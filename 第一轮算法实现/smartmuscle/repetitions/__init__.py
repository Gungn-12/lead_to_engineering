"""SmartMuscle A09: split consecutive repetitions and unified counting.

Public A01-frozen entries
-------------------------
``ingest_candidates(main, flex, vision, evidence) -> LedgerResult``
``resolve_pending(watermark) -> LedgerResult``
``active_reps() -> ActiveRepsView`` (events, replacement records, notices)

These module-level functions delegate to a process-local default
:class:`RepetitionLedger`; use :class:`RepetitionLedger` directly for isolated
state.  Both expose the same three method names.  A09 exclusively owns
``countable`` / active leaves / the replacement tree and emits only
``earliest_affected_ms`` + ``affected_ids`` to A00.

Minimal call::

    from smartmuscle.repetitions import RepetitionLedger
    ledger = RepetitionLedger(session_id="sess-demo", set_id="set-demo")
    result = ledger.ingest_candidates(main=[{"id": "c1", "side": "right",
                                             "start_ms": 0.0, "end_ms": 1000.0,
                                             "available_at_ms": 1100.0}])
    assert result.counts.completed_roundtrip == 1
    assert ledger.active_reps()[0].id == "rep-c1"
"""

from __future__ import annotations

from .config import (
    BRANCHES,
    CONFIG_VERSION,
    DEFAULT_CONFIG_PATH,
    MODULE_VERSION,
    RepetitionConfig,
    config_from_mapping,
    load_config,
)
from .errors import (
    CandidateInputError,
    CandidateOriginConflict,
    CandidateRevisionConflict,
    CandidateRevisionOrderError,
    EvidenceConflictError,
    LedgerResetError,
    RepetitionError,
    SessionMismatchError,
    WatermarkInputError,
    WatermarkOrderError,
)
from .evidence import (
    EVIDENCE_FAMILIES,
    NormalizedEvidence,
    classify_evidence,
    evidence_digest,
    normalize_evidence,
)
from .historical import (
    HISTORICAL_EVENT_DETAIL,
    HISTORICAL_SPLIT_CSV,
    MAIN_MODE,
    check_expected,
    read_event_detail,
    replay_historical_split,
)
from .grouping import (
    CandidateCluster,
    ORIGINS,
    VALID_SIDES,
    cluster_observations,
    collapse_copies,
    copy_key,
    make_event_id,
    normalize_candidate,
    sanitize_id_token,
)
from .ledger import (
    RepetitionLedger,
    active_reps,
    configure,
    get_default_ledger,
    ingest_candidates,
    ingest_pairing_receipts,
    ingest_visual_candidates,
    replan_pairing_receipts,
    resolve_pending,
)
from .models import (
    ActiveRepsView,
    AlternatingRelation,
    BilateralGroup,
    COUNT_CLASSES,
    CountSummary,
    HandoffRecord,
    LedgerResult,
    RepetitionEvent,
    RecomputeNotice,
    ReplacementRecord,
    SCHEMA_VERSION,
    SourceObservation,
)
from .splitting import (
    DEPLOYMENT_BRANCH,
    GATE_ALLOW,
    GATE_PENDING,
    GATE_REFUSE_INDETERMINATE,
    GATE_REFUSE_UNCALIBRATED,
    GATE_TOP_HOLD,
    HISTORICAL_BRANCH,
    Gap,
    GateOutcome,
    HistoricalSplit,
    evaluate_gap_gate,
    evidence_matches_gap,
    flex_gaps_from_intervals,
    historical_split_interval,
)

__all__ = [
    "BRANCHES",
    "CONFIG_VERSION",
    "DEFAULT_CONFIG_PATH",
    "MODULE_VERSION",
    "RepetitionConfig",
    "config_from_mapping",
    "load_config",
    "CandidateInputError",
    "CandidateOriginConflict",
    "CandidateRevisionConflict",
    "CandidateRevisionOrderError",
    "EvidenceConflictError",
    "LedgerResetError",
    "RepetitionError",
    "SessionMismatchError",
    "WatermarkInputError",
    "WatermarkOrderError",
    "EVIDENCE_FAMILIES",
    "NormalizedEvidence",
    "classify_evidence",
    "evidence_digest",
    "normalize_evidence",
    "CandidateCluster",
    "ORIGINS",
    "VALID_SIDES",
    "cluster_observations",
    "collapse_copies",
    "copy_key",
    "make_event_id",
    "normalize_candidate",
    "sanitize_id_token",
    "RepetitionLedger",
    "active_reps",
    "configure",
    "get_default_ledger",
    "ingest_candidates",
    "ingest_pairing_receipts",
    "ingest_visual_candidates",
    "replan_pairing_receipts",
    "resolve_pending",
    "ActiveRepsView",
    "AlternatingRelation",
    "BilateralGroup",
    "COUNT_CLASSES",
    "CountSummary",
    "HandoffRecord",
    "LedgerResult",
    "RepetitionEvent",
    "RecomputeNotice",
    "ReplacementRecord",
    "SCHEMA_VERSION",
    "SourceObservation",
    "DEPLOYMENT_BRANCH",
    "GATE_ALLOW",
    "GATE_PENDING",
    "GATE_REFUSE_INDETERMINATE",
    "GATE_REFUSE_UNCALIBRATED",
    "GATE_TOP_HOLD",
    "HISTORICAL_BRANCH",
    "Gap",
    "GateOutcome",
    "HistoricalSplit",
    "evaluate_gap_gate",
    "evidence_matches_gap",
    "flex_gaps_from_intervals",
    "historical_split_interval",
    "HISTORICAL_EVENT_DETAIL",
    "HISTORICAL_SPLIT_CSV",
    "MAIN_MODE",
    "check_expected",
    "read_event_detail",
    "replay_historical_split",
]
