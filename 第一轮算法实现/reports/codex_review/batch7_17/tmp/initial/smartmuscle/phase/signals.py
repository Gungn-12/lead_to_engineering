"""Signal adapters and the exact historical phase grid for A11."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from .config import PhaseConfig, config_from_mapping
from .errors import PhaseInputError
from .types import GridDiagnostics


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_integer_ms(value: Any, name: str) -> int:
    if isinstance(value, bool) or value is None:
        raise PhaseInputError("invalid_rep_interval", f"{name} must be an integral millisecond value")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_rep_interval", f"{name} must be numeric") from exc
    if not math.isfinite(number) or not number.is_integer():
        raise PhaseInputError("rep_interval_not_integer_ms", f"{name} must be an integral millisecond value")
    return int(number)


def rep_interval(rep: Any) -> tuple[int, int]:
    """Read only the A09-owned activity interval, never plan labels."""

    status = _get(rep, "status")
    if isinstance(status, str) and status in {"superseded", "retracted"}:
        raise PhaseInputError(
            "inactive_rep_event",
            f"rep event status {status!r} is not an active A09 leaf",
        )
    a = _as_integer_ms(_get(rep, "start_ms"), "start_ms")
    b = _as_integer_ms(_get(rep, "end_ms"), "end_ms")
    if a < 0 or b <= a:
        raise PhaseInputError("invalid_rep_interval", f"need finite 0 <= start_ms < end_ms, got [{a}, {b})")
    return a, b


def rep_identity(rep: Any) -> dict[str, Any]:
    rid = _get(rep, "id", _get(rep, "rep_id"))
    session = _get(rep, "session_id")
    set_id = _get(rep, "set_id")
    rev = _get(rep, "revision")
    if rev is not None and not isinstance(rev, bool):
        try:
            rev_int = int(rev)
        except (TypeError, ValueError):
            rev_int = None
    else:
        rev_int = None
    return {
        "rep_id": str(rid) if rid not in (None, "") else None,
        "session_id": str(session) if session not in (None, "") else None,
        "set_id": str(set_id) if set_id not in (None, "") else None,
        "revision": rev_int,
    }


def _extract_times(container: Any, top: Any, key: str) -> Any:
    if isinstance(container, Mapping):
        times = container.get("t_ms", container.get("times_ms"))
        if times is not None:
            return times
    elif container is not None:
        times = getattr(container, "t_ms", getattr(container, "times_ms", None))
        if times is not None:
            return times
    return _get(top, f"{key}_t_ms")


def _extract_values(container: Any) -> Any:
    if isinstance(container, Mapping):
        for key in ("values", "samples", "data"):
            if key in container:
                return container[key]
        return None
    if hasattr(container, "values") and not isinstance(container, np.ndarray):
        values = container.values
        # ndarray.flatiter/array views also have .values only in unusual wrappers;
        # a plain object exposing .values is the supported lightweight wrapper.
        return values
    if hasattr(container, "samples"):
        return container.samples
    return container


def _extract_valid(container: Any, top: Any, key: str) -> Any:
    if isinstance(container, Mapping):
        for option in ("valid", "valid_mask", "is_valid", "mask"):
            if option in container:
                return container[option]
    elif container is not None:
        for option in ("valid", "valid_mask", "is_valid"):
            if hasattr(container, option):
                return getattr(container, option)
    return _get(top, f"{key}_valid")


def _array(value: Any, key: str, *, numeric_code: str = "signal_not_numeric") -> np.ndarray:
    try:
        arr = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError(numeric_code, f"{key} must be numeric") from exc
    if arr.size == 0:
        raise PhaseInputError(f"empty_{key}_signal", f"{key} signal is empty")
    if not np.isfinite(arr).all():
        raise PhaseInputError("signal_not_finite", f"{key} contains NaN or infinity")
    return arr


def _check_times(times: Any, length: int, step_ms: float, key: str) -> None:
    if times is None:
        return
    try:
        t = np.asarray(times, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_signal_time", f"{key}.t_ms must be numeric") from exc
    if t.ndim != 1 or len(t) != length:
        raise PhaseInputError("signal_time_length_mismatch", f"{key}.t_ms length must equal values length")
    if not np.isfinite(t).all():
        raise PhaseInputError("invalid_signal_time", f"{key}.t_ms contains NaN or infinity")
    expected = np.arange(length, dtype=np.float64) * step_ms
    if not np.allclose(t, expected, rtol=0.0, atol=1e-6):
        raise PhaseInputError(
            "non_native_time_grid",
            f"{key} must be the zero-origin {step_ms:g} ms native grid",
        )


def _valid_mask(value: Any, length: int, key: str) -> np.ndarray:
    if value is None:
        return np.ones(length, dtype=bool)
    try:
        mask = np.asarray(value, dtype=bool)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_signal_mask", f"{key} validity mask must be boolean-like") from exc
    if mask.ndim != 1 or len(mask) != length:
        raise PhaseInputError("signal_mask_length_mismatch", f"{key} validity mask length must equal values length")
    return mask


@dataclass(frozen=True)
class PhaseGrid:
    """Internal/public diagnostic grid: native session ms and strict phase.

    Arrays are not part of ``to_dict``; use :attr:`diagnostics` for JSON output.
    """

    t_ms: np.ndarray
    phase: np.ndarray
    gyro_rad_s: np.ndarray | None
    flex_interpolated: np.ndarray | None
    diagnostics: GridDiagnostics
    config: PhaseConfig

    def to_dict(self) -> dict[str, Any]:
        return self.diagnostics.to_dict()


def _read_imu(signals: Any) -> tuple[np.ndarray | None, Any, Any, str | None]:
    if signals is None:
        return None, None, None, "imu_unavailable"
    value = _get(signals, "imu")
    source_key = "imu"
    times = _extract_times(value, signals, "imu")
    valid = _extract_valid(value, signals, "imu")
    if value is None:
        value = _get(signals, "gyro")
        source_key = "gyro"
        times = _extract_times(value, signals, "gyro")
        if times is None:
            times = _get(signals, "gyro_t_ms")
        valid = _extract_valid(value, signals, "gyro")
    if value is None:
        return None, None, None, "imu_unavailable"
    if _get(signals, "imu_available", True) is False and _get(signals, "gyro") is None:
        return None, None, None, "imu_marked_unavailable"
    # An embedded gyro field is accepted without requiring accel/mag axes.
    embedded = _get(value, "gyro")
    if embedded is not None:
        arr = _array(embedded, "imu.gyro")
        if arr.ndim != 2 or arr.shape[1] != 3:
            raise PhaseInputError("invalid_gyro_shape", f"imu.gyro must be (N,3), got {arr.shape}")
    else:
        raw = _extract_values(value)
        if raw is None:
            raise PhaseInputError("signal_mapping_missing_values", "imu mapping needs values/samples/data or gyro")
        arr = _array(raw, source_key)
        if arr.ndim != 2:
            raise PhaseInputError("invalid_imu_shape", f"IMU array must be two-dimensional, got {arr.shape}")
        if source_key == "gyro":
            if arr.shape[1] != 3:
                raise PhaseInputError("invalid_gyro_shape", f"gyro must be (N,3), got {arr.shape}")
        else:
            if arr.shape[1] not in (6, 9):
                raise PhaseInputError("invalid_imu_shape", f"IMU array must be (N,6) or (N,9), got {arr.shape}")
            # Native A10 convention: ax,ay,az,gx,gy,gz[,mx,my,mz].
            arr = arr[:, 3:6]
    _check_times(times, len(arr), 10.0, source_key)
    return arr, times, _valid_mask(valid, len(arr), source_key), None


def _read_flex(signals: Any) -> tuple[np.ndarray | None, Any, Any, str | None]:
    if signals is None:
        return None, None, None, "flex_unavailable"
    if _get(signals, "flex_available", True) is False:
        return None, None, None, "flex_marked_unavailable"
    calibrated_present = (
        "flex_calibrated" in signals
        if isinstance(signals, Mapping)
        else hasattr(signals, "flex_calibrated")
    )
    if calibrated_present and not _get(signals, "flex_calibrated"):
        return None, None, None, "flex_uncalibrated"
    polarity = _get(signals, "flex_polarity")
    if polarity is not None and (isinstance(polarity, bool) is False) and float(polarity) == 0.0:
        return None, None, None, "flex_polarity_invalid"
    value = _get(signals, "flex")
    if value is None:
        return None, None, None, "flex_unavailable"
    raw = _extract_values(value)
    if raw is None:
        raise PhaseInputError("signal_mapping_missing_values", "flex mapping needs values/samples/data")
    arr = _array(raw, "flex")
    if arr.ndim == 2 and arr.shape[1] == 1:
        arr = arr[:, 0]
    if arr.ndim != 1:
        raise PhaseInputError("invalid_flex_shape", f"FLEX must be one-dimensional, got {arr.shape}")
    times = _extract_times(value, signals, "flex")
    _check_times(times, len(arr), 20.0, "flex")
    valid = _valid_mask(_extract_valid(value, signals, "flex"), len(arr), "flex")
    return arr, times, valid, None


def build_grid(rep: Any, signals: Any, *, config: PhaseConfig | Mapping[str, Any] | None = None) -> PhaseGrid:
    """Build exactly ``t=arange(ceil(a/10), ceil(b/10))*10`` and strict phase.

    The denominator is always ``b-a``; never the first-to-last sample span.
    FLEX anchors are ``arange(a//20, b//20+1)*20`` and the historical
    ``np.interp`` rule right-clamps above the last available anchor.  A missing
    terminal FLEX anchor is reported incomplete rather than padded.
    """

    cfg = config_from_mapping(config) if not isinstance(config, PhaseConfig) else config
    a, b = rep_interval(rep)
    start_index = (a + 9) // 10
    stop_index = (b + 9) // 10
    t = np.arange(start_index, stop_index, dtype=np.int64) * 10
    denominator = float(b - a)
    phase = (t.astype(np.float64) - float(a)) / denominator
    sample_count = len(t)
    first_t = float(t[0]) if sample_count else None
    last_t = float(t[-1]) if sample_count else None
    first_phase = float(phase[0]) if sample_count else None
    last_phase = float(phase[-1]) if sample_count else None

    gyro_full, _, imu_valid, imu_missing_reason = _read_imu(signals)
    gyro: np.ndarray | None = None
    imu_status = "available"
    imu_reason: str | None = None
    imu_first_index: int | None = None
    imu_last_index: int | None = None
    imu_count = 0
    if gyro_full is None:
        imu_status = "unavailable"
        imu_reason = imu_missing_reason or "imu_unavailable"
    elif sample_count == 0:
        imu_status = "incomplete"
        imu_reason = "empty_phase_grid"
    else:
        wanted_last = int(t[-1] // 10)
        if len(gyro_full) <= wanted_last:
            imu_status = "incomplete"
            imu_reason = "imu_samples_missing"
        elif not bool(imu_valid[start_index : stop_index].all()):
            imu_status = "incomplete"
            imu_reason = "imu_gap_in_required_window"
        elif len(t) < cfg.smoothing_window_samples:
            imu_status = "incomplete"
            imu_reason = "too_few_imu_samples_for_smoothing"
        else:
            gyro = gyro_full[start_index:stop_index, :]
            imu_first_index = start_index
            imu_last_index = stop_index - 1
            imu_count = len(gyro)

    flex_full, _, flex_valid, flex_missing_reason = _read_flex(signals)
    flex_interp: np.ndarray | None = None
    flex_status = "available"
    flex_reason: str | None = None
    first_anchor = a // 20
    last_anchor = b // 20
    flex_anchor_first: float | None = None
    flex_anchor_last: float | None = None
    flex_anchor_count = 0
    flex_last_source_index: int | None = None
    flex_right_clamped_count = 0
    flex_interrupts = 0
    if flex_full is None:
        flex_status = "unavailable"
        flex_reason = flex_missing_reason or "flex_unavailable"
    elif sample_count == 0:
        flex_status = "incomplete"
        flex_reason = "empty_phase_grid"
    elif len(flex_full) <= last_anchor:
        flex_status = "incomplete"
        flex_reason = "flex_samples_missing"
    elif not bool(flex_valid[first_anchor : last_anchor + 1].all()):
        flex_status = "incomplete"
        flex_reason = "flex_gap_in_required_anchors"
    else:
        anchors = np.arange(first_anchor, last_anchor + 1, dtype=np.int64) * 20
        values = flex_full[first_anchor : last_anchor + 1]
        flex_interp = np.interp(t.astype(np.float64), anchors.astype(np.float64), values)
        flex_anchor_first = float(anchors[0])
        flex_anchor_last = float(anchors[-1])
        flex_anchor_count = len(anchors)
        flex_last_source_index = int(last_anchor)
        flex_right_clamped_count = int(np.sum(t > anchors[-1]))
        flex_interrupts = int(np.sum(~flex_valid))

    diagnostics = GridDiagnostics(
        rep_start_ms=a,
        rep_end_ms=b,
        denominator_ms=denominator,
        sample_count=sample_count,
        first_t_ms=first_t,
        last_t_ms=last_t,
        first_phase=first_phase,
        last_phase=last_phase,
        imu_first_index=imu_first_index,
        imu_last_index=imu_last_index,
        imu_sample_count=imu_count,
        imu_status=imu_status,
        imu_reason=imu_reason,
        flex_anchor_first_ms=flex_anchor_first,
        flex_anchor_last_ms=flex_anchor_last,
        flex_anchor_count=flex_anchor_count,
        flex_last_source_index=flex_last_source_index,
        flex_status=flex_status,
        flex_reason=flex_reason,
        flex_right_clamped_count=flex_right_clamped_count,
        flex_interrupts=flex_interrupts,
        smoothing_window_samples=cfg.smoothing_window_samples,
        normalization_floor=cfg.normalization_floor,
    )
    return PhaseGrid(
        t_ms=t,
        phase=phase,
        gyro_rad_s=gyro,
        flex_interpolated=flex_interp,
        diagnostics=diagnostics,
        config=cfg,
    )


__all__ = ["PhaseGrid", "build_grid", "rep_identity", "rep_interval"]
