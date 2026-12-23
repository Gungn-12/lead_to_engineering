"""SmartMuscle A13: visual kinematics and range-of-motion achievement.

Frozen A01 entry names (proposed signatures, contract 1.0.0):

* ``extract_trajectory(frames, view, side)`` -> :class:`Trajectory`
* ``visual_candidates(trajectory)`` -> :class:`VisualCandidateSet`
* ``assess_rom(rep, target, trajectory)`` -> :class:`RomResult`
* ``summarize_rom(results)`` -> :class:`RomSummary`

All four are pure functions: no module-level mutable state, no reset needed.
``VisionLedger`` is an optional explicit state owner for repeated messages,
session switching, stream reset and out-of-order arrival; A09 remains the
sole owner of countable events and the replacement tree.

Minimal call::

    from smartmuscle.vision import extract_trajectory, visual_candidates
    traj = extract_trajectory(frames, "side", "right")
    found = visual_candidates(traj)
    for candidate in found.candidates:      # A01 candidate, tentative, countable=False
        ledger.ingest_visual_candidates([candidate], evidence=found.evidence)
"""

from __future__ import annotations

from .candidates import visual_candidates
from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    DEFAULT_CONFIG_PATH,
    MODULE_VERSION,
    SCHEMA_VERSION,
    VisionConfig,
    config_from_mapping,
    config_to_dict,
    load_config,
)
from .errors import VisionInputError
from .ledger import VisionLedger
from .rom import assess_rom, summarize_rom
from .specs import (
    ACTION_METRIC,
    ACTION_VIEWS,
    A10_CLASSES,
    METRIC_FIELDS,
    SIGNAL_CYCLE,
    SIGNAL_QUALIFIED_PROJECTIONS,
    normalize_side,
    normalize_view,
)
from .trajectory import coerce_trajectory, extract_trajectory
from .types import (
    RomResult,
    RomSummary,
    Trajectory,
    VisionLedgerResult,
    VisualCandidateSet,
)

__all__ = [
    "extract_trajectory",
    "visual_candidates",
    "assess_rom",
    "summarize_rom",
    "VisionLedger",
    "Trajectory",
    "VisualCandidateSet",
    "RomResult",
    "RomSummary",
    "VisionLedgerResult",
    "VisionConfig",
    "VisionInputError",
    "load_config",
    "config_from_mapping",
    "config_to_dict",
    "normalize_view",
    "normalize_side",
    "coerce_trajectory",
    "METRIC_FIELDS",
    "SIGNAL_CYCLE",
    "SIGNAL_QUALIFIED_PROJECTIONS",
    "ACTION_METRIC",
    "ACTION_VIEWS",
    "A10_CLASSES",
    "MODULE_VERSION",
    "CONFIG_VERSION",
    "ALGORITHM_VERSION",
    "SCHEMA_VERSION",
    "DEFAULT_CONFIG_PATH",
]
