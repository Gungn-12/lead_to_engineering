"""SmartMuscle A16: personal references and deterministic feedback arbitration.

Batch 6 round 1 public entries::

    get_reference(context, as_of)            -> immutable ReferenceSnapshot
    decide_feedback(rep, evidence, history)  -> at most one FeedbackDecision
    update_reference(rep)                    -> ReferenceUpdate (via ledger state)
    review_response(prompt, subsequent_reps) -> ReviewResult

The four frozen-name entries are pure functions.  ``CoachingLedger`` is the
explicit optional state owner for reference history, append-only prompt log
and message idempotency.  No state is held at module level.
"""

from __future__ import annotations

from .adapters import (
    bilateral_onset_evidence,
    compensation_evidence,
    review_rep_from_vision,
    rom_evidence,
    tempo_evidence,
)
from .arbitration import decide_feedback
from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    MODULE_VERSION,
    SNAPSHOT_VERSION,
    CandidateSpec,
    CoachingConfig,
    config_from_mapping,
    config_to_dict,
    load_config,
)
from .conditions import build_context_key, condition_key_document
from .errors import CoachingInputError
from .cycle import CoachingCycleResult, run_coaching_cycle
from .ledger import CoachingLedger, update_reference
from .reference import get_reference, normalize_observation
from .review import review_response
from .types import (
    FeedbackDecision,
    LedgerTransition,
    MetricReference,
    ReferenceSnapshot,
    ReferenceUpdate,
    ReviewResult,
)

__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "MODULE_VERSION",
    "SNAPSHOT_VERSION",
    "CandidateSpec",
    "CoachingConfig",
    "CoachingCycleResult",
    "CoachingInputError",
    "CoachingLedger",
    "FeedbackDecision",
    "LedgerTransition",
    "MetricReference",
    "ReferenceSnapshot",
    "ReferenceUpdate",
    "ReviewResult",
    "build_context_key",
    "bilateral_onset_evidence",
    "compensation_evidence",
    "condition_key_document",
    "config_from_mapping",
    "config_to_dict",
    "decide_feedback",
    "get_reference",
    "load_config",
    "normalize_observation",
    "review_rep_from_vision",
    "rom_evidence",
    "run_coaching_cycle",
    "tempo_evidence",
    "review_response",
    "update_reference",
]
