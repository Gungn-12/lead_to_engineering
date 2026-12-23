"""Whole-repetition (A10 scope ``whole_session``) EMG RMS/MDF feature entry.

A10 froze the deployment backup profile ``EMG_FLEX_WS`` with
``feature_scope="whole_session"``, ``mdf_profile="welch_v04"``,
``branch="raw"`` and 14 ordered names.  The window is the single effective
prediction interval ``[rep.start_ms, rep.end_ms)`` of that repetition — not a
phase average and not all repetitions of a session merged.  The same
extractor is intended for A10 training and inference.

``whole_session_features(rep, signals)`` is directly usable as A10's
``a07_feature_provider``: it returns the provider mapping (all provenance
fields, names, units, values) and raises A10's ``FeatureInputError`` with a
concrete code when the data are insufficient.  ``whole_session_emg`` is the
nullable diagnostic form for callers that want a status/reason instead of an
exception.

EMG is the raw branch (A10 frozen spec), RMS = sqrt(mean(raw²)) over the
ceil-aligned samples in the interval; MDF/band ratios are ``welch_v04`` over
those same contiguous raw samples.  FLEX percentiles and quarter profiles
follow A10's frozen 14-d definition exactly (20 ms bins aligned to session
zero; FLEX baseline = median of the first 250 samples).
"""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .config import (
    DEFAULT_CONFIG,
    EmgFeatureConfig,
    PROFILE_WELCH,
)
from .errors import EmgFeatureError
from .spectrum import welch_v04

WHOLE_SESSION_PROFILE = "EMG_FLEX_WS"
WHOLE_SESSION_FEATURE_ID = "a10_emg_flex_lr_14d_whole_session"
WHOLE_SESSION_FEATURE_VERSION = "2.0.0+welch-v04"
WHOLE_SESSION_ALGORITHM_VERSION = "welch_v04"
RELATIVE_DENOM_EPS = 1e-8
FLEX_BASELINE_SAMPLES = 250
EMG_BIN_SAMPLES = 10
BIN_MS = 20.0

WS_NAMES: tuple[str, ...] = (
    "emg_rms_uV",
    "emg_mdf_Hz",
    "flex_delta_p10_ADC",
    "flex_delta_p50_ADC",
    "flex_delta_p90_ADC",
    "flex_delta_p100_ADC",
    "emg_rel_mean_q1",
    "emg_rel_mean_q2",
    "emg_rel_mean_q3",
    "emg_rel_mean_q4",
    "flex_rel_mean_q1",
    "flex_rel_mean_q2",
    "flex_rel_mean_q3",
    "flex_rel_mean_q4",
)
WS_UNITS: tuple[str, ...] = (
    "uV",
    "Hz",
    "ADC",
    "ADC",
    "ADC",
    "ADC",
    "1",
    "1",
    "1",
    "1",
    "1",
    "1",
    "1",
    "1",
)

WHOLE_SESSION_FEATURE_SPEC: dict[str, Any] = {
    "feature_id": WHOLE_SESSION_FEATURE_ID,
    "feature_version": WHOLE_SESSION_FEATURE_VERSION,
    "feature_scope": "whole_session",
    "mdf_profile": PROFILE_WELCH,
    "branch": "raw",
    "sampling_rate_hz": 500.0,
    "window_type": "hann_periodic",
    "window_samples": 256,
    "overlap_samples": 128,
    "band_hz": [20.0, 210.0],
    "algorithm_version": WHOLE_SESSION_ALGORITHM_VERSION,
}


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _rep_window(rep: Any) -> tuple[float, float, str | None, str | None, str | None]:
    a = _field(rep, "start_ms")
    b = _field(rep, "end_ms")
    if a is None or b is None:
        raise EmgFeatureError("rep_missing_interval", "rep needs start_ms and end_ms")
    try:
        af, bf = float(a), float(b)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("invalid_rep_interval", "rep times must be numeric") from exc
    if not (math.isfinite(af) and math.isfinite(bf)) or af < 0.0 or not (af < bf):
        raise EmgFeatureError("invalid_rep_interval", f"need finite 0 <= start_ms < end_ms, got [{af},{bf})")
    rep_id = _field(rep, "rep_id", _field(rep, "id"))
    return af, bf, (None if rep_id is None else str(rep_id)), _field(rep, "set_id"), _field(rep, "session_id")


