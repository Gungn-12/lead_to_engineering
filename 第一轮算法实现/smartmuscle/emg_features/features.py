"""``phase_features(signal, phase, quality)`` — algorithm 01 + 06 by phase.

Only the native 500 Hz grid, physical session-time phase intervals and
complete windows fully inside the phase (and inside one contiguous valid run)
are used.  Nothing here reads plan labels, exercise names or file paths, and
nothing stretches/re-samples time.

Scope of the frozen result fields
---------------------------------
* ``mdf_hz`` and the three band ratios: ``welch_v04`` scope ``phase`` on the
  selected branch (default ``filtered``), windows wholly inside this phase.
* amplitude ``rms_uv``/``mav_uv``: selected branch samples inside
  ``[start_ms,end_ms)`` marked valid; ``coverage_fraction`` is reported.
* envelope metrics: always from the filtered branch 25-point RMS envelope
  (the frozen design says band-passed EMG); overlapping hop time is used for
  active duration, never the 50 ms window length twice.
* optional wavelet branch: db4 detail energy shares, independent of Welch.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from .config import (
    DEFAULT_CONFIG,
    FEATURE_VERSION,
    MODULE_VERSION,
    EmgFeatureConfig,
    PROFILE_WELCH,
)
from .envelope import envelope_metrics, extract_envelope, select_phase_envelope
from .errors import EmgFeatureError
from .quality import parse_quality_gate
from .signal import as_signal, signal_arrays
from .spectrum import welch_v04_from_windows
from .types import (
    PHASE_METRIC_UNITS,
    WAVELET_METRIC_KEYS,
    Metric,
    PhaseFeatureResult,
    QualityGate,
)
from .wavelet import combine_wavelet_runs

_BLOCKED_PHASE_STATUSES = {"unavailable", "invalid", "rejected", "superseded"}


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


@dataclass(frozen=True)
class _PhaseInfo:
    start_ms: float
    end_ms: float
    phase_type: str
    status: str | None
    reason: str | None
    phase_id: str | None
    session_id: str | None
    set_id: str | None
    rep_id: str | None


def _read_phase(phase: Any) -> _PhaseInfo:
    if phase is None:
        raise EmgFeatureError("phase_required", "phase must be an A11 PhaseInterval or mapping")
    start = _field(phase, "start_ms")
    end = _field(phase, "end_ms")
    if start is None or end is None:
        raise EmgFeatureError("phase_missing_interval", "phase needs start_ms and end_ms")
    try:
        a = float(start)
        b = float(end)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("invalid_phase_interval", "phase times must be numeric") from exc
    if not (math.isfinite(a) and math.isfinite(b)) or a < 0.0 or b <= a:
        raise EmgFeatureError(
            "invalid_phase_interval", f"need finite 0 <= start_ms < end_ms, got [{a}, {b})"
        )
    status_raw = _field(phase, "status")
    status = None if status_raw is None else str(status_raw)
    reason_raw = _field(phase, "reason")
    reason = None if reason_raw in (None, "") else str(reason_raw)
    phase_id = _field(phase, "phase_id")
    if phase_id is None:
        phase_id = _field(phase, "id")
    return _PhaseInfo(
        start_ms=a,
        end_ms=b,
        phase_type=str(_field(phase, "phase_type", "unknown")),
        status=status,
        reason=reason,
        phase_id=None if phase_id is None else str(phase_id),
        session_id=_field(phase, "session_id"),
        set_id=_field(phase, "set_id"),
        rep_id=_field(phase, "rep_id"),
    )


def _rest_baseline_pair(rest_baseline: Any) -> tuple[float | None, float | None]:
    if rest_baseline is None:
        return None, None
    mean_keys = ("mean_uv", "baseline_mean_uv", "rest_mean_uv", "envelope_mean_uv", "mean")
    sigma_keys = ("sigma_uv", "baseline_sigma_uv", "rest_sigma_uv", "envelope_sigma_uv", "sigma")
    mean = sigma = None
    for key in mean_keys:
        value = _field(rest_baseline, key)
        if value is not None:
            mean = value
            break
    for key in sigma_keys:
        value = _field(rest_baseline, key)
        if value is not None:
            sigma = value
            break
    try:
        mean_f = None if mean is None else float(mean)
        sigma_f = None if sigma is None else float(sigma)
    except (TypeError, ValueError):
        return None, None
    if mean_f is None or sigma_f is None:
        return None, None
    if not (math.isfinite(mean_f) and math.isfinite(sigma_f)) or sigma_f < 0.0:
        return None, None
    return mean_f, sigma_f


def _sample_bounds(
    signal_start_ms: float, dt: float, start_ms: float, end_ms: float, n: int
) -> tuple[int, int]:
    i0 = max(0, int(math.ceil((start_ms - signal_start_ms) / dt - 1e-9)))
    i1 = min(n, int(math.ceil((end_ms - signal_start_ms) / dt - 1e-9)))
    return i0, i1


def _true_runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Return half-open index runs where ``mask`` is True."""

    if mask.size == 0:
        return []
    padded = np.concatenate(([False], mask.astype(bool), [False]))
    changes = np.diff(padded.astype(np.int8))
    starts = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    return [(int(a), int(b)) for a, b in zip(starts, ends)]


