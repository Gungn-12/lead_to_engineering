"""SmartMuscle A14: target tempo, velocity loss and external gravity moment.

Frozen A01 entry names (contract 1.0.0):

* ``assess_tempo(rep, goal, reference)`` -> :class:`TempoAssessment`
* ``estimate_velocity_loss(trajectory, reference)`` -> :class:`VelocityLossResult`
* ``review_moment(load, geometry, phases)`` -> :class:`MomentReview`

All three are pure functions: no module-level mutable state, no reset needed.
``PerformanceLedger`` is an optional explicit state owner for duplicate
messages, session switching, stream reset and out-of-order arrival; it never
updates an A16 reference.  ``build_reference_observation`` is the hand-off
mapping for A16's later ``update_reference`` call.
"""

from __future__ import annotations

from .candidate import (
    REQUIRED_CONFOUNDERS,
    decide_fatigue_candidate,
    normalize_confounders,
    normalize_mdf_trend,
)
from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG_PATH,
    MODULE_VERSION,
    SCHEMA_VERSION,
    PerformanceConfig,
    config_from_mapping,
    config_to_dict,
    load_config,
)
from .errors import PerformanceError, PerformanceInputError, PerformanceStateError
from .ledger import PerformanceLedger
from .moment import review_moment
from .observation import build_reference_observation
from .reference import ReferenceView, read_reference
from .tempo import TempoGoal, assess_tempo, parse_tempo_goal
from .types import (
    DISCLAIMER,
    MOMENT_UNIT,
    VELOCITY_METRIC_KEY,
    VELOCITY_UNIT,
    FatigueCandidate,
    LedgerResult,
    MetricValue,
    MomentReview,
    PeakRegion,
    ReferenceTrace,
    TempoAssessment,
    TempoPhaseDeviation,
    VelocityLossResult,
)
from .velocity import estimate_velocity_loss

__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG_PATH",
    "DISCLAIMER",
    "MOMENT_UNIT",
    "MODULE_VERSION",
    "PerformanceConfig",
    "PerformanceError",
    "PerformanceInputError",
    "PerformanceLedger",
    "PerformanceStateError",
    "REQUIRED_CONFOUNDERS",
    "ReferenceView",
    "SCHEMA_VERSION",
    "TempoGoal",
    "VELOCITY_METRIC_KEY",
    "VELOCITY_UNIT",
    "VelocityLossResult",
    "TempoAssessment",
    "TempoPhaseDeviation",
    "MetricValue",
    "ReferenceTrace",
    "MomentReview",
    "PeakRegion",
    "FatigueCandidate",
    "LedgerResult",
    "assess_tempo",
    "build_reference_observation",
    "config_from_mapping",
    "config_to_dict",
    "decide_fatigue_candidate",
    "estimate_velocity_loss",
    "load_config",
    "normalize_confounders",
    "normalize_mdf_trend",
    "parse_tempo_goal",
    "read_reference",
    "review_moment",
]

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION
