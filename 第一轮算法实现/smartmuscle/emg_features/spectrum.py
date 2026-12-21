"""Three non-interchangeable MDF definitions, kept in separate functions.

* ``welch_v04``       – new deployment reference (A07): 256-point periodic
  Hann, 128-sample step, per-window demean, averaged one-sided PSD, linear
  endpoint interpolation at 20/60/120/210 Hz, trapezoidal integration and a
  linear MDF crossing between adjacent cumulative-integral grid points.
* ``history_bin256``  – historical H07 ablation read-only convention: 500 Hz,
  256-point (symmetric numpy) Hann, overlap 128, per-window demean, first
  discrete FFT bin whose cumulative power reaches half inside 20–210 Hz.
* ``app_legacy``      – a line-by-line port of the original App
  ``powerSpectrum``: n = largest power of two <= input length capped at 512
  (n < 64 -> no result), periodic Hann, half-window step, per-window demean,
  first discrete bin reaching half inside 20–min(450, 0.45*fs) Hz.

The three results never feed each other.  Every result stores its profile,
scope, branch, sample rate, window type/length, overlap, band and algorithm
version.  Values use microvolts squared per hertz (µV²/Hz).
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from .config import (
    DEFAULT_CONFIG,
    EmgFeatureConfig,
    PROFILE_APP_LEGACY,
    PROFILE_HISTORY,
    PROFILE_WELCH,
)
from .errors import EmgFeatureError
from .types import SpectrumResult

WELCH_WINDOW = 256
WELCH_STEP = 128
WELCH_OVERLAP = 128
WELCH_BAND_HZ = (20.0, 210.0)
WELCH_ENDPOINTS_HZ = (20.0, 60.0, 120.0, 210.0)
BAND_NAMES = ("20_60", "60_120", "120_210")
HISTORY_WINDOW = 256
HISTORY_STEP = 128
APP_LEGACY_WINDOW_CAP = 512
APP_LEGACY_MIN_WINDOW = 64


def hann_periodic(n: int) -> np.ndarray:
    n = int(n)
    if n < 2:
        raise EmgFeatureError("invalid_hann_length", "Hann length must be >= 2")
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / n)


def hann_symmetric(n: int) -> np.ndarray:
    n = int(n)
    if n < 2:
        raise EmgFeatureError("invalid_hann_length", "Hann length must be >= 2")
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / (n - 1))


def welch_window_count(n_samples: int) -> int:
    """Number of complete 256-sample windows with 128-sample step."""

    n = int(n_samples)
    if n < WELCH_WINDOW:
        return 0
    return 1 + (n - WELCH_WINDOW) // WELCH_STEP


def app_legacy_window_length(n_samples: int) -> int | None:
    """Original App rule: largest 2^k <= len, capped 512, min 64."""

    n = int(n_samples)
    if n < APP_LEGACY_MIN_WINDOW:
        return None
    return int(min(APP_LEGACY_WINDOW_CAP, 2 ** int(math.floor(math.log2(n)))))


def app_legacy_band_upper_hz(sampling_rate_hz: float) -> float:
    return float(min(450.0, 0.45 * float(sampling_rate_hz)))


def _validate_1d(samples: Any, name: str = "samples") -> np.ndarray:
    try:
        arr = np.asarray(samples, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("samples_not_numeric", f"{name} must be numeric") from exc
    if arr.ndim != 1:
        raise EmgFeatureError("samples_not_1d", f"{name} must be one-dimensional")
    if arr.size == 0:
        raise EmgFeatureError("empty_samples", f"{name} must be non-empty")
    if not np.isfinite(arr).all():
        raise EmgFeatureError("non_finite_samples", f"{name} contains NaN or infinity")
    return arr


def _periodogram(seg_dm: np.ndarray, window: np.ndarray, fs: float) -> np.ndarray:
    """One-sided periodogram of one demeaned, windowed segment (µV²/Hz)."""

    n = len(seg_dm)
    spectrum = np.fft.rfft(seg_dm * window)
    scale = 1.0 / (float(fs) * float(np.sum(window * window)))
    psd = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag) * scale
    if n % 2 == 0:
        if n > 2:
            psd[1:-1] *= 2.0
    else:
        psd[1:] *= 2.0
    return psd


def _welch_psd(windows: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Mean one-sided PSD from a stack of complete 256-sample windows."""

    windows = np.asarray(windows, dtype=np.float64)
    if windows.ndim != 2 or windows.shape[1] != WELCH_WINDOW:
        raise EmgFeatureError("invalid_welch_windows", "windows must be (n, 256)")
    window = hann_periodic(WELCH_WINDOW)
    demeaned = windows - windows.mean(axis=1, keepdims=True)
    # Vectorised periodograms; identical arithmetic to _periodogram.
    spectra = np.fft.rfft(demeaned * window[None, :], axis=1)
    scale = 1.0 / (fs * float(np.sum(window * window)))
    psd = (spectra.real ** 2 + spectra.imag ** 2) * scale
    psd[:, 1:-1] *= 2.0
    mean_psd = psd.mean(axis=0)
    freqs = np.fft.rfftfreq(WELCH_WINDOW, 1.0 / fs)
    return mean_psd, freqs


def _welch_integral_metrics(
    freqs: np.ndarray,
    psd: np.ndarray,
    *,
    band_edges: Sequence[float] = WELCH_ENDPOINTS_HZ,
    power_floor_uv2: float = 1e-12,
) -> dict[str, Any]:
    """Insert exact band endpoints, integrate by trapezoid, interpolate MDF."""

    edges = tuple(float(item) for item in band_edges)
    if len(edges) != 4 or not (edges[0] < edges[1] < edges[2] < edges[3]):
        raise EmgFeatureError("invalid_band_edges", "need four strictly increasing Hz edges")
    lo, hi = edges[0], edges[-1]
    inside = freqs[(freqs >= lo - 1e-12) & (freqs <= hi + 1e-12)]
    grid = np.unique(np.round(np.concatenate([inside, np.asarray(edges)]), 12))
    # Keep the requested endpoints exactly (rounding only removes duplicates).
    grid = grid[(grid >= lo) & (grid <= hi)]
    psd_grid = np.interp(grid, freqs, psd)
    segments = 0.5 * (psd_grid[1:] + psd_grid[:-1]) * np.diff(grid)
    cumulative = np.concatenate(([0.0], np.cumsum(segments)))
    total = float(cumulative[-1])
    empty = {
        "band_powers_uv2": {name: None for name in BAND_NAMES},
        "band_ratios": {name: None for name in BAND_NAMES},
        "mdf_hz": None,
        "mnf_hz": None,
        "integration_grid_hz": grid,
        "cumulative_band_power_uv2": cumulative,
        "total_band_power_uv2": total,
        "status": "unavailable",
    }
    if not math.isfinite(total) or total <= 0.0:
        return {**empty, "reason": "zero_power"}
    if total < float(power_floor_uv2):
        return {**empty, "reason": "low_power"}
    band_powers: dict[str, float] = {}
    for index, name in enumerate(BAND_NAMES):
        a, b = edges[index], edges[index + 1]
        ia = int(np.argmin(np.abs(grid - a)))
        ib = int(np.argmin(np.abs(grid - b)))
        band_powers[name] = float(cumulative[ib] - cumulative[ia])
    ratios = {name: float(value / total) for name, value in band_powers.items()}
    half = total / 2.0
    crossing = int(np.searchsorted(cumulative, half, side="left"))
    crossing = max(1, min(crossing, len(grid) - 1))
    prev_cum = float(cumulative[crossing - 1])
    next_cum = float(cumulative[crossing])
    width = next_cum - prev_cum
    if width <= 0.0:
        # Degenerate flat cumulative segment; fall back to its left endpoint.
        mdf = float(grid[crossing - 1])
    else:
        fraction = (half - prev_cum) / width
        mdf = float(grid[crossing - 1] + fraction * (grid[crossing] - grid[crossing - 1]))
    mnf = float(np.trapezoid(grid * psd_grid, grid) / total)
    return {
        "band_powers_uv2": band_powers,
        "band_ratios": ratios,
        "mdf_hz": mdf,
        "mnf_hz": mnf,
        "integration_grid_hz": grid,
        "cumulative_band_power_uv2": cumulative,
        "total_band_power_uv2": total,
        "status": "available",
        "reason": None,
    }


