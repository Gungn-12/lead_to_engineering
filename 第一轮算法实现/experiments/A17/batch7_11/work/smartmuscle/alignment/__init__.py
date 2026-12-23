"""SmartMuscle A12: onset timing (07) and same-progress alignment (08).

Frozen A01 entry names (contract 1.0.0)::

    estimate_onsets(native, quality, delays)   -> OnsetResult
    fit_progress(valid_reps)                   -> ProgressMapping
    project_features(mapping, features)        -> ProjectionResult

All three are pure functions (no module-level mutable state, no reset).
``OnsetLedger`` is an optional explicit state owner for duplicate messages,
session/set switching, stream reset and out-of-order arrival.

Evidence: deterministic synthetic signals + the saved A07 feature sample and
A11 phase output; not a real-device independent validation and not a claim of
reproducing an unspecified LCH formula.
"""

from __future__ import annotations

from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG_PATH,
    MODULE_VERSION,
    SCHEMA_VERSION,
    AlignmentConfig,
    config_from_mapping,
    config_to_dict,
    load_config,
    parameters_frozen,
    replace_config,
    unfrozen_parameters,
)
from .errors import (
    AlignmentConfigError,
    AlignmentError,
    AlignmentInputError,
    AlignmentStateError,
)
from .garch import (
    LIKELIHOOD_DEFINITION,
    detect_emg_onset_garch,
    garch_variance_series,
    validate_garch_params,
)
from .onsets import estimate_onsets, parse_delays, parse_quality, time_difference
from .progress import fit_progress
from .projection import project_features
from .state import OnsetLedger
from .types import (
    DIFFERENCE_INTERPRETATION,
    PROGRESS_INTERPRETATION,
    ChannelOnset,
    Detection,
    EnvelopeProjection,
    GarchOnsetResult,
    GarchRecursionResult,
    OnsetLedgerResult,
    OnsetResult,
    ProgressMapping,
    ProgressTemplate,
    ProjectionResult,
    RepProgressMap,
    RepProjection,
    SpectralScalarProjection,
    TimeDifference,
)

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "ALGORITHM_VERSION",
    "AlignmentConfig",
    "AlignmentConfigError",
    "AlignmentError",
    "AlignmentInputError",
    "AlignmentStateError",
    "ChannelOnset",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG_PATH",
    "DIFFERENCE_INTERPRETATION",
    "Detection",
    "EnvelopeProjection",
    "GarchOnsetResult",
    "GarchRecursionResult",
    "LIKELIHOOD_DEFINITION",
    "MODULE_VERSION",
    "OnsetLedger",
    "OnsetLedgerResult",
    "OnsetResult",
    "PROGRESS_INTERPRETATION",
    "ProgressMapping",
    "ProgressTemplate",
    "ProjectionResult",
    "RepProgressMap",
    "RepProjection",
    "SCHEMA_VERSION",
    "SpectralScalarProjection",
    "TimeDifference",
    "config_from_mapping",
    "config_to_dict",
    "detect_emg_onset_garch",
    "estimate_onsets",
    "fit_progress",
    "garch_variance_series",
    "load_config",
    "parameters_frozen",
    "parse_delays",
    "parse_quality",
    "project_features",
    "replace_config",
    "time_difference",
    "unfrozen_parameters",
    "validate_garch_params",
]
