"""A10 five-action classification and historical EMG+FLEX backup baseline.

Public pure entries
-------------------
``train_classifier(fold, features)``
    Fit one A10 random forest using only the supplied training fold.
``extract_features(rep, signals, profile)``
    Extract exact ordered features with units and provenance.
``classify_rep(rep, signals, availability, models)``
    Return class, label-keyed probabilities, selected path and conflict flags.
``classify_for_a11(...)``
    Return the plain JSON-safe predicted-class payload for A11.

Historical offline reproduction lives in the same package's L/LR profiles and
``classify_historical_given``; those names are intentionally not reachable as a
deployment fallback from ``classify_rep``.  Batch 5 adds retrained frozen
``EMG_FLEX_WS`` whole-session backup models (model version 2.0.0) built with
the delivered A07 ``whole_session_features`` provider, and consumes A06
``PoseReview`` evidence via ``review=`` / ``apply_a06_review``.  The primary
A10 class is retained; A06's delivered historical same-fold report is negative.
"""

from .errors import (
    ClassificationError,
    CompatibilityIssue,
    FeatureInputError,
    ModelArtifactError,
    ModelCompatibilityError,
)
from .features import (
    electromechanical_diagnostics,
    extract_features,
    has_signal,
    imu_column_count,
)
from .model import (
    RF_PARAMETERS,
    a01_model_manifest,
    load_classifier_model,
    save_classifier_model,
    train_classifier,
)
from .routing import (
    PATH_GIVEN_HISTORICAL,
    PATH_IMU6,
    PATH_IMU9,
    PATH_WHOLESESSION,
    apply_a06_review,
    classify_for_a11,
    classify_historical_given,
    classify_rep,
    default_a07_feature_provider,
)
from .specs import (
    BIN_MS,
    BP_NAMES,
    B_NAMES,
    CLASSES,
    CLASS_INDEX,
    DEPLOYMENT_MDF_PROFILE,
    EMG_SAMPLES_PER_BIN,
    FEATURE_SPECS,
    FLEX_BASELINE_SAMPLES,
    HISTORY_MDF_PROFILE,
    L_NAMES,
    LR_NAMES,
    MODULE_VERSION,
    P_NAMES,
    R_NAMES,
    SP_NAMES,
    S_NAMES,
    FeatureSpec,
    dimension,
    feature_names,
    feature_units,
    get_feature_spec,
)
from .types import (
    ClassificationResult,
    ClassifierModel,
    FeatureTable,
    FeatureVector,
    SignalAvailability,
    compatibility_issues,
    ensure_compatible,
)

__version__ = MODULE_VERSION
__contract_version__ = "1.0.0"

__all__ = [
    "BIN_MS",
    "BP_NAMES",
    "B_NAMES",
    "CLASSES",
    "CLASS_INDEX",
    "ClassificationError",
    "ClassificationResult",
    "ClassifierModel",
    "CompatibilityIssue",
    "DEPLOYMENT_MDF_PROFILE",
    "EMG_SAMPLES_PER_BIN",
    "FEATURE_SPECS",
    "FLEX_BASELINE_SAMPLES",
    "FeatureInputError",
    "FeatureSpec",
    "FeatureTable",
    "FeatureVector",
    "HISTORY_MDF_PROFILE",
    "L_NAMES",
    "LR_NAMES",
    "MODULE_VERSION",
    "ModelArtifactError",
    "ModelCompatibilityError",
    "PATH_GIVEN_HISTORICAL",
    "PATH_IMU6",
    "PATH_IMU9",
    "PATH_WHOLESESSION",
    "P_NAMES",
    "R_NAMES",
    "RF_PARAMETERS",
    "SP_NAMES",
    "S_NAMES",
    "SignalAvailability",
    "a01_model_manifest",
    "apply_a06_review",
    "classify_for_a11",
    "classify_historical_given",
    "classify_rep",
    "default_a07_feature_provider",
    "compatibility_issues",
    "dimension",
    "electromechanical_diagnostics",
    "ensure_compatible",
    "extract_features",
    "feature_names",
    "feature_units",
    "get_feature_spec",
    "has_signal",
    "imu_column_count",
    "load_classifier_model",
    "save_classifier_model",
    "train_classifier",
]
