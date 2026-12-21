"""Immutable A16 output types (read-only snapshot, update, decision, review)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .util import jsonable


@dataclass(frozen=True)
class MetricReference:
    """One metric's frozen reference view."""

    metric_key: str
    phase: str
    value: float | None
    unit: str
    quality: float
    status: str
    reason: str | None
    n_required: int
    n_valid: int
    aggregation: str
    measurement_definition: str
    version: str
    contributions: tuple[Mapping[str, Any], ...] = ()
    eligible_observation_ids: tuple[str, ...] = ()
    excluded: tuple[Mapping[str, Any], ...] = ()
    superseded: tuple[Mapping[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric_key": self.metric_key,
            "phase": self.phase,
            "value": self.value,
            "unit": self.unit,
            "quality": self.quality,
            "status": self.status,
            "reason": self.reason,
            "n_required": self.n_required,
            "n_valid": self.n_valid,
            "aggregation": self.aggregation,
            "measurement_definition": self.measurement_definition,
            "version": self.version,
            "contributions": jsonable(self.contributions),
            "eligible_observation_ids": list(self.eligible_observation_ids),
            "excluded": jsonable(self.excluded),
            "superseded": jsonable(self.superseded),
        }


@dataclass(frozen=True)
class ReferenceSnapshot:
    """Immutable as-of personal-reference snapshot.

    ``record`` is the A01 ``reference_snapshot`` record for validation /
    serialization.  ``metrics`` and ``to_a00_context()`` carry the richer
    contribution versions, measurement definition, condition comparability
    and text reasons that the frozen contract record cannot hold.
    """

    snapshot_id: str
    revision: int
    snapshot_version: str
    algorithm_version: str
    as_of_ms: float
    subject_id: str
    context_key: str
    condition_profile: str
    conditions: Mapping[str, Any]
    comparability: Mapping[str, Any]
    metrics: Mapping[str, MetricReference]
    entries: tuple[Mapping[str, Any], ...]
    record: Mapping[str, Any]
    visible_history: tuple[Mapping[str, Any], ...] = ()
    context_view: Mapping[str, Any] = field(default_factory=dict)

    # convenient aliases for downstream consumers -------------------------
    @property
    def reference_snapshot_id(self) -> str:
        return self.snapshot_id

    @property
    def reference_revision(self) -> int:
        return self.revision

    @property
    def as_of(self) -> float:
        return self.as_of_ms

    @property
    def values(self) -> Mapping[str, float | None]:
        return self.context_view["values"]

    @property
    def statuses(self) -> Mapping[str, str]:
        return self.context_view["statuses"]

    @property
    def units(self) -> Mapping[str, str]:
        return self.context_view["units"]

    @property
    def reasons(self) -> Mapping[str, str | None]:
        return self.context_view["reasons"]

    def metric(self, metric_key: str) -> MetricReference | None:
        return self.metrics.get(metric_key)

    def value(self, metric_key: str) -> float | None:
        item = self.metrics.get(metric_key)
        return None if item is None else item.value

    def __getitem__(self, key: str) -> Any:
        return self.context_view[key]

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_version": self.snapshot_version,
            "algorithm_version": self.algorithm_version,
            "snapshot_id": self.snapshot_id,
            "revision": self.revision,
            "as_of_ms": self.as_of_ms,
            "subject_id": self.subject_id,
            "context_key": self.context_key,
            "condition_profile": self.condition_profile,
            "conditions": jsonable(self.conditions),
            "comparability": jsonable(self.comparability),
            "values": {key: item.value for key, item in self.metrics.items()},
            "statuses": {key: item.status for key, item in self.metrics.items()},
            "units": {key: item.unit for key, item in self.metrics.items()},
            "reasons": {key: item.reason for key, item in self.metrics.items()},
            "measurement_definitions": {
                key: item.measurement_definition for key, item in self.metrics.items()
            },
            "contributing_event_versions": {
                key: [row["event_version"] for row in item.contributions]
                for key, item in self.metrics.items()
            },
            "metrics": {key: item.to_dict() for key, item in self.metrics.items()},
            "entries": jsonable(self.entries),
            "visible_history": jsonable(self.visible_history),
            "record": jsonable(self.record),
        }

    def to_a00_context(self) -> dict[str, Any]:
        """Copy the frozen view accepted by A00's ``reference_snapshot`` context."""

        return jsonable(self.context_view)

    def to_record(self) -> dict[str, Any]:
        """Copy the A01 ``reference_snapshot`` record for schema validation."""

        return jsonable(self.record)


