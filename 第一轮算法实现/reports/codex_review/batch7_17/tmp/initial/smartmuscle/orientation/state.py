"""Stateful IMU ingestion: ``update_imu(sample, state, calibration) -> Orientation``.

State ownership
---------------
* ``OrientationState`` is owned by the caller (A00 pipeline / a session
  adapter).  A06 never uses module-level mutable state.
* State is keyed by ``(device_id, clock_segment_id)``: a new clock segment or
  another device starts with a fresh filter and warm-up.
* A session switch (``session_id`` change on the same key), a time gap
  (``dt > max_gap_ms`` or a sample-index jump), a bias-mode change and an
  explicit ``state.reset(...)`` all clear the filter epoch: the new sample is
  **pending / warm-up**, quality 0 — a previous confidence is never continued
  across missing data.

Bias coordination with A04
--------------------------
A04 ``calibration.parameters.channels.gyro.bias_rad_s`` is a *static rest*
bias.  If it is valid for the sample's device/time we subtract it once from
the gyro **before** the VQF backend and ask the backend to disable its own
bias estimator (``bias_source='a04_static'``).  When that is not possible the
A04 bias is **not** applied and VQF estimates the bias itself
(``bias_source='vqf_internal'``).  The two are never subtracted twice.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Mapping

from .config import ALGORITHM_VERSION, CONFIG_VERSION, resolve_config
from .errors import OrientationInputError, OrientationStateError
from .gravity import GravityReferenceTracker
from .quaternion import is_rotation_matrix
from .types import Orientation, OrientationTrajectory, QUATERNION_CONVENTION
from .vqf_adapter import create_official_vqf_backend

MAX_EVENTS = 5000


# --------------------------------------------------------------------------- #
# sample parsing
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ImuSample:
    device_id: str
    clock_segment_id: str
    t_ms: float
    gyro_rad_s: tuple[float, float, float]
    acc_m_s2: tuple[float, float, float]
    mag_uT: tuple[float, float, float] | None = None
    mag_valid: bool = False
    sample_index: int | None = None
    session_id: str | None = None
    source_ids: tuple[str, ...] = ()
    available_at_ms: float | None = None
    non_finite: bool = False


def _vec3(value: Any, field_name: str) -> tuple[float, float, float] | None:
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError as exc:
        raise OrientationInputError(f"sample.{field_name} must be a sequence of 3 numbers", code="malformed_sample") from exc
    if len(items) != 3:
        raise OrientationInputError(f"sample.{field_name} must have length 3", code="malformed_sample")
    out: list[float] = []
    for item in items:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            try:
                item = float(item)
            except (TypeError, ValueError) as exc:
                raise OrientationInputError(f"sample.{field_name} contains a non-number", code="malformed_sample") from exc
        out.append(float(item))
    return (out[0], out[1], out[2])


def parse_imu_sample(sample: Any) -> ImuSample:
    """Normalise a mapping / :class:`ImuSample` into an :class:`ImuSample`.

    Structural problems raise :class:`OrientationInputError` with code
    ``malformed_sample``.  Non-finite numbers are *not* a structural error:
    they are flagged ``non_finite=True`` and returned as an ``unavailable``
    snapshot by :func:`update_imu` (a data-quality issue must not crash a
    stream).
    """

    if isinstance(sample, ImuSample):
        return sample
    if not isinstance(sample, Mapping):
        raise OrientationInputError("sample must be a mapping or ImuSample", code="malformed_sample")
    device_id = sample.get("device_id")
    clock_segment_id = sample.get("clock_segment_id")
    if not isinstance(device_id, str) or not device_id:
        raise OrientationInputError("sample.device_id must be a non-empty string", code="malformed_sample")
    if not isinstance(clock_segment_id, str) or not clock_segment_id:
        raise OrientationInputError(
            "sample.clock_segment_id must be a non-empty string", code="malformed_sample"
        )
    t_raw = sample.get("t_ms")
    if isinstance(t_raw, bool) or not isinstance(t_raw, (int, float)) or not math.isfinite(float(t_raw)):
        raise OrientationInputError("sample.t_ms must be a finite session millisecond number", code="malformed_sample")
    gyro = _vec3(sample.get("gyro_rad_s", sample.get("gyro")), "gyro_rad_s")
    acc = _vec3(sample.get("acc_m_s2", sample.get("acc")), "acc_m_s2")
    if gyro is None or acc is None:
        raise OrientationInputError("sample needs gyro_rad_s and acc_m_s2 3-vectors", code="malformed_sample")
    mag_value = sample.get("mag_uT", sample.get("mag"))
    mag = _vec3(mag_value, "mag_uT") if mag_value is not None else None
    mag_valid_raw = sample.get("mag_valid")
    if mag_valid_raw is None:
        mag_valid = mag is not None
    elif isinstance(mag_valid_raw, bool):
        mag_valid = mag_valid_raw
    else:
        raise OrientationInputError("sample.mag_valid must be boolean", code="malformed_sample")
    if not mag_valid:
        mag = None
    idx = sample.get("sample_index", sample.get("seq"))
    if idx is not None:
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise OrientationInputError("sample.sample_index must be an integer", code="malformed_sample")
    session_id = sample.get("session_id")
    if session_id is not None and not isinstance(session_id, str):
        raise OrientationInputError("sample.session_id must be a string or null", code="malformed_sample")
    source_ids = sample.get("source_ids", ()) or ()
    if isinstance(source_ids, str):
        source_ids = (source_ids,)
    non_finite = not all(math.isfinite(x) for x in (*gyro, *acc))
    if mag is not None and not all(math.isfinite(x) for x in mag):
        non_finite = True
    return ImuSample(
        device_id=device_id,
        clock_segment_id=clock_segment_id,
        t_ms=float(t_raw),
        gyro_rad_s=gyro,
        acc_m_s2=acc,
        mag_uT=mag,
        mag_valid=mag_valid,
        sample_index=idx,
        session_id=session_id,
        source_ids=tuple(str(s) for s in source_ids),
        available_at_ms=None if sample.get("available_at_ms") is None else float(sample["available_at_ms"]),
        non_finite=non_finite,
    )


# --------------------------------------------------------------------------- #
# A04 calibration context
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class CalibrationContext:
    calibration_id: str | None = None
    device_id: str | None = None
    usable: bool = False
    gyro_bias_rad_s: tuple[float, float, float] | None = None
    mount_matrix: tuple[tuple[float, float, float], ...] | None = None
    valid_from_ms: float | None = None
    valid_to_ms: float | None = None
    reasons: tuple[str, ...] = ()
    source: str = "none"


def _calibration_fields(calibration: Any) -> Mapping[str, Any]:
    """Return the calibration *record* mapping from several accepted shapes."""

    if calibration is None:
        return {}
    if isinstance(calibration, Mapping):
        if calibration.get("record_type") == "calibration":
            return calibration
        if isinstance(calibration.get("record"), Mapping):
            return calibration["record"]
        return calibration
    record = getattr(calibration, "record", None)
    if isinstance(record, Mapping):
        return record
    raise OrientationInputError(
        "calibration must be an A04 Calibration, a calibration record mapping or None",
        code="malformed_calibration",
    )


def calibration_context(calibration: Any, *, t_ms: float, device_id: str | None = None) -> CalibrationContext:
    """Extract the gyro-bias and mount parts of an A04 calibration for time ``t_ms``.

    Accepts an A04 ``Calibration`` object, a contract ``calibration`` record
    mapping, a simplified mapping ``{"gyro_bias_rad_s": [...],
    "mount_matrix": [[...]]}`` or ``None``.  Returns invalid/expired
    calibrations as *no context* with a reason instead of raising.
    """

    if calibration is None:
        return CalibrationContext(reasons=("calibration_missing",), source="none")
    rec = _calibration_fields(calibration)
    reasons: list[str] = []
    cal_id = rec.get("id")
    cal_device = rec.get("device_id")
    if rec.get("record_type") == "calibration":
        if rec.get("status") != "valid":
            reasons.append("calibration_not_valid")
        vf = rec.get("valid_from_ms")
        vt = rec.get("valid_to_ms")
        try:
            vf = None if vf is None else float(vf)
            vt = None if vt is None else float(vt)
        except (TypeError, ValueError):
            reasons.append("calibration_time_invalid")
            vf = vt = None
        if vf is not None and t_ms < vf:
            reasons.append("calibration_not_yet_valid")
        if vt is not None and t_ms >= vt:
            reasons.append("calibration_expired")
        if cal_device is not None and device_id is not None and cal_device != device_id:
            reasons.append("calibration_device_mismatch")
        params = rec.get("parameters") or {}
        channels = params.get("channels") or {}
        gyro_channel = channels.get("gyro") or {}
        mount = channels.get("mount") or {}
        bias_raw = gyro_channel.get("bias_rad_s") if gyro_channel.get("calibrated") else None
        rotation = mount.get("rotation") or {}
        matrix_raw = rotation.get("matrix") if rotation.get("calibrated") else None
        if matrix_raw is not None:
            if rotation.get("direction") not in (None, "device_to_body"):
                reasons.append("mount_direction_unsupported")
                matrix_raw = None
            if mount.get("calibrated") is False:
                reasons.append("mount_not_calibrated")
                matrix_raw = None
        source = "a04_calibration_record"
    else:
        # simplified mapping: no record envelope
        vf = rec.get("valid_from_ms")
        vt = rec.get("valid_to_ms")
        if vf is not None and t_ms < float(vf):
            reasons.append("calibration_not_yet_valid")
        if vt is not None and t_ms >= float(vt):
            reasons.append("calibration_expired")
        bias_raw = rec.get("gyro_bias_rad_s")
        matrix_raw = rec.get("mount_matrix")
        source = "simplified_calibration_mapping"

    bias: tuple[float, float, float] | None = None
    if bias_raw is not None:
        try:
            b = tuple(float(x) for x in bias_raw)
            if len(b) == 3 and all(math.isfinite(x) for x in b):
                bias = (b[0], b[1], b[2])
            else:
                reasons.append("gyro_bias_malformed")
        except (TypeError, ValueError):
            reasons.append("gyro_bias_malformed")

    matrix: tuple[tuple[float, float, float], ...] | None = None
    if matrix_raw is not None:
        ok, why = is_rotation_matrix(matrix_raw)
        if ok:
            matrix = tuple(tuple(float(x) for x in row) for row in matrix_raw)  # type: ignore[assignment]
        else:
            reasons.append(why or "mount_matrix_invalid")
    elif not reasons:
        reasons.append("mount_reference_unavailable")

    usable = not any(
        r
        in (
            "calibration_not_valid",
            "calibration_not_yet_valid",
            "calibration_expired",
            "calibration_device_mismatch",
            "calibration_time_invalid",
        )
        for r in reasons
    )
    if not usable:
        return CalibrationContext(
            calibration_id=None if cal_id is None else str(cal_id),
            device_id=None if cal_device is None else str(cal_device),
            usable=False,
            gyro_bias_rad_s=None,
            mount_matrix=None,
            valid_from_ms=vf if isinstance(vf, float) else None,
            valid_to_ms=vt if isinstance(vt, float) else None,
            reasons=tuple(dict.fromkeys(reasons)),
            source=source,
        )
    return CalibrationContext(
        calibration_id=None if cal_id is None else str(cal_id),
        device_id=None if cal_device is None else str(cal_device),
        usable=True,
        gyro_bias_rad_s=bias,
        mount_matrix=matrix,
        valid_from_ms=vf if isinstance(vf, float) else None,
        valid_to_ms=vt if isinstance(vt, float) else None,
        reasons=tuple(dict.fromkeys(reasons)),
        source=source,
    )


# --------------------------------------------------------------------------- #
# internal segment state
# --------------------------------------------------------------------------- #
@dataclass
class _Segment:
    device_id: str
    clock_segment_id: str
    session_id: str | None = None
    backend: Any | None = None
    backend_available: bool = False
    backend_name: str | None = None
    backend_version: str | None = None
    backend_reason: str | None = None
    bias_estimation_controllable: bool = False
    backend_notes: tuple[str, ...] = ()
    backend_selection_done: bool = False
    bias_request_a04: bool | None = None
    bias_source: str = "none"
    a04_bias: tuple[float, float, float] | None = None

    last_t_ms: float | None = None
    last_index: int | None = None
    warmup_start_t_ms: float | None = None
    warmup_count: int = 0
    total_samples: int = 0
    invalid_samples: int = 0
    dropped_samples: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    rejected_mag_samples: int = 0
    last_orientation: Orientation | None = None
    last_reset_reason: str | None = None
    history: list[Orientation] = field(default_factory=list)

    mag_ref_norm: float | None = None
    mag_state: str = "not_seen"
    mag_good_streak: int = 0
    mag_ever_seen: bool = False

    gravity: GravityReferenceTracker | None = None


def _default_backend_factory(config: Mapping[str, Any], *, bias_estimation_enabled: bool) -> Any:
    return create_official_vqf_backend(config, bias_estimation_enabled=bias_estimation_enabled)


# --------------------------------------------------------------------------- #
# the public state object
# --------------------------------------------------------------------------- #
class OrientationState:
    """Caller-owned filter state for all devices / clock segments of a session."""

    algorithm_version = ALGORITHM_VERSION
    config_version = CONFIG_VERSION

    def __init__(
        self,
        config: Mapping[str, Any] | None = None,
        *,
        backend_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.config = resolve_config(config)
        self._backend_factory = backend_factory or _default_backend_factory
        self._segments: dict[tuple[str, str], _Segment] = {}
        self.events: list[dict[str, Any]] = []

    # -- bookkeeping ------------------------------------------------------
    def _event(self, kind: str, **detail: Any) -> None:
        item = {"event": kind, **{k: v for k, v in detail.items()}}
        self.events.append(item)
        if len(self.events) > MAX_EVENTS:
            del self.events[: len(self.events) - MAX_EVENTS]

    def _get_segment(self, device_id: str, clock_segment_id: str) -> _Segment:
        key = (device_id, clock_segment_id)
        seg = self._segments.get(key)
        if seg is None:
            seg = _Segment(
                device_id=device_id,
                clock_segment_id=clock_segment_id,
                gravity=GravityReferenceTracker(self.config),
            )
            self._segments[key] = seg
        return seg

    def _reset_epoch(self, seg: _Segment, reason: str, t_ms: float | None = None) -> None:
        """Clear all filter/warm-up/magnetic epoch state for one segment."""

        seg.backend = None
        seg.backend_available = False
        seg.backend_name = None
        seg.backend_version = None
        seg.backend_reason = None
        seg.bias_estimation_controllable = False
        seg.backend_notes = ()
        seg.backend_selection_done = False
        seg.bias_request_a04 = None
        seg.bias_source = "none"
        seg.a04_bias = None
        seg.warmup_start_t_ms = None
        seg.warmup_count = 0
        seg.last_reset_reason = reason
        seg.mag_ref_norm = None
        seg.mag_state = "not_seen"
        seg.mag_good_streak = 0
        if seg.gravity is not None:
            seg.gravity.reset()

    # -- public reset ------------------------------------------------------
    def reset(
        self,
        device_id: str | None = None,
        clock_segment_id: str | None = None,
        *,
        reason: str = "manual_reset",
    ) -> int:
        """Forget filter state/history for matching segments; returns count.

        ``reset()`` with no ids clears every segment (e.g. session/binding
        boundary).  Resetting drops the segment object entirely, so the next
        sample starts from warm-up with no continuation of confidence.
        """

        if device_id is None and clock_segment_id is None:
            keys = list(self._segments)
        else:
            keys = [
                k
                for k in self._segments
                if (device_id is None or k[0] == device_id)
                and (clock_segment_id is None or k[1] == clock_segment_id)
            ]
        for k in keys:
            del self._segments[k]
        self._event("manual_reset", device_id=device_id, clock_segment_id=clock_segment_id, reason=reason, cleared=len(keys))
        return len(keys)

    # -- diagnostics / trajectory -----------------------------------------
    def status(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for (dev, clk), seg in self._segments.items():
            rows.append(
                {
                    "device_id": dev,
                    "clock_segment_id": clk,
                    "session_id": seg.session_id,
                    "backend_available": seg.backend_available,
                    "backend_name": seg.backend_name,
                    "backend_version": seg.backend_version,
                    "backend_reason": seg.backend_reason,
                    "bias_source": seg.bias_source,
                    "bias_estimation_controllable": seg.bias_estimation_controllable,
                    "warmup_count": seg.warmup_count,
                    "total_samples": seg.total_samples,
                    "dropped_samples": seg.dropped_samples,
                    "duplicates": seg.duplicates,
                    "out_of_order": seg.out_of_order,
                    "rejected_mag_samples": seg.rejected_mag_samples,
                    "mag_state": seg.mag_state,
                    "last_t_ms": seg.last_t_ms,
                    "history_len": len(seg.history),
                }
            )
        return rows

    def trajectory(
        self, device_id: str | None = None, clock_segment_id: str | None = None
    ) -> OrientationTrajectory:
        keys = list(self._segments)
        if device_id is None and clock_segment_id is None:
            if len(keys) != 1:
                raise OrientationStateError(
                    "trajectory() needs device_id and clock_segment_id when the state holds != 1 segment",
                    code="ambiguous_segment",
                )
            key = keys[0]
        else:
            matches = [
                k
                for k in keys
                if (device_id is None or k[0] == device_id)
                and (clock_segment_id is None or k[1] == clock_segment_id)
            ]
            if len(matches) != 1:
                raise OrientationStateError(
                    f"expected exactly one matching segment, found {len(matches)}", code="ambiguous_segment"
                )
            key = matches[0]
        return OrientationTrajectory.from_orientations(self._segments[key].history)

    # -- main update -------------------------------------------------------
    def update(self, sample: Any, calibration: Any = None) -> Orientation:
        """See :func:`update_imu`."""

        s = parse_imu_sample(sample)
        key = (s.device_id, s.clock_segment_id)
        seg = self._get_segment(*key)
        cfg = self.config
        timing = cfg["timing"]
        period_ms = float(timing["sample_period_ms"])
        max_gap_ms = float(timing["max_gap_ms"])
        warmup_samples = int(timing["warmup_samples"])
        warmup_ms = float(timing["warmup_ms"])
        max_history = int(timing["max_history_samples"])

        # -- ordering: duplicate / out-of-order ----------------------------
        same_as_last = (
            s.sample_index is not None and seg.last_index is not None and s.sample_index == seg.last_index
        ) or (seg.last_t_ms is not None and s.t_ms == seg.last_t_ms)
        before_last = (
            s.sample_index is not None and seg.last_index is not None and s.sample_index < seg.last_index
        ) or (seg.last_t_ms is not None and s.t_ms < seg.last_t_ms)
        if same_as_last:
            seg.duplicates += 1
            self._event("duplicate_sample_ignored", device_id=s.device_id, clock_segment_id=s.clock_segment_id, t_ms=s.t_ms)
            last = seg.last_orientation
            if last is not None:
                return replace(
                    last,
                    duplicate=True,
                    reason="duplicate_sample_ignored",
                    reasons=(*last.reasons, "duplicate_sample_ignored"),
                )
            return self._unavailable_snapshot(seg, s, "duplicate_sample_ignored", duplicate=True)
        if before_last:
            seg.out_of_order += 1
            self._event("out_of_order_sample_ignored", device_id=s.device_id, clock_segment_id=s.clock_segment_id, t_ms=s.t_ms)
            return self._unavailable_snapshot(seg, s, "out_of_order_sample_ignored", out_of_order=True)

        # -- session switch --------------------------------------------------
        reset_reason: str | None = None
        if s.session_id is not None and seg.session_id is not None and s.session_id != seg.session_id:
            self._reset_epoch(seg, "session_switched", s.t_ms)
            reset_reason = "session_switched"
            seg.last_t_ms = None
            seg.last_index = None
            self._event(
                "session_switched",
                device_id=s.device_id,
                clock_segment_id=s.clock_segment_id,
                old_session_id=seg.session_id,
                new_session_id=s.session_id,
                t_ms=s.t_ms,
            )
        if s.session_id is not None:
            seg.session_id = s.session_id

        # -- non-finite data quality ---------------------------------------
        if s.non_finite:
            seg.invalid_samples += 1
            seg.last_t_ms = s.t_ms
            if s.sample_index is not None:
                seg.last_index = s.sample_index
            self._reset_epoch(seg, "non_finite_imu_sample", s.t_ms)
            self._event("non_finite_imu_sample", device_id=s.device_id, clock_segment_id=s.clock_segment_id, t_ms=s.t_ms)
            return self._unavailable_snapshot(seg, s, "non_finite_imu_sample")

        # -- gap / dropped samples -----------------------------------------
        dt_ms: float | None = None
        if seg.last_t_ms is not None:
            dt_ms = s.t_ms - seg.last_t_ms
            index_jump = (
                s.sample_index is not None and seg.last_index is not None and s.sample_index - seg.last_index > 1
            )
            if dt_ms > max_gap_ms or index_jump:
                if index_jump:
                    dropped = int(s.sample_index) - int(seg.last_index) - 1
                else:
                    dropped = max(0, int(round(dt_ms / period_ms)) - 1)
                seg.dropped_samples += max(0, dropped)
                self._reset_epoch(seg, "gap_reset", s.t_ms)
                reset_reason = "gap_reset"
                self._event(
                    "gap_reset",
                    device_id=s.device_id,
                    clock_segment_id=s.clock_segment_id,
                    t_ms=s.t_ms,
                    dt_ms=dt_ms,
                    dropped_samples=max(0, dropped),
                )

        # -- calibration context & bias coordination ------------------------
        ctx = calibration_context(calibration, t_ms=s.t_ms, device_id=s.device_id)
        want_a04 = ctx.gyro_bias_rad_s is not None

        if seg.backend_selection_done and seg.bias_request_a04 is not None and seg.bias_request_a04 != want_a04:
            self._reset_epoch(seg, "bias_mode_changed", s.t_ms)
            reset_reason = "bias_mode_changed"
            self._event("bias_mode_changed", device_id=s.device_id, clock_segment_id=s.clock_segment_id, t_ms=s.t_ms)

        if not seg.backend_selection_done:
            try:
                selection = self._backend_factory(cfg, bias_estimation_enabled=not want_a04)
            except Exception as exc:  # a broken optional backend must not crash a stream
                selection = type(
                    "FailedSelection",
                    (),
                    {
                        "backend": None,
                        "available": False,
                        "backend_name": "unknown",
                        "backend_version": None,
                        "reason": "vqf_backend_error",
                        "bias_estimation_controllable": False,
                        "notes": (f"{type(exc).__name__}: {exc}",),
                    },
                )()
            seg.backend = selection.backend
            seg.backend_available = bool(selection.available and selection.backend is not None)
            seg.backend_name = getattr(selection, "backend_name", None)
            seg.backend_version = getattr(selection, "backend_version", None)
            seg.backend_reason = getattr(selection, "reason", None)
            seg.bias_estimation_controllable = bool(getattr(selection, "bias_estimation_controllable", False))
            seg.backend_notes = tuple(getattr(selection, "notes", ()) or ())
            seg.bias_request_a04 = want_a04
            seg.backend_selection_done = True
            if not seg.backend_available:
                seg.backend = None
                seg.bias_source = "none"
                seg.a04_bias = None
            elif want_a04 and seg.bias_estimation_controllable:
                seg.bias_source = "a04_static"
                seg.a04_bias = ctx.gyro_bias_rad_s
            else:
                seg.bias_source = "vqf_internal"
                seg.a04_bias = None

        # -- filter update ---------------------------------------------------
        first_of_epoch = seg.warmup_count == 0
        if first_of_epoch or dt_ms is None:
            dt_s = period_ms / 1000.0
        else:
            dt_s = max(0.0, dt_ms) / 1000.0
        gyro_for_filter = s.gyro_rad_s
        if seg.bias_source == "a04_static" and seg.a04_bias is not None:
            b = seg.a04_bias
            gyro_for_filter = (
                s.gyro_rad_s[0] - b[0],
                s.gyro_rad_s[1] - b[1],
                s.gyro_rad_s[2] - b[2],
            )
        mag_for_backend: tuple[float, float, float] | None = None
        mag_state = self._update_mag_gate(seg, s, dt_s)
        if mag_state == "used":
            mag_for_backend = s.mag_uT
        backend_error: str | None = None
        if seg.backend is not None:
            try:
                seg.backend.update_gyro(gyro_for_filter, dt_s)
                seg.backend.update_acc(s.acc_m_s2, dt_s)
                if mag_for_backend is not None:
                    seg.backend.update_mag(mag_for_backend, dt_s)
            except Exception as exc:  # keep streaming; mark this sample unavailable
                backend_error = f"{type(exc).__name__}: {exc}"

        quaternion: tuple[float, float, float, float] | None = None
        bias_est: tuple[float, float, float] | None = None
        if seg.backend is not None and backend_error is None:
            try:
                quaternion = seg.backend.get_quaternion()
                bias_est = seg.backend.get_bias_estimate()
            except Exception as exc:
                backend_error = f"{type(exc).__name__}: {exc}"
                quaternion = None

        # -- gravity reference ---------------------------------------------
        gravity = seg.gravity.update(s.acc_m_s2, s.t_ms, dt_ms if not first_of_epoch else None)

        # -- warm-up ----------------------------------------------------------
        if seg.warmup_count == 0:
            seg.warmup_start_t_ms = s.t_ms
        seg.warmup_count += 1
        seg.total_samples += 1
        elapsed = s.t_ms - (float(seg.warmup_start_t_ms) if seg.warmup_start_t_ms is not None else s.t_ms)
        warmup_done = seg.warmup_count >= warmup_samples and elapsed >= warmup_ms
        warmup = not warmup_done
        progress = 0.0 if warmup_samples <= 0 else min(1.0, seg.warmup_count / warmup_samples)
        if warmup_ms > 0:
            progress = min(progress, elapsed / warmup_ms)
        progress = max(0.0, min(1.0, progress))

        reasons: list[str] = []
        if reset_reason:
            reasons.append(reset_reason)
        if warmup:
            reasons.append("warmup")
        if backend_error:
            reasons.append("vqf_backend_error")
        if seg.backend is None and seg.backend_reason:
            reasons.append(seg.backend_reason)
        if seg.mag_state in ("rejected_disturbance", "missing", "reacquiring"):
            reasons.append(f"mag_{seg.mag_state}")

        if seg.backend is None:
            status = "unavailable"
            reason = seg.backend_reason or "vqf_backend_unavailable"
            quality = 0.0
            quaternion = None
        elif backend_error is not None:
            status = "unavailable"
            reason = "vqf_backend_error"
            quality = 0.0
            quaternion = None
        elif warmup:
            status = "pending"
            reason = "warmup"
            quality = 0.0
        elif quaternion is None:
            status = "unavailable"
            reason = "orientation_estimate_missing"
            quality = 0.0
        else:
            status = "available"
            reason = None
            quality = 1.0

        orientation = Orientation(
            device_id=s.device_id,
            clock_segment_id=s.clock_segment_id,
            session_id=seg.session_id,
            t_ms=s.t_ms,
            sample_index=s.sample_index,
            status=status,
            reason=reason,
            reasons=tuple(dict.fromkeys(reasons)),
            quaternion_wxyz=quaternion,
            quaternion_convention=QUATERNION_CONVENTION,
            quality=quality,
            warmup=warmup,
            warmup_progress=progress,
            warmup_samples=seg.warmup_count,
            bias_source=seg.bias_source,
            gyro_bias_rad_s=seg.a04_bias,
            vqf_bias_estimate_rad_s=bias_est,
            mag_state=seg.mag_state,
            mag_used=mag_for_backend is not None,
            six_axis=mag_for_backend is None,
            gravity_reference=gravity,
            duplicate=False,
            out_of_order=False,
            dropped_samples=seg.dropped_samples,
            rejected_mag_samples=seg.rejected_mag_samples,
            source_ids=tuple(dict.fromkeys((*s.source_ids, *((ctx.calibration_id,) if ctx.calibration_id else ())))),
        )

        seg.last_t_ms = s.t_ms
        if s.sample_index is not None:
            seg.last_index = s.sample_index
        seg.last_orientation = orientation
        seg.last_reset_reason = None
        seg.history.append(orientation)
        if len(seg.history) > max_history:
            del seg.history[: len(seg.history) - max_history]
        return orientation

    # -- helpers -------------------------------------------------------------
    def _update_mag_gate(self, seg: _Segment, s: ImuSample, dt_s: float) -> str:
        mag_cfg = self.config["magnetic"]
        rel_threshold = float(mag_cfg["norm_rel_threshold"])
        lo = float(mag_cfg["norm_min_uT"])
        hi = float(mag_cfg["norm_max_uT"])
        reacquire = int(mag_cfg["reacquire_samples"])
        tau_s = float(mag_cfg["norm_tau_s"])
        previous_state = seg.mag_state
        mag = s.mag_uT
        if mag is None:
            if previous_state != "missing":
                if previous_state in ("used", "rejected_disturbance", "reacquiring"):
                    self._event("mag_removed", device_id=s.device_id, clock_segment_id=s.clock_segment_id, t_ms=s.t_ms)
            seg.mag_state = "missing"
            seg.mag_good_streak = 0
            return seg.mag_state

        seg.mag_ever_seen = True
        norm = math.sqrt(mag[0] ** 2 + mag[1] ** 2 + mag[2] ** 2)
        bad = False
        why = None
        if not math.isfinite(norm) or norm < lo or norm > hi:
            bad = True
            why = "mag_norm_out_of_range"
        elif seg.mag_ref_norm is not None and seg.mag_ref_norm > 0:
            if abs(norm - seg.mag_ref_norm) / seg.mag_ref_norm > rel_threshold:
                bad = True
                why = "mag_norm_deviation"
        if bad:
            seg.mag_state = "rejected_disturbance"
            seg.mag_good_streak = 0
            seg.rejected_mag_samples += 1
            self._event(
                "mag_disturbance_rejected",
                device_id=s.device_id,
                clock_segment_id=s.clock_segment_id,
                t_ms=s.t_ms,
                reason=why,
                norm_uT=norm,
            )
            return seg.mag_state

        # accepted candidate: update the slow norm reference
        if seg.mag_ref_norm is None:
            seg.mag_ref_norm = norm
        else:
            alpha = dt_s / (tau_s + dt_s) if (tau_s + dt_s) > 0 else 1.0
            seg.mag_ref_norm = seg.mag_ref_norm + alpha * (norm - seg.mag_ref_norm)

        if previous_state in ("not_seen", "used"):
            if previous_state == "not_seen":
                seg.mag_good_streak = 0
            seg.mag_state = "used"
            seg.mag_good_streak = 0
            return seg.mag_state

        # recovering from disturbance / removal → require a stable streak
        seg.mag_good_streak += 1
        if seg.mag_good_streak >= reacquire:
            seg.mag_state = "used"
            seg.mag_good_streak = 0
            self._event(
                "mag_reacquired",
                device_id=s.device_id,
                clock_segment_id=s.clock_segment_id,
                t_ms=s.t_ms,
                reacquire_samples=reacquire,
            )
            return seg.mag_state
        seg.mag_state = "reacquiring"
        return seg.mag_state

    def _unavailable_snapshot(
        self,
        seg: _Segment,
        s: ImuSample,
        reason: str,
        *,
        duplicate: bool = False,
        out_of_order: bool = False,
    ) -> Orientation:
        return Orientation(
            device_id=s.device_id,
            clock_segment_id=s.clock_segment_id,
            session_id=seg.session_id or s.session_id,
            t_ms=s.t_ms,
            sample_index=s.sample_index,
            status="unavailable",
            reason=reason,
            reasons=(reason,),
            quaternion_wxyz=None,
            quaternion_convention=QUATERNION_CONVENTION,
            quality=0.0,
            warmup=seg.warmup_count < int(self.config["timing"]["warmup_samples"]),
            warmup_progress=0.0,
            warmup_samples=seg.warmup_count,
            bias_source=seg.bias_source,
            gyro_bias_rad_s=seg.a04_bias,
            vqf_bias_estimate_rad_s=None,
            mag_state=seg.mag_state,
            mag_used=False,
            six_axis=True,
            gravity_reference=None,
            duplicate=duplicate,
            out_of_order=out_of_order,
            dropped_samples=seg.dropped_samples,
            rejected_mag_samples=seg.rejected_mag_samples,
            source_ids=tuple(dict.fromkeys((*s.source_ids,))),
        )


def update_imu(sample: Any, state: OrientationState, calibration: Any = None) -> Orientation:
    """Feed one IMU sample and return the resulting :class:`Orientation` snapshot.

    Parameters
    ----------
    sample
        Mapping (or :class:`ImuSample`) with: ``device_id``,
        ``clock_segment_id``, ``t_ms`` (session ms), ``gyro_rad_s`` (rad/s),
        ``acc_m_s2`` (m/s^2), optional ``mag_uT`` (µT), ``mag_valid``,
        ``sample_index``, ``session_id``, ``source_ids``.
    state
        Caller-owned :class:`OrientationState` (one per session is fine; it is
        keyed by device and clock segment internally).
    calibration
        Optional A04 ``Calibration`` / calibration record.  Provides the
        static gyro bias (``channels.gyro.bias_rad_s``) and the device→body
        mount matrix (``channels.mount.rotation.matrix``).  Only the bias is
        used by ``update_imu``; the mount is consumed by
        :func:`describe_orientation`.

    Returns
    -------
    Orientation
        ``status='available'`` + quaternion when warm and the VQF backend is
        installed; ``pending`` during warm-up; ``unavailable`` with a reason
        when the optional ``vqf`` backend is missing or the sample is
        non-finite / out-of-order / duplicate.  ``gravity_reference`` is
        populated independently (accelerometer only).

    Notes
    -----
    Duplicate messages are ignored without touching the filter; out-of-order
    messages are ignored and reported with ``out_of_order=True``.
    """

    if not isinstance(state, OrientationState):
        raise OrientationStateError("state must be an OrientationState", code="invalid_state")
    return state.update(sample, calibration)


__all__ = [
    "CalibrationContext",
    "ImuSample",
    "OrientationState",
    "calibration_context",
    "parse_imu_sample",
    "update_imu",
]
