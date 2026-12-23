"""A05 stable identifiers, feature order and versioned analysis defaults.

The historical baseline configuration is a *reproduction* profile.  The T1
thresholds are an explicitly unvalidated causal-screening proposal; neither
set of numbers is silently tuned from held-out outcomes.
"""
from __future__ import annotations

CONTRACT_VERSION = "1.0.0"
MODULE_VERSION = "A05-B3-R1"
FEATURE_VERSION = "a05_given_segment.v1.0.0"
CAUSAL_FEATURE_VERSION = "a05_causal_screen.v1.0.0"
MODEL_VERSION = "1.0.0"

FEATURE_NAMES_9 = (
    "peak_abs",
    "rms",
    "crest_factor",
    "low_ratio_max",
    "low_ratio_median",
    "low_ratio_max_minus_median",
    "accel_vector_diff_norm_max",
    "flex_abs_step_diff_max",
    "flex_abs_span",
)
FEATURE_UNITS_9 = ("uV", "uV", "1", "1", "1", "1", "m/s^2", "ADC", "ADC")
FEATURE_SETS = (2, 6, 9)

# Historical prefixes, in exactly the order of 复算组合.py's quality row.
FEATURE_SET_SLICES = {
    2: slice(0, 2),  # amplitude only
    6: slice(0, 6),  # EMG spectrum/amplitude only
    9: slice(0, 9),  # joint EMG + IMU acceleration + FLEX
}

# Two family-level gates, not an assertion about any one downstream metric
# implementation.  Consumers match these prefixes; exact EMG-free outputs
# (A09 count, pace, video, encoder) are deliberately not in this list.
RESTRICTED_METRIC_KEYS = ("emg.local.*", "emg.cross_modal.*")
PROTECTED_METRIC_KEYS = ("rep.count", "rep.status", "pace.rhythm", "video.*", "encoder.*")

# Frozen values copied from the task's reproduction instruction.  The JSON
# config files under configs/A05 are byte-level descriptive snapshots of these
# code defaults; tests keep them aligned and record their SHA-256.
BASELINE_PARAMS = {
    "profile": "given_segment_historical_reproduction",
    "feature_version": FEATURE_VERSION,
    "sampling_rate_hz": 500.0,
    "emg_sample_period_ms": 2.0,
    "accel_sample_period_ms": 10.0,
    "flex_sample_period_ms": 20.0,
    "emg_slice": "ceil((a)/2):ceil((b)/2) (a,b integer session ms)",
    "demean_scope": "entire [a,b) segment",
    "window_samples": 100,
    "window_step_samples": 10,
    "window_rms": "unweighted RMS of mean-subtracted 100-sample windows",
    "power": "abs(rfft(window * symmetric_hann(100)))**2",
    "hann_kind": "symmetric",
    "low_band_bin_indices": [1, 2, 3],
    "low_band_denominator_bin_indices": [1, 42],
    "low_ratio": "sum(power[1:4]) / (sum(power[1:43]) + eps)",
    "epsilon": 1e-9,
    "low_power_floor": 1e-12,
    "peak_selection": "first window attaining max valid low ratio",
    "peak_center": "a + 20*i + 100 ms",
    "accel_slice": "accel[(t-100)//10:(t+100)//10, :3], right-exclusive, expected 20 rows",
    "flex_slice": "flex[(t-100)//20:(t+100)//20], right-exclusive, expected 10 values",
    "classifier": "RandomForestClassifier",
    "n_estimators": 80,
    "min_samples_leaf": 2,
    "class_weight": "balanced_subsample",
    "random_state": 20261219,
    "threshold": 0.5,
    "fold_rule": "20-fold leave-one-subject-out from A03 loso_splits; train 95 sessions / test 5 sessions",
    "feature_sets": [2, 6, 9],
    "positive_label": "A03/逐次动作指标.csv flag=True (saved human-labelled reference; never inferred from waveform)",
    "metric": "pooled out-of-fold Average Precision + threshold>=0.5 hit/false-positive/miss counts",
}

CAUSAL_PARAMS = {
    "profile": "t1_causal_screening_heuristic",
    "feature_version": CAUSAL_FEATURE_VERSION,
    "sampling_rate_hz": 500.0,
    "eval_step_ms": 100.0,
    "trailing_window_samples": 100,
    "trailing_window_ms": 200.0,
    "mean_center": "per trailing window before spectrum",
    "window_power": "abs(rfft(window * symmetric_hann(100)))**2",
    "low_ratio": "sum(power[1:4]) / (sum(power[1:43]) + 1e-9)",
    "epsilon": 1e-9,
    "low_power_floor": 1e-12,
    "min_rest_windows": 6,
    "rest_history_max": 120,
    "rms_scale_floor": 1.0,
    "low_scale_floor": 0.05,
    "crest_scale_floor": 0.5,
    "suspect_z": 4.0,
    "clear_z": 2.0,
    "recovery_windows": 2,
    "validation_status": "unvalidated_heuristic_not_an_AP_or_probability",
    "evidence_note": "uses only previously observed rest baseline, trailing 100-sample window, crest factor and observed recovery; no future and no global peak",
}


def feature_set_slice(feature_set: int) -> slice:
    """Return the frozen first-N column slice, rejecting invented set sizes."""
    if feature_set not in FEATURE_SET_SLICES:
        raise ValueError(f"feature_set must be one of {FEATURE_SETS}, got {feature_set!r}")
    return FEATURE_SET_SLICES[feature_set]
