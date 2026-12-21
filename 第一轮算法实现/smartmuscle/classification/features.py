"""Pure A10 feature extraction.

Historical reproduction follows ``复算自动分段与分类.py`` and
``复算信号特征增益.py`` exactly for the data windows they define.  The public
entry :func:`extract_features` never reads action labels, session paths or plan
boundaries; only ``rep.start_ms`` / ``rep.end_ms`` and numeric signals are
used.

Units: IMU m/s^2, rad/s, uT; gyro magnitude percentile deg/s; EMG RMS uV;
EMG MDF Hz (historical table provenance only); FLEX ADC code; normalised EMG
and FLEX profiles are dimensionless (1).
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from .errors import FeatureInputError
from .specs import (
    BIN_MS,
    EMG_SAMPLES_PER_BIN,
    FLEX_BASELINE_SAMPLES,
    HISTORY_MDF_PROFILE,
    RELATIVE_DENOM_EPS,
    FeatureSpec,
    get_feature_spec,
)
from .types import FeatureVector


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _rep_window(rep: Any) -> tuple[float, float]:
    start = _get_field(rep, "start_ms")
    end = _get_field(rep, "end_ms")
    if start is None or end is None:
        raise FeatureInputError("rep_missing_interval", "rep must provide start_ms and end_ms")
    if isinstance(start, bool) or isinstance(end, bool):
        raise FeatureInputError("invalid_rep_interval", "rep times must be numeric, not booleans")
    try:
        a = float(start)
        b = float(end)
    except (TypeError, ValueError) as exc:
        raise FeatureInputError("invalid_rep_interval", "rep times must be numeric") from exc
    if not (math.isfinite(a) and math.isfinite(b)) or a < 0 or not (a < b):
        raise FeatureInputError("invalid_rep_interval", f"need finite 0 <= start_ms < end_ms, got [{a}, {b})")
    return a, b


def _signal_present(signals: Any, key: str) -> bool:
    if signals is None:
        return False
    if isinstance(signals, Mapping):
        value = signals.get(key)
    else:
        value = getattr(signals, key, None)
    if value is None:
        return False
    if isinstance(value, Mapping):
        value = value.get("values", value.get("samples", value.get("data")))
    return value is not None


def has_signal(signals: Any, key: str) -> bool:
    """Whether a named channel is present (without validating its contents)."""

    return _signal_present(signals, key)


def _read_signal(signals: Any, key: str) -> tuple[np.ndarray, np.ndarray | None]:
    if signals is None:
        raise FeatureInputError("missing_signals", f"signals is None; {key} channel required")
    if isinstance(signals, Mapping):
        if key not in signals or signals[key] is None:
            raise FeatureInputError(f"{key}_unavailable", f"signals lacks {key!r}")
        value = signals[key]
    else:
        value = getattr(signals, key, None)
        if value is None:
            raise FeatureInputError(f"{key}_unavailable", f"signals lacks {key!r}")
    t_ms: Any = None
    if isinstance(value, Mapping):
        t_ms = value.get("t_ms")
        if "values" in value:
            value = value["values"]
        elif "samples" in value:
            value = value["samples"]
        elif "data" in value:
            value = value["data"]
        else:
            raise FeatureInputError("signal_mapping_missing_values", f"{key} mapping must have values/samples/data")
    else:
        # A lightweight wrapper may instead expose .values / .samples.
        if hasattr(value, "values") and not isinstance(value, np.ndarray):
            value = value.values
        elif hasattr(value, "samples"):
            value = value.samples
    try:
        arr = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise FeatureInputError("signal_not_numeric", f"{key} must be numeric") from exc
    if arr.size == 0:
        raise FeatureInputError(f"empty_{key}_signal", f"{key} signal is empty")
    if not np.isfinite(arr).all():
        raise FeatureInputError("signal_not_finite", f"{key} contains NaN or infinity")
    t = None if t_ms is None else np.asarray(t_ms, dtype=np.float64)
    return arr, t


def _validate_native_grid(t: np.ndarray | None, length: int, step_ms: float, key: str) -> None:
    """The index formulas are valid only on the native, zero-origin grid."""

    if t is None:
        return
    if t.ndim != 1 or len(t) != length:
        raise FeatureInputError("signal_time_length_mismatch", f"{key}.t_ms length must equal values length")
    if not np.isfinite(t).all():
        raise FeatureInputError("signal_not_finite", f"{key}.t_ms contains non-finite values")
    expected = np.arange(length, dtype=np.float64) * step_ms
    if not np.allclose(t, expected, rtol=0.0, atol=1e-6):
        raise FeatureInputError(
            "non_native_time_grid",
            f"{key} must be zero-origin {step_ms:g} ms grid for index-window extraction",
        )


def _channels(signals: Any, key: str, step_ms: float) -> np.ndarray:
    arr, t = _read_signal(signals, key)
    _validate_native_grid(t, len(arr), step_ms, key)
    return arr


def imu_column_count(signals: Any) -> int:
    """Return the available IMU axis count (6 or 9) or raise FeatureInputError."""

    arr = _channels(signals, "imu", 10.0)
    if arr.ndim != 2 or arr.shape[1] not in (6, 9):
        raise FeatureInputError("invalid_imu_shape", f"IMU array must be (N,6) or (N,9), got {arr.shape}")
    return int(arr.shape[1])


def _imu_values(profile: str, x: np.ndarray) -> tuple[np.ndarray, dict[str, Any]]:
    if x.shape[1] not in (6, 9):
        raise FeatureInputError("invalid_imu_shape", f"IMU slice must have 6 or 9 axes, got {x.shape}")
    n = int(x.shape[0])
    if profile in {"B", "BP"} and x.shape[1] != 9:
        raise FeatureInputError("magnetic_axes_missing", f"{profile} requires all nine IMU axes")
    if n == 0:
        raise FeatureInputError("empty_imu_window", "the [start,end) IMU row slice is empty")
    if profile in {"P", "BP", "SP"} and n < 4:
        raise FeatureInputError(
            "too_few_imu_samples_for_quarters",
            f"{profile} requires at least four IMU samples for four non-empty quarters; got {n}",
        )

    gyro_p95 = float(np.percentile(np.linalg.norm(x[:, 3:6], axis=1) * 180.0 / np.pi, 95))
    diagnostics: dict[str, Any] = {"imu_sample_count": n, "imu_quarter_samples": None}

    if profile == "B":
        values = np.concatenate([x.mean(axis=0), x.std(axis=0), [gyro_p95]])
    elif profile == "S":
        six = x[:, :6]
        values = np.concatenate([six.mean(axis=0), six.std(axis=0), [gyro_p95]])
    else:
        quarters = np.array_split(x, 4)
        diagnostics["imu_quarter_samples"] = [int(len(q)) for q in quarters]
        path = np.concatenate([q[:, :6].mean(axis=0) for q in quarters])
        if profile == "P":
            values = path
        elif profile == "BP":
            values = np.concatenate([x.mean(axis=0), x.std(axis=0), [gyro_p95], path])
        elif profile == "SP":
            six = x[:, :6]
            values = np.concatenate([six.mean(axis=0), six.std(axis=0), [gyro_p95], path])
        else:
            raise FeatureInputError("unknown_feature_profile", f"profile {profile!r} is not an IMU feature profile")
    return np.asarray(values, dtype=np.float64), diagnostics


def _historical_stats(rep: Any, signals: Any) -> tuple[float, float]:
    stats = None
    if isinstance(signals, Mapping):
        stats = signals.get("historical_given_stats")
    if stats is None:
        stats = _get_field(rep, "historical_stats")
    if stats is None:
        raise FeatureInputError(
            "historical_given_stats_unavailable",
            "L/LR need table RMS and MDF in signals['historical_given_stats'] (never infer from file names)",
        )
    if not isinstance(stats, Mapping):
        raise FeatureInputError("historical_given_stats_invalid", "historical_given_stats must be a mapping")
    profile = stats.get("mdf_profile", HISTORY_MDF_PROFILE)
    if profile != HISTORY_MDF_PROFILE:
        raise FeatureInputError(
            "mdf_profile_mismatch",
            f"historical 14-d features require mdf_profile={HISTORY_MDF_PROFILE!r}, got {profile!r}",
        )
    scope = stats.get("feature_scope", "rep")
    if scope != "rep":
        raise FeatureInputError("feature_scope_mismatch", f"historical given features are rep-scoped, got {scope!r}")
    rms = stats.get("rms_uv", stats.get("RMS"))
    mdf = stats.get("mdf_hz", stats.get("MDF"))
    if rms is None:
        raise FeatureInputError("rms_unavailable", "historical_given_stats lacks rms_uv/RMS")
    if mdf is None:
        raise FeatureInputError("mdf_unavailable", "historical_given_stats lacks mdf_hz/MDF")
    try:
        rms_value = float(rms)
        mdf_value = float(mdf)
    except (TypeError, ValueError) as exc:
        raise FeatureInputError("historical_given_stats_invalid", "RMS and MDF must be numeric") from exc
    if not (math.isfinite(rms_value) and math.isfinite(mdf_value)) or rms_value < 0 or mdf_value < 0:
        raise FeatureInputError("historical_given_stats_invalid", "RMS and MDF must be finite and non-negative")
    return rms_value, mdf_value


def _relative_profile(z: np.ndarray) -> np.ndarray:
    if len(z) < 4:
        raise FeatureInputError("too_few_20ms_bins_for_quarters", "four non-empty quarters need at least four bins")
    quarters = np.array_split(z, 4)
    means = np.asarray([float(part.mean()) for part in quarters], dtype=np.float64)
    denom = float(np.mean(np.abs(z))) + RELATIVE_DENOM_EPS
    return means / denom


def electromechanical_diagnostics(
    u: Sequence[float] | np.ndarray,
    w: Sequence[float] | np.ndarray,
    *,
    window_start_20ms_ms: float = 0.0,
    n_level_bins: int = 10,
) -> dict[str, Any]:
    """Describe peak order and matched-FLEX-level loading/release EMG difference.

    This is a diagnostic only and is never appended to the 14-dimensional
    feature vector.  Bins are the same 20 ms sequences used by R.  Peak times
    are nominal bin starts (20 ms resolution); no sub-bin or physiological
    latency is claimed.  Loading is defined as bins up to and including the
    first FLEX peak; release is the remaining bins.  FLEX levels divide that
    segment's baseline-subtracted FLEX range into ``n_level_bins`` equal-width
    bands.  The reported delta is mean(EMG RMS loading) - mean(EMG RMS
    release) for bins at the same FLEX level; positive means higher EMG during
    loading at that matched level.
    """

    from .specs import BIN_MS

    a = np.asarray(u, dtype=np.float64)
    b = np.asarray(w, dtype=np.float64)
    if a.ndim != 1 or b.ndim != 1 or len(a) != len(b) or len(a) == 0:
        raise FeatureInputError("invalid_diagnostic_sequences", "u and w must be equal-length non-empty 1-D arrays")
    if not (np.isfinite(a).all() and np.isfinite(b).all()):
        raise FeatureInputError("signal_not_finite", "diagnostic sequences must be finite")
    if n_level_bins < 1:
        raise FeatureInputError("invalid_level_bins", "n_level_bins must be a positive integer")
    n = int(len(a))
    emg_peak = int(np.argmax(a))
    flex_peak = int(np.argmax(b))
    lag = (emg_peak - flex_peak) * BIN_MS
    if lag > 0:
        order = "emg_before_flex"
    elif lag < 0:
        order = "emg_after_flex"
    else:
        order = "same_20ms_bin"
    result: dict[str, Any] = {
        "available": True,
        "bin_ms": BIN_MS,
        "n_bins": n,
        "emg_peak_bin": emg_peak,
        "flex_peak_bin": flex_peak,
        "emg_peak_time_ms": float(window_start_20ms_ms) + emg_peak * BIN_MS,
        "flex_peak_time_ms": float(window_start_20ms_ms) + flex_peak * BIN_MS,
        "emg_peak_minus_flex_peak_ms": float(lag),
        "peak_order": order,
        "loading_release": {"available": False},
    }
    loading_mask = np.arange(n) <= flex_peak
    release_mask = ~loading_mask
    span = float(b.max() - b.min())
    if not loading_mask.any() or not release_mask.any() or span <= RELATIVE_DENOM_EPS:
        reason = "flex_peak_at_segment_edge" if not (loading_mask.any() and release_mask.any()) else "flat_flex_trajectory"
        result["loading_release"] = {"available": False, "reason": reason}
        return result
    levels = np.floor((b - float(b.min())) / span * n_level_bins).astype(int)
    levels = np.clip(levels, 0, n_level_bins - 1)
    per_level: list[dict[str, Any]] = []
    deltas: list[float] = []
    for level in range(n_level_bins):
        load = loading_mask & (levels == level)
        release = release_mask & (levels == level)
        if load.any() and release.any():
            load_mean = float(a[load].mean())
            release_mean = float(a[release].mean())
            delta = load_mean - release_mean
            per_level.append(
                {
                    "level": level,
                    "loading_n": int(load.sum()),
                    "release_n": int(release.sum()),
                    "loading_emg_rms_uV": load_mean,
                    "release_emg_rms_uV": release_mean,
                    "loading_minus_release_uV": delta,
                }
            )
            deltas.append(delta)
    result["loading_release"] = {
        "available": bool(deltas),
        "reason": None if deltas else "no_flex_level_has_both_loading_and_release",
        "n_level_bins": n_level_bins,
        "n_matched_levels": len(deltas),
        "per_level": per_level,
        "mean_loading_minus_release_uV": float(np.mean(deltas)) if deltas else None,
        "median_loading_minus_release_uV": float(np.median(deltas)) if deltas else None,
    }
    return result


def _given_sequences(rep: Any, signals: Any) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    a, b = _rep_window(rep)
    emg = _channels(signals, "emg", 2.0).reshape(-1)
    flex = _channels(signals, "flex", 20.0).reshape(-1)
    if len(emg) < EMG_SAMPLES_PER_BIN:
        raise FeatureInputError("emg_too_short", "EMG needs at least one complete 10-sample (20 ms) bin")
    if len(flex) < FLEX_BASELINE_SAMPLES:
        raise FeatureInputError(
            "flex_baseline_too_short",
            f"FLEX baseline needs the first {FLEX_BASELINE_SAMPLES} samples; got {len(flex)}",
        )
    lo = int(math.ceil(a / BIN_MS))
    hi = int(math.floor(b / BIN_MS))
    n_bins = hi - lo
    if n_bins < 1:
        raise FeatureInputError("empty_20ms_window", "no complete 20 ms bin lies inside [start_ms,end_ms)")
    if n_bins < 4:
        raise FeatureInputError(
            "too_few_20ms_bins_for_quarters",
            f"four non-empty 20 ms quarters require at least four bins; got {n_bins}",
        )
    emg_complete = len(emg) // EMG_SAMPLES_PER_BIN
    if hi > emg_complete:
        raise FeatureInputError(
            "emg_window_out_of_bounds",
            f"activity ends at 20 ms bin {hi}, but only {emg_complete} complete EMG bins exist",
        )
    if hi > len(flex):
        raise FeatureInputError("flex_window_out_of_bounds", f"activity ends at bin {hi}, but only {len(flex)} FLEX samples exist")
    # EMG RMS per complete 20 ms box (ten 500 Hz samples).  A trailing partial
    # box, if any, is never used.  Indexing is from session start, matching the
    # historical 复算信号特征增益.py grouping.
    emg_boxes = emg[: emg_complete * EMG_SAMPLES_PER_BIN].reshape(emg_complete, EMG_SAMPLES_PER_BIN)
    emg_rms = np.sqrt(np.mean(np.square(emg_boxes), axis=1))
    baseline = float(np.median(flex[:FLEX_BASELINE_SAMPLES]))
    u = emg_rms[lo:hi].copy()
    w = (flex[lo:hi] - baseline).copy()
    abs_u = float(np.mean(np.abs(u)))
    abs_w = float(np.mean(np.abs(w)))
    if abs_u < RELATIVE_DENOM_EPS:
        raise FeatureInputError("low_signal_amplitude", f"EMG mean |RMS| {abs_u:g} is below epsilon {RELATIVE_DENOM_EPS:g}")
    if abs_w < RELATIVE_DENOM_EPS:
        raise FeatureInputError("low_signal_amplitude", f"FLEX mean |delta| {abs_w:g} is below epsilon {RELATIVE_DENOM_EPS:g}")
    context = {
        "start_ms": a,
        "end_ms": b,
        "emg_bin_range": [lo, hi],
        "n_20ms_bins": n_bins,
        "emg_quarter_samples": [int(len(part)) for part in np.array_split(u, 4)],
        "flex_quarter_samples": [int(len(part)) for part in np.array_split(w, 4)],
        "emg_abs_mean_uV": abs_u,
        "flex_abs_mean_delta_adc": abs_w,
        "flex_baseline_median_adc": baseline,
        "relative_epsilon": RELATIVE_DENOM_EPS,
        "window_start_20ms_ms": float(lo * BIN_MS),
    }
    return u, w, context


def _extract_given(profile: str, rep: Any, signals: Any) -> FeatureVector:
    u, w, context = _given_sequences(rep, signals)
    parts: list[float] = []
    if profile in {"L", "LR"}:
        rms_value, mdf_value = _historical_stats(rep, signals)
        flex_percentiles = np.percentile(w, [10, 50, 90, 100])
        parts.extend([rms_value, mdf_value, *map(float, flex_percentiles)])
    if profile in {"R", "LR"}:
        parts.extend(map(float, _relative_profile(u)))
        parts.extend(map(float, _relative_profile(w)))
    diagnostics = {
        "given_window": context,
        "electromechanical": electromechanical_diagnostics(
            u, w, window_start_20ms_ms=context["window_start_20ms_ms"]
        ),
        "mdf_profile": HISTORY_MDF_PROFILE if profile in {"L", "LR"} else None,
        "global_correlation_features_used": False,
    }
    return FeatureVector(spec=get_feature_spec(profile), values=tuple(parts), diagnostics=diagnostics)


def extract_features(rep: Any, signals: Any, profile: str) -> FeatureVector:
    """Extract one A10 feature vector for a half-open ``[start_ms,end_ms)`` rep.

    Parameters
    ----------
    rep:
        Mapping/object with finite numeric ``start_ms`` and ``end_ms`` (session
        milliseconds, half-open).  For the historical given-segment baseline
        the caller supplies the table's activity window (its ``pause_start_ms``
        as ``end_ms``).  Optional label-like fields are ignored.
    signals:
        Mapping/object with session-aligned full arrays on the native zero-origin
        grid: ``imu`` is (N,6) or (N,9); ``emg`` is 500 Hz and ``flex`` 50 Hz.
        A channel may be a sequence, an object with ``values``, or a mapping
        with ``values``/``samples`` and optional ``t_ms``.  If ``t_ms`` is
        present it must equal the native grid.  IMU rows are selected by
        ``ceil(start_ms/10)`` .. ``ceil(end_ms/10)`` (end exclusive); EMG is
        grouped into ten-sample 20 ms RMS boxes; FLEX subtracts the median of
        the first 250 samples and uses complete 20 ms bins inside the interval.
        ``L``/``LR`` additionally require ``historical_given_stats`` with
        ``rms_uv`` and ``mdf_hz`` (or table keys RMS/MDF) and
        ``mdf_profile='history_bin256'``; they never read plan-table paths.
    profile:
        ``B`` (19), ``S`` (13), ``P`` (24), ``BP`` (43), ``SP`` (37), historical
        given-segment ``L`` (6), ``R`` (8), ``LR`` (14).  The batch-5 deployment
        profile ``EMG_FLEX_WS`` is only accepted from an injected A07 provider,
        not fabricated here.

    Returns
    -------
    FeatureVector:
        Exact ordered values, units and FeatureSpec plus JSON-safe diagnostics
        (including peak timing and matched-FLEX-level loading/release delta for
        given-segment profiles).  Diagnostics do not add dimensions.

    Raises
    ------
    FeatureInputError:
        Missing/malformed signals, non-native grid, empty/underfilled window
        (<4 samples/bins), non-finite values, insufficient FLEX baseline, low
        amplitude (<1e-8 relative denominator) or missing/incompatible MDF.
    """

    try:
        spec: FeatureSpec = get_feature_spec(profile)
    except KeyError as exc:
        raise FeatureInputError("unknown_feature_profile", f"unknown A10 feature profile {profile!r}") from exc
    if profile == "EMG_FLEX_WS":
        raise FeatureInputError(
            "a07_whole_session_features_unavailable",
            "EMG_FLEX_WS must be supplied by a validated A07 whole-session feature provider",
        )
    if profile in {"L", "R", "LR"}:
        return _extract_given(profile, rep, signals)

    a, b = _rep_window(rep)
    imu = _channels(signals, "imu", 10.0)
    if imu.ndim != 2 or imu.shape[1] not in (6, 9):
        raise FeatureInputError("invalid_imu_shape", f"IMU array must be (N,6) or (N,9), got {imu.shape}")
    lo = int(math.ceil(a / 10.0))
    hi = int(math.ceil(b / 10.0))
    if hi > len(imu):
        raise FeatureInputError(
            "imu_window_out_of_bounds", f"IMU rows [{lo},{hi}) exceed the available {len(imu)} rows"
        )
    values, diagnostics = _imu_values(profile, imu[lo:hi])
    diagnostics = {**diagnostics, "imu_row_range": [lo, hi]}
    return FeatureVector(spec=spec, values=tuple(map(float, values)), diagnostics=diagnostics)


__all__ = [
    "electromechanical_diagnostics",
    "extract_features",
    "has_signal",
    "imu_column_count",
    "feature_names",
    "feature_units",
]


def feature_names(profile: str) -> tuple[str, ...]:
    from .specs import feature_names as _feature_names

    return _feature_names(profile)


def feature_units(profile: str) -> tuple[str, ...]:
    from .specs import feature_units as _feature_units

    return _feature_units(profile)
