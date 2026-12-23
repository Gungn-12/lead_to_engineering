"""A15 same-side coordination and bilateral upper-arm pairing.

Public compute entries (contract names):
    shoulder_arm_metrics(pair)
    pair_bilateral(left, right, mode="synchronous", limits=None)
    decompose_delays(pair, uncertainty=None)

Stateful extension for duplicate/revision/session/stream/reset handling:
    CoordinationLedger

A15 only proposes relationships and emits A01 ``evidence`` receipts.  A09 is
the sole writer of repetition counts and ``bilateral_group`` records.
"""

from .config import PairingLimits, parameter_provenance, read_config, resolve_limits
from .delays import decompose_delays
from .errors import (
    CoordinationConflictError,
    CoordinationError,
    CoordinationInputError,
    CoordinationSessionError,
    CoordinationWatermarkError,
)
from .models import (
    BilateralMatch,
    DelayDecomposition,
    GatedDifference,
    PairingResult,
    ShoulderArmMetrics,
    SideEvent,
    UnpairedEvent,
)
from .pairing import pair_bilateral
from .state import CoordinationLedger, CoordinationSnapshot, CoordinationUpdate
from .synergy import shoulder_arm_metrics

__version__ = "A15-B6-R1"
ALGORITHM_VERSION = "A15-B6-R1"
CONFIG_VERSION = "A15-CFG-B6-R1"
CONTRACT_SCHEMA_VERSION = "1.0.0"

__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "CONTRACT_SCHEMA_VERSION",
    "BilateralMatch",
    "CoordinationConflictError",
    "CoordinationError",
    "CoordinationInputError",
    "CoordinationLedger",
    "CoordinationSessionError",
    "CoordinationSnapshot",
    "CoordinationUpdate",
    "CoordinationWatermarkError",
    "DelayDecomposition",
    "GatedDifference",
    "PairingLimits",
    "PairingResult",
    "ShoulderArmMetrics",
    "SideEvent",
    "UnpairedEvent",
    "decompose_delays",
    "pair_bilateral",
    "parameter_provenance",
    "read_config",
    "resolve_limits",
    "shoulder_arm_metrics",
]