def _missing_metrics(
    *,
    reason: str,
    status: str,
    quality: float,
    source_ids: tuple[str, ...],
    include_wavelet: bool,
) -> dict[str, Metric]:
    out = {
        key: Metric.missing(
            unit=unit, version=FEATURE_VERSION, source_ids=source_ids,
            status=status, reason=reason, quality=quality,
        )
        for key, unit in PHASE_METRIC_UNITS.items()
    }
    if include_wavelet:
        for key in WAVELET_METRIC_KEYS:
            out[key] = Metric.missing(
                unit="1", version=FEATURE_VERSION, source_ids=source_ids,
                status=status, reason=reason, quality=quality,
            )
    return out


def phase_features(
    signal: Any,
    phase: Any,
    quality: Any,
    *,
    rest_baseline: Any = None,
    config: EmgFeatureConfig | None = None,
    branch: str | None = None,
    enable_wavelet: bool | None = None,
) -> PhaseFeatureResult:
    """Compute phase amplitude, envelope shape, Welch spectrum/bands and MDF.

    Parameters
    ----------
    signal:
        :class:`EmgSignal` (or mapping, see :func:`as_signal`) with native
        500 Hz arrays, ``start_ms`` session origin, optional ``gaps`` and
        per-sample ``valid_mask``.  ``filtered_uv`` is required for the default
        ``branch="filtered"`` and for the filtered envelope.
    phase:
        A11 ``PhaseInterval``-shaped object/mapping with finite
        ``start_ms < end_ms`` on the session timeline.  ``status="pending"`` is
        accepted (A11's historical two-phase output is pending); an explicit
        ``unavailable/invalid/rejected/superseded`` status is refused.
    quality:
        A05-style result object or mapping, or ``None``.  Only a clean gate
        permits values; contamination nulls the affected phase (the caller
        passes the affected phase/quality pair), unknown/no quality gives
        ``status="pending"`` with null values.
    rest_baseline:
        Optional mapping/object with ``mean_uv`` and ``sigma_uv`` on the
        *envelope amplitude* scale.  When absent, threshold is 20 % of the
        envelope peak and ``threshold_source`` says so.
    config:
        Versioned :class:`EmgFeatureConfig`; ``None`` uses API defaults.
    branch:
        ``"filtered"`` (default) or ``"raw"`` for amplitude + Welch.  The
        envelope always uses the filtered branch.
    enable_wavelet:
        Optional switch for the independent db4 detail-energy branch.

    Returns
    -------
    PhaseFeatureResult
        JSON-safe frozen dataclass with a ``metrics`` mapping of
        :class:`Metric` values (value/unit/quality/status/reason/source_ids/
        version), an ``envelope`` time series in physical session ms, the
        averaged one-sided PSD with frequencies grid, and diagnostics.
    """

    cfg = config or DEFAULT_CONFIG
    if not isinstance(cfg, EmgFeatureConfig):
        raise TypeError("config must be an EmgFeatureConfig or None")
    sig = as_signal(signal)
    ph = _read_phase(phase)
    if branch is None:
        branch = cfg.default_phase_branch
    if branch not in {"raw", "filtered"}:
        raise EmgFeatureError("invalid_branch", "branch must be 'raw' or 'filtered'")
    if enable_wavelet is None:
        enable_wavelet = bool(getattr(cfg, "wavelet_enabled_default", False))
    include_wavelet = bool(enable_wavelet)
    gate: QualityGate = parse_quality_gate(
        quality, phase_start_ms=ph.start_ms, phase_end_ms=ph.end_ms
    )

    source_ids = tuple(sig.source_ids or ())
    session_id = ph.session_id if ph.session_id is not None else sig.session_id
    set_id = ph.set_id if ph.set_id is not None else sig.set_id
    rep_id = ph.rep_id if ph.rep_id is not None else sig.rep_id
    duration_ms = float(ph.end_ms - ph.start_ms)

    def blocked(status: str, reason: str, coverage: float | None = None) -> PhaseFeatureResult:
        return PhaseFeatureResult(
            status=status,
            reason=reason,
            session_id=session_id,
            set_id=set_id,
            rep_id=rep_id,
            phase_id=ph.phase_id,
            phase_type=ph.phase_type,
            phase_status=ph.status,
            phase_reason=ph.reason,
            start_ms=ph.start_ms,
            end_ms=ph.end_ms,
            duration_ms=duration_ms,
            branch=branch,
            mdf_profile=PROFILE_WELCH,
            feature_version=FEATURE_VERSION,
            module_version=MODULE_VERSION,
            quality=float(gate.quality),
            source_ids=source_ids,
            coverage_fraction=coverage,
            metrics=_missing_metrics(
                reason=reason, status=status, quality=float(gate.quality),
                source_ids=source_ids, include_wavelet=include_wavelet,
            ),
            envelope=None,
            spectrum=None,
            wavelet={"status": "unavailable", "reason": reason} if include_wavelet else None,
            diagnostics={
                "config_version": cfg.config_version,
                "quality_gate": gate.to_dict(),
                "blocked": True,
                "phase_interval_rule": "half-open [start_ms,end_ms), session ms, native 500 Hz",
            },
        )

    if float(sig.sampling_rate_hz) != 500.0:
        raise EmgFeatureError(
            "unsupported_sampling_rate",
            f"phase_features needs native 500 Hz, got {sig.sampling_rate_hz!r}",
        )
    try:
        raw, filt, valid_mask = signal_arrays(sig)
    except EmgFeatureError as exc:
        return blocked("unavailable", exc.code)
    n_total = int(valid_mask.size)
    if n_total == 0:
        return blocked("unavailable", "empty_signal")
    if ph.status is not None and ph.status.strip().lower() in _BLOCKED_PHASE_STATUSES:
        return blocked("unavailable", ph.reason or f"phase_status_{ph.status}")
    if ph.start_ms < float(sig.start_ms) - 1e-6 or ph.end_ms > float(sig.end_ms) + 1e-6:
        return blocked("unavailable", "phase_out_of_signal_range")
    if gate.gate == "contaminated":
        return blocked("unavailable", "emg_artifact_suspected")
    if gate.gate != "clean":
        return blocked("pending", gate.reason or "quality_not_assessed")

    dt = cfg.sample_period_ms
    i0, i1 = _sample_bounds(float(sig.start_ms), dt, ph.start_ms, ph.end_ms, n_total)
    if i1 <= i0:
        return blocked("unavailable", "phase_shorter_than_sample")
    n_phase = int(i1 - i0)
    valid = np.array(valid_mask, dtype=bool, copy=True)
    for gap_start, gap_end in sig.gaps:
        g0 = max(0, int(math.ceil((gap_start - float(sig.start_ms)) / dt - 1e-9)))
        g1 = min(n_total, int(math.ceil((gap_end - float(sig.start_ms)) / dt - 1e-9)))
        if g1 > g0:
            valid[g0:g1] = False
    valid_phase = valid[i0:i1]
    n_valid = int(np.sum(valid_phase))
    coverage = float(n_valid / n_phase)
    if n_valid == 0:
        return blocked("unavailable", "no_valid_samples_in_phase", coverage=coverage)
    if not np.isfinite(valid_mask[i0:i1]).all():  # bool mask cannot be non-finite; kept cheap
        return blocked("unavailable", "non_finite_valid_mask", coverage=coverage)

    data = raw if branch == "raw" else filt
    if data is None:
        return blocked("unavailable", f"{branch}_branch_unavailable", coverage=coverage)
    data = np.asarray(data, dtype=np.float64)
    data_phase = data[i0:i1]
    if not np.isfinite(data_phase[valid_phase]).all():
        return blocked("unavailable", "non_finite_emg", coverage=coverage)

    source_ids = source_ids
    q = float(gate.quality)
    metrics: dict[str, Metric] = {}

    def put(key: str, value: float | int | None, *, available: bool = True,
            reason: str | None = None, unit: str | None = None) -> None:
        unit_value = unit or PHASE_METRIC_UNITS[key]
        if available and value is not None:
            metrics[key] = Metric(float(value), unit_value, q, "available", None, source_ids, FEATURE_VERSION)
        else:
            metrics[key] = Metric.missing(
                unit=unit_value, version=FEATURE_VERSION, source_ids=source_ids,
                status="unavailable", reason=reason or "unavailable", quality=q,
            )

    # ---- amplitude on the selected branch, only valid phase samples --------
    valid_values = data_phase[valid_phase]
    rms_uv = float(np.sqrt(np.mean(valid_values * valid_values)))
    mav_uv = float(np.mean(np.abs(valid_values)))
    put("rms_uv", rms_uv)
    put("mav_uv", mav_uv)
    put("duration_ms", duration_ms)
    put("coverage_fraction", coverage)
    put("n_samples", n_phase)

    diagnostics: dict[str, Any] = {
        "config_version": cfg.config_version,
        "quality_gate": gate.to_dict(),
        "phase_interval_rule": "half-open [start_ms,end_ms), session ms, native 500 Hz",
        "sample_bounds": [int(i0), int(i1)],
        "n_phase_samples": n_phase,
        "n_valid_samples": n_valid,
        "coverage_fraction": coverage,
        "branch": branch,
        "phase_status": ph.status,
        "phase_reason": ph.reason,
        "source_ids": list(source_ids),
    }

    # ---- 25-point RMS envelope (always the filtered branch) ----------------
    filtered_arr = filt
    envelope_dict: dict[str, Any] | None = None
    if filtered_arr is None:
        put("peak_envelope_uv", None, available=False, reason="filtered_branch_unavailable")
        for key in ("active_duration_ms", "active_ratio", "top10_energy_ratio", "cog_ms",
                    "cog_pct", "decay50_ms", "threshold_uv", "peak_time_ms",
                    "n_envelope_windows", "top10_count"):
            put(key, None, available=False, reason="filtered_branch_unavailable")
        envelope_dict = {"status": "unavailable", "reason": "filtered_branch_unavailable"}
    else:
        filtered_arr = np.asarray(filtered_arr, dtype=np.float64)
        if sig.envelope is not None:
            envelope_series = sig.envelope
        else:
            envelope_series = extract_envelope(
                filtered_arr,
                start_ms=float(sig.start_ms),
                sampling_rate_hz=float(sig.sampling_rate_hz),
                valid_mask=valid_mask,
                gaps=sig.gaps,
                config=cfg,
            )
        env_values, env_times = select_phase_envelope(envelope_series, ph.start_ms, ph.end_ms)
        rest_pair = _rest_baseline_pair(
            rest_baseline if rest_baseline is not None else sig.rest_baseline
        )
        env = envelope_metrics(
            env_values,
            env_times,
            phase_start_ms=ph.start_ms,
            phase_end_ms=ph.end_ms,
            hop_ms=float(envelope_series.hop_ms),
            rest_baseline_mean=rest_pair[0],
            rest_baseline_sigma=rest_pair[1],
            config=cfg,
        )
        env_reasons = env.get("reasons", {})
        put("n_envelope_windows", env["n_windows"])
        put("peak_envelope_uv", env["peak_uv"], available=env["peak_uv"] is not None,
            reason=env_reasons.get("peak_uv", "no_complete_envelope_window"))
        put("peak_time_ms", env["peak_time_ms"], available=env["peak_time_ms"] is not None,
            reason=env_reasons.get("peak_uv", "no_complete_envelope_window"))
        put("threshold_uv", env["threshold_uv"], available=env["threshold_uv"] is not None,
            reason=env_reasons.get("threshold_uv", "no_complete_envelope_window"))
        put("active_duration_ms", env["active_duration_ms"], available=env["active_duration_ms"] is not None,
            reason=env_reasons.get("active_duration_ms", "no_complete_envelope_window"))
        put("active_ratio", env["active_ratio"], available=env["active_ratio"] is not None,
            reason=env_reasons.get("active_ratio", "no_complete_envelope_window"))
        put("top10_count", env["top10_count"] if env["n_windows"] else None,
            available=bool(env["n_windows"]), reason=env_reasons.get("top10_energy_ratio", "no_complete_envelope_window"))
        put("top10_energy_ratio", env["top10_energy_ratio"],
            available=env["top10_energy_ratio"] is not None,
            reason=env_reasons.get("top10_energy_ratio", "no_complete_envelope_window"))
        put("cog_ms", env["cog_ms"], available=env["cog_ms"] is not None,
            reason=env_reasons.get("cog_ms", "no_complete_envelope_window"))
        put("cog_pct", env["cog_pct"], available=env["cog_pct"] is not None,
            reason=env_reasons.get("cog_pct", "no_complete_envelope_window"))
        put("decay50_ms", env["decay50_ms"], available=env["decay50_ms"] is not None,
            reason=env_reasons.get("decay50_ms", "decay50_not_reached"))
        envelope_dict = {
            "status": "available" if env["n_windows"] else "unavailable",
            "reason": None if env["n_windows"] else "no_complete_envelope_window",
            "value_uv": [float(v) for v in env_values],
            "time_ms": [float(v) for v in env_times],
            "window_start_ms": [
                float(envelope_series.window_start_ms[i])
                for i, (v, t, ws, we, ok) in enumerate(zip(
                    envelope_series.value_uv, envelope_series.time_ms,
                    envelope_series.window_start_ms, envelope_series.window_end_ms,
                    envelope_series.valid,
                ))
                if ok and ws >= ph.start_ms - 1e-9 and we <= ph.end_ms + 1e-9
            ],
            "window_end_ms": [
                float(envelope_series.window_end_ms[i])
                for i, (v, t, ws, we, ok) in enumerate(zip(
                    envelope_series.value_uv, envelope_series.time_ms,
                    envelope_series.window_start_ms, envelope_series.window_end_ms,
                    envelope_series.valid,
                ))
                if ok and ws >= ph.start_ms - 1e-9 and we <= ph.end_ms + 1e-9
            ],
            "window_samples": int(envelope_series.window_samples),
            "hop_samples": int(envelope_series.hop_samples),
            "window_ms": float(envelope_series.window_ms),
            "hop_ms": float(envelope_series.hop_ms),
            "time_definition": "midpoint of 50 ms half-open RMS window; session ms",
            "threshold_source": env.get("threshold_source"),
            "energy_sum_uv2": env.get("energy_sum_uv2"),
            "hop_usage": "active_duration_ms = active_window_count * hop_ms (10 ms default), never window_ms",
        }
        diagnostics.update(
            {
                "threshold_source": env.get("threshold_source"),
                "threshold_uv": env.get("threshold_uv"),
                "envelope_energy_sum_uv2": env.get("energy_sum_uv2"),
                "active_window_count": env.get("active_window_count"),
                "envelope_hop_ms": float(envelope_series.hop_ms),
            }
        )

    # ---- Welch v04 over complete valid windows wholly inside this phase ----
    runs_global: list[tuple[int, int]] = [
        (i0 + a, i0 + b) for a, b in _true_runs(valid_phase)
    ]
    window_starts: list[int] = []
    for run_start, run_end in runs_global:
        length = run_end - run_start
        if length >= 256:
            n_run_windows = 1 + (length - 256) // 128
            window_starts.extend(run_start + 128 * j for j in range(n_run_windows))
    window_starts_arr = list(window_starts)
    diagnostics["valid_runs_in_phase"] = [[int(a), int(b)] for a, b in runs_global]
    spectrum_dict: dict[str, Any] | None = None
    if not window_starts_arr:
        put("n_windows", 0)
        for key in ("mdf_hz", "band_20_60_ratio", "band_60_120_ratio", "band_120_210_ratio"):
            put(key, None, available=False, reason="window_too_short")
        spectrum_dict = {
            "status": "unavailable",
            "reason": "window_too_short",
            "profile": PROFILE_WELCH,
            "scope": "phase",
            "branch": branch,
            "n_windows": 0,
            "window_start_samples": [],
            "window_start_ms": [],
            "window_rule": "complete 256-sample windows with step 128, no crossing phase boundary or gap",
            "mdf_profile": PROFILE_WELCH,
            "sampling_rate_hz": 500.0,
            "window_type": "hann_periodic",
            "window_samples": 256,
            "overlap_samples": 128,
            "band_hz": [20.0, 210.0],
            "algorithm_version": PROFILE_WELCH,
            "feature_scope": "phase",
            "n_valid_contiguous_samples": n_valid,
        }
    else:
        windows = np.stack([data[s : s + 256] for s in window_starts_arr])
        spec = welch_v04_from_windows(
            windows,
            window_starts_samples=window_starts_arr,
            t0_ms=float(sig.start_ms),
            scope="phase",
            branch=branch,
            config=cfg,
        )
        spec = _replace_spec_n_samples(spec, n_phase)
        spectrum_dict = spec.to_dict()
        spectrum_dict["feature_scope"] = "phase"
        spectrum_dict["mdf_profile"] = PROFILE_WELCH
        # Make the physical window times session ms (as provided by spec).
        put("n_windows", int(spec.n_windows))
        put("mdf_hz", spec.mdf_hz, available=spec.mdf_hz is not None,
            reason=spec.reason or "unavailable")
        for name, metric_key in (
            ("20_60", "band_20_60_ratio"),
            ("60_120", "band_60_120_ratio"),
            ("120_210", "band_120_210_ratio"),
        ):
            value = spec.band_ratios.get(name)
            put(metric_key, value, available=value is not None, reason=spec.reason or "unavailable")
        diagnostics.update(
            {
                "welch_n_windows": int(spec.n_windows),
                "welch_status": spec.status,
                "welch_reason": spec.reason,
                "welch_window_start_ms": list(spec.window_start_ms or ()),
                "welch_window_start_samples": list(spec.window_start_samples),
            }
        )

    # ---- optional independent db4 detail-energy branch --------------------
    wavelet_dict: dict[str, Any] | None = None
    if include_wavelet:
        runs_for_wavelet = [data[a:b] for a, b in runs_global]
        wres = combine_wavelet_runs(
            runs_for_wavelet,
            sampling_rate_hz=500.0,
            max_level=int(cfg.wavelet_max_level),
            trim_coefficients=int(cfg.wavelet_trim_coefficients),
        )
        wavelet_dict = wres
        detail_ratios = wres.get("detail_energy_ratios", {}) if wres.get("status") == "available" else {}
        for idx in range(1, 5):
            key = f"wavelet_d{idx}_ratio"
            value = detail_ratios.get(f"D{idx}")
            if wres.get("status") == "available" and value is not None:
                metrics[key] = Metric(float(value), "1", q, "available", None, source_ids, FEATURE_VERSION)
            else:
                reason = wres.get("reason") or "wavelet_level_unavailable"
                metrics[key] = Metric.missing(
                    unit="1", version=FEATURE_VERSION, source_ids=source_ids,
                    status="unavailable", reason=reason, quality=q,
                )

    return PhaseFeatureResult(
        status="available",
        reason=None,
        session_id=session_id,
        set_id=set_id,
        rep_id=rep_id,
        phase_id=ph.phase_id,
        phase_type=ph.phase_type,
        phase_status=ph.status,
        phase_reason=ph.reason,
        start_ms=ph.start_ms,
        end_ms=ph.end_ms,
        duration_ms=duration_ms,
        branch=branch,
        mdf_profile=PROFILE_WELCH,
        feature_version=FEATURE_VERSION,
        module_version=MODULE_VERSION,
        quality=q,
        source_ids=source_ids,
        coverage_fraction=coverage,
        metrics=metrics,
        envelope=envelope_dict,
        spectrum=spectrum_dict,
        wavelet=wavelet_dict,
        diagnostics=diagnostics,
    )


def _replace_spec_n_samples(spec: Any, n_phase: int) -> Any:
    from dataclasses import replace

    diagnostics = dict(spec.diagnostics)
    diagnostics["window_sample_total"] = spec.n_samples
    diagnostics["phase_sample_count"] = int(n_phase)
    return replace(spec, n_samples=int(n_phase), diagnostics=diagnostics)


__all__ = ["phase_features"]
