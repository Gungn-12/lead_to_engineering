"""Optional, independent db4 dyadic detail-energy branch (algorithm 01).

This branch is NOT a substitute for the Welch custom bands.  It reports the
nominal 500 Hz dyadic detail bands (D1 125–250, D2 62.5–125, D3 31.25–62.5,
D4 15.625–31.25 Hz; filters have transition bands).  The decomposition is
switchable via ``enable_wavelet`` and never changes any Welch/MDF result.

Recorded choices (all A07 proposals, not frozen values):

* wavelet family: ``db4`` (Daubechies, 8-tap, orthonormal);
* level cap: 4; actual levels shrink for short inputs;
* boundary extension: periodic on the native sequence;
* boundary trimming: drop the last ``L-1 = 7`` coefficients of every detail
  level and of the final approximation (coefficient-count rule, listed
  explicitly in every result);
* energy denominator: retained decomposition energy
  ``sum(trimmed details) + trimmed final approximation``; the ratio of the
  retained energy to the plain signal energy is reported separately.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from .errors import EmgFeatureError

# PyWavelets db4 dec_lo coefficients (orthogonal scaling filter, sum = sqrt(2)).
DB4_DEC_LO: tuple[float, ...] = (
    0.2303778133088965,
    0.7148465705529154,
    0.6308807679298587,
    -0.02798376941685985,
    -0.1870348117190931,
    0.0308413818355607,
    0.0328830116668852,
    -0.0105974017850690,
)
DB4_LENGTH = 8


def _db4_high_pass() -> np.ndarray:
    h = np.asarray(DB4_DEC_LO, dtype=np.float64)
    # QMF high-pass partner of the scaling filter.
    return np.array([((-1.0) ** k) * h[DB4_LENGTH - 1 - k] for k in range(DB4_LENGTH)], dtype=np.float64)


def _dwt_step(a: np.ndarray, h: np.ndarray, g: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = int(a.size)
    if n < 2:
        raise EmgFeatureError("wavelet_input_too_short", "DWT step needs at least two samples")
    m = int(math.ceil(n / 2.0))
    indices = (np.arange(m, dtype=np.int64)[:, None] * 2 + np.arange(DB4_LENGTH)[None, :]) % n
    ext = a[indices]
    return ext @ h, ext @ g


def wavelet_band_energies(
    samples: Sequence[float] | np.ndarray,
    *,
    sampling_rate_hz: float = 500.0,
    max_level: int = 4,
    wavelet: str = "db4",
    boundary_extension: str = "periodic",
    trim_coefficients: int = 7,
) -> dict[str, Any]:
    """Return nominal dyadic detail energy ratios for one contiguous sample run."""

    if wavelet != "db4":
        raise EmgFeatureError("unsupported_wavelet", "only db4 is implemented")
    if boundary_extension != "periodic":
        raise EmgFeatureError("unsupported_boundary_extension", "only periodic extension is implemented")
    if float(sampling_rate_hz) != 500.0:
        raise EmgFeatureError("unsupported_sampling_rate", "the dyadic branch is defined at 500 Hz")
    try:
        x = np.asarray(samples, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("wavelet_not_numeric", "samples must be numeric") from exc
    if x.ndim != 1:
        raise EmgFeatureError("wavelet_not_1d", "samples must be a 1-D array")
    if x.size and not np.isfinite(x).all():
        raise EmgFeatureError("non_finite_emg", "samples contain NaN or infinity")
    n_input = int(x.size)
    if n_input < 2:
        return _unavailable("wavelet_input_too_short", n_input, sampling_rate_hz, max_level, trim_coefficients)
    h = np.asarray(DB4_DEC_LO, dtype=np.float64)
    g = _db4_high_pass()
    a = x.copy()
    details: list[np.ndarray] = []
    levels_used = 0
    for level in range(1, int(max_level) + 1):
        if a.size < 2:
            break
        a_next, d = _dwt_step(a, h, g)
        valid = int(d.size) - int(trim_coefficients)
        if valid <= 0:
            break
        details.append(d[:valid])
        a = a_next
        levels_used = level
    if levels_used == 0:
        return _unavailable("wavelet_input_too_short", n_input, sampling_rate_hz, max_level, trim_coefficients)
    approx_valid = int(a.size) - int(trim_coefficients)
    approx = a[: max(0, approx_valid)]
    detail_energy = [float(np.sum(item * item)) for item in details]
    approx_energy = float(np.sum(approx * approx)) if approx.size else 0.0
    retained = float(sum(detail_energy) + approx_energy)
    signal_energy = float(np.sum(x * x))
    if not math.isfinite(retained) or retained <= 0.0:
        return _unavailable("wavelet_energy_zero", n_input, sampling_rate_hz, max_level, trim_coefficients)
    ratio_keys = [f"D{level}" for level in range(1, levels_used + 1)]
    ratios = {key: value / retained for key, value in zip(ratio_keys, detail_energy)}
    nominal_bands = {
        key: [float(sampling_rate_hz) / (2.0 ** (level + 1)), float(sampling_rate_hz) / (2.0 ** level)]
        for level, key in enumerate(ratio_keys, start=1)
    }
    valid_counts = {key: int(item.size) for key, item in zip(ratio_keys, details)}
    effective_input = {key: int(valid_counts[key] * (2 ** level)) for level, key in enumerate(ratio_keys, start=1)}
    return {
        "status": "available",
        "reason": None,
        "wavelet": "db4",
        "filter_length": DB4_LENGTH,
        "max_level": int(max_level),
        "levels_used": int(levels_used),
        "boundary_extension": boundary_extension,
        "trim_coefficients_per_level": int(trim_coefficients),
        "trim_rule": "drop the last L-1=7 coefficients of every detail level and of the final approximation",
        "n_input_samples": n_input,
        "detail_energy_uv2": {key: detail_energy[i] for i, key in enumerate(ratio_keys)},
        "detail_energy_ratios": ratios,
        "approximation_energy_uv2": approx_energy,
        "approximation_energy_ratio": approx_energy / retained,
        "retained_total_energy_uv2": retained,
        "signal_energy_uv2": signal_energy,
        "energy_retention_fraction": float(retained / signal_energy) if signal_energy > 0 else None,
        "energy_denominator": "retained_total_decomposition_energy (trimmed D1..DJ + trimmed final approximation)",
        "nominal_bands_hz": nominal_bands,
        "valid_coefficients": valid_counts,
        "effective_input_samples": effective_input,
        "not_equal_to_welch_bands": True,
        "note": "nominal dyadic bands have transition bands; do not equate them with 20-60/60-120/120-210 Hz",
    }


def _unavailable(
    reason: str, n_input: int, sampling_rate_hz: float, max_level: int, trim: int
) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "reason": reason,
        "wavelet": "db4",
        "filter_length": DB4_LENGTH,
        "max_level": int(max_level),
        "levels_used": 0,
        "boundary_extension": "periodic",
        "trim_coefficients_per_level": int(trim),
        "trim_rule": "drop the last L-1=7 coefficients of every detail level and of the final approximation",
        "n_input_samples": int(n_input),
        "detail_energy_uv2": {},
        "detail_energy_ratios": {},
        "approximation_energy_uv2": None,
        "approximation_energy_ratio": None,
        "retained_total_energy_uv2": None,
        "signal_energy_uv2": None,
        "energy_retention_fraction": None,
        "energy_denominator": "retained_total_decomposition_energy (trimmed D1..DJ + trimmed final approximation)",
        "nominal_bands_hz": {},
        "valid_coefficients": {},
        "effective_input_samples": {},
        "not_equal_to_welch_bands": True,
        "note": "not enough boundary-trimmed coefficients",
    }


def combine_wavelet_runs(runs: Sequence[Sequence[float]], *, sampling_rate_hz: float = 500.0,
                         max_level: int = 4, trim_coefficients: int = 7) -> dict[str, Any]:
    """Aggregate per-contiguous-run db4 energies without crossing any gap.

    Each contiguous run is transformed separately (its own periodic boundary);
    the retained detail/approximation energies are summed across runs and the
    denominator is the summed retained energy.  A run too short to be
    decomposed is skipped and counted.
    """

    per_run: list[dict[str, Any]] = []
    detail_energy: dict[str, float] = {}
    approx_energy = 0.0
    retained_total = 0.0
    signal_energy = 0.0
    used_levels = 0
    skipped = 0
    for run in runs:
        result = wavelet_band_energies(
            run,
            sampling_rate_hz=sampling_rate_hz,
            max_level=max_level,
            trim_coefficients=trim_coefficients,
        )
        if result["status"] != "available":
            skipped += 1
            continue
        per_run.append(result)
        used_levels = max(used_levels, int(result["levels_used"]))
        for key, value in result["detail_energy_uv2"].items():
            detail_energy[key] = detail_energy.get(key, 0.0) + float(value)
        approx_energy += float(result["approximation_energy_uv2"])
        retained_total += float(result["retained_total_energy_uv2"])
        signal_energy += float(result["signal_energy_uv2"])
    if not per_run or retained_total <= 0.0:
        return _unavailable("wavelet_input_too_short", sum(len(run) for run in runs), sampling_rate_hz, max_level, trim_coefficients)
    keys = [f"D{level}" for level in range(1, used_levels + 1)]
    ratios = {key: detail_energy.get(key, 0.0) / retained_total for key in keys}
    nominal = per_run[0].get("nominal_bands_hz", {})
    return {
        "status": "available",
        "reason": None,
        "wavelet": "db4",
        "filter_length": DB4_LENGTH,
        "max_level": int(max_level),
        "levels_used": int(used_levels),
        "boundary_extension": "periodic",
        "trim_coefficients_per_level": int(trim_coefficients),
        "trim_rule": "drop the last L-1=7 coefficients of every detail level and of the final approximation",
        "n_input_samples": int(signal_energy and sum(len(run) for run in runs)),
        "n_runs_used": len(per_run),
        "n_runs_skipped": int(skipped),
        "detail_energy_uv2": {key: float(detail_energy.get(key, 0.0)) for key in keys},
        "detail_energy_ratios": ratios,
        "approximation_energy_uv2": float(approx_energy),
        "approximation_energy_ratio": float(approx_energy / retained_total),
        "retained_total_energy_uv2": float(retained_total),
        "signal_energy_uv2": float(signal_energy),
        "energy_retention_fraction": float(retained_total / signal_energy) if signal_energy > 0 else None,
        "energy_denominator": "retained_total_decomposition_energy (trimmed D1..DJ + trimmed final approximation)",
        "nominal_bands_hz": {key: nominal.get(key) for key in keys if nominal.get(key) is not None},
        "valid_coefficients": {
            key: int(sum(run["valid_coefficients"].get(key, 0) for run in per_run)) for key in keys
        },
        "effective_input_samples": {
            key: int(sum(run["effective_input_samples"].get(key, 0) for run in per_run)) for key in keys
        },
        "per_run": per_run,
        "not_equal_to_welch_bands": True,
        "note": "nominal dyadic bands have transition bands; do not equate them with 20-60/60-120/120-210 Hz",
    }


__all__ = [
    "DB4_DEC_LO",
    "DB4_LENGTH",
    "combine_wavelet_runs",
    "wavelet_band_energies",
]