def _read_channel(signals: Any, key: str, step_ms: float) -> tuple[np.ndarray | None, str | None]:
    if signals is None:
        return None, f"{key}_signal_unavailable"
    value = _field(signals, key)
    if value is None:
        return None, f"{key}_signal_unavailable"
    t_ms = None
    if isinstance(value, Mapping):
        t_ms = value.get("t_ms")
        for field_name in ("values", "samples", "data"):
            if field_name in value:
                value = value[field_name]
                break
        else:
            raise EmgFeatureError("signal_mapping_missing_values", f"{key} mapping must have values/samples/data")
    elif hasattr(value, "values") and not isinstance(value, np.ndarray):
        value = value.values
    try:
        arr = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("signal_not_numeric", f"{key} must be numeric") from exc
    if arr.ndim == 2 and arr.shape[1] == 1:
        arr = arr[:, 0]
    if arr.ndim != 1:
        raise EmgFeatureError("invalid_signal_shape", f"{key} must be a 1-D native-grid array")
    if arr.size == 0:
        return None, f"empty_{key}_signal"
    if not np.isfinite(arr).all():
        return None, "signal_not_finite"
    if t_ms is not None:
        t = np.asarray(t_ms, dtype=np.float64)
        expected = np.arange(arr.size, dtype=np.float64) * step_ms
        if t.ndim != 1 or t.size != arr.size or not np.allclose(t, expected, rtol=0.0, atol=1e-6):
            raise EmgFeatureError(
                "non_native_time_grid",
                f"{key} t_ms must equal 0,{step_ms},... on the native zero-origin grid",
            )
    return arr, None


def _relative_profile(values: np.ndarray) -> list[float]:
    denom = float(np.mean(np.abs(values)))
    return [float(part.mean() / (denom + RELATIVE_DENOM_EPS)) for part in np.array_split(values, 4)]


def _unavailable(
    reason: str,
    *,
    start_ms: float | None = None,
    end_ms: float | None = None,
    rep_id: str | None = None,
    set_id: str | None = None,
    session_id: str | None = None,
    diagnostics: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "reason": reason,
        "session_id": session_id,
        "set_id": set_id,
        "rep_id": rep_id,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "n_samples": None,
        "n_windows": None,
        "window_start_ms": None,
        "rms_uv": None,
        "mav_uv": None,
        "mdf_hz": None,
        "band_ratios": {"20_60": None, "60_120": None, "120_210": None},
        "band_powers_uv2": {"20_60": None, "60_120": None, "120_210": None},
        "total_band_power_uv2": None,
        "freq_hz": None,
        "psd_uv2_per_hz": None,
        "names": list(WS_NAMES),
        "units": list(WS_UNITS),
        "values": None,
        "feature_spec": dict(WHOLE_SESSION_FEATURE_SPEC),
        "diagnostics": dict(diagnostics or {}),
    }


