"""25-point (50 ms) RMS envelope and phase shape metrics (algorithm 06).

Envelope windows overlap by design: the documented A07 first exposure uses a
5-sample (10 ms) hop.  Consequently an "active" window contributes its HOP
(10 ms), never its 50 ms window length, to the accumulated active duration;
overlapping windows are not counted twice.  Top-10 % chooses
``max(1, ceil(0.10 * n_windows))`` highest-energy windows.  All times are
session milliseconds and all windows are half-open; a phase result only uses
envelopes whose whole 50 ms window lies inside the phase.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from .config import DEFAULT_CONFIG, EmgFeatureConfig
from .errors import EmgFeatureError
from .types import EnvelopeSeries


def top10_count(n_windows: int, fraction: float = 0.10) -> int:
    """Top-k rounding rule: max(1, ceil(fraction * n))."""

    n = int(n_windows)
    if n < 1:
        return 0
    return max(1, int(math.ceil(float(fraction) * n - 1e-12)))


def extract_envelope(
    filtered_uv: Sequence[float] | np.ndarray,
    *,
    start_ms: float,
    sampling_rate_hz: float = 500.0,
    valid_mask: Sequence[bool] | np.ndarray | None = None,
    gaps: Sequence[tuple[float, float]] = (),
    window_samples: int | None = None,
    hop_samples: int | None = None,
    config: EmgFeatureConfig | None = None,
) -> EnvelopeSeries:
    """Non-causal reference 25-point RMS envelope used for phase slicing.

    Windows start at offsets ``0, hop, 2*hop, ...`` on the native grid.  A
    window is flagged invalid when any of its samples is invalid
    (``valid_mask=False`` / warm-up) or when it overlaps a supplied gap.  This
    matches, bit-for-bit, the envelope that :func:`process_emg` emits for a
    contiguous chunk stream because the first fully post-warm window begins
    at offset 125 (125 = 25 * 5) for the default 125-sample warm-up.
    """

    cfg = config or DEFAULT_CONFIG
    try:
        x = np.asarray(filtered_uv, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("envelope_not_numeric", "filtered_uv must be numeric") from exc
    if x.ndim != 1:
        raise EmgFeatureError("envelope_not_1d", "filtered_uv must be one-dimensional")
    if x.size and not np.isfinite(x).all():
        raise EmgFeatureError("non_finite_emg", "filtered_uv contains NaN or infinity")
    if float(sampling_rate_hz) != 500.0:
        raise EmgFeatureError("unsupported_sampling_rate", "envelope grid is native 500 Hz")
    window = int(cfg.envelope_window_samples if window_samples is None else window_samples)
    hop = int(cfg.envelope_hop_samples if hop_samples is None else hop_samples)
    if window < 1 or hop < 1:
        raise EmgFeatureError("invalid_envelope_window", "window and hop must be positive")
    dt = cfg.sample_period_ms
    n = int(x.size)
    if n < window:
        return EnvelopeSeries(
            value_uv=(),
            time_ms=(),
            window_start_ms=(),
            window_end_ms=(),
            valid=(),
            window_samples=window,
            hop_samples=hop,
            window_ms=float(window * dt),
            hop_ms=float(hop * dt),
        )
    windows = np.lib.stride_tricks.sliding_window_view(x, window)[::hop]
    values = np.sqrt(np.mean(windows * windows, axis=1))
    offsets = np.arange(values.shape[0], dtype=np.int64) * hop
    starts = float(start_ms) + offsets * dt
    ends = starts + window * dt
    centers = (starts + ends) / 2.0
    if valid_mask is None:
        valid = np.ones(values.shape[0], dtype=bool)
    else:
        mask = np.asarray(valid_mask, dtype=bool)
        if mask.ndim != 1 or mask.size != n:
            raise EmgFeatureError("valid_mask_length_mismatch", "valid_mask must match signal length")
        valid = np.lib.stride_tricks.sliding_window_view(mask, window)[::hop].all(axis=1)
    for a, b in gaps:
        valid &= ~((starts < float(b) - 1e-9) & (ends > float(a) + 1e-9))
    return EnvelopeSeries(
        value_uv=tuple(float(v) for v in values),
        time_ms=tuple(float(v) for v in centers),
        window_start_ms=tuple(float(v) for v in starts),
        window_end_ms=tuple(float(v) for v in ends),
        valid=tuple(bool(v) for v in valid),
        window_samples=window,
        hop_samples=hop,
        window_ms=float(window * dt),
        hop_ms=float(hop * dt),
    )


def select_phase_envelope(
    envelope: EnvelopeSeries,
    phase_start_ms: float,
    phase_end_ms: float,
) -> tuple[list[float], list[float]]:
    """Return envelope values/centres wholly inside ``[start_ms,end_ms)``."""

    values: list[float] = []
    centers: list[float] = []
    tol = 1e-9
    for i, (ws, we, valid) in enumerate(
        zip(envelope.window_start_ms, envelope.window_end_ms, envelope.valid)
    ):
        if bool(valid) and ws >= float(phase_start_ms) - tol and we <= float(phase_end_ms) + tol:
            values.append(float(envelope.value_uv[i]))
            centers.append(float(envelope.time_ms[i]))
    return values, centers


def envelope_metrics(
    values_uv: Sequence[float],
    time_ms: Sequence[float],
    *,
    phase_start_ms: float,
    phase_end_ms: float,
    hop_ms: float,
    rest_baseline_mean: float | None = None,
    rest_baseline_sigma: float | None = None,
    config: EmgFeatureConfig | None = None,
) -> dict[str, Any]:
    """Compute active duration, concentration, CoG and decay for one phase.

    ``values_uv`` are the accepted 25-point RMS values (µV) whose full window
    lies inside the phase.  ``time_ms`` are their midpoints.  Missing cases
    return ``None`` plus a concrete reason in ``reasons``.
    """

    cfg = config or DEFAULT_CONFIG
    values = np.asarray(values_uv, dtype=np.float64)
    times = np.asarray(time_ms, dtype=np.float64)
    if values.ndim != 1 or times.ndim != 1 or values.size != times.size:
        raise EmgFeatureError("envelope_length_mismatch", "values_uv and time_ms must align")
    phase_duration = float(phase_end_ms) - float(phase_start_ms)
    if phase_duration <= 0.0:
        raise EmgFeatureError("invalid_phase_interval", "phase_end_ms must exceed phase_start_ms")
    n = int(values.size)
    out: dict[str, Any] = {
        "n_windows": n,
        "peak_uv": None,
        "peak_time_ms": None,
        "threshold_uv": None,
        "threshold_source": None,
        "active_window_count": 0,
        "active_duration_ms": None,
        "active_ratio": None,
        "top10_count": 0,
        "top10_energy_ratio": None,
        "cog_ms": None,
        "cog_pct": None,
        "decay50_ms": None,
        "decay50_time_ms": None,
        "energy_sum_uv2": None,
        "reasons": {},
        "hop_ms": float(hop_ms),
    }
    if n == 0:
        out["reasons"] = {
            "peak_uv": "no_complete_envelope_window",
            "threshold_uv": "no_complete_envelope_window",
            "active_duration_ms": "no_complete_envelope_window",
            "active_ratio": "no_complete_envelope_window",
            "top10_energy_ratio": "no_complete_envelope_window",
            "cog_ms": "no_complete_envelope_window",
            "cog_pct": "no_complete_envelope_window",
            "decay50_ms": "no_complete_envelope_window",
        }
        return out
    if not (np.isfinite(values).all() and np.isfinite(times).all()) or (values < 0).any():
        raise EmgFeatureError("invalid_envelope_values", "envelope values must be finite and >= 0")
    energies = values * values
    energy_sum = float(np.sum(energies))
    peak_index = int(np.argmax(values))
    peak = float(values[peak_index])
    out["peak_uv"] = peak
    out["peak_time_ms"] = float(times[peak_index])
    out["energy_sum_uv2"] = energy_sum

    if rest_baseline_mean is not None and rest_baseline_sigma is not None:
        try:
            mean = float(rest_baseline_mean)
            sigma = float(rest_baseline_sigma)
        except (TypeError, ValueError):
            mean = sigma = float("nan")
        if math.isfinite(mean) and math.isfinite(sigma) and sigma >= 0.0:
            threshold = max(mean + cfg.envelope_rest_sigma_k * sigma, cfg.envelope_peak_fraction * peak)
            source = "max(rest_baseline_mean+3sigma,0.20*peak)"
        else:
            threshold = cfg.envelope_peak_fraction * peak
            source = "0.20*peak_no_valid_rest_baseline"
    else:
        threshold = cfg.envelope_peak_fraction * peak
        source = "0.20*peak_no_rest_baseline"
    out["threshold_uv"] = float(threshold)
    out["threshold_source"] = source
    active = values > threshold  # strict >; threshold ties are inactive
    active_count = int(np.sum(active))
    out["active_window_count"] = active_count
    out["active_duration_ms"] = float(active_count * float(hop_ms))
    out["active_ratio"] = float(out["active_duration_ms"] / phase_duration)

    if energy_sum < float(cfg.envelope_energy_floor_uv2):
        out["reasons"].update(
            {
                "top10_energy_ratio": "emg_near_zero",
                "cog_ms": "emg_near_zero",
                "cog_pct": "emg_near_zero",
                "decay50_ms": "emg_near_zero",
            }
        )
        return out

    n_top = top10_count(n, cfg.top_fraction)
    out["top10_count"] = n_top
    top_energies = np.sort(energies)[::-1][:n_top]
    out["top10_energy_ratio"] = float(np.sum(top_energies) / energy_sum)
    cog = float(np.sum(times * energies) / energy_sum)
    out["cog_ms"] = cog
    out["cog_pct"] = float((cog - float(phase_start_ms)) / phase_duration * 100.0)

    target = cfg.decay_fraction * peak
    found = False
    decay_time = None
    if target > 0.0:
        for j in range(peak_index + 1, n):
            if values[j] <= target:
                found = True
                decay_time = float(times[j])
                break
    if found and decay_time is not None:
        out["decay50_time_ms"] = decay_time
        out["decay50_ms"] = float(decay_time - float(times[peak_index]))
    else:
        out["reasons"]["decay50_ms"] = "decay50_not_reached"
    return out


__all__ = [
    "envelope_metrics",
    "extract_envelope",
    "select_phase_envelope",
    "top10_count",
]
