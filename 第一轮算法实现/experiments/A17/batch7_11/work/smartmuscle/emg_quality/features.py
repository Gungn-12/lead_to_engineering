"""Exact given-segment baseline features (historical reproduction semantics).

The numerical order is the historical quality row's first 9 columns, so the
2/6/9-dimensional models are simply its first 2/6/9 columns.  No future or
whole-session peak is used by the T1 module; this module is offline only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import math
import warnings

import numpy as np

from .constants import (
    BASELINE_PARAMS,
    FEATURE_NAMES_9,
    FEATURE_SET_SLICES,
    FEATURE_UNITS_9,
    FEATURE_VERSION,
)
from .types import RawRecording, RepWindow, TimeWindow, json_number


def _reason_for_missing(name: str) -> str:
    """Translate a missing feature column into a stable, human-readable reason."""

    return {
        "peak_abs": "emg_peak_unavailable",
        "rms": "emg_rms_unavailable",
        "crest_factor": "crest_factor_unavailable",
        "low_ratio_max": "low_ratio_unavailable",
        "low_ratio_median": "low_ratio_unavailable",
        "low_ratio_max_minus_median": "low_ratio_unavailable",
        "accel_vector_diff_norm_max": "accel_feature_unavailable",
        "flex_abs_step_diff_max": "flex_feature_unavailable",
        "flex_abs_span": "flex_feature_unavailable",
    }[name]


@dataclass(frozen=True)
class FeatureVector:
    """Nine nullable features plus explicit boundary/window diagnostics.

    ``values`` always has 9 slots in ``FEATURE_NAMES_9`` order.  None means
    unavailable, never zero.  ``status="partial"`` means some amplitude-only
    columns survive but a requested larger prefix/model must reject them.
    """

    feature_version: str
    values: tuple[float | None, ...]
    status: str
    reason: str | None
    missing: tuple[str, ...]
    missing_reasons: tuple[tuple[str, str], ...]
    n_samples: int
    n_windows: int
    start_ms: float
    end_ms: float
    peak_window_index: int | None = None
    peak_window_start_ms: float | None = None
    peak_window_end_ms: float | None = None
    peak_center_ms: float | None = None
    accel_window: TimeWindow | None = None
    flex_window: TimeWindow | None = None
    accel_rows: int = 0
    flex_rows: int = 0

    def selected(self, feature_set: int) -> tuple[float, ...] | None:
        """Return the exact first-N numeric tuple, or None if any is missing."""

        if feature_set not in FEATURE_SET_SLICES:
            raise ValueError(f"unsupported feature_set {feature_set!r}")
        n = feature_set
        vals = self.values[:n]
        if len(vals) != n or any(v is None for v in vals):
            return None
        return tuple(float(v) for v in vals)

    def missing_reason(self, feature_set: int) -> str:
        for name in FEATURE_NAMES_9[:feature_set]:
            if name in self.missing:
                for missing_name, reason in self.missing_reasons:
                    if missing_name == name:
                        return reason
                return _reason_for_missing(name)
        return self.reason or "requested_features_unavailable"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_version": self.feature_version,
            "status": self.status,
            "reason": self.reason,
            "values": {
                name: None if value is None else float(value)
                for name, value in zip(FEATURE_NAMES_9, self.values)
            },
            "missing": list(self.missing),
            "missing_reasons": {name: reason for name, reason in self.missing_reasons},
            "n_samples": self.n_samples,
            "n_windows": self.n_windows,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "peak_window_index": self.peak_window_index,
            "peak_window": (
                None
                if self.peak_window_start_ms is None or self.peak_window_end_ms is None
                else {"start_ms": self.peak_window_start_ms, "end_ms": self.peak_window_end_ms}
            ),
            "peak_center_ms": self.peak_center_ms,
            "accel_window": None if self.accel_window is None else self.accel_window.to_dict(),
            "flex_window": None if self.flex_window is None else self.flex_window.to_dict(),
            "accel_rows": self.accel_rows,
            "flex_rows": self.flex_rows,
        }


def _empty_vector(
    *,
    reason: str,
    n_samples: int,
    n_windows: int,
    start_ms: float,
    end_ms: float,
    detail_reason: str | None = None,
    values: Sequence[float | None] | None = None,
) -> FeatureVector:
    if values is None:
        values = (None,) * 9
    else:
        values = tuple(None if v is None else json_number(v) for v in values)
    missing = tuple(name for name, value in zip(FEATURE_NAMES_9, values) if value is None)
    missing_reasons = tuple(
        (name, detail_reason or _reason_for_missing(name)) for name in missing
    )
    if not missing:
        status = "available"
    elif len(missing) < 9:
        status = "partial"
    else:
        status = "unavailable"
    return FeatureVector(
        feature_version=FEATURE_VERSION,
        values=values,
        status=status,
        reason=reason,
        missing=missing,
        missing_reasons=missing_reasons,
        n_samples=n_samples,
        n_windows=n_windows,
        start_ms=float(start_ms),
        end_ms=float(end_ms),
    )


def _finite_value(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _overlaps_any_gap(gaps: Sequence[TimeWindow], window: TimeWindow) -> bool:
    return any(window.start_ms < gap.end_ms and gap.start_ms < window.end_ms for gap in gaps)


def _ceil_grid_index(origin_ms: float, target_ms: float, period_ms: float) -> int:
    # session timestamps are ms and the source grids are exactly 2/10/20 ms.
    # The tiny tolerance keeps integer-ms boundaries exact despite float roundoff.
    return int(math.ceil((target_ms - origin_ms) / period_ms - 1e-9))


def _floor_grid_index(origin_ms: float, target_ms: float, period_ms: float) -> int:
    # The historical cross-modal slicing uses Python // (floor), not ceil.
    # This is observably different when the peak centre is not divisible by 10
    # or 20 ms; keeping it is required for exact reproduction.
    return int(math.floor((target_ms - origin_ms) / period_ms + 1e-9))


def slice_emg_segment(raw: RawRecording, rep: RepWindow) -> tuple[np.ndarray, int, int]:
    """Return the historical raw EMG slice as a float array.

    ``e[(a+1)//2:(b+1)//2]`` for zero-origin integer ms is exactly the
    half-open session interval [a,b) sampled every 2 ms.  Returned indexes are
    relative to ``raw.emg_uv`` (not absolute session indexes).  Python
    negative-index wrapping is never used.
    """

    arr = np.asarray(raw.emg_uv, dtype=float)
    if arr.ndim != 1:
        raise ValueError("raw.emg_uv must be a one-dimensional sequence")
    i0 = _ceil_grid_index(float(raw.emg_start_ms), float(rep.start_ms), 2.0)
    i1 = _ceil_grid_index(float(raw.emg_start_ms), float(rep.end_ms), 2.0)
    i0_clamped = max(0, i0)
    i1_clamped = min(len(arr), max(0, i1))
    return arr[i0_clamped:i1_clamped], i0, i1


def _extract_accel(
    raw: RawRecording,
    centre_ms: float,
    gaps: Sequence[TimeWindow],
) -> tuple[tuple[float, float, float], TimeWindow | None, int, str | None]:
    """Take exactly accel[(t-100)//10:(t+100)//10, :3] after safe checks."""

    window = TimeWindow(centre_ms - 100.0, centre_ms + 100.0)
    if raw.accel_m_s2 is None:
        return (None, None, 0, "accel_stream_absent")  # type: ignore[return-value]
    arr = np.asarray(raw.accel_m_s2, dtype=float)
    if arr.ndim != 2 or arr.shape[1] < 3 or arr.shape[0] == 0:
        return (None, window, 0, "invalid_accel_shape")
    if raw.accel_saturated:
        return (None, window, 0, "accel_saturated")
    if not np.isfinite(arr).all():
        return (None, window, 0, "non_finite_accel")
    if _overlaps_any_gap(gaps, window):
        return (None, window, 0, "accel_gap_in_window")
    raw_i0 = _floor_grid_index(float(raw.accel_start_ms), window.start_ms, 10.0)
    raw_i1 = _floor_grid_index(float(raw.accel_start_ms), window.end_ms, 10.0)
    # Clip to the valid nonnegative range, then require the full 20-row window.
    i0 = max(0, raw_i0)
    i1 = min(len(arr), max(0, raw_i1))
    if raw_i0 < 0:
        return (None, window, max(0, i1 - i0), "negative_index_refused")
    if i1 - i0 != 20:
        return (None, window, max(0, i1 - i0), "incomplete_accel_window")
    vals = arr[i0:i1, :3]
    if not np.isfinite(vals).all():
        return (None, window, 0, "non_finite_accel")
    with np.errstate(over="ignore", invalid="ignore"):
        diffs = np.diff(vals, axis=0)
        norms = np.sqrt((diffs * diffs).sum(axis=1))
    max_norm = float(np.max(norms))
    if not math.isfinite(max_norm):
        return (None, window, 0, "non_finite_accel_feature")
    return (max_norm, window, 20, None)  # type: ignore[return-value]


def _extract_flex(
    raw: RawRecording,
    centre_ms: float,
    gaps: Sequence[TimeWindow],
) -> tuple[dict[str, float | None], TimeWindow | None, int, str | None]:
    """Take exactly flex[(t-100)//20:(t+100)//20] (10 values, right exclusive)."""

    window = TimeWindow(centre_ms - 100.0, centre_ms + 100.0)
    absent = ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "flex_stream_absent")
    if raw.flex_adc is None:
        return absent
    arr = np.asarray(raw.flex_adc, dtype=float)
    if arr.ndim != 1 or arr.size == 0:
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "invalid_flex_shape")
    if raw.flex_saturated:
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "flex_saturated")
    if not np.isfinite(arr).all():
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "non_finite_flex")
    if _overlaps_any_gap(gaps, window):
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "flex_gap_in_window")
    raw_i0 = _floor_grid_index(float(raw.flex_start_ms), window.start_ms, 20.0)
    raw_i1 = _floor_grid_index(float(raw.flex_start_ms), window.end_ms, 20.0)
    i0 = max(0, raw_i0)
    i1 = min(len(arr), max(0, raw_i1))
    if raw_i0 < 0:
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, max(0, i1 - i0), "negative_index_refused")
    if i1 - i0 != 10:
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, max(0, i1 - i0), "incomplete_flex_window")
    vals = arr[i0:i1]
    if not np.isfinite(vals).all():
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "non_finite_flex")
    step = float(np.max(np.abs(np.diff(vals))))
    span = float(abs(vals[-1] - vals[0]))
    if not (math.isfinite(step) and math.isfinite(span)):
        return ({"flex_abs_step_diff_max": None, "flex_abs_span": None}, window, 0, "non_finite_flex_feature")
    return ({"flex_abs_step_diff_max": step, "flex_abs_span": span}, window, 10, None)


