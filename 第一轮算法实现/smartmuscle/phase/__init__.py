"""SmartMuscle A11: turn points and the separate four-stage extension.

Required public entries (A01-frozen names)
------------------------------------------
``turn_candidates(rep, signals)``
    Fit and compare the historical single-turn candidates, or with
    ``strategy="extended"`` retain them and add the explicitly unvalidated
    adaptive/sign/plateau route.
``resolve_phases(rep, candidates, predicted_class, vision)``
    Select the eligible turn, return boundaries/phases/pending status and a
    half-open phase representation suitable for conversion to A01 records.

The historical and extended routes use distinct strategy and candidate names.
No plan boundary, plan label, file-path class token or future sample is read
by the predictors.  ``PhaseLedger`` is the optional explicit owner for
duplicate messages, revisions, session switch, ordering and stream reset.
"""

from .config import (
    ALGORITHM_VERSION,
    CLASS_NAMES,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG,
    MODULE_VERSION,
    TURN_STRATEGIES,
    PhaseConfig,
    config_from_mapping,
    load_config,
)
from .core import turn_candidates
from .errors import PhaseError, PhaseInputError, PhaseStateError
from .resolver import resolve_phases
from .signals import PhaseGrid, build_grid, rep_identity, rep_interval
from .state import PhaseLedger, PhaseLedgerResult
from .types import (
    AxisEstimate,
    BoundaryEstimate,
    GridDiagnostics,
    PhaseInterval,
    PhaseResolution,
    RestIntervalView,
    TurnCandidate,
    TurnCandidates,
)
from .vision import (
    ElbowTrajectory,
    VisionEvaluation,
    coerce_elbow_trajectory,
    evaluate_elbow_minimum,
)

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "ALGORITHM_VERSION",
    "AxisEstimate",
    "BoundaryEstimate",
    "CLASS_NAMES",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG",
    "ElbowTrajectory",
    "GridDiagnostics",
    "MODULE_VERSION",
    "PhaseConfig",
    "PhaseError",
    "PhaseGrid",
    "PhaseInputError",
    "PhaseInterval",
    "PhaseLedger",
    "PhaseLedgerResult",
    "PhaseResolution",
    "PhaseStateError",
    "RestIntervalView",
    "TURN_STRATEGIES",
    "TurnCandidate",
    "TurnCandidates",
    "VisionEvaluation",
    "build_grid",
    "coerce_elbow_trajectory",
    "config_from_mapping",
    "evaluate_elbow_minimum",
    "load_config",
    "rep_identity",
    "rep_interval",
    "resolve_phases",
    "turn_candidates",
]