def _empty_spectrum(
    *,
    profile: str,
    reason: str,
    sampling_rate_hz: float,
    window_type: str,
    window_samples: int,
    overlap_samples: int,
    n_samples: int,
    n_windows: int,
    window_start_samples: Sequence[int] = (),
    window_start_ms: Sequence[float] | None = None,
    freq_hz: Sequence[float] = (),
    psd: Sequence[float] = (),
    band_hz: tuple[float, float] = WELCH_BAND_HZ,
    endpoints: tuple[float, ...] | None = None,
    resolution: float | None = None,
    scope: str | None = None,
    branch: str | None = None,
    diagnostics: Mapping[str, Any] | None = None,
) -> SpectrumResult:
    return SpectrumResult(
        profile=profile,
        status="unavailable",
        reason=reason,
        sampling_rate_hz=float(sampling_rate_hz),
        window_type=window_type,
        window_samples=int(window_samples),
        overlap_samples=int(overlap_samples),
        n_samples=int(n_samples),
        n_windows=int(n_windows),
        window_start_samples=tuple(int(x) for x in window_start_samples),
        window_start_ms=None if window_start_ms is None else tuple(float(x) for x in window_start_ms),
        freq_hz=tuple(float(x) for x in freq_hz),
        psd_uv2_per_hz=tuple(float(x) for x in psd),
        mdf_hz=None,
        mnf_hz=None,
        total_band_power_uv2=None,
        band_powers_uv2={name: None for name in BAND_NAMES},
        band_ratios={name: None for name in BAND_NAMES},
        integration_grid_hz=None,
        cumulative_band_power_uv2=None,
        band_hz=tuple(band_hz),
        interpolation_endpoints_hz=endpoints,
        frequency_resolution_hz=resolution,
        algorithm_version=profile,
        scope=scope,
        branch=branch,
        diagnostics=dict(diagnostics or {}),
    )