@dataclass(frozen=True)
class ReferenceUpdate:
    accepted: bool
    status: str
    reason: str | None
    session_id: str | None
    rep_id: str | None
    accepted_observations: tuple[str, ...] = ()
    superseded_observations: tuple[str, ...] = ()
    rejected_observations: tuple[Mapping[str, Any], ...] = ()
    watermark_ms: float | None = None
    epoch: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "status": self.status,
            "reason": self.reason,
            "session_id": self.session_id,
            "rep_id": self.rep_id,
            "accepted_observations": list(self.accepted_observations),
            "superseded_observations": list(self.superseded_observations),
            "rejected_observations": jsonable(self.rejected_observations),
            "watermark_ms": self.watermark_ms,
            "epoch": self.epoch,
        }


@dataclass(frozen=True)
class FeedbackDecision:
    status: str
    reason: str | None
    feedback: Mapping[str, Any] | None
    candidates: tuple[Mapping[str, Any], ...]
    selected: str | None
    selected_evidence_ids: tuple[str, ...]
    cooldown: Mapping[str, Any]
    evaluated_at_ms: float
    dedupe_key: str | None
    review_prompt: Mapping[str, Any] | None = None
    duplicate: bool = False
    snapshot_id: str | None = None
    message_id: str | None = None
    session_id: str | None = None
    set_id: str | None = None
    rep_ordinal: int | None = None
    input_digest: str | None = None

    @property
    def issued(self) -> bool:
        return self.feedback is not None and not self.duplicate

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "feedback": jsonable(self.feedback) if self.feedback is not None else None,
            "candidates": jsonable(self.candidates),
            "selected": self.selected,
            "selected_evidence_ids": list(self.selected_evidence_ids),
            "cooldown": jsonable(self.cooldown),
            "evaluated_at_ms": self.evaluated_at_ms,
            "dedupe_key": self.dedupe_key,
            "review_prompt": jsonable(self.review_prompt) if self.review_prompt is not None else None,
            "duplicate": self.duplicate,
            "snapshot_id": self.snapshot_id,
            "message_id": self.message_id,
            "session_id": self.session_id,
            "set_id": self.set_id,
            "rep_ordinal": self.rep_ordinal,
            "input_digest": self.input_digest,
        }


@dataclass(frozen=True)
class ReviewResult:
    review_id: str
    feedback_id: str | None
    status: str
    reasons: tuple[str, ...]
    scope: str
    target_metric: str
    unit: str
    aggregation: str
    pre_window: Mapping[str, Any]
    post_window: Mapping[str, Any]
    changes: Mapping[str, Any]
    mdc: Mapping[str, Any] | None
    mdc_valid: bool
    mdc_issues: tuple[str, ...]
    comparability: Mapping[str, Any]
    source_set_ids: tuple[str, ...]
    prompt_set_id: str | None
    causal_claim: bool = False
    notes: tuple[str, ...] = ()
    assessed_at_ms: float | None = None

    @property
    def improved(self) -> bool | None:
        if self.status in {"short_term_improvement_observed", "next_set_maintenance_observed"}:
            return True
        if self.status == "not_confirmed":
            return False
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "review_id": self.review_id,
            "feedback_id": self.feedback_id,
            "status": self.status,
            "reasons": list(self.reasons),
            "scope": self.scope,
            "target_metric": self.target_metric,
            "unit": self.unit,
            "aggregation": self.aggregation,
            "pre_window": jsonable(self.pre_window),
            "post_window": jsonable(self.post_window),
            "changes": jsonable(self.changes),
            "mdc": jsonable(self.mdc) if self.mdc is not None else None,
            "mdc_valid": self.mdc_valid,
            "mdc_issues": list(self.mdc_issues),
            "comparability": jsonable(self.comparability),
            "source_set_ids": list(self.source_set_ids),
            "prompt_set_id": self.prompt_set_id,
            "causal_claim": self.causal_claim,
            "notes": list(self.notes),
            "assessed_at_ms": self.assessed_at_ms,
        }


@dataclass(frozen=True)
class LedgerTransition:
    operation: str
    status: str
    accepted: bool
    changed: bool
    session_id: str | None
    epoch: int
    reason: str | None = None
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "status": self.status,
            "accepted": self.accepted,
            "changed": self.changed,
            "session_id": self.session_id,
            "epoch": self.epoch,
            "reason": self.reason,
            "diagnostics": jsonable(self.diagnostics),
        }


__all__ = [
    "FeedbackDecision",
    "LedgerTransition",
    "MetricReference",
    "ReferenceSnapshot",
    "ReferenceUpdate",
    "ReviewResult",
]
