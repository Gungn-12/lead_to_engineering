"""A05 · EMG quality and contact-artifact screening (batch 3).

Public entry points owned by this module
----------------------------------------
``screen_stream(chunk, state)``
    Pure-causal T1 heuristic trailing-window risk snapshot.
``assess_rep(raw, rep, model)``
    Offline given-segment (or explicitly matching auto-boundary) probability
    and limited affected-metric directive.
``fit_quality(fold, feature_set)``
    Fit one 80-tree, seed-20261219 Random Forest for a prepared training fold.
``assess_auto_rep(raw, auto_segment, model)``
    Reserved fourth-batch A09 automatic-segment recheck hook.  Current given
    baseline models are refused there by boundary-source check.

The public evidence levels are deliberately separate: saved-waveform
retraining for the historical given-segment baseline, and an unvalidated
synthetic/causal-only T1 screen.  The T1 score never inherits the offline AP.
"""
from __future__ import annotations

from .assessment import RepAssessment, assess_auto_rep, assess_rep, reassess_auto_rep
from .causal import EmgChunk, StreamScreenResult, StreamState, screen_stream
from .constants import (
    CAUSAL_FEATURE_VERSION,
    CAUSAL_PARAMS,
    CONTRACT_VERSION,
    FEATURE_NAMES_9,
    FEATURE_SETS,
    FEATURE_UNITS_9,
    FEATURE_VERSION,
    MODULE_VERSION,
    MODEL_VERSION,
    PROTECTED_METRIC_KEYS,
    RESTRICTED_METRIC_KEYS,
    BASELINE_PARAMS,
)
from .features import (
    FeatureVector,
    extract_features,
    extract_given_segment_features,
    slice_emg_segment,
)
from .models import (
    CONFIG_SHA256,
    QualityModel,
    TrainingFold,
    fit_quality,
    load_quality_model,
    save_quality_model,
)
from .records import result_to_evidence_record, to_quality_flag_record
from .restrictions import (
    AffectedMetricsDirective,
    NO_EFFECT,
    is_protected_metric,
    is_restricted_metric,
    pause_emg_comparisons,
)
from .types import AutoSegment, RawRecording, RepWindow, TimeWindow

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "AffectedMetricsDirective",
    "AutoSegment",
    "BASELINE_PARAMS",
    "CAUSAL_FEATURE_VERSION",
    "CAUSAL_PARAMS",
    "CONFIG_SHA256",
    "CONTRACT_VERSION",
    "EmgChunk",
    "FEATURE_NAMES_9",
    "FEATURE_SETS",
    "FEATURE_UNITS_9",
    "FEATURE_VERSION",
    "FeatureVector",
    "MODEL_VERSION",
    "MODULE_VERSION",
    "NO_EFFECT",
    "PROTECTED_METRIC_KEYS",
    "QualityModel",
    "RESTRICTED_METRIC_KEYS",
    "RawRecording",
    "RepAssessment",
    "RepWindow",
    "StreamScreenResult",
    "StreamState",
    "TimeWindow",
    "TrainingFold",
    "assess_auto_rep",
    "assess_rep",
    "extract_features",
    "extract_given_segment_features",
    "fit_quality",
    "is_protected_metric",
    "is_restricted_metric",
    "load_quality_model",
    "pause_emg_comparisons",
    "reassess_auto_rep",
    "result_to_evidence_record",
    "save_quality_model",
    "to_quality_flag_record",
    "screen_stream",
    "slice_emg_segment",
]
