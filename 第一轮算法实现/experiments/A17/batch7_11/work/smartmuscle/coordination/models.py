"""Frozen result types for A15 (session-time milliseconds throughout).

A15 returns *suggestions* and receipt Evidence.  Only A09 writes repetition
counts and ``bilateral_group`` records; no object in this module is a count.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any, Mapping


def plain(value: Any) -> Any:
    """Convert dataclasses/tuples to JSON-native values without altering numbers."""

    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if hasattr(value, "to_dict"):
        return plain(value.to_dict())
    return value


def _dataclass_dict(value: Any) -> dict[str, Any]:
    return {item.name: plain(getattr(value, item.name)) for item in fields(value)}


@dataclass(frozen=True)
class SideEvent:
    """Normalized, side-labelled upper-arm record used by A15.

    Input boundary times are session ms on half-open ``[start_ms,end_ms)``.
    ``onset_ms`` defaults to the supplied repetition boundary start only
    because the input record itself defines that boundary; it is not an EMG
    onset estimate.  Missing peak/top/ROM values remain ``None``.
    """

    id: str
    revision: int
    side: str
    body_site: str | None
    start_ms: float
    end_ms: float
    onset_ms: float | None
    top_entry_ms: float | None
    top_exit_ms: float | None
    rom: float | None
    rom_unit: str | None
    calibration_id: str | None
    calibration_version: str | None
    reference_id: str | None
    session_id: str | None
    set_id: str | None
    clock_group_id: str | None
    countable: bool | None
    mode: str | None
    status: str | None
    available_at_ms: float
    event_time_ms: float
    revision_time_ms: float
    source_ids: tuple[str, ...]
    eligibility_issues: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return _dataclass_dict(self)


@dataclass(frozen=True)
class UnpairedEvent:
    """One side event left outside every accepted suggestion (never a count)."""

    id: str
    revision: int
    side: str
    reason: str
    input_index: int

    def to_dict(self) -> dict[str, Any]:
        return _dataclass_dict(self)


@dataclass(frozen=True)
class BilateralMatch:
    """One accepted monotone left/right correspondence (left-minus-right)."""

    group_event_id: str
    pairing_version: str
    left_event: SideEvent
    right_event: SideEvent
    left_index: int
    right_index: int
    cost: float
    lag_ms: float
    overlap_ms: float
    iou: float

    @property
    def left_id(self) -> str:
        return self.left_event.id

    @property
    def right_id(self) -> str:
        return self.right_event.id

    @property
    def left_revision(self) -> int:
        return self.left_event.revision

    @property
    def right_revision(self) -> int:
        return self.right_event.revision

    def to_dict(self) -> dict[str, Any]:
        payload = _dataclass_dict(self)
        payload.update(
            left_id=self.left_id,
            right_id=self.right_id,
            left_revision=self.left_revision,
            right_revision=self.right_revision,
        )
        return payload


@dataclass(frozen=True)
class PairingResult:
    """Pure pairing result: matches, unpaired events, ambiguity and receipts.

    ``receipts`` are A01 ``evidence(kind="bilateral_relation_receipt")``
    records to hand to A09.  They are suggestions only and contain at most one
    member when unpaired, so replaying one cannot create a false group.
    """

    status: str
    mode: str
    pairing_version: str
    algorithm_version: str
    config_version: str
    session_id: str | None
    set_id: str | None
    matches: tuple[BilateralMatch, ...]
    unpaired: tuple[UnpairedEvent, ...]
    receipts: tuple[dict[str, Any], ...]
    blocking_reasons: tuple[str, ...]
    ambiguity: dict[str, Any] | None
    limits: dict[str, Any]
    input_reordered: bool
    duplicate_input_count: int

    @property
    def empty_pairs(self) -> tuple[UnpairedEvent, ...]:
        """Alias used in handoff language: events with no accepted pair."""

        return self.unpaired

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "mode": self.mode,
            "pairing_version": self.pairing_version,
            "algorithm_version": self.algorithm_version,
            "config_version": self.config_version,
            "session_id": self.session_id,
            "set_id": self.set_id,
            "matches": [item.to_dict() for item in self.matches],
            "unpaired": [item.to_dict() for item in self.unpaired],
            "empty_pairs": [item.to_dict() for item in self.unpaired],
            "receipts": [dict(item) for item in self.receipts],
            "blocking_reasons": list(self.blocking_reasons),
            "ambiguity": plain(self.ambiguity),
            "limits": dict(self.limits),
            "input_reordered": self.input_reordered,
            "duplicate_input_count": self.duplicate_input_count,
        }


@dataclass(frozen=True)
class ShoulderArmMetrics:
    """Algorithm 15: same-side metrics inside one common valid phase window."""

    status: str
    reason: str | None
    side: str | None
    shoulder_id: str | None
    arm_id: str | None
    valid_intersection: tuple[float, float] | None
    valid_intersection_duration_ms: float | None
    valid_window_source: str | None
    shoulder_activity_ms: tuple[tuple[float, float], ...]
    arm_activity_ms: tuple[tuple[float, float], ...]
    shoulder_clipped_ms: tuple[tuple[float, float], ...]
    arm_clipped_ms: tuple[tuple[float, float], ...]
    coverage_shoulder: float | None
    coverage_arm: float | None
    intersection_duration_ms: float | None
    union_duration_ms: float | None
    iou: float | None
    iou_reason: str | None
    empty_union: bool | None
    active_disjoint: bool | None
    onset_difference_ms: float | None
    onset_uncertainty_ms: float | None
    onset_interval_ms: tuple[float, float] | None
    onset_includes_zero: bool | None
    onset_order: str
    onset_reason: str | None
    peak_delta_ms: float | None
    peak_uncertainty_ms: float | None
    peak_interval_ms: tuple[float, float] | None
    peak_order: str
    peak_reason: str | None
    calibration_independent: bool
    calibration_reason: str | None
    trajectory_status: str
    trajectory_reason: str
    trajectory_drift_ms: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "side": self.side,
            "shoulder_id": self.shoulder_id,
            "arm_id": self.arm_id,
            "interval_convention": "half_open_session_ms",
            "valid_intersection": _interval_dict(self.valid_intersection),
            "valid_intersection_duration_ms": self.valid_intersection_duration_ms,
            "valid_window_source": self.valid_window_source,
            "activity_intervals_ms": {
                "shoulder": plain(self.shoulder_activity_ms),
                "arm": plain(self.arm_activity_ms),
                "shoulder_clipped": plain(self.shoulder_clipped_ms),
                "arm_clipped": plain(self.arm_clipped_ms),
            },
            "coverage": {
                "shoulder": self.coverage_shoulder,
                "arm": self.coverage_arm,
            },
            "activity": {
                "intersection_duration_ms": self.intersection_duration_ms,
                "union_duration_ms": self.union_duration_ms,
                "iou": self.iou,
                "iou_reason": self.iou_reason,
                "empty_union": self.empty_union,
                "active_disjoint": self.active_disjoint,
            },
            "iou": self.iou,
            "onset_difference": {
                "convention": "shoulder_minus_arm",
                "difference_ms": self.onset_difference_ms,
                "uncertainty_ms": self.onset_uncertainty_ms,
                "interval_ms": list(self.onset_interval_ms)
                if self.onset_interval_ms is not None
                else None,
                "includes_zero": self.onset_includes_zero,
                "order": self.onset_order,
                "reason": self.onset_reason,
            },
            "peak_order": {
                "difference_ms": self.peak_delta_ms,
                "uncertainty_ms": self.peak_uncertainty_ms,
                "interval_ms": list(self.peak_interval_ms)
                if self.peak_interval_ms is not None
                else None,
                "order": self.peak_order,
                "reason": self.peak_reason,
            },
            "calibration": {
                "independent": self.calibration_independent,
                "reason": self.calibration_reason,
            },
            "trajectory": {
                "status": self.trajectory_status,
                "reason": self.trajectory_reason,
                "drift_ms": self.trajectory_drift_ms,
            },
        }


def _interval_dict(interval: tuple[float, float] | None) -> dict[str, float] | None:
    if interval is None:
        return None
    return {"start_ms": interval[0], "end_ms": interval[1]}


@dataclass(frozen=True)
class GatedDifference:
    """A single left-minus-right estimate with an explicit uncertainty gate."""

    metric: str
    value: float | None
    unit: str
    uncertainty: float | None
    lower: float | None
    upper: float | None
    includes_zero: bool | None
    relation: str
    claim: str | None
    status: str
    reason: str | None
    left_value: float | None
    right_value: float | None
    basis: str | None

    @property
    def interval(self) -> tuple[float, float] | None:
        if self.lower is None or self.upper is None:
            return None
        return (self.lower, self.upper)

    def to_dict(self) -> dict[str, Any]:
        payload = _dataclass_dict(self)
        payload["difference"] = payload.pop("value")
        payload["interval"] = list(self.interval) if self.interval is not None else None
        return payload


@dataclass(frozen=True)
class DelayDecomposition:
    """Algorithm 18 differences and only the claims allowed by uncertainty."""

    status: str
    reason: str | None
    group_event_id: str | None
    pairing_version: str | None
    left_id: str | None
    right_id: str | None
    onset: GatedDifference
    top_entry: GatedDifference
    top_exit: GatedDifference
    up_duration: GatedDifference
    down_duration: GatedDifference
    hold_duration: GatedDifference
    rom: GatedDifference
    left_timing: dict[str, Any]
    right_timing: dict[str, Any]
    confirmed_claims: tuple[str, ...]
    interpretation_boundary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "group_event_id": self.group_event_id,
            "pairing_version": self.pairing_version,
            "left_id": self.left_id,
            "right_id": self.right_id,
            "convention": "left_minus_right",
            "differences": {
                "onset": self.onset.to_dict(),
                "top_entry": self.top_entry.to_dict(),
                "top_exit": self.top_exit.to_dict(),
                "up_duration": self.up_duration.to_dict(),
                "down_duration": self.down_duration.to_dict(),
                "hold_duration": self.hold_duration.to_dict(),
                "rom": self.rom.to_dict(),
            },
            "left_timing": plain(self.left_timing),
            "right_timing": plain(self.right_timing),
            "confirmed_claims": list(self.confirmed_claims),
            "interpretation_boundary": self.interpretation_boundary,
        }
