"""Typed values crossing the A06 boundaries.

All ``*_ms`` are session-timeline milliseconds.  Gyro rad/s, acceleration
m/s^2, magnetic field microtesla.  Quaternions are ``(w, x, y, z)`` and
rotate **sensor -> world** (active rotation, world z up).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .config import ALGORITHM_VERSION, CONFIG_VERSION

QUATERNION_CONVENTION = "wxyz_sensor_to_world_active_z_up"
WORLD_FRAME = "earth_z_up_gravity_down"
FEATURE_VERSION = "A06-FEAT-B5-R1"
REVIEW_VERSION = "A06-REVIEW-B5-R1"


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "tolist"):
        return _plain(value.tolist())
    return str(value)


def _as_float_tuple(values: Any, n: int) -> tuple[float, ...] | None:
    if values is None:
        return None
    try:
        out = tuple(float(v) for v in values)
    except (TypeError, ValueError):
        return None
    if len(out) != n or not all(math.isfinite(v) for v in out):
        return None
    return out


# --------------------------------------------------------------------------- #
# per-sample filter output
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class GravityReference:
    """Accelerometer-only gravity direction in the sensor frame (tilt only).

    ``up_sensor`` is the unit specific-force direction at rest, i.e. the
    direction of "up" expressed in the sensor frame.  This has no heading
    information and is never called a VQF attitude.
    """

    valid: bool
    warmup: bool
    up_sensor: tuple[float, float, float] | None
    magnitude_m_s2: float | None
    quality: float
    reason: str | None = None
    high_dynamic: bool = False

    def to_dict(self) -> dict[str, Any]:
        return _plain(
            {
                "valid": self.valid,
                "warmup": self.warmup,
                "up_sensor": self.up_sensor,
                "magnitude_m_s2": self.magnitude_m_s2,
                "quality": self.quality,
                "reason": self.reason,
                "high_dynamic": self.high_dynamic,
            }
        )


@dataclass(frozen=True)
class Orientation:
    """One ``update_imu`` return value: a snapshot of the per-segment filter."""

    device_id: str
    clock_segment_id: str
    session_id: str | None
    t_ms: float
    sample_index: int | None
    status: str  # available | pending | unavailable
    reason: str | None
    reasons: tuple[str, ...]
    quaternion_wxyz: tuple[float, float, float, float] | None
    quaternion_convention: str
    quality: float
    warmup: bool
    warmup_progress: float
    warmup_samples: int
    bias_source: str  # a04_static | vqf_internal | none
    gyro_bias_rad_s: tuple[float, float, float] | None
    vqf_bias_estimate_rad_s: tuple[float, float, float] | None
    mag_state: str
    mag_used: bool
    six_axis: bool
    gravity_reference: GravityReference | None
    duplicate: bool = False
    out_of_order: bool = False
    dropped_samples: int = 0
    rejected_mag_samples: int = 0
    source_ids: tuple[str, ...] = ()
    algorithm_version: str = ALGORITHM_VERSION
    config_version: str = CONFIG_VERSION

    @property
    def available(self) -> bool:
        return self.status == "available"

    def to_dict(self) -> dict[str, Any]:
        return _plain(
            {
                "device_id": self.device_id,
                "clock_segment_id": self.clock_segment_id,
                "session_id": self.session_id,
                "t_ms": self.t_ms,
                "sample_index": self.sample_index,
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "quaternion_wxyz": self.quaternion_wxyz,
                "quaternion_convention": self.quaternion_convention,
                "quality": self.quality,
                "warmup": self.warmup,
                "warmup_progress": self.warmup_progress,
                "warmup_samples": self.warmup_samples,
                "bias_source": self.bias_source,
                "gyro_bias_rad_s": self.gyro_bias_rad_s,
                "vqf_bias_estimate_rad_s": self.vqf_bias_estimate_rad_s,
                "mag_state": self.mag_state,
                "mag_used": self.mag_used,
                "six_axis": self.six_axis,
                "gravity_reference": None
                if self.gravity_reference is None
                else self.gravity_reference.to_dict(),
                "duplicate": self.duplicate,
                "out_of_order": self.out_of_order,
                "dropped_samples": self.dropped_samples,
                "rejected_mag_samples": self.rejected_mag_samples,
                "source_ids": list(self.source_ids),
                "algorithm_version": self.algorithm_version,
                "config_version": self.config_version,
            }
        )


# --------------------------------------------------------------------------- #
# trajectory container
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class OrientationTrajectory:
    """Columnar trajectory accepted by :func:`describe_orientation`.

    Missing values (gaps / warm-up) are ``None`` entries, never zeros.
    """

    t_ms: tuple[float, ...]
    quaternion_wxyz: tuple[tuple[float, float, float, float] | None, ...] | None = None
    gravity_up_sensor: tuple[tuple[float, float, float] | None, ...] | None = None
    quality: tuple[float, ...] | None = None
    gravity_quality: tuple[float, ...] | None = None
    valid: tuple[bool, ...] | None = None
    mag_used: tuple[bool, ...] | None = None
    device_id: str | None = None
    clock_segment_id: str | None = None
    source_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        n = len(self.t_ms)
        for name in (
            "quaternion_wxyz",
            "gravity_up_sensor",
            "quality",
            "gravity_quality",
            "valid",
            "mag_used",
        ):
            col = getattr(self, name)
            if col is not None and len(col) != n:
                raise ValueError(f"trajectory column {name} has length {len(col)} != {n}")
        if any(b < a for a, b in zip(self.t_ms, self.t_ms[1:])):
            raise ValueError("trajectory t_ms must be non-decreasing")

    def __len__(self) -> int:
        return len(self.t_ms)

    @classmethod
    def from_orientations(cls, orientations: Iterable[Orientation]) -> "OrientationTrajectory":
        rows = list(orientations)
        if not rows:
            return cls(t_ms=())
        device_id = rows[-1].device_id
        clock_segment_id = rows[-1].clock_segment_id
        source_ids = tuple(dict.fromkeys(s for r in rows for s in r.source_ids))
        return cls(
            t_ms=tuple(r.t_ms for r in rows),
            quaternion_wxyz=tuple(r.quaternion_wxyz for r in rows),
            gravity_up_sensor=tuple(
                None
                if (r.gravity_reference is None or not r.gravity_reference.valid)
                else r.gravity_reference.up_sensor
                for r in rows
            ),
            quality=tuple(float(r.quality) for r in rows),
            gravity_quality=tuple(
                0.0 if r.gravity_reference is None else float(r.gravity_reference.quality) for r in rows
            ),
            valid=tuple(r.status == "available" for r in rows),
            mag_used=tuple(bool(r.mag_used) for r in rows),
            device_id=device_id,
            clock_segment_id=clock_segment_id,
            source_ids=source_ids,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "OrientationTrajectory":
        t = data.get("t_ms")
        if t is None:
            raise ValueError("trajectory mapping needs a t_ms sequence")
        t_ms = tuple(float(x) for x in t)
        q_raw = data.get("quaternion_wxyz", data.get("quaternion"))
        quat = None if q_raw is None else tuple(_as_float_tuple(q, 4) for q in q_raw)
        up_raw = data.get("gravity_up_sensor")
        up = None if up_raw is None else tuple(_as_float_tuple(u, 3) for u in up_raw)
        quality_raw = data.get("quality")
        quality = None if quality_raw is None else tuple(float(x) for x in quality_raw)
        gq_raw = data.get("gravity_quality")
        gq = None if gq_raw is None else tuple(float(x) for x in gq_raw)
        valid_raw = data.get("valid")
        valid = None if valid_raw is None else tuple(bool(x) for x in valid_raw)
        mag_raw = data.get("mag_used")
        mag = None if mag_raw is None else tuple(bool(x) for x in mag_raw)
        return cls(
            t_ms=t_ms,
            quaternion_wxyz=quat,
            gravity_up_sensor=up,
            quality=quality,
            gravity_quality=gq,
            valid=valid,
            mag_used=mag,
            device_id=data.get("device_id"),
            clock_segment_id=data.get("clock_segment_id"),
            source_ids=tuple(data.get("source_ids", ()) or ()),
        )

    def to_dict(self) -> dict[str, Any]:
        return _plain(
            {
                "t_ms": self.t_ms,
                "quaternion_wxyz": self.quaternion_wxyz,
                "gravity_up_sensor": self.gravity_up_sensor,
                "quality": self.quality,
                "gravity_quality": self.gravity_quality,
                "valid": self.valid,
                "mag_used": self.mag_used,
                "device_id": self.device_id,
                "clock_segment_id": self.clock_segment_id,
                "source_ids": self.source_ids,
            }
        )


def coerce_trajectory(trajectory: Any) -> OrientationTrajectory:
    """Accept a container, a mapping or an iterable of ``Orientation`` rows."""

    from .errors import OrientationInputError

    if isinstance(trajectory, OrientationTrajectory):
        return trajectory
    if isinstance(trajectory, Mapping):
        try:
            return OrientationTrajectory.from_mapping(trajectory)
        except (TypeError, ValueError) as exc:
            raise OrientationInputError(f"malformed trajectory mapping: {exc}", code="malformed_trajectory") from exc
    if isinstance(trajectory, (list, tuple)):
        if not trajectory:
            return OrientationTrajectory(t_ms=())
        if all(isinstance(x, Orientation) for x in trajectory):
            return OrientationTrajectory.from_orientations(trajectory)
        if all(isinstance(x, Mapping) for x in trajectory):
            # rows shaped like {"t_ms":..., "quaternion_wxyz":..., ...}
            if any("quaternion_wxyz" in x or "gravity_up_sensor" in x for x in trajectory) and all(
                "t_ms" in x for x in trajectory
            ):
                cols: dict[str, list[Any]] = {"t_ms": []}
                for row in trajectory:
                    cols["t_ms"].append(row["t_ms"])
                    for key in (
                        "quaternion_wxyz",
                        "gravity_up_sensor",
                        "quality",
                        "gravity_quality",
                        "valid",
                        "mag_used",
                    ):
                        if any(key in r for r in trajectory):
                            cols.setdefault(key, []).append(row.get(key))
                try:
                    return OrientationTrajectory.from_mapping(cols)
                except (TypeError, ValueError) as exc:
                    raise OrientationInputError(
                        f"malformed trajectory rows: {exc}", code="malformed_trajectory"
                    ) from exc
    raise OrientationInputError(
        "trajectory must be OrientationTrajectory, a mapping with t_ms or a sequence of Orientation",
        code="malformed_trajectory",
    )


# --------------------------------------------------------------------------- #
# describe_orientation output
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class OrientationFeatures:
    """Gravity-referenced pose features for one repetition interval."""

    status: str  # available | unavailable
    reason: str | None
    reasons: tuple[str, ...]
    mode: str  # "quaternion" | "gravity_reference" | "none"
    rep_id: str | None
    start_ms: float
    end_ms: float
    n_samples: int
    expected_samples: int
    coverage: float
    quality: float
    first_t_ms: float | None
    last_t_ms: float | None
    start_quaternion_wxyz: tuple[float, float, float, float] | None
    end_quaternion_wxyz: tuple[float, float, float, float] | None
    relative_quaternion_wxyz: tuple[float, float, float, float] | None
    rotation_angle_deg: float | None
    rotation_axis_world: tuple[float, float, float] | None
    rotation_axis_device: tuple[float, float, float] | None
    rotation_axis_body: tuple[float, float, float] | None
    axis_gravity_angle_deg: float | None
    axis_reason: str | None
    start_tilt_deg: float | None
    end_tilt_deg: float | None
    tilt_change_deg: float | None
    tilt_reason: str | None
    start_up_sensor: tuple[float, float, float] | None
    end_up_sensor: tuple[float, float, float] | None
    gravity_change_deg: float | None
    peak_tilt_deg: float | None
    peak_tilt_t_ms: float | None
    minimal_rotation_axis_sensor: tuple[float, float, float] | None
    motion_level: str  # adequate | low | unknown
    mount_used: bool
    heading_reliable: bool
    mag_used_fraction: float | None
    trajectory: Mapping[str, Any]
    algorithm_version: str = ALGORITHM_VERSION
    config_version: str = CONFIG_VERSION
    feature_version: str = FEATURE_VERSION
    source_ids: tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        return self.status == "available"

    def to_dict(self) -> dict[str, Any]:
        return _plain(
            {
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "mode": self.mode,
                "rep_id": self.rep_id,
                "start_ms": self.start_ms,
                "end_ms": self.end_ms,
                "n_samples": self.n_samples,
                "expected_samples": self.expected_samples,
                "coverage": self.coverage,
                "quality": self.quality,
                "first_t_ms": self.first_t_ms,
                "last_t_ms": self.last_t_ms,
                "start_quaternion_wxyz": self.start_quaternion_wxyz,
                "end_quaternion_wxyz": self.end_quaternion_wxyz,
                "relative_quaternion_wxyz": self.relative_quaternion_wxyz,
                "rotation_angle_deg": self.rotation_angle_deg,
                "rotation_axis_world": self.rotation_axis_world,
                "rotation_axis_device": self.rotation_axis_device,
                "rotation_axis_body": self.rotation_axis_body,
                "axis_gravity_angle_deg": self.axis_gravity_angle_deg,
                "axis_reason": self.axis_reason,
                "start_tilt_deg": self.start_tilt_deg,
                "end_tilt_deg": self.end_tilt_deg,
                "tilt_change_deg": self.tilt_change_deg,
                "tilt_reason": self.tilt_reason,
                "start_up_sensor": self.start_up_sensor,
                "end_up_sensor": self.end_up_sensor,
                "gravity_change_deg": self.gravity_change_deg,
                "peak_tilt_deg": self.peak_tilt_deg,
                "peak_tilt_t_ms": self.peak_tilt_t_ms,
                "minimal_rotation_axis_sensor": self.minimal_rotation_axis_sensor,
                "motion_level": self.motion_level,
                "mount_used": self.mount_used,
                "heading_reliable": self.heading_reliable,
                "mag_used_fraction": self.mag_used_fraction,
                "trajectory": self.trajectory,
                "algorithm_version": self.algorithm_version,
                "config_version": self.config_version,
                "feature_version": self.feature_version,
                "source_ids": list(self.source_ids),
            }
        )

    def to_json(self) -> str:
        import json as _json

        return _json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, allow_nan=False)


# --------------------------------------------------------------------------- #
# review output
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PoseReview:
    """Advisory class-review evidence for A10 (never the final class)."""

    status: str  # advisory | not_applicable | unavailable
    reason: str
    initial_class: str | None
    recommended_class: str | None
    pose_class: str | None
    confidence: float | None
    eligible: bool
    class_conflict: bool
    applied: bool
    override_enabled: bool
    policy_version: str | None
    gain_report: Mapping[str, Any] | None
    evidence: Mapping[str, Any]
    source: str = "a06_pose_review"
    review_version: str = REVIEW_VERSION
    algorithm_version: str = ALGORITHM_VERSION
    config_version: str = CONFIG_VERSION

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe dict; ``recommended_class``/``confidence``/``source`` are
        the keys A10's existing ``review=`` injection reads."""

        return _plain(
            {
                "status": self.status,
                "reason": self.reason,
                "source": self.source,
                "initial_class": self.initial_class,
                "recommended_class": self.recommended_class,
                "pose_class": self.pose_class,
                "confidence": self.confidence,
                "eligible": self.eligible,
                "class_conflict": self.class_conflict,
                "applied": self.applied,
                "override_enabled": self.override_enabled,
                "policy_version": self.policy_version,
                "gain_report": self.gain_report,
                "evidence": self.evidence,
                "review_version": self.review_version,
                "algorithm_version": self.algorithm_version,
                "config_version": self.config_version,
            }
        )

    def to_evidence_record(
        self,
        *,
        evidence_id: str,
        revision: int = 1,
        event_time_ms: float,
        available_at_ms: float | None = None,
        revision_time_ms: float | None = None,
        source_ids: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """Build a contract 1.0.0 ``evidence`` record (kind ``pose_review``).

        The caller owns id/revision/time bookkeeping; A06 does not write
        records to disk.  ``source_ids`` defaults to the feature source ids
        (or ``[evidence_id]`` when absent).
        """

        if available_at_ms is None:
            available_at_ms = event_time_ms
        if revision_time_ms is None:
            revision_time_ms = available_at_ms
        if source_ids is None:
            source_ids = list(self.evidence.get("source_ids", ()) or ()) or [evidence_id]
        return {
            "schema_version": "1.0.0",
            "record_type": "evidence",
            "id": str(evidence_id),
            "revision": int(revision),
            "source_ids": [str(s) for s in source_ids],
            "event_time_ms": float(event_time_ms),
            "available_at_ms": float(available_at_ms),
            "revision_time_ms": float(revision_time_ms),
            "kind": "pose_review",
            "status": "available" if self.status == "advisory" else "unavailable",
            "reason": self.reason,
            "payload": self.to_dict(),
        }


__all__ = [
    "FEATURE_VERSION",
    "GravityReference",
    "Orientation",
    "OrientationFeatures",
    "OrientationTrajectory",
    "PoseReview",
    "QUATERNION_CONVENTION",
    "REVIEW_VERSION",
    "WORLD_FRAME",
    "coerce_trajectory",
]
