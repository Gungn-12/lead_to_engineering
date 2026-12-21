"""Explicit *experimental* fixed-parameter GARCH(1,1) onset path (algorithm 07).

The task book gives only the variance recursion

    sigma_t^2 = omega + alpha * x_{t-1}^2 + beta * sigma_{t-1}^2

and names an "LCH" likelihood feature of Wang et al. (IEEE TBME 2024) without
providing its full formula.  This module therefore *does not* claim a paper
reproduction.  It implements the stated recursion with explicit parameter,
stationarity, initial-value and variance-floor checks, plus a clearly labelled
Gaussian conditional negative-log-likelihood proxy as a separate experimental
path (``paper_reproduction=False``).

The default (production-facing) onset estimate in ``estimate_onsets`` is the
sustained threshold baseline; the functions here are opt-in.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from .config import CONTRACT_VERSION, MODULE_VERSION
from .errors import AlignmentInputError
from .types import GarchOnsetResult, GarchRecursionResult

LIKELIHOOD_DEFINITION = (
    "Gaussian conditional negative log-likelihood proxy: "
    "0.5*(log(sigma_t^2) + x_t^2/sigma_t^2), up to the constant log(2*pi); "
    "statistic for thresholding is the squared standardised residual x_t^2/sigma_t^2"
)


def validate_garch_params(omega: float, alpha: float, beta: float) -> tuple[float, float, float]:
    """Return validated floats or raise ``AlignmentInputError`` with a stable code."""

    values = []
    for name, value in (("omega", omega), ("alpha", alpha), ("beta", beta)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AlignmentInputError(
                "garch_parameter_invalid", f"GARCH parameter {name} must be a finite number"
            )
        number = float(value)
        if not math.isfinite(number):
            raise AlignmentInputError(
                "garch_parameter_invalid", f"GARCH parameter {name} must be finite"
            )
        values.append(number)
    om, al, be = values
    if om < 0.0 or al < 0.0 or be < 0.0:
        raise AlignmentInputError(
            "garch_parameter_negative", "GARCH(1,1) parameters must all be >= 0"
        )
    if om == 0.0:
        raise AlignmentInputError(
            "garch_omega_nonpositive",
            "GARCH(1,1) omega must be > 0 (a zero constant is a degenerate recursion)",
        )
    if al + be >= 1.0:
        raise AlignmentInputError(
            "garch_not_stationary",
            f"GARCH(1,1) requires alpha + beta < 1, got {al + be!r}",
        )
    return om, al, be


def _as_native_emg(samples_uv: Sequence[float], sampling_rate_hz: float) -> np.ndarray:
    try:
        x = np.asarray(samples_uv, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise AlignmentInputError(
            "invalid_emg_samples", "EMG samples must be a one-dimensional numeric sequence"
        ) from exc
    if x.ndim != 1:
        raise AlignmentInputError(
            "invalid_emg_samples", "EMG samples must be one-dimensional"
        )
    if x.size == 0:
        raise AlignmentInputError("empty_emg_samples", "EMG samples must not be empty")
    if not np.all(np.isfinite(x)):
        raise AlignmentInputError(
            "non_finite_sample", "EMG samples contain NaN or infinite values"
        )
    if isinstance(sampling_rate_hz, bool) or not isinstance(sampling_rate_hz, (int, float)):
        raise AlignmentInputError("invalid_sampling_rate", "sampling_rate_hz must be a number")
    if float(sampling_rate_hz) != 500.0:
        raise AlignmentInputError(
            "garch_requires_native_500hz",
            "the experimental GARCH path is defined on native 500 Hz clean EMG",
        )
    return x


def garch_variance_series(
    samples_uv: Sequence[float],
    omega: float,
    alpha: float,
    beta: float,
    *,
    initial_variance: float,
    variance_floor: float = 1e-6,
    with_likelihood_proxy: bool = True,
    sampling_rate_hz: float = 500.0,
) -> GarchRecursionResult:
    """Run ``sigma_t^2 = omega + alpha*x_{t-1}^2 + beta*sigma_{t-1}^2``.

    Initial value: ``sigma_0^2 = max(initial_variance, variance_floor)`` and the
    recursion starts at ``t=1`` (so the first step uses ``x_0^2``).  Every
    conditional variance is clamped below by ``variance_floor``; the number of
    clamps is reported.  ``initial_variance`` must be a positive finite number
    supplied by the caller (for example the rest-segment sample variance).
    """

    om, al, be = validate_garch_params(omega, alpha, beta)
    x = _as_native_emg(samples_uv, sampling_rate_hz)
    if isinstance(initial_variance, bool) or not isinstance(initial_variance, (int, float)):
        raise AlignmentInputError(
            "garch_initial_variance_missing",
            "GARCH initial variance must be supplied as a positive finite number",
        )
    init = float(initial_variance)
    if not math.isfinite(init) or init <= 0.0:
        raise AlignmentInputError(
            "garch_initial_variance_invalid",
            "GARCH initial variance must be a positive finite number",
        )
    if isinstance(variance_floor, bool) or not isinstance(variance_floor, (int, float)):
        raise AlignmentInputError(
            "garch_variance_floor_invalid", "variance_floor must be a positive finite number"
        )
    floor = float(variance_floor)
    if not math.isfinite(floor) or floor <= 0.0:
        raise AlignmentInputError(
            "garch_variance_floor_invalid", "variance_floor must be > 0"
        )

    n = int(x.shape[0])
    variance = np.empty(n, dtype=np.float64)
    first = max(init, floor)
    floor_clip_count = int(init < floor)
    variance[0] = first
    for t in range(1, n):
        raw = om + al * float(x[t - 1]) ** 2 + be * float(variance[t - 1])
        if raw < floor:
            raw = floor
            floor_clip_count += 1
        variance[t] = raw

    likelihood = None
    if with_likelihood_proxy:
        likelihood = tuple(
            float(0.5 * (math.log(float(v)) + float(xx) ** 2 / float(v)))
            for xx, v in zip(x, variance)
        )

    return GarchRecursionResult(
        variance_uv2=tuple(float(v) for v in variance),
        omega_uv2=om,
        alpha=al,
        beta=be,
        initial_variance_uv2=init,
        variance_floor_uv2=floor,
        floor_clip_count=floor_clip_count,
        n_samples=n,
        stability_margin=float(1.0 - al - be),
        likelihood_proxy=likelihood,
        paper_reproduction=False,
        likelihood_definition=LIKELIHOOD_DEFINITION if with_likelihood_proxy else None,
    )


def detect_emg_onset_garch(
    samples_uv: Sequence[float],
    sampling_rate_hz: float = 500.0,
    *,
    omega: float,
    alpha: float,
    beta: float,
    initial_variance: float,
    variance_floor: float = 1e-6,
    warmup_samples: int = 100,
    threshold: float = 3.0,
    sustain_samples: int = 15,
    start_ms: float = 0.0,
    search_start_ms: float | None = None,
    search_end_ms: float | None = None,
) -> GarchOnsetResult:
    """Experimental EMG onset via squared standardised-residual thresholding.

    The recursion runs over the whole array; the first ``warmup_samples`` are
    never searched.  An onset is the first sample at/after the search start
    for which ``x_t^2 / sigma_t^2 > threshold`` for ``sustain_samples``
    consecutive samples.
    """

    x = _as_native_emg(samples_uv, sampling_rate_hz)
    n = int(x.shape[0])
    dt = 1000.0 / 500.0
    if isinstance(warmup_samples, bool) or not isinstance(warmup_samples, int) or warmup_samples < 1:
        raise AlignmentInputError("invalid_warmup", "warmup_samples must be an integer >= 1")
    if isinstance(sustain_samples, bool) or not isinstance(sustain_samples, int) or sustain_samples < 1:
        raise AlignmentInputError("invalid_sustain", "sustain_samples must be an integer >= 1")
    if not math.isfinite(float(threshold)) or float(threshold) <= 0.0:
        raise AlignmentInputError("invalid_threshold", "threshold must be a positive finite number")

    recursion = garch_variance_series(
        x,
        omega,
        alpha,
        beta,
        initial_variance=initial_variance,
        variance_floor=variance_floor,
        sampling_rate_hz=sampling_rate_hz,
    )
    variance = np.asarray(recursion.variance_uv2, dtype=np.float64)
    statistic = np.where(variance > 0.0, x * x / variance, np.inf)

    win_start = float(start_ms) if search_start_ms is None else float(search_start_ms)
    win_end = float(start_ms) + (n - 1) * dt if search_end_ms is None else float(search_end_ms)
    first_index = max(int(math.ceil((win_start - float(start_ms)) / dt)), int(warmup_samples))
    last_index = min(int(math.floor((win_end - float(start_ms)) / dt)), n - 1)
    warmup_end_ms = float(start_ms) + (warmup_samples - 1) * dt

    base = dict(
        threshold=float(threshold),
        sustain_samples=sustain_samples,
        warmup_samples=warmup_samples,
        warmup_end_ms=warmup_end_ms,
        sampling_rate_hz=500.0,
        omega_uv2=recursion.omega_uv2,
        alpha=recursion.alpha,
        beta=recursion.beta,
        initial_variance_uv2=recursion.initial_variance_uv2,
        variance_floor_uv2=recursion.variance_floor_uv2,
        floor_clip_count=recursion.floor_clip_count,
        stability_margin=recursion.stability_margin,
    )

    common_diag: dict[str, Any] = {
        "n_samples": n,
        "search_start_ms": win_start,
        "search_end_ms": win_end,
        "search_first_index": first_index,
        "search_last_index": last_index,
        "sampling_interval_ms": dt,
        "max_statistic": float(np.max(statistic[warmup_samples:])) if warmup_samples < n else None,
        "contract_version": CONTRACT_VERSION,
        "module_version": MODULE_VERSION,
    }

    if first_index > last_index:
        return GarchOnsetResult(
            status="unavailable",
            reason="search_window_too_short_or_inside_warmup",
            onset_ms=None,
            crossing_index=None,
            n_consecutive_above=None,
            diagnostics=common_diag,
            **base,
        )

    run = 0
    crossing: int | None = None
    for i in range(first_index, last_index + 1):
        if statistic[i] > float(threshold):
            run += 1
            if run >= sustain_samples:
                crossing = i - sustain_samples + 1
                break
        else:
            run = 0

    if crossing is None:
        return GarchOnsetResult(
            status="unavailable",
            reason="no_sustained_exceedance_in_search_window",
            onset_ms=None,
            crossing_index=None,
            n_consecutive_above=None,
            diagnostics=common_diag,
            **base,
        )

    return GarchOnsetResult(
        status="available",
        reason=None,
        onset_ms=float(start_ms) + crossing * dt,
        crossing_index=int(crossing),
        n_consecutive_above=sustain_samples,
        diagnostics={**common_diag, "onset_localisation_error_ms": dt},
        **base,
    )


__all__ = [
    "LIKELIHOOD_DEFINITION",
    "detect_emg_onset_garch",
    "garch_variance_series",
    "validate_garch_params",
]
