"""Sustained-threshold onset baselines on native session time (algorithm 07).

Three independent detectors, all using the same rest-baseline structure:

* ``detect_emg_onset``  - trailing RMS envelope of native 500 Hz EMG (uV)
* ``detect_imu_onset``  - magnitude of angular velocity (rad/s)
* ``detect_flex_onset`` - backward-difference slope of calibrated FLEX (ADC/s)

They never look at plan labels, file paths or future EMG features.  A channel
that cannot produce a usable onset returns a ``Detection`` with
``status='unavailable'`` and a specific ``reason``; malformed shapes raise
``AlignmentInputError``.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .config import AlignmentConfig
from .errors import AlignmentInputError
from .types import Detection


def _finite_array(values: Any, *, name: str) -> np.ndarray:
    try:
        arr = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise AlignmentInputError("invalid_channel_samples", f"{name} must be numeric") from exc
    if arr.ndim != 1:
        raise AlignmentInputError("invalid_channel_samples", f"{name} must be one-dimensional")
    if arr.size == 0:
        raise AlignmentInputError("empty_channel_samples", f"{name} must not be empty")
    if not np.all(np.isfinite(arr)):
        raise AlignmentInputError("non_finite_sample", f"{name} contains NaN or infinite values")
    return arr


def channel_times_ms(
    channel: Mapping[str, Any], n_samples: int, *, name: str
) -> tuple[np.ndarray, float]:
    """Return native sample times and the sampling interval (ms).

    Either ``time_ms`` (strictly increasing) or ``start_ms`` + ``sampling_rate_hz``
    must be supplied.  Device microseconds are not accepted here: ``native`` is
    already the session-time (ms) view.
    """

    raw = channel.get("time_ms", channel.get("times_ms"))
    if raw is not None:
        times = _finite_array(raw, name=f"{name}.time_ms")
        if times.shape[0] != n_samples:
            raise AlignmentInputError(
                "time_length_mismatch", f"{name}.time_ms length differs from samples"
            )
        if times.shape[0] < 2:
            raise AlignmentInputError(
                "non_monotonic_time", f"{name}.time_ms needs at least two strictly increasing samples"
            )
        steps = np.diff(times)
        if not bool(np.all(steps > 0.0)):
            raise AlignmentInputError(
                "non_monotonic_time", f"{name}.time_ms must be strictly increasing"
            )
        dt = float(np.median(steps))
        return times, dt
    start_ms = channel.get("start_ms")
    fs = channel.get("sampling_rate_hz")
    if start_ms is None or fs is None:
        raise AlignmentInputError(
            "missing_channel_timing",
            f"{name} needs time_ms, or start_ms and sampling_rate_hz",
        )
    if isinstance(start_ms, bool) or not isinstance(start_ms, (int, float)):
        raise AlignmentInputError("invalid_channel_timing", f"{name}.start_ms must be a number")
    if isinstance(fs, bool) or not isinstance(fs, (int, float)) or float(fs) <= 0.0:
        raise AlignmentInputError(
            "invalid_sampling_rate", f"{name}.sampling_rate_hz must be > 0"
        )
    dt = 1000.0 / float(fs)
    start = float(start_ms)
    times = start + np.arange(n_samples, dtype=np.float64) * dt
    return times, dt


def _robust_baseline(values: np.ndarray) -> tuple[float, float]:
    if values.size == 0:
        return float("nan"), float("nan")
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    sigma = 1.4826 * mad
    return median, sigma


def _locate_sustained(
    times: np.ndarray,
    statistic: np.ndarray,
    threshold: float,
    *,
    search_start_ms: float,
    search_end_ms: float,
    sustain_samples: int,
) -> tuple[int | None, int | None, int]:
    """First index starting a run of >= sustain_samples over threshold.

    Returns ``(onset_index, onset_run_start_index, longest_or_final_run)``.
    Indices of ``statistic`` are scanned where ``search_start <= time <= search_end``.
    """

    in_window = (times >= float(search_start_ms)) & (times <= float(search_end_ms))
    idx = np.flatnonzero(in_window)
    longest = 0
    run = 0
    for i in idx:
        if statistic[int(i)] > threshold:
            run += 1
            longest = max(longest, run)
            if run >= sustain_samples:
                return int(i) - sustain_samples + 1, int(i), run
        else:
            run = 0
    return None, None, longest


def _rest_mask(times: np.ndarray, rest_lo: float, rep_start_ms: float) -> np.ndarray:
    return (times >= rest_lo) & (times < float(rep_start_ms))


def detect_emg_onset(
    channel: Mapping[str, Any],
    *,
    rep_start_ms: float,
    rest_lo_ms: float,
    search_start_ms: float,
    search_end_ms: float,
    config: AlignmentConfig,
) -> Detection:
    """Trailing-RMS sustained-threshold EMG onset on native 500 Hz EMG."""

    samples = _finite_array(
        channel.get("samples_uv", channel.get("values_uv", channel.get("samples"))),
        name="emg.samples_uv",
    )
    times, dt = channel_times_ms(channel, samples.shape[0], name="emg")
    window_samples = max(1, int(round(float(config.emg_envelope_window_ms) / dt)))
    if window_samples > samples.shape[0]:
        return Detection(
            channel="emg",
            status="unavailable",
            reason="emg_shorter_than_envelope_window",
            observed_ms=None,
            method="emg_trailing_rms_sustained_threshold",
            sampling_rate_hz=1000.0 / dt,
            sampling_interval_ms=dt,
            localisation_error_ms=float(config.emg_envelope_window_ms) / 2.0,
            notes={"envelope_window_samples": window_samples, "n_samples": int(samples.shape[0])},
        )

    squares = samples * samples
    csum = np.concatenate(([0.0], np.cumsum(squares)))
    idx = np.arange(window_samples - 1, samples.shape[0])
    mean_sq = (csum[idx + 1] - csum[idx + 1 - window_samples]) / float(window_samples)
    envelope = np.sqrt(np.maximum(mean_sq, 0.0))
    env_times = 0.5 * (times[idx + 1 - window_samples] + times[idx])

    rest_vals = envelope[_rest_mask(env_times, rest_lo_ms, rep_start_ms)]
    if rest_vals.size < 2:
        return Detection(
            channel="emg",
            status="unavailable",
            reason="insufficient_rest_context",
            observed_ms=None,
            method="emg_trailing_rms_sustained_threshold",
            sampling_rate_hz=1000.0 / dt,
            sampling_interval_ms=dt,
            localisation_error_ms=float(config.emg_envelope_window_ms) / 2.0,
            warmup_ms=window_samples * dt,
            rest_sample_count=int(rest_vals.size),
            notes={"envelope_window_samples": window_samples},
        )
    median, sigma = _robust_baseline(rest_vals)
    threshold = max(
        float(config.emg_threshold_uv),
        median + float(config.emg_baseline_k_sigma) * sigma,
    )
    sustain_samples = max(1, int(math.ceil(float(config.emg_sustain_ms) / dt)))
    found, run_end, longest = _locate_sustained(
        env_times,
        envelope,
        threshold,
        search_start_ms=search_start_ms,
        search_end_ms=search_end_ms,
        sustain_samples=sustain_samples,
    )
    n_considered = int(
        np.count_nonzero((env_times >= search_start_ms) & (env_times <= search_end_ms))
    )
    base = dict(
        channel="emg",
        method="emg_trailing_rms_sustained_threshold",
        threshold=float(threshold),
        threshold_unit="uV",
        baseline_value=median,
        baseline_sigma=sigma,
        rest_sample_count=int(rest_vals.size),
        rest_window_ms=(float(rest_lo_ms), float(rep_start_ms)),
        warmup_ms=window_samples * dt,
        sustain_ms=float(config.emg_sustain_ms),
        sustain_samples=sustain_samples,
        n_samples_considered=n_considered,
        sampling_rate_hz=1000.0 / dt,
        sampling_interval_ms=dt,
        localisation_error_ms=float(config.emg_envelope_window_ms) / 2.0,
        notes={
            "envelope_window_samples": window_samples,
            "envelope_time_convention": "midpoint of trailing RMS window; session ms",
            "n_envelope_points": int(envelope.shape[0]),
            "longest_run": int(longest),
        },
    )
    if found is None:
        return Detection(status="unavailable", reason="no_sustained_exceedance_in_search_window",
                         observed_ms=None, crossing_index=None, n_consecutive_above=None, **base)
    return Detection(
        status="available",
        reason=None,
        observed_ms=float(env_times[found]),
        crossing_index=int(found),
        n_consecutive_above=int(sustain_samples),
        **base,
    )


def _gyro_magnitude(channel: Mapping[str, Any]) -> np.ndarray:
    raw = channel.get("gyro_rad_s", channel.get("gyro"))
    if raw is not None:
        try:
            arr = np.asarray(raw, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise AlignmentInputError("invalid_channel_samples", "imu.gyro_rad_s must be numeric") from exc
        if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] != 3:
            raise AlignmentInputError(
                "invalid_gyro_shape", "imu.gyro_rad_s must have shape (N, 3) in rad/s"
            )
        if not np.all(np.isfinite(arr)):
            raise AlignmentInputError("non_finite_sample", "imu.gyro_rad_s contains non-finite values")
        return np.sqrt(np.sum(arr * arr, axis=1))
    components = [channel.get(key) for key in ("gx_rad_s", "gy_rad_s", "gz_rad_s")]
    if all(item is not None for item in components):
        arrays = [_finite_array(item, name=f"imu.{key}") for item, key in zip(components, ("gx", "gy", "gz"))]
        if len({a.shape[0] for a in arrays}) != 1:
            raise AlignmentInputError(
                "invalid_gyro_shape", "imu gx/gy/gz must have the same length"
            )
        return np.sqrt(arrays[0] ** 2 + arrays[1] ** 2 + arrays[2] ** 2)
    raise AlignmentInputError(
        "missing_channel_data", "imu channel needs gyro_rad_s (N,3) or gx/gy/gz arrays"
    )


def detect_imu_onset(
    channel: Mapping[str, Any],
    *,
    rep_start_ms: float,
    rest_lo_ms: float,
    search_start_ms: float,
    search_end_ms: float,
    config: AlignmentConfig,
) -> Detection:
    """Sustained-threshold onset on the angular-velocity magnitude ||omega||."""

    magnitude = _gyro_magnitude(channel)
    times, dt = channel_times_ms(channel, magnitude.shape[0], name="imu")
    rest_vals = magnitude[_rest_mask(times, rest_lo_ms, rep_start_ms)]
    if rest_vals.size < 2:
        return Detection(
            channel="imu",
            status="unavailable",
            reason="insufficient_rest_context",
            observed_ms=None,
            method="imu_gyro_magnitude_sustained_threshold",
            sampling_rate_hz=1000.0 / dt,
            sampling_interval_ms=dt,
            localisation_error_ms=0.0,
            rest_sample_count=int(rest_vals.size),
        )
    median, sigma = _robust_baseline(rest_vals)
    threshold = max(
        float(config.imu_threshold_rad_s),
        median + float(config.imu_baseline_k_sigma) * sigma,
    )
    sustain_samples = max(1, int(math.ceil(float(config.imu_sustain_ms) / dt)))
    found, run_end, longest = _locate_sustained(
        times,
        magnitude,
        threshold,
        search_start_ms=search_start_ms,
        search_end_ms=search_end_ms,
        sustain_samples=sustain_samples,
    )
    n_considered = int(
        np.count_nonzero((times >= search_start_ms) & (times <= search_end_ms))
    )
    base = dict(
        channel="imu",
        method="imu_gyro_magnitude_sustained_threshold",
        threshold=float(threshold),
        threshold_unit="rad/s",
        baseline_value=median,
        baseline_sigma=sigma,
        rest_sample_count=int(rest_vals.size),
        rest_window_ms=(float(rest_lo_ms), float(rep_start_ms)),
        warmup_ms=0.0,
        sustain_ms=float(config.imu_sustain_ms),
        sustain_samples=sustain_samples,
        n_samples_considered=n_considered,
        sampling_rate_hz=1000.0 / dt,
        sampling_interval_ms=dt,
        localisation_error_ms=0.0,
        notes={
            "statistic": "sqrt(gx^2+gy^2+gz^2) rad/s",
            "longest_run": int(longest),
        },
    )
    if found is None:
        return Detection(status="unavailable", reason="no_sustained_exceedance_in_search_window",
                         observed_ms=None, crossing_index=None, n_consecutive_above=None, **base)
    return Detection(
        status="available",
        reason=None,
        observed_ms=float(times[found]),
        crossing_index=int(found),
        n_consecutive_above=int(sustain_samples),
        **base,
    )


def flex_calibrated_values(
    channel: Mapping[str, Any],
) -> tuple[np.ndarray | None, str | None, str, dict[str, Any]]:
    """Resolve the FLEX channel into polarity-corrected calibrated ADC samples.

    Returns ``(values, reason, provenance, notes)``.  Accepted forms:

    * ``calibrated_adc``: a caller-provided already-calibrated series;
    * ``values_adc`` + ``calibration`` (A04 ``Calibration`` object or its record):
      requires ``channels.flex.calibrated is True`` and polarity in {-1, +1};
    * ``values_adc`` + ``calibrated: True`` + ``polarity``.
    """

    notes: dict[str, Any] = {}
    raw_calibrated = channel.get("calibrated_adc")
    if raw_calibrated is not None:
        values = _finite_array(raw_calibrated, name="flex.calibrated_adc")
        return values, None, "caller_supplied_calibrated_adc", notes

    raw = channel.get("values_adc", channel.get("adc", channel.get("samples_adc")))
    if raw is None:
        return None, "channel_data_missing", "none", notes
    values = _finite_array(raw, name="flex.values_adc")

    calibration = channel.get("calibration")
    polarity: int | None = None
    if calibration is not None:
        if hasattr(calibration, "flex_valid") and hasattr(calibration, "flex_polarity"):
            ok = bool(getattr(calibration, "flex_valid"))
            polarity = getattr(calibration, "flex_polarity")
        elif isinstance(calibration, Mapping):
            record = calibration.get("record") if isinstance(calibration.get("record"), Mapping) else calibration
            if isinstance(record.get("parameters"), Mapping):
                flex_info = (record["parameters"].get("channels") or {}).get("flex") or {}
            elif isinstance(record.get("channels"), Mapping):
                flex_info = record["channels"].get("flex") or {}
            else:
                flex_info = {}
            ok = bool(flex_info.get("calibrated")) is True
            if record.get("status") not in (None, "valid"):
                ok = False
            polarity = flex_info.get("polarity")
        else:
            ok = False
        if not ok:
            return None, "flex_not_calibrated", "calibration_not_valid", notes
        if polarity not in (-1, 1):
            return None, "flex_polarity_unknown", "calibration_polarity_missing", notes
        notes["calibration_source"] = "a04_calibration"
        return polarity * values, None, "a04_calibration_polarity_corrected", notes

    if channel.get("calibrated") is True:
        polarity = channel.get("polarity", 1)
        if polarity not in (-1, 1):
            return None, "flex_polarity_unknown", "explicit_polarity_missing", notes
        notes["calibration_source"] = "caller_declared_calibrated"
        return int(polarity) * values, None, "caller_declared_polarity_corrected", notes

    return None, "flex_not_calibrated", "none", notes


def detect_flex_onset(
    channel: Mapping[str, Any],
    *,
    rep_start_ms: float,
    rest_lo_ms: float,
    search_start_ms: float,
    search_end_ms: float,
    config: AlignmentConfig,
) -> Detection:
    """Sustained-threshold onset on the backward-difference slope of calibrated FLEX."""

    values, reason, provenance, notes = flex_calibrated_values(channel)
    if values is None:
        return Detection(
            channel="flex",
            status="unavailable",
            reason=reason,
            observed_ms=None,
            method="flex_calibrated_slope_sustained_threshold",
            notes={"calibration_provenance": provenance, **notes},
        )

    times, dt = channel_times_ms(channel, values.shape[0], name="flex")
    if values.shape[0] < 2:
        return Detection(
            channel="flex",
            status="unavailable",
            reason="flex_too_few_samples",
            observed_ms=None,
            method="flex_calibrated_slope_sustained_threshold",
        )
    step_ms = np.diff(times)
    slope = np.diff(values) / (step_ms / 1000.0)
    slope_times = times[1:]
    rest_vals = slope[_rest_mask(slope_times, rest_lo_ms, rep_start_ms)]
    if rest_vals.size < 2:
        return Detection(
            channel="flex",
            status="unavailable",
            reason="insufficient_rest_context",
            observed_ms=None,
            method="flex_calibrated_slope_sustained_threshold",
            sampling_rate_hz=1000.0 / dt,
            sampling_interval_ms=dt,
            localisation_error_ms=dt,
            rest_sample_count=int(rest_vals.size),
        )
    median, sigma = _robust_baseline(rest_vals)
    threshold = max(
        float(config.flex_slope_threshold_adc_per_s),
        median + float(config.flex_baseline_k_sigma) * sigma,
    )
    sustain_samples = max(1, int(math.ceil(float(config.flex_sustain_ms) / dt)))
    found, run_end, longest = _locate_sustained(
        slope_times,
        slope,
        threshold,
        search_start_ms=search_start_ms,
        search_end_ms=search_end_ms,
        sustain_samples=sustain_samples,
    )
    n_considered = int(
        np.count_nonzero((slope_times >= search_start_ms) & (slope_times <= search_end_ms))
    )
    base = dict(
        channel="flex",
        method="flex_calibrated_slope_sustained_threshold",
        threshold=float(threshold),
        threshold_unit="ADC/s",
        baseline_value=median,
        baseline_sigma=sigma,
        rest_sample_count=int(rest_vals.size),
        rest_window_ms=(float(rest_lo_ms), float(rep_start_ms)),
        warmup_ms=dt,
        sustain_ms=float(config.flex_sustain_ms),
        sustain_samples=sustain_samples,
        n_samples_considered=n_considered,
        sampling_rate_hz=1000.0 / dt,
        sampling_interval_ms=dt,
        localisation_error_ms=dt,
        notes={
            "statistic": "backward difference (y_t - y_{t-1}) / dt on polarity-corrected FLEX",
            "calibration_provenance": provenance,
            "longest_run": int(longest),
            **notes,
        },
    )
    if found is None:
        return Detection(status="unavailable", reason="no_sustained_exceedance_in_search_window",
                         observed_ms=None, crossing_index=None, n_consecutive_above=None, **base)
    return Detection(
        status="available",
        reason=None,
        observed_ms=float(slope_times[found]),
        crossing_index=int(found),
        n_consecutive_above=int(sustain_samples),
        **base,
    )


__all__ = [
    "channel_times_ms",
    "detect_emg_onset",
    "detect_flex_onset",
    "detect_imu_onset",
    "flex_calibrated_values",
]