def whole_session_emg(
    rep: Any,
    signals: Any,
    *,
    config: EmgFeatureConfig | None = None,
) -> dict[str, Any]:
    """Nullable diagnostic form of the 14-d whole-repetition A10 provider.

    Returns a JSON-safe dict with ``status`` and ``reason``; on success
    ``values`` holds the 14 floats in ``WS_NAMES`` order, plus the full
    spectrum and diagnostics.  Data-domain refusals give null values and a
    reason; malformed shapes raise :class:`EmgFeatureError`.
    """

    cfg = config or DEFAULT_CONFIG
    a, b, rep_id, set_id, session_id = _rep_window(rep)
    session_id = session_id if session_id is not None else None

    emg, emg_missing = _read_channel(signals, "emg", 2.0)
    if emg is None:
        return _unavailable(emg_missing or "emg_signal_unavailable", start_ms=a, end_ms=b,
                            rep_id=rep_id, set_id=set_id, session_id=session_id)
    flex, flex_missing = _read_channel(signals, "flex", 20.0)
    if flex is None:
        return _unavailable(flex_missing or "flex_signal_unavailable", start_ms=a, end_ms=b,
                            rep_id=rep_id, set_id=set_id, session_id=session_id)

    n_emg = int(emg.size)
    i0 = int(math.ceil(a / 2.0 - 1e-9))
    i1 = int(math.ceil(b / 2.0 - 1e-9))
    if i0 < 0 or i1 <= i0 or i1 > n_emg:
        return _unavailable("emg_window_out_of_bounds", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id,
                            diagnostics={"emg_sample_range": [i0, i1], "emg_samples": n_emg})
    emg_slice = emg[i0:i1]
    n_samples = int(emg_slice.size)
    rms_uv = float(np.sqrt(np.mean(emg_slice * emg_slice)))
    mav_uv = float(np.mean(np.abs(emg_slice)))

    spec = welch_v04(
        emg_slice,
        sampling_rate_hz=500.0,
        scope="whole_session",
        branch="raw",
        t0_ms=float(i0 * 2.0),
        config=cfg,
    )
    diagnostics: dict[str, Any] = {
        "emg_sample_range": [i0, i1],
        "emg_window_start_ms": float(i0 * 2.0),
        "emg_window_end_ms_exclusive": float(i1 * 2.0),
        "emg_window_rule": "sample i is in [start,end) iff t_i=i*2ms is in the half-open interval; i0=ceil(start/2), i1=ceil(end/2)",
        "mdf_scope": "whole_session (single effective prediction interval [start_ms,end_ms)); never an average of phase MDF",
        "mdf_profile": PROFILE_WELCH,
        "branch": "raw",
        "welch_n_windows": int(spec.n_windows),
        "welch_window_start_ms": list(spec.window_start_ms or ()),
        "welch_status": spec.status,
        "welch_reason": spec.reason,
        "welch_window_start_samples_in_slice": list(spec.window_start_samples),
        "config_version": cfg.config_version,
    }
    if spec.status != "available":
        # Keep the RMS/MAV diagnostic visible, but the 14-d vector is unavailable.
        out = _unavailable(spec.reason or "welch_unavailable", start_ms=a, end_ms=b, rep_id=rep_id,
                           set_id=set_id, session_id=session_id, diagnostics=diagnostics)
        out["n_samples"] = n_samples
        out["n_windows"] = int(spec.n_windows)
        out["rms_uv"] = rms_uv
        out["mav_uv"] = mav_uv
        out["diagnostics"] = diagnostics
        return out

    # ---- FLEX / quarter-profile terms follow A10's frozen 14-d definition ----
    if flex.size < FLEX_BASELINE_SAMPLES:
        diagnostics["n_flex_samples"] = int(flex.size)
        return _unavailable("flex_baseline_too_short", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id, diagnostics=diagnostics)
    lo = int(math.ceil(a / BIN_MS - 1e-9))
    hi = int(math.floor(b / BIN_MS + 1e-9))
    n_bins = hi - lo
    if n_bins < 1:
        return _unavailable("empty_20ms_window", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id, diagnostics=diagnostics)
    if n_bins < 4:
        return _unavailable("too_few_20ms_bins_for_quarters", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id,
                            diagnostics={**diagnostics, "emg_bin_range": [lo, hi], "n_20ms_bins": n_bins})
    emg_complete = n_emg // EMG_BIN_SAMPLES
    if hi > emg_complete:
        return _unavailable("emg_window_out_of_bounds", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id,
                            diagnostics={**diagnostics, "emg_bin_range": [lo, hi], "emg_complete_bins": emg_complete})
    if hi > int(flex.size):
        return _unavailable("flex_window_out_of_bounds", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id,
                            diagnostics={**diagnostics, "emg_bin_range": [lo, hi], "flex_samples": int(flex.size)})
    emg_boxes = emg[: emg_complete * EMG_BIN_SAMPLES].reshape(emg_complete, EMG_BIN_SAMPLES)
    emg_box_rms = np.sqrt(np.mean(emg_boxes * emg_boxes, axis=1))
    u = emg_box_rms[lo:hi].copy()
    baseline = float(np.median(flex[:FLEX_BASELINE_SAMPLES]))
    w = flex[lo:hi].astype(np.float64) - baseline
    abs_u = float(np.mean(np.abs(u)))
    abs_w = float(np.mean(np.abs(w)))
    diagnostics.update(
        {
            "emg_bin_range": [lo, hi],
            "n_20ms_bins": n_bins,
            "emg_quarter_samples": [int(len(part)) for part in np.array_split(u, 4)],
            "flex_quarter_samples": [int(len(part)) for part in np.array_split(w, 4)],
            "emg_abs_mean_uV": abs_u,
            "flex_abs_mean_delta_ADC": abs_w,
            "flex_baseline_median_ADC": baseline,
            "relative_epsilon": RELATIVE_DENOM_EPS,
            "window_start_20ms_ms": float(lo * BIN_MS),
            "flex_baseline_window_samples": [0, FLEX_BASELINE_SAMPLES],
        }
    )
    if abs_u < RELATIVE_DENOM_EPS:
        return _unavailable("low_signal_amplitude", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id, diagnostics=diagnostics)
    if abs_w < RELATIVE_DENOM_EPS:
        return _unavailable("low_signal_amplitude", start_ms=a, end_ms=b, rep_id=rep_id,
                            set_id=set_id, session_id=session_id, diagnostics=diagnostics)
    flex_p = np.percentile(w, [10, 50, 90, 100])
    emg_q = _relative_profile(u)
    flex_q = _relative_profile(w)
    values = [rms_uv, float(spec.mdf_hz), *map(float, flex_p), *emg_q, *flex_q]
    if len(values) != len(WS_NAMES):
        raise EmgFeatureError("internal_dimension_mismatch", "whole-session feature dimension is not 14")
    return {
        "status": "available",
        "reason": None,
        "session_id": session_id,
        "set_id": set_id,
        "rep_id": rep_id,
        "start_ms": a,
        "end_ms": b,
        "n_samples": n_samples,
        "n_windows": int(spec.n_windows),
        "window_start_ms": list(spec.window_start_ms or ()),
        "rms_uv": rms_uv,
        "mav_uv": mav_uv,
        "mdf_hz": float(spec.mdf_hz),
        "band_ratios": dict(spec.band_ratios),
        "band_powers_uv2": dict(spec.band_powers_uv2),
        "total_band_power_uv2": spec.total_band_power_uv2,
        "freq_hz": list(spec.freq_hz),
        "psd_uv2_per_hz": list(spec.psd_uv2_per_hz),
        "names": list(WS_NAMES),
        "units": list(WS_UNITS),
        "values": values,
        "feature_spec": dict(WHOLE_SESSION_FEATURE_SPEC),
        "diagnostics": diagnostics,
    }


