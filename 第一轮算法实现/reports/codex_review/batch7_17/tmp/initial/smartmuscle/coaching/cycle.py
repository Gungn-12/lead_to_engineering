"""A16 round-2 orchestration: get history -> decide -> update, never reordered.

``run_coaching_cycle`` is a thin explicit order guard around one current
repetition.  It does not add hidden state or a scheduler: the caller passes
the explicit ``CoachingLedger``.  Steps are always:

1. ``get_reference(context, as_of_ms)`` returns the frozen historical
   snapshot (before this repetition is visible/confirmed).
2. ``evidence_factory(snapshot)`` (or the supplied evidence) and
   ``decide_feedback`` judge the current repetition against that snapshot.
3. Only after the decision, and only when not frozen/pending/invalid, the
   supplied update rep is handed to ``update_reference``.  A suspected merge
   or pending confirmation never updates the reference.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .errors import CoachingInputError
from .ledger import CoachingLedger
from .types import FeedbackDecision, ReferenceSnapshot, ReferenceUpdate

_BLOCKING_STATUSES = {"frozen_suspected_merge", "pending_confirmation", "not_eligible"}


@dataclass(frozen=True)
class CoachingCycleResult:
    snapshot: ReferenceSnapshot
    decision: FeedbackDecision
    reference_update: ReferenceUpdate | None
    skipped_update_reason: str | None
    order: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot": self.snapshot.to_dict(),
            "decision": self.decision.to_dict(),
            "reference_update": self.reference_update.to_dict()
            if self.reference_update is not None
            else None,
            "skipped_update_reason": self.skipped_update_reason,
            "order": list(self.order),
        }


def run_coaching_cycle(
    ledger: CoachingLedger,
    context: Mapping[str, Any],
    as_of_ms: float,
    rep: Mapping[str, Any],
    evidence: Any = None,
    *,
    evidence_factory: Callable[[ReferenceSnapshot], Any] | None = None,
    update_rep: Mapping[str, Any] | None = None,
    history: Any = None,
) -> CoachingCycleResult:
    """Run one repetition in the required causal order.

    ``evidence_factory`` is called with the just-frozen snapshot, so a real
    A14/A13 adapter can compute the current performance only from that
    snapshot.  The reference update (if any) happens after the decision and
    is skipped when the decision is frozen/pending/invalid.
    """

    if not isinstance(ledger, CoachingLedger):
        raise CoachingInputError("invalid_ledger", "run_coaching_cycle needs an explicit CoachingLedger")
    if evidence_factory is not None and evidence is not None:
        raise CoachingInputError(
            "ambiguous_evidence", "pass evidence or evidence_factory, not both"
        )

    snapshot = ledger.get_reference(context, as_of_ms)          # 1. history first
    resolved_evidence = (
        evidence_factory(snapshot) if evidence_factory is not None else evidence
    )
    decision = ledger.decide_feedback(                     # 2. judge current
        rep,
        resolved_evidence if resolved_evidence is not None else [],
        history=history,
        snapshot=snapshot,
    )

    if update_rep is None:                                     # no update requested
        return CoachingCycleResult(
            snapshot=snapshot,
            decision=decision,
            reference_update=None,
            skipped_update_reason=None,
            order=("get_reference", "decide_feedback"),
        )
    if decision.status in _BLOCKING_STATUSES:
        return CoachingCycleResult(
            snapshot=snapshot,
            decision=decision,
            reference_update=None,
            skipped_update_reason=decision.reason or decision.status,
            order=("get_reference", "decide_feedback", "update_reference_skipped"),
        )

    update = ledger.update_reference(update_rep)             # 3. update last
    return CoachingCycleResult(
        snapshot=snapshot,
        decision=decision,
        reference_update=update,
        skipped_update_reason=None,
        order=("get_reference", "decide_feedback", "update_reference"),
    )


__all__ = ["CoachingCycleResult", "run_coaching_cycle"]
