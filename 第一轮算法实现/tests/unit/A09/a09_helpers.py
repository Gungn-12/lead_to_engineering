"""Small synthetic input builders for the A09 unit tests (no real data)."""

from __future__ import annotations

from typing import Any, Iterable, Mapping


def candidate(
    cid: str,
    start: float,
    end: float,
    *,
    side: str = "right",
    origin: str = "main",
    source: str | None = None,
    available_at: float | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    if source is None:
        source = {"main": "arm-ring", "flex": "flex-1", "vision": "camera-1"}[origin]
    kind = {"main": "activity", "flex": "flex_activity", "vision": "visual_repetition"}[origin]
    record: dict[str, Any] = {
        "id": cid,
        "side": side,
        "start_ms": float(start),
        "end_ms": float(end),
        "event_time_ms": float(start),
        "available_at_ms": float(end + 100 if available_at is None else available_at),
        "source_path": source,
        "source_device_id": source,
        "source_ids": [source],
        "kind": kind,
        "score": 1.0,
    }
    record.update(overrides)
    return record


def main_candidate(cid: str, start: float, end: float, **overrides: Any) -> dict[str, Any]:
    return candidate(cid, start, end, origin="main", **overrides)


def flex_segments(
    segments: Iterable[tuple[float, float]],
    *,
    side: str = "right",
    source: str = "flex-1",
    prefix: str = "flex",
) -> list[dict[str, Any]]:
    return [
        candidate(f"{prefix}-{index}-{start:g}-{end:g}", start, end, side=side, origin="flex", source=source)
        for index, (start, end) in enumerate(segments)
    ]


def flex_for_gap(
    gap_start: float,
    gap_end: float,
    *,
    start: float = 0.0,
    end: float = 3000.0,
    side: str = "right",
    source: str = "flex-1",
    prefix: str = "flex",
) -> list[dict[str, Any]]:
    return flex_segments(
        [(start, gap_start), (gap_end, end)], side=side, source=source, prefix=prefix
    )


def flex_evidence(
    decision: str = "bottom_release",
    *,
    interval: tuple[float, float] = (600.0, 800.0),
    split_allowed: bool | None = None,
    status: str = "available",
    directional: bool = True,
    calibration_version: str | None = "A04-B3-R1",
    evidence_id: str | None = None,
    reason: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    if split_allowed is None:
        split_allowed = decision == "bottom_release"
    if reason is None:
        reason = {
            "bottom_release": "bottom_release_confirmed",
            "top_hold": "high_plateau_low_drop",
            "pending_release": "reload_not_observed",
            "unavailable": "flex_polarity_conflict",
            "indeterminate": "shape_indeterminate",
        }.get(decision, decision)
    record: dict[str, Any] = {
        "id": evidence_id
        or f"flex-ev-{decision}-{interval[0]:g}-{interval[1]:g}",
        "decision": decision,
        "status": status,
        "reason": reason,
        "split_allowed": split_allowed,
        "handoff": "A09" if decision == "bottom_release" else ("A11" if decision == "top_hold" else None),
        "interval": {"start_ms": float(interval[0]), "end_ms": float(interval[1])},
        "calibration": {"id": "cal-a09" if calibration_version else None, "version": calibration_version},
        "directional_features_available": directional,
        "quality": 1.0,
        "source_ids": ["flex-1"],
        "available_at_ms": float(interval[1] + 20),
        "event_time_ms": float(interval[0]),
    }
    record.update(overrides)
    return record


def direction_evidence(
    trusted: bool | None = True,
    *,
    interval: tuple[float, float] = (600.0, 800.0),
    evidence_id: str = "rt-ev-1",
    status: str = "available",
    **overrides: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "kind": "direction_roundtrip",
        "id": evidence_id,
        "revision": 1,
        "revision_time_ms": float(interval[1] + 30),
        "status": status,
        "event_time_ms": float(interval[0]),
        "available_at_ms": float(interval[1] + 30),
        "source_ids": ["arm-ring"],
        "interval": {"start_ms": float(interval[0]), "end_ms": float(interval[1])},
        "quality": 0.9,
        "payload": {"roundtrip_trusted": trusted},
    }
    record.update(overrides)
    return record


def visual_evidence(
    evidence_id: str = "ev-visual-1",
    *,
    status: str = "available",
    reason: str | None = None,
    interval: tuple[float, float] = (1000.0, 3000.0),
    **overrides: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": evidence_id,
        "revision": 1,
        "source_ids": ["camera-1"],
        "event_time_ms": float(interval[0]),
        "available_at_ms": float(interval[1] + 100),
        "revision_time_ms": float(interval[1] + 110),
        "kind": "visual_candidate",
        "subject_ids": [],
        "interval": {"start_ms": float(interval[0]), "end_ms": float(interval[1])},
        "quality": 0.9 if status == "available" else 0.0,
        "status": status,
        "payload": {"visible_frames": 12, "total_frames": 12} if status == "available" else {"visible_frames": 0},
    }
    if reason is not None:
        record["reason"] = reason
    record.update(overrides)
    return record


def bilateral_receipt(
    member_ids: tuple[str, str] | list[str] = ("rep-L", "rep-R"),
    *,
    group_event_id: str | None = "bg-1",
    roles: Mapping[str, str] | None = None,
    evidence_id: str = "ev-bilateral-receipt-1",
    status: str = "available",
    payload_extra: Mapping[str, Any] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    members = list(member_ids)
    if roles is None:
        roles = {member: ("left" if index == 0 else "right") for index, member in enumerate(members)}
    payload: dict[str, Any] = {"member_ids": members}
    if group_event_id is not None:
        payload["group_event_id"] = group_event_id
        payload["role"] = "bilateral_parent"
        payload["member_roles"] = dict(roles)
    if payload_extra:
        payload.update(payload_extra)
    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": evidence_id,
        "revision": 1,
        "source_ids": [group_event_id or "bilateral"],
        "event_time_ms": 19600.0,
        "available_at_ms": 19700.0,
        "revision_time_ms": 19800.0,
        "kind": "bilateral_relation_receipt",
        "subject_ids": [],
        "quality": 0.95,
        "status": status,
        "payload": payload,
    }
    record.update(overrides)
    return record