def _raise_a10_feature_input(code: str, message: str, details: Mapping[str, Any] | None = None) -> None:
    """Raise A10's FeatureInputError so classify_rep turns this into unavailable."""

    try:
        from smartmuscle.classification.errors import FeatureInputError
    except Exception as exc:  # pragma: no cover - classification always exists in E
        raise EmgFeatureError(code, message, details=details) from exc
    raise FeatureInputError(code, message, details=details or {})


def whole_session_features(
    rep: Any,
    signals: Any,
    *,
    config: EmgFeatureConfig | None = None,
) -> dict[str, Any]:
    """A10-compatible ``a07_feature_provider(rep, signals)`` result.

    Returns a mapping with every frozen ``EMG_FLEX_WS`` provenance field,
    ``names``/``units``/``values`` (14) and ``diagnostics``.  Insufficient data
    or malformed inputs raise ``smartmuscle.classification.errors.FeatureInputError``
    with a stable reason code, which ``classify_rep`` converts into an
    ``unavailable`` classification result.
    """

    try:
        detailed = whole_session_emg(rep, signals, config=config)
    except EmgFeatureError as exc:
        _raise_a10_feature_input(exc.code, exc.message, exc.details)
    if detailed["status"] != "available":
        _raise_a10_feature_input(
            detailed["reason"] or "whole_session_emg_unavailable",
            f"A07 whole-session EMG feature unavailable: {detailed['reason']}",
            {"diagnostics": detailed.get("diagnostics", {})},
        )
    spec = detailed["feature_spec"]
    return {
        "profile": WHOLE_SESSION_PROFILE,
        "feature_id": spec["feature_id"],
        "feature_version": spec["feature_version"],
        "feature_scope": spec["feature_scope"],
        "mdf_profile": spec["mdf_profile"],
        "branch": spec["branch"],
        "sampling_rate_hz": spec["sampling_rate_hz"],
        "window_type": spec["window_type"],
        "window_samples": spec["window_samples"],
        "overlap_samples": spec["overlap_samples"],
        "band_hz": list(spec["band_hz"]),
        "algorithm_version": spec["algorithm_version"],
        "names": list(detailed["names"]),
        "units": list(detailed["units"]),
        "values": list(detailed["values"]),
        "diagnostics": dict(detailed["diagnostics"]),
    }


# A short alias some callers may use; the canonical A07 name is whole_session_features.
a07_whole_session_provider = whole_session_features

__all__ = [
    "WHOLE_SESSION_FEATURE_ID",
    "WHOLE_SESSION_FEATURE_SPEC",
    "WHOLE_SESSION_FEATURE_VERSION",
    "WHOLE_SESSION_PROFILE",
    "WS_NAMES",
    "WS_UNITS",
    "a07_whole_session_provider",
    "whole_session_emg",
    "whole_session_features",
]