def extract_given_segment_features(
    raw: RawRecording,
    rep: RepWindow,
    *,
    power_floor: float = float(BASELINE_PARAMS["low_power_floor"]),
) -> FeatureVector:
    """Compute the exact historical 9-column given-segment feature row.

    Missing optional modalities, invalid lengths, gaps, saturation, non-finite
    values and low-power windows are represented as None plus a reason.  No
    array is mutated and no outside state is read.
    """

    start_ms = float(rep.start_ms)
    end_ms = float(rep.end_ms)
    arr = np.asarray(raw.emg_uv, dtype=float)
    if arr.ndim != 1:
        return _empty_vector(reason="emg_not_one_dimensional", n_samples=0, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    try:
        x_raw, raw_i0, raw_i1 = slice_emg_segment(raw, rep)
    except ValueError:
        return _empty_vector(reason="invalid_emg_input", n_samples=0, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    n = int(x_raw.size)
    # Explicit, non-wrapping boundaries.  Clipping may shorten the observed
    # slice; the expected-count check below then rejects instead of patching.
    if raw_i0 < 0:
        return _empty_vector(reason="negative_index_refused", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    expected_samples = _ceil_grid_index(float(raw.emg_start_ms), end_ms, 2.0) - _ceil_grid_index(float(raw.emg_start_ms), start_ms, 2.0)
    if raw_i1 > len(arr) or n != expected_samples:
        return _empty_vector(reason="incomplete_emg_segment", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    if raw.emg_saturated:
        return _empty_vector(reason="emg_saturated", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    if not np.isfinite(x_raw).all():
        return _empty_vector(reason="non_finite_emg", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    if n < int(BASELINE_PARAMS["window_samples"]):
        return _empty_vector(reason="window_too_short", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)
    if _overlaps_any_gap(tuple(raw.gaps), TimeWindow(start_ms, end_ms)):
        return _empty_vector(reason="emg_gap_in_rep", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)

    x = x_raw - x_raw.mean()
    rms = float(np.sqrt(np.mean(x * x)))
    if not math.isfinite(rms) or rms <= 0.0:
        return _empty_vector(reason="zero_rms", n_samples=n, n_windows=0, start_ms=start_ms, end_ms=end_ms)

    window_samples = int(BASELINE_PARAMS["window_samples"])
    window_step = int(BASELINE_PARAMS["window_step_samples"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        windows = np.lib.stride_tricks.sliding_window_view(x, window_samples)[::window_step]
        window_rms = np.sqrt(np.mean(windows * windows, axis=1))
        max_window_rms = float(np.max(window_rms))
        crest = max_window_rms / rms
        taper = np.hanning(window_samples)
        spectrum = np.fft.rfft(windows * taper, axis=1)
        power = (np.abs(spectrum) ** 2).astype(float)
        numerators = power[:, 1:4].sum(axis=1)
        denominator_raw = power[:, 1:43].sum(axis=1)
    n_windows = int(windows.shape[0])
    if not (math.isfinite(crest) and math.isfinite(max_window_rms)):
        return _empty_vector(reason="non_finite_crest_factor", n_samples=n, n_windows=n_windows, start_ms=start_ms, end_ms=end_ms)

    values: list[float | None] = [float(np.max(np.abs(x))), rms, float(crest), None, None, None, None, None, None]
    missing_reasons: dict[str, str] = {}

    low_power = (not np.isfinite(denominator_raw).all()) or bool(
        np.any(denominator_raw <= float(power_floor))
    )
    if low_power:
        for name in FEATURE_NAMES_9[3:6]:
            missing_reasons[name] = "low_power_window"
        # Peak window cannot be selected without valid low ratios, therefore
        # the cross-modal window tied to that peak is unavailable as well.
        for name in FEATURE_NAMES_9[6:]:
            missing_reasons[name] = "peak_window_unavailable_low_power"
    else:
        low = numerators / (denominator_raw + float(BASELINE_PARAMS["epsilon"]))
        if not np.isfinite(low).all():
            for name in FEATURE_NAMES_9[3:6]:
                missing_reasons[name] = "non_finite_low_ratio"
            for name in FEATURE_NAMES_9[6:]:
                missing_reasons[name] = "peak_window_unavailable_non_finite_low_ratio"
        else:
            peak_i = int(np.argmax(low))  # numpy argmax returns the first maximum
            low_max = float(low[peak_i])
            low_median = float(np.median(low))
            values[3] = low_max
            values[4] = low_median
            values[5] = low_max - low_median
            peak_center = start_ms + 20.0 * peak_i + 100.0
            peak_start = start_ms + 20.0 * peak_i
            peak_end = peak_start + 200.0

            accel_value, accel_window, accel_rows, accel_reason = _extract_accel(raw, peak_center, tuple(raw.gaps))
            flex_values, flex_window, flex_rows, flex_reason = _extract_flex(raw, peak_center, tuple(raw.gaps))
            values[6] = accel_value
            values[7] = flex_values["flex_abs_step_diff_max"]
            values[8] = flex_values["flex_abs_span"]
            if accel_value is None and accel_reason:
                missing_reasons["accel_vector_diff_norm_max"] = accel_reason
            if flex_values["flex_abs_step_diff_max"] is None and flex_reason:
                missing_reasons["flex_abs_step_diff_max"] = flex_reason
                missing_reasons["flex_abs_span"] = flex_reason

            result = _build_result(
                values=values,
                missing_reasons=missing_reasons,
                n_samples=n,
                n_windows=n_windows,
                start_ms=start_ms,
                end_ms=end_ms,
                peak_window_index=peak_i,
                peak_window_start_ms=peak_start,
                peak_window_end_ms=peak_end,
                peak_center_ms=peak_center,
                accel_window=accel_window,
                flex_window=flex_window,
                accel_rows=accel_rows,
                flex_rows=flex_rows,
            )
            return result

    return _build_result(
        values=values,
        missing_reasons=missing_reasons,
        n_samples=n,
        n_windows=n_windows,
        start_ms=start_ms,
        end_ms=end_ms,
    )


def _build_result(
    *,
    values: Sequence[float | None],
    missing_reasons: dict[str, str],
    n_samples: int,
    n_windows: int,
    start_ms: float,
    end_ms: float,
    peak_window_index: int | None = None,
    peak_window_start_ms: float | None = None,
    peak_window_end_ms: float | None = None,
    peak_center_ms: float | None = None,
    accel_window: TimeWindow | None = None,
    flex_window: TimeWindow | None = None,
    accel_rows: int = 0,
    flex_rows: int = 0,
) -> FeatureVector:
    vals = tuple(None if v is None else json_number(v) for v in values)
    missing = tuple(name for name, v in zip(FEATURE_NAMES_9, vals) if v is None)
    reason_pairs = tuple((name, missing_reasons.get(name, _reason_for_missing(name))) for name in missing)
    if not missing:
        status = "available"
        reason = None
    elif len(missing) < 9:
        status = "partial"
        reason = next((missing_reasons.get(name) for name in missing if missing_reasons.get(name)), None)
    else:
        status = "unavailable"
        reason = next((missing_reasons.get(name) for name in missing if missing_reasons.get(name)), "features_unavailable")
    return FeatureVector(
        feature_version=FEATURE_VERSION,
        values=vals,
        status=status,
        reason=reason,
        missing=missing,
        missing_reasons=reason_pairs,
        n_samples=n_samples,
        n_windows=n_windows,
        start_ms=float(start_ms),
        end_ms=float(end_ms),
        peak_window_index=peak_window_index,
        peak_window_start_ms=peak_window_start_ms,
        peak_window_end_ms=peak_window_end_ms,
        peak_center_ms=peak_center_ms,
        accel_window=accel_window,
        flex_window=flex_window,
        accel_rows=accel_rows,
        flex_rows=flex_rows,
    )


# Descriptive alias used in docs and tests; there is only one implementation.
extract_features = extract_given_segment_features

__all__ = [
    "FEATURE_NAMES_9",
    "FEATURE_UNITS_9",
    "FeatureVector",
    "extract_given_segment_features",
    "extract_features",
    "slice_emg_segment",
]