def welch_v04(
    samples: Any,
    *,
    sampling_rate_hz: float = 500.0,
    scope: str | None = None,
    branch: str | None = None,
    t0_ms: float = 0.0,
    config: EmgFeatureConfig | None = None,
) -> SpectrumResult:
    """New deployment reference spectrum (``welch_v04``)."""

    cfg = config or DEFAULT_CONFIG
    if float(sampling_rate_hz) != 500.0:
        raise EmgFeatureError(
            "unsupported_sampling_rate",
            f"welch_v04 is frozen at native 500 Hz, got {sampling_rate_hz!r}",
        )
    arr = _validate_1d(samples)
    n = int(arr.size)
    count = welch_window_count(n)
    starts = tuple(range(0, n - WELCH_WINDOW + 1, WELCH_STEP)) if count else ()
    resolution = 500.0 / WELCH_WINDOW
    if count == 0:
        return _empty_spectrum(
            profile=PROFILE_WELCH,
            reason="window_too_short",
            sampling_rate_hz=500.0,
            window_type="hann_periodic",
            window_samples=WELCH_WINDOW,
            overlap_samples=WELCH_OVERLAP,
            n_samples=n,
            n_windows=0,
            window_start_ms=(),
            freq_hz=np.fft.rfftfreq(WELCH_WINDOW, 1.0 / 500.0).tolist(),
            psd=[0.0] * (WELCH_WINDOW // 2 + 1),
            resolution=resolution,
            scope=scope,
            branch=branch,
            diagnostics={"window_offsets_rule": "step 128; complete windows only"},
        )
    windows = np.stack([arr[s : s + WELCH_WINDOW] for s in starts])
    mean_psd, freqs = _welch_psd(windows, 500.0)
    metrics = _welch_integral_metrics(
        freqs,
        mean_psd,
        band_edges=tuple(cfg.welch_band_edges_hz),
        power_floor_uv2=cfg.welch_power_floor_uv2,
    )
    start_ms = tuple(float(t0_ms) + s * cfg.sample_period_ms for s in starts)
    status = str(metrics["status"])
    return SpectrumResult(
        profile=PROFILE_WELCH,
        status=status,
        reason=metrics["reason"],
        sampling_rate_hz=500.0,
        window_type="hann_periodic",
        window_samples=WELCH_WINDOW,
        overlap_samples=WELCH_OVERLAP,
        n_samples=n,
        n_windows=int(count),
        window_start_samples=starts,
        window_start_ms=start_ms,
        freq_hz=tuple(float(x) for x in freqs),
        psd_uv2_per_hz=tuple(float(x) for x in mean_psd),
        mdf_hz=metrics["mdf_hz"],
        mnf_hz=metrics["mnf_hz"],
        total_band_power_uv2=metrics["total_band_power_uv2"],
        band_powers_uv2=metrics["band_powers_uv2"],
        band_ratios=metrics["band_ratios"],
        integration_grid_hz=tuple(float(x) for x in metrics["integration_grid_hz"]),
        cumulative_band_power_uv2=tuple(float(x) for x in metrics["cumulative_band_power_uv2"]),
        band_hz=(20.0, 210.0),
        interpolation_endpoints_hz=WELCH_ENDPOINTS_HZ,
        frequency_resolution_hz=resolution,
        algorithm_version=PROFILE_WELCH,
        scope=scope,
        branch=branch,
        diagnostics={
            "window_offsets_rule": "start 0, step 128, complete 256-sample windows",
            "per_window_demean": True,
            "window_type": "hann_periodic (0.5 - 0.5*cos(2*pi*n/N))",
            "one_sided_scaling": "2*|X|^2/(fs*sum(w^2)) for interior bins; DC/Nyquist once",
            "spectrum": "arithmetic mean across windows",
            "integration": "linear endpoint interpolation + trapezoid on union(native bins, 20/60/120/210)",
            "mdf_rule": "linear interpolation between adjacent cumulative-integral points at half total",
            "power_floor_uv2": float(cfg.welch_power_floor_uv2),
            "frequency_resolution_hz": resolution,
            "path": "welch_v04",
        },
    )


def welch_v04_from_windows(
    windows: np.ndarray,
    *,
    window_starts_samples: Sequence[int] | None = None,
    t0_ms: float = 0.0,
    scope: str | None = None,
    branch: str | None = None,
    config: EmgFeatureConfig | None = None,
) -> SpectrumResult:
    """Welch-v04 metrics from explicitly chosen complete 256-sample windows.

    Used by :func:`phase_features`, where the windows must be fully inside a
    phase and inside one contiguous valid run (never concatenating across a
    gap).  The PSD is the arithmetic mean over these windows.
    """

    cfg = config or DEFAULT_CONFIG
    w = np.asarray(windows, dtype=np.float64)
    if w.ndim != 2 or w.shape[1] != WELCH_WINDOW:
        raise EmgFeatureError("invalid_welch_windows", "windows must be (n, 256)")
    if w.shape[0] == 0:
        return _empty_spectrum(
            profile=PROFILE_WELCH,
            reason="window_too_short",
            sampling_rate_hz=500.0,
            window_type="hann_periodic",
            window_samples=WELCH_WINDOW,
            overlap_samples=WELCH_OVERLAP,
            n_samples=0,
            n_windows=0,
            freq_hz=np.fft.rfftfreq(WELCH_WINDOW, 1.0 / 500.0).tolist(),
            psd=[0.0] * (WELCH_WINDOW // 2 + 1),
            resolution=500.0 / WELCH_WINDOW,
            scope=scope,
            branch=branch,
        )
    if not np.isfinite(w).all():
        raise EmgFeatureError("non_finite_samples", "windows contain NaN or infinity")
    mean_psd, freqs = _welch_psd(w, 500.0)
    metrics = _welch_integral_metrics(
        freqs,
        mean_psd,
        band_edges=tuple(cfg.welch_band_edges_hz),
        power_floor_uv2=cfg.welch_power_floor_uv2,
    )
    starts = tuple(int(x) for x in window_starts_samples) if window_starts_samples is not None else ()
    start_ms = (
        tuple(float(t0_ms) + s * cfg.sample_period_ms for s in starts) if starts else None
    )
    return SpectrumResult(
        profile=PROFILE_WELCH,
        status=str(metrics["status"]),
        reason=metrics["reason"],
        sampling_rate_hz=500.0,
        window_type="hann_periodic",
        window_samples=WELCH_WINDOW,
        overlap_samples=WELCH_OVERLAP,
        n_samples=int(w.shape[0] * WELCH_WINDOW),
        n_windows=int(w.shape[0]),
        window_start_samples=starts,
        window_start_ms=start_ms,
        freq_hz=tuple(float(x) for x in freqs),
        psd_uv2_per_hz=tuple(float(x) for x in mean_psd),
        mdf_hz=metrics["mdf_hz"],
        mnf_hz=metrics["mnf_hz"],
        total_band_power_uv2=metrics["total_band_power_uv2"],
        band_powers_uv2=metrics["band_powers_uv2"],
        band_ratios=metrics["band_ratios"],
        integration_grid_hz=tuple(float(x) for x in metrics["integration_grid_hz"]),
        cumulative_band_power_uv2=tuple(float(x) for x in metrics["cumulative_band_power_uv2"]),
        band_hz=(20.0, 210.0),
        interpolation_endpoints_hz=WELCH_ENDPOINTS_HZ,
        frequency_resolution_hz=500.0 / WELCH_WINDOW,
        algorithm_version=PROFILE_WELCH,
        scope=scope,
        branch=branch,
        diagnostics={
            "window_offsets_rule": "caller-provided complete 256-sample valid windows",
            "per_window_demean": True,
            "window_type": "hann_periodic (0.5 - 0.5*cos(2*pi*n/N))",
            "one_sided_scaling": "2*|X|^2/(fs*sum(w^2)) for interior bins; DC/Nyquist once",
            "spectrum": "arithmetic mean across windows",
            "integration": "linear endpoint interpolation + trapezoid on union(native bins, 20/60/120/210)",
            "mdf_rule": "linear interpolation between adjacent cumulative-integral points at half total",
            "power_floor_uv2": float(cfg.welch_power_floor_uv2),
            "frequency_resolution_hz": 500.0 / WELCH_WINDOW,
            "path": "welch_v04",
        },
    )


def history_bin256(
    samples: Any,
    *,
    sampling_rate_hz: float = 500.0,
    scope: str | None = None,
    branch: str | None = None,
    t0_ms: float = 0.0,
) -> SpectrumResult:
    """Historical H07 read-only reproduction: first discrete bin at half."""

    if float(sampling_rate_hz) != 500.0:
        raise EmgFeatureError(
            "unsupported_sampling_rate",
            f"history_bin256 is defined at 500 Hz, got {sampling_rate_hz!r}",
        )
    arr = _validate_1d(samples)
    n = int(arr.size)
    count = welch_window_count(n)
    starts = tuple(range(0, n - HISTORY_WINDOW + 1, HISTORY_STEP)) if count else ()
    # All 3,173 historical table values match with a periodic Hann; a symmetric
    # np.hanning(256) matches only 3,150/3,173 (23 off by one discrete bin).
    window = hann_periodic(HISTORY_WINDOW)
    resolution = 500.0 / HISTORY_WINDOW
    freqs = np.fft.rfftfreq(HISTORY_WINDOW, 1.0 / 500.0)
    if count == 0:
        return _empty_spectrum(
            profile=PROFILE_HISTORY,
            reason="window_too_short",
            sampling_rate_hz=500.0,
            window_type="hann",
            window_samples=HISTORY_WINDOW,
            overlap_samples=128,
            n_samples=n,
            n_windows=0,
            freq_hz=freqs.tolist(),
            psd=[0.0] * len(freqs),
            resolution=resolution,
            scope=scope,
            branch=branch,
            diagnostics={"hann_implementation": "periodic Hann 0.5-0.5*cos(2*pi*n/N)", "mdf_rule": "first discrete bin at half"},
        )
    windows = np.stack([arr[s : s + HISTORY_WINDOW] for s in starts])
    demeaned = windows - windows.mean(axis=1, keepdims=True)
    spectra = np.fft.rfft(demeaned * window[None, :], axis=1)
    scale = 1.0 / (500.0 * float(np.sum(window * window)))
    per = (spectra.real ** 2 + spectra.imag ** 2) * scale
    per[:, 1:-1] *= 2.0
    mean_psd = per.mean(axis=0)
    lo = int(math.ceil(20.0 * HISTORY_WINDOW / 500.0))
    hi = int(math.floor(210.0 * HISTORY_WINDOW / 500.0))
    band_sum = float(np.sum(mean_psd[lo : hi + 1]))
    if not math.isfinite(band_sum) or band_sum <= 0.0:
        return SpectrumResult(
            profile=PROFILE_HISTORY,
            status="unavailable",
            reason="zero_power",
            sampling_rate_hz=500.0,
            window_type="hann",
            window_samples=HISTORY_WINDOW,
            overlap_samples=128,
            n_samples=n,
            n_windows=int(count),
            window_start_samples=starts,
            window_start_ms=tuple(float(t0_ms) + s * 2.0 for s in starts),
            freq_hz=tuple(float(x) for x in freqs),
            psd_uv2_per_hz=tuple(float(x) for x in mean_psd),
            mdf_hz=None,
            mnf_hz=None,
            total_band_power_uv2=None,
            band_powers_uv2={name: None for name in BAND_NAMES},
            band_ratios={name: None for name in BAND_NAMES},
            integration_grid_hz=None,
            cumulative_band_power_uv2=None,
            band_hz=(20.0, 210.0),
            interpolation_endpoints_hz=None,
            frequency_resolution_hz=resolution,
            algorithm_version=PROFILE_HISTORY,
            scope=scope,
            branch=branch,
            diagnostics={"band_bin_range": [lo, hi], "band_power_sum_native_bins": band_sum},
        )
    cumulative = np.cumsum(mean_psd[lo : hi + 1])
    index = int(np.searchsorted(cumulative, band_sum / 2.0, side="left"))
    index = max(0, min(index, hi - lo))
    mdf = float(freqs[lo + index])
    mnf = float(np.sum(freqs[lo : hi + 1] * mean_psd[lo : hi + 1]) / band_sum)
    return SpectrumResult(
        profile=PROFILE_HISTORY,
        status="available",
        reason=None,
        sampling_rate_hz=500.0,
        window_type="hann",
        window_samples=HISTORY_WINDOW,
        overlap_samples=128,
        n_samples=n,
        n_windows=int(count),
        window_start_samples=starts,
        window_start_ms=tuple(float(t0_ms) + s * 2.0 for s in starts),
        freq_hz=tuple(float(x) for x in freqs),
        psd_uv2_per_hz=tuple(float(x) for x in mean_psd),
        mdf_hz=mdf,
        mnf_hz=mnf,
        total_band_power_uv2=None,
        band_powers_uv2={name: None for name in BAND_NAMES},
        band_ratios={name: None for name in BAND_NAMES},
        integration_grid_hz=None,
        cumulative_band_power_uv2=None,
        band_hz=(20.0, 210.0),
        interpolation_endpoints_hz=None,
        frequency_resolution_hz=resolution,
        algorithm_version=PROFILE_HISTORY,
        scope=scope,
        branch=branch,
        diagnostics={
            "hann_implementation": "periodic Hann 0.5-0.5*cos(2*pi*n/N)",
            "band_bin_range": [lo, hi],
            "band_bin_edges_hz": [float(freqs[lo]), float(freqs[hi])],
            "band_power_sum_native_bins": band_sum,
            "mdf_rule": "first_discrete_bin_at_or_above_half_cumulative_power",
            "note": "historical table values carry 5-decimal rounding; this function is read-only comparison",
        },
    )


def app_legacy(
    samples: Any,
    *,
    sampling_rate_hz: float = 500.0,
    scope: str | None = None,
    branch: str | None = None,
    t0_ms: float = 0.0,
) -> SpectrumResult:
    """Line-by-line port of the original App ``powerSpectrum`` (comparison only)."""

    fs = float(sampling_rate_hz)
    if not math.isfinite(fs) or fs <= 0.0:
        raise EmgFeatureError("invalid_sampling_rate", "sampling_rate_hz must be > 0")
    arr = _validate_1d(samples)
    input_length = int(arr.size)
    n = app_legacy_window_length(input_length)
    band_hi = app_legacy_band_upper_hz(fs)
    if n is None:
        return _empty_spectrum(
            profile=PROFILE_APP_LEGACY,
            reason="input_shorter_than_64",
            sampling_rate_hz=fs,
            window_type="hann_periodic",
            window_samples=0,
            overlap_samples=0,
            n_samples=input_length,
            n_windows=0,
            band_hz=(20.0, band_hi),
            resolution=None,
            scope=scope,
            branch=branch,
            diagnostics={"window_rule": "largest power of two <= len, cap 512, min 64"},
        )
    hann = hann_periodic(n)
    energy = float(np.sum(hann * hann))
    count = 0
    p = np.zeros(n // 2 + 1, dtype=np.float64)
    step = n // 2
    offsets: list[int] = []
    for off in range(0, input_length - n + 1, step):
        seg = arr[off : off + n]
        seg = seg - float(np.mean(seg))
        spectrum = np.fft.rfft(seg * hann)
        # Index 0 and n/2 are intentionally NOT accumulated (as in engine.js).
        p[1 : n // 2] += 2.0 * (
            spectrum.real[1 : n // 2] ** 2 + spectrum.imag[1 : n // 2] ** 2
        ) / (fs * energy)
        count += 1
        offsets.append(off)
    freqs = np.arange(n // 2 + 1, dtype=np.float64) * fs / n
    lo = int(math.ceil(20.0 * n / fs))
    hi = int(math.floor(band_hi * n / fs))
    total = float(np.sum(p[lo : hi + 1])) if hi >= lo else 0.0
    if count == 0:
        raise EmgFeatureError("app_legacy_no_window", "no complete app_legacy window formed")
    psd = p / float(count)
    if not math.isfinite(total) or total <= 0.0:
        return SpectrumResult(
            profile=PROFILE_APP_LEGACY,
            status="unavailable",
            reason="zero_power",
            sampling_rate_hz=fs,
            window_type="hann_periodic",
            window_samples=int(n),
            overlap_samples=int(n // 2),
            n_samples=input_length,
            n_windows=int(count),
            window_start_samples=tuple(offsets),
            window_start_ms=tuple(float(t0_ms) + off * 1000.0 / fs for off in offsets),
            freq_hz=tuple(float(x) for x in freqs),
            psd_uv2_per_hz=tuple(float(x) for x in psd),
            mdf_hz=None,
            mnf_hz=None,
            total_band_power_uv2=None,
            band_powers_uv2={name: None for name in BAND_NAMES},
            band_ratios={name: None for name in BAND_NAMES},
            integration_grid_hz=None,
            cumulative_band_power_uv2=None,
            band_hz=(20.0, band_hi),
            interpolation_endpoints_hz=None,
            frequency_resolution_hz=fs / n,
            algorithm_version=PROFILE_APP_LEGACY,
            scope=scope,
            branch=branch,
            diagnostics={"band_bin_range": [lo, hi], "window_rule": "largest power of two <= len cap 512 min 64"},
        )
    cumulative = np.cumsum(p[lo : hi + 1])
    index = int(np.searchsorted(cumulative, total / 2.0, side="left"))
    index = max(0, min(index, hi - lo))
    mdf = float(freqs[lo + index])
    mnf = float(np.sum(freqs[lo : hi + 1] * p[lo : hi + 1]) / total)
    return SpectrumResult(
        profile=PROFILE_APP_LEGACY,
        status="available",
        reason=None,
        sampling_rate_hz=fs,
        window_type="hann_periodic",
        window_samples=int(n),
        overlap_samples=int(n // 2),
        n_samples=input_length,
        n_windows=int(count),
        window_start_samples=tuple(offsets),
        window_start_ms=tuple(float(t0_ms) + off * 1000.0 / fs for off in offsets),
        freq_hz=tuple(float(x) for x in freqs),
        psd_uv2_per_hz=tuple(float(x) for x in psd),
        mdf_hz=mdf,
        mnf_hz=mnf,
        total_band_power_uv2=None,
        band_powers_uv2={name: None for name in BAND_NAMES},
        band_ratios={name: None for name in BAND_NAMES},
        integration_grid_hz=None,
        cumulative_band_power_uv2=None,
        band_hz=(20.0, band_hi),
        interpolation_endpoints_hz=None,
        frequency_resolution_hz=fs / n,
        algorithm_version=PROFILE_APP_LEGACY,
        scope=scope,
        branch=branch,
        diagnostics={
            "band_bin_range": [lo, hi],
            "band_upper_hz": band_hi,
            "window_rule": "largest power of two <= len cap 512 min 64",
            "hann": "periodic (1-cos(2*pi*i/n))/2",
            "step_samples": int(step),
            "excluded_bins": "DC and Nyquist not accumulated (engine.js loop k=1..n/2-1)",
            "mdf_rule": "first_discrete_bin_at_or_above_half_cumulative_power",
            "engine_power_definition": "p[k]/count over [lo,hi] inclusive",
            "scope": "original App comparison only",
        },
    )


__all__ = [
    "BAND_NAMES",
    "WELCH_BAND_HZ",
    "WELCH_ENDPOINTS_HZ",
    "WELCH_WINDOW",
    "WELCH_STEP",
    "app_legacy",
    "app_legacy_band_upper_hz",
    "app_legacy_window_length",
    "hann_periodic",
    "hann_symmetric",
    "history_bin256",
    "welch_v04",
    "welch_v04_from_windows",
    "welch_window_count",
]
