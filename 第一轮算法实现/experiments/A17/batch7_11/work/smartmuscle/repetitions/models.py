"""Public A09 data types and their A01 contract record adapters.

All times are session-timeline milliseconds and all intervals are half-open
``[start_ms, end_ms)``.  ``event_time_ms`` is the occurrence anchor (for a
repetition: its end boundary), ``available_at_ms`` is the earliest causal
visibility boundary and ``revision_time_ms`` the commit time of a revision.
They are never conflated.

A09 owns ``count_class`` / ``countable`` / the replacement tree.  ``status``
keeps the A01 repetition status vocabulary; ``count_class`` is the A09
counting classification:

``completed_roundtrip``
    A completed motion round trip.  ``countable=True``; the only class that
    contributes to ``event_units``.
``attempt``
    A detected, closed but incomplete attempt (for example a flushed tail).
    Visible, not countable.
``non_target``
    A candidate that was explicitly marked as a non-target motion.
``pending``
    Waiting for T3/T4 evidence.  ``status="provisional"`` while open and
    ``status="retracted"`` after a refusal at set end / watermark timeout.
    Neither form is countable.

Amplitude/length classification (e.g. "below target", "duration < 800 ms") is
*not* represented here: those stay separate A13/A16 evidence and must not
mutate ``count_class``/``countable``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Any, Mapping

SCHEMA_VERSION = "1.0.0"
COUNT_CLASSES = ("completed_roundtrip", "attempt", "non_target", "pending")
REQUIRED_STATUSES = ("provisional", "confirmed", "superseded", "retracted")


def _plain(value: Any) -> Any:
    """Convert nested dataclasses/tuples to JSON-native values."""

    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_plain(item) for item in value)
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return _plain(value.to_dict())
    return value


@dataclass(frozen=True)
class SourceObservation:
    """One validated candidate observation as received from one origin.

    Preserves the originating candidate id, source path, device/source token,
    side, measurement point, interval, boundary time uncertainty and evidence
    ids.  Candidate ids are the A01 ``candidate.id`` values (or the A08
    ``candidate_id`` alias); they double as evidence provenance tokens.
    """

    candidate_id: str
    origin: str  # main | flex | vision
    source_key: str
    source_ids: tuple[str, ...]
    source_path: str
    kind: str
    side: str
    start_ms: float
    end_ms: float
    event_time_ms: float
    available_at_ms: float
    score: float
    evidence_ids: tuple[str, ...] = ()
    start_uncertainty_ms: float | None = None
    end_uncertainty_ms: float | None = None
    measurement_point: str | None = None
    binding_segment_id: str | None = None
    clock_segment_id: str | None = None
    revision: int = 1
    complete: bool | None = None
    outcome_hint: str | None = None
    session_id: str | None = None
    raw_digest: str = ""

    @property
    def interval(self) -> tuple[float, float]:
        return (self.start_ms, self.end_ms)

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}


@dataclass(frozen=True)
class RepetitionEvent:
    """A09-owned final event (active leaf or historical parent revision)."""

    id: str
    revision: int
    session_id: str
    set_id: str
    ordinal: int
    start_ms: float
    end_ms: float
    side: str
    status: str
    countable: bool
    count_class: str
    reason: str | None
    source_ids: tuple[str, ...]
    candidate_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    provenance: tuple[SourceObservation, ...]
    start_uncertainty_ms: float | None = None
    end_uncertainty_ms: float | None = None
    supersedes: tuple[str, ...] = ()
    replaced_by: tuple[str, ...] = ()
    split_from: str | None = None
    rest_intervals: tuple[tuple[float, float], ...] = ()
    split_branch: str | None = None
    split_decision: str | None = None
    flags: tuple[str, ...] = ()
    handoff: str | None = None
    available_at_ms: float = 0.0
    revision_time_ms: float = 0.0
    event_time_ms: float = 0.0

    # ------------------------------------------------------------------ views
    @property
    def interval(self) -> tuple[float, float]:
        return (self.start_ms, self.end_ms)

    @property
    def is_active_leaf(self) -> bool:
        return self.status in {"provisional", "confirmed"}

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}

    def to_record(self) -> dict[str, Any]:
        """A01 ``repetition`` wire record (schema-valid; no unknown fields)."""

        record: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "record_type": "repetition",
            "id": self.id,
            "revision": self.revision,
            "source_ids": list(self.source_ids),
            "event_time_ms": self.event_time_ms,
            "available_at_ms": self.available_at_ms,
            "revision_time_ms": self.revision_time_ms,
            "set_id": self.set_id,
            "ordinal": self.ordinal,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "side": self.side,
            "status": self.status,
            "countable": self.countable,
        }
        if self.supersedes:
            record["supersedes"] = list(self.supersedes)
        if self.replaced_by:
            record["replaced_by"] = list(self.replaced_by)
        if self.reason:
            record["reason"] = self.reason
        return record

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RepetitionEvent":
        return _from_mapping(cls, payload)


@dataclass(frozen=True)
class ReplacementRecord:
    """Audit record for an atomic parent -> children replacement (split)."""

    replacement_id: str
    session_id: str
    set_id: str
    parent_id: str
    parent_revision: int
    previous_parent_revision: int | None
    child_ids: tuple[str, ...]
    child_revisions: tuple[int, ...]
    earliest_affected_ms: float
    affected_ids: tuple[str, ...]
    rest_intervals: tuple[tuple[float, float], ...]
    branch: str
    reason: str
    evidence_ids: tuple[str, ...]
    candidate_ids: tuple[str, ...]
    revision_time_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}


@dataclass(frozen=True)
class RecomputeNotice:
    """Minimal A00-facing invalidation notice.

    A09 only tells A00 the earliest invalidation point and the affected ids.
    Downstream feature/phase/classification recomputation is triggered by A00
    and must never rewrite already-issued prompt logs.
    """

    notice_id: str
    session_id: str
    set_id: str
    set_revision: int
    reason: str
    earliest_affected_ms: float
    affected_ids: tuple[str, ...]
    replaces: tuple[str, ...]
    creates: tuple[dict[str, Any], ...]
    revision_time_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}

    def to_a00_notice(self) -> dict[str, Any]:
        """Full notice for ``pipeline.RevisionLedger.apply`` (A00-B4 adapter).

        Includes ``set_revision``, ``affected_ids``, ``reason`` and
        ``revision_time_ms`` in addition to the legacy ``revision`` key.
        Empty ``creates`` is valid for a refusal/retraction or a same-id
        content revision in the A00-B4 ``RevisionLedger`` (``A00-B4-I1``).
        ``to_dict()`` remains the canonical full serialisation.
        """

        notice = self.to_dict()
        notice["revision"] = self.set_revision
        return notice


@dataclass(frozen=True)
class BilateralGroup:
    """A15 bilateral relationship receipt materialised as one aggregate event.

    The two side members remain active countable leaves with their own
    boundaries; this aggregate is NOT a replacement parent.  ``event_units``
    counts the group once instead of its two members.
    """

    id: str
    revision: int
    session_id: str
    set_id: str
    group_event_id: str
    member_ids: tuple[str, ...]
    member_roles: tuple[tuple[str, str], ...]
    start_ms: float
    end_ms: float
    status: str
    counts_as_single_event: bool
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    available_at_ms: float
    revision_time_ms: float
    pairing_version: str | None = None
    mode: str = "synchronous"

    def roles_mapping(self) -> dict[str, str]:
        return dict(self.member_roles)

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}

    def to_record(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "record_type": "bilateral_group",
            "id": self.id,
            "revision": self.revision,
            "source_ids": list(self.source_ids),
            "event_time_ms": self.end_ms,
            "available_at_ms": self.available_at_ms,
            "revision_time_ms": self.revision_time_ms,
            "group_event_id": self.group_event_id,
            "role": "bilateral_parent",
            "member_ids": list(self.member_ids),
            "member_roles": self.roles_mapping(),
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "status": self.status,
            "counts_as_single_event": self.counts_as_single_event,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "BilateralGroup":
        return _from_mapping(cls, payload)


@dataclass(frozen=True)
class AlternatingRelation:
    """A15 alternating-mode pairing: recorded but NEVER collapsed into one unit.

    Alternating training counts per side.  The relation keeps the pairing
    reference (members/pairing_version/evidence) without touching the two
    countable leaves or ``event_units``.  ``counts_as_single_event`` is always
    False; this is intentionally not an A01 ``bilateral_group`` record
    (A01 requires a confirmed bilateral_group to count as one event).
    """

    group_event_id: str
    pairing_version: str | None
    member_ids: tuple[str, ...]
    member_roles: tuple[tuple[str, str], ...]
    start_ms: float
    end_ms: float
    evidence_ids: tuple[str, ...]
    available_at_ms: float
    mode: str = "alternating"
    counts_as_single_event: bool = False

    def roles_mapping(self) -> dict[str, str]:
        return dict(self.member_roles)

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}


@dataclass(frozen=True)
class HandoffRecord:
    """Handoff of a high-position hold (``top_hold``) candidate to A11."""

    handoff_id: str
    target: str
    session_id: str
    set_id: str
    event_id: str
    start_ms: float
    end_ms: float
    side: str
    reason: str
    evidence_ids: tuple[str, ...]
    candidate_ids: tuple[str, ...]
    revision_time_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _plain(getattr(self, field.name)) for field in fields(self)}


@dataclass(frozen=True)
class CountSummary:
    """Unified counting view over active leaves and confirmed bilateral groups."""

    completed_roundtrip: int
    event_units: int
    attempts: int
    non_target: int
    pending: int
    refused: int
    bilateral_groups: int
    by_side: Mapping[str, Mapping[str, int]]
    alternating_relations: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "completed_roundtrip": self.completed_roundtrip,
            "event_units": self.event_units,
            "attempts": self.attempts,
            "non_target": self.non_target,
            "pending": self.pending,
            "refused": self.refused,
            "bilateral_groups": self.bilateral_groups,
            "by_side": _plain(self.by_side),
            "alternating_relations": self.alternating_relations,
        }


@dataclass(frozen=True)
class ActiveRepsView:
    """Result of ``active_reps()``: events + replacements + recompute notices.

    Iterating the view yields the active leaf events (so ``for ev in
    active_reps()`` works).  ``replacement_records`` and
    ``recompute_notices`` are append-only audit views; ``recompute_notices``
    includes every notice this ledger has emitted.
    """

    session_id: str
    set_id: str
    events: tuple[RepetitionEvent, ...]
    bilateral_groups: tuple[BilateralGroup, ...]
    replacement_records: tuple[ReplacementRecord, ...]
    recompute_notices: tuple[RecomputeNotice, ...]
    handoffs: tuple[HandoffRecord, ...]
    counts: CountSummary
    pending_event_ids: tuple[str, ...]
    applied_watermark_ms: float | None = None
    refused_events: tuple[RepetitionEvent, ...] = ()
    alternating_relations: tuple[AlternatingRelation, ...] = ()
    receipt_results: tuple[dict[str, Any], ...] = ()
    superseded_bilateral_groups: tuple[BilateralGroup, ...] = ()
    superseded_pairing_receipt_ids: tuple[str, ...] = ()

    def __iter__(self):
        return iter(self.events)

    def __len__(self) -> int:
        return len(self.events)

    def __getitem__(self, index):
        return self.events[index]

    @property
    def countable_events(self) -> tuple[RepetitionEvent, ...]:
        return tuple(event for event in self.events if event.countable)

    @property
    def pending_events(self) -> tuple[RepetitionEvent, ...]:
        return tuple(event for event in self.events if event.count_class == "pending")

    @property
    def side_leaves(self) -> tuple[RepetitionEvent, ...]:
        """Countable valid leaves for A15 (left/right side only)."""

        return tuple(
            event for event in self.events if event.countable and event.side in ("left", "right")
        )

    def to_dict(self, *, include_records: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "session_id": self.session_id,
            "set_id": self.set_id,
            "events": [event.to_dict() for event in self.events],
            "bilateral_groups": [group.to_dict() for group in self.bilateral_groups],
            "replacement_records": [record.to_dict() for record in self.replacement_records],
            "recompute_notices": [notice.to_dict() for notice in self.recompute_notices],
            "handoffs": [handoff.to_dict() for handoff in self.handoffs],
            "counts": self.counts.to_dict(),
            "pending_event_ids": list(self.pending_event_ids),
            "applied_watermark_ms": self.applied_watermark_ms,
            "refused_events": [event.to_dict() for event in self.refused_events],
            "alternating_relations": [relation.to_dict() for relation in self.alternating_relations],
            "receipt_results": _plain(self.receipt_results),
            "superseded_bilateral_groups": [
                group.to_dict() for group in self.superseded_bilateral_groups
            ],
            "superseded_pairing_receipt_ids": list(self.superseded_pairing_receipt_ids),
        }
        if include_records:
            payload["repetition_records"] = [event.to_record() for event in self.events]
            payload["bilateral_group_records"] = [group.to_record() for group in self.bilateral_groups]
        return payload


@dataclass(frozen=True)
class LedgerResult:
    """Return type of ``ingest_candidates`` / ``resolve_pending`` / receipt entry."""

    operation: str
    changed: bool
    events: tuple[RepetitionEvent, ...]
    bilateral_groups: tuple[BilateralGroup, ...]
    replacement_records: tuple[ReplacementRecord, ...]
    recompute_notices: tuple[RecomputeNotice, ...]
    new_events: tuple[RepetitionEvent, ...]
    new_replacements: tuple[ReplacementRecord, ...]
    new_notices: tuple[RecomputeNotice, ...]
    counts: CountSummary
    accepted_candidate_ids: tuple[str, ...] = ()
    duplicate_candidate_ids: tuple[str, ...] = ()
    accepted_evidence_ids: tuple[str, ...] = ()
    duplicate_evidence_ids: tuple[str, ...] = ()
    refused_event_ids: tuple[str, ...] = ()
    review_event_ids: tuple[str, ...] = ()
    receipt_results: tuple[dict[str, Any], ...] = ()
    watermark_ms: float | None = None
    notes: tuple[str, ...] = ()
    new_group_ids: tuple[str, ...] = ()
    handoffs: tuple[HandoffRecord, ...] = ()
    alternating_relations: tuple[AlternatingRelation, ...] = ()
    new_alternating_ids: tuple[str, ...] = ()
    superseded_group_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "changed": self.changed,
            "events": [event.to_dict() for event in self.events],
            "bilateral_groups": [group.to_dict() for group in self.bilateral_groups],
            "replacement_records": [record.to_dict() for record in self.replacement_records],
            "recompute_notices": [notice.to_dict() for notice in self.recompute_notices],
            "new_events": [event.to_dict() for event in self.new_events],
            "new_replacements": [record.to_dict() for record in self.new_replacements],
            "new_notices": [notice.to_dict() for notice in self.new_notices],
            "counts": self.counts.to_dict(),
            "accepted_candidate_ids": list(self.accepted_candidate_ids),
            "duplicate_candidate_ids": list(self.duplicate_candidate_ids),
            "accepted_evidence_ids": list(self.accepted_evidence_ids),
            "duplicate_evidence_ids": list(self.duplicate_evidence_ids),
            "refused_event_ids": list(self.refused_event_ids),
            "review_event_ids": list(self.review_event_ids),
            "receipt_results": _plain(self.receipt_results),
            "watermark_ms": self.watermark_ms,
            "notes": list(self.notes),
            "new_group_ids": list(self.new_group_ids),
            "handoffs": [handoff.to_dict() for handoff in self.handoffs],
            "alternating_relations": [relation.to_dict() for relation in self.alternating_relations],
            "new_alternating_ids": list(self.new_alternating_ids),
            "superseded_group_ids": list(self.superseded_group_ids),
        }


def _from_mapping(cls, payload: Mapping[str, Any]):
    """Construct a frozen dataclass from its ``to_dict`` output."""

    names = {item.name for item in fields(cls)}
    kwargs = {key: value for key, value in payload.items() if key in names}
    # JSON turns tuples into lists: restore the tuple-typed fields.
    for item in fields(cls):
        value = kwargs.get(item.name)
        if isinstance(value, list) and "tuple[" in str(item.type):
            kwargs[item.name] = tuple(tuple(inner) if isinstance(inner, list) else inner for inner in value)
    return cls(**kwargs)


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


__all__ = [
    "SCHEMA_VERSION",
    "COUNT_CLASSES",
    "SourceObservation",
    "RepetitionEvent",
    "ReplacementRecord",
    "RecomputeNotice",
    "BilateralGroup",
    "AlternatingRelation",
    "HandoffRecord",
    "CountSummary",
    "ActiveRepsView",
    "LedgerResult",
    "_finite",
]
