"""A06 ``review_class``: advisory-only, default keep, gain gating, no truth routing."""

from __future__ import annotations

import numpy as np
import pytest

from a06_helpers import make_policy, review_features
from smartmuscle.orientation import (
    PoseReview,
    ReviewPolicyError,
    override_gate,
    review_class,
    validate_review_policy,
)
from smartmuscle.orientation.review import ALL_CLASSES, REVIEWABLE_CLASSES


def test_only_bench_and_shoulder_press_are_reviewable():
    assert set(REVIEWABLE_CLASSES) == {"bench", "shoulder_press"}
    assert set(ALL_CLASSES) == {"bench", "curl", "fly", "lateral_raise", "shoulder_press"}
    for cls in ("curl", "fly", "lateral_raise"):
        r = review_class(review_features(), {"predicted_class": cls, "status": "available"})
        assert r.status == "not_applicable"
        assert r.reason == "initial_class_not_reviewable"
        assert r.eligible is False
        assert r.recommended_class == cls
        assert r.applied is False and r.override_enabled is False


def test_default_review_keeps_initial_class_and_is_advisory_only():
    for cls in ("bench", "shoulder_press"):
        r = review_class(review_features(), {"predicted_class": cls, "status": "available"})
        assert isinstance(r, PoseReview)
        assert r.status == "advisory"
        assert r.reason == "review_rule_not_frozen"
        assert r.eligible is True
        assert r.recommended_class == cls
        assert r.initial_class == cls
        assert r.pose_class is None
        assert r.class_conflict is False
        assert r.applied is False
        assert r.override_enabled is False
        assert r.confidence is None
        d = r.to_dict()
        assert d["source"] == "a06_pose_review"
        assert d["recommended_class"] == cls
        assert d["applied"] is False


def test_initial_string_and_unavailable_initial_are_handled():
    r = review_class(review_features(), "bench")
    assert r.recommended_class == "bench" and r.eligible is True
    r = review_class(review_features(), {"predicted_class": None, "status": "unavailable"})
    assert r.status == "not_applicable"
    assert r.reason == "initial_class_unavailable"
    assert r.recommended_class is None
    r = review_class(review_features(), {"predicted_class": "bench", "status": "unavailable"})
    assert r.status == "not_applicable"
    assert r.reason == "initial_class_unavailable"
    r = review_class(review_features(), {"predicted_class": "not_a_class"})
    assert r.status == "not_applicable"


def test_unavailable_or_low_quality_or_low_motion_features_block_review():
    cases = [
        (review_features(status="unavailable", reason="insufficient_orientation_coverage"), "insufficient_orientation_coverage"),
        (review_features(quality=0.2), "pose_quality_below_threshold"),
        (review_features(coverage=0.2), "pose_coverage_below_threshold"),
        (review_features(motion_level="low"), "low_motion_amplitude"),
        (review_features(motion_level="unknown"), "pose_motion_unknown"),
    ]
    for feats, expected_reason in cases:
        r = review_class(feats, {"predicted_class": "bench", "status": "available"})
        assert r.status == "unavailable"
        assert r.reason == expected_reason
        assert r.eligible is False
        assert r.recommended_class == "bench"  # never drops the initial class
        assert r.applied is False
    r = review_class(None, {"predicted_class": "shoulder_press", "status": "available"})
    assert r.status == "unavailable" and r.eligible is False
    assert r.recommended_class == "shoulder_press"


def test_policy_needs_frozen_flag_and_full_same_fold_same_segment_positive_gain_report():
    feats = review_features(peak_tilt_deg=80.0)
    initial = {"predicted_class": "bench", "status": "available"}

    def gate(policy):
        return override_gate(policy)

    enabled, reason = gate(make_policy())
    assert enabled is True and reason == "frozen_positive_net_gain"

    assert gate(make_policy(frozen=False)) == (False, "review_rule_not_frozen")
    assert gate(make_policy(same_fold=False)) == (False, "gain_report_not_same_fold")
    assert gate(make_policy(same_segments=False)) == (False, "gain_report_not_same_segments")
    assert gate(make_policy(truth_used=True)) == (False, "gain_report_truth_routing_unsafe")
    assert gate(make_policy(corrected=8, new_wrong=8, net_gain=0)) == (False, "no_positive_net_gain")
    assert gate(make_policy(corrected=8, new_wrong=12, net_gain=-4)) == (False, "no_positive_net_gain")
    bad = make_policy()
    bad["gain_report"]["net_gain"] = 99
    assert gate(bad) == (False, "gain_report_net_gain_inconsistent")
    no_gain = make_policy()
    del no_gain["gain_report"]
    assert gate(no_gain) == (False, "gain_report_missing")
    zero_cov = make_policy(coverage=0.0)
    assert gate(zero_cov) == (False, "gain_report_coverage_zero")
    empty = make_policy(n_reviewable=0)
    assert gate(empty) == (False, "gain_report_empty")

    r = review_class(feats, initial, policy=make_policy(frozen=False))
    assert r.override_enabled is False
    assert r.recommended_class == "bench"  # default keep
    assert r.class_conflict is True  # pose says shoulder_press
    assert r.pose_class == "shoulder_press"
    assert r.applied is False


def test_negative_net_gain_report_keeps_initial_but_still_flags_class_conflict():
    feats = review_features(peak_tilt_deg=80.0)
    r = review_class(feats, {"predicted_class": "bench", "status": "available"},
                     policy=make_policy(corrected=25, new_wrong=464, net_gain=-439))
    assert r.status == "advisory"
    assert r.reason == "no_positive_net_gain"
    assert r.pose_class == "shoulder_press"
    assert r.class_conflict is True
    assert r.recommended_class == "bench"
    assert r.override_enabled is False
    assert r.applied is False
    assert r.gain_report["net_gain"] == -439


def test_frozen_positive_gain_policy_recommends_the_pose_class_but_never_applies():
    feats = review_features(peak_tilt_deg=80.0)
    r = review_class(feats, {"predicted_class": "bench", "status": "available"}, policy=make_policy())
    assert r.status == "advisory"
    assert r.reason == "override_enabled"
    assert r.pose_class == "shoulder_press"
    assert r.recommended_class == "shoulder_press"
    assert r.class_conflict is True
    assert r.override_enabled is True
    assert r.applied is False  # final class is A10's decision
    assert r.policy_version == "A06-REVIEW-TEST-POLICY"
    assert r.confidence is None

    agree = review_class(feats, {"predicted_class": "shoulder_press", "status": "available"}, policy=make_policy())
    assert agree.class_conflict is False
    assert agree.recommended_class == "shoulder_press"
    assert agree.override_enabled is True
    assert agree.applied is False

    low = review_class(review_features(peak_tilt_deg=60.0), {"predicted_class": "bench"}, policy=make_policy())
    assert low.pose_class == "bench"
    assert low.class_conflict is False
    assert low.recommended_class == "bench"


def test_truth_like_fields_never_change_the_route_input():
    feats = review_features(peak_tilt_deg=80.0)
    initial = {"predicted_class": "bench", "status": "available"}
    base = review_class(feats, initial, policy=make_policy()).to_dict()
    polluted_initial = {
        "predicted_class": "bench",
        "status": "available",
        "true_class": "shoulder_press",
        "label": "shoulder_press",
        "exercise": "shoulder_press",
    }
    polluted_feats = review_features(
        peak_tilt_deg=80.0,
        true_class="shoulder_press",
        label="shoulder_press",
        exercise="curl",
        subject="SIM01",
        fold="fold-SIM01",
    )
    other = review_class(polluted_feats, polluted_initial, policy=make_policy()).to_dict()
    assert other == base
    # features with only truth labels and no numeric pose signal still route by pose only
    f2 = review_features(peak_tilt_deg=None, true_class="shoulder_press")
    r = review_class(f2, initial, policy=make_policy())
    assert r.status == "unavailable"
    assert r.reason == "pose_feature_missing_for_rule"
    assert r.recommended_class == "bench"


def test_policy_structural_validation_rejects_bad_shapes():
    with pytest.raises(ReviewPolicyError):
        validate_review_policy("not a mapping")
    bad = make_policy()
    bad["rule"]["above_class"] = "curl"
    with pytest.raises(ReviewPolicyError):
        validate_review_policy(bad)
    bad = make_policy()
    bad["rule"]["kind"] = "magic"
    with pytest.raises(ReviewPolicyError):
        validate_review_policy(bad)
    bad = make_policy()
    del bad["policy_version"]
    with pytest.raises(ReviewPolicyError):
        validate_review_policy(bad)
    with pytest.raises(ReviewPolicyError):
        review_class(review_features(), {"predicted_class": "bench"}, policy={"policy_version": "x"})


def test_review_to_evidence_record_is_contract_valid():
    from smartmuscle.core import validate_record

    r = review_class(review_features(peak_tilt_deg=80.0), {"predicted_class": "bench", "status": "available"})
    rec = r.to_evidence_record(
        evidence_id="ev-pose-review-a06-test",
        event_time_ms=1000.0,
        available_at_ms=1000.0,
        revision_time_ms=1100.0,
    )
    res = validate_record(rec, record_type="evidence")
    assert res.valid, [getattr(e, "message", str(e)) for e in res.errors]
    assert rec["kind"] == "pose_review"
    assert rec["payload"]["applied"] is False
    assert rec["payload"]["recommended_class"] == "bench"


# --------------------------------------------------------------------------- #
# Integration with A10's existing optional ``review=`` injection (no A10 edit)
# --------------------------------------------------------------------------- #
class _FixedEstimator:
    def __init__(self, classes, probs):
        self.classes_ = np.asarray(classes, dtype=object)
        self._probs = np.asarray(probs, dtype=float)

    def predict_proba(self, X):
        X = np.asarray(X, dtype=float)
        return np.tile(self._probs, (len(X), 1))


def _a10_model(chosen: str):
    from smartmuscle.classification import CLASSES, ClassifierModel, get_feature_spec

    probs = [0.85 if c == chosen else 0.15 / 4 for c in CLASSES]
    return ClassifierModel(
        model_id="fake-a06-review-integration",
        model_version="unit-test-only",
        spec=get_feature_spec("BP"),
        classes=CLASSES,
        estimator=_FixedEstimator(CLASSES, probs),
        applicable_path="unit_test_fixture",
    )


def _a10_signals():
    rng = np.random.default_rng(20261130)
    imu = rng.normal(size=(800, 9)).astype(float)
    imu[:, :3] += np.array([1.0, -2.0, 9.8])
    return {"imu": imu}


def _a10_avail():
    return {
        "imu_available": True,
        "mag_valid": True,
        "emg_available": False,
        "flex_available": False,
        "flex_calibrated": False,
        "emg_artifact": False,
    }


def test_a10_accepts_our_review_evidence_and_keeps_its_final_class():
    from smartmuscle.classification import classify_rep

    rep = {"start_ms": 5000.0, "end_ms": 5400.0}
    signals = _a10_signals()
    model = {"BP": _a10_model("bench")}
    base = classify_rep(rep, signals, _a10_avail(), model)
    assert base.predicted_class == "bench"

    # default A06 review (accepts the A10 ClassificationResult object directly):
    # keep initial → A10 sees no conflict, class unchanged
    review = review_class(review_features(peak_tilt_deg=80.0), base)
    out = classify_rep(rep, signals, _a10_avail(), model, review=review.to_dict())
    assert out.predicted_class == base.predicted_class == "bench"
    assert out.probabilities == base.probabilities
    assert out.review["applied"] is False
    assert "a06_review_conflict" not in out.conflict_flags

    # a frozen positive-gain test policy recommends shoulder_press while A10 still writes bench
    policy = make_policy()
    review2 = review_class(
        review_features(peak_tilt_deg=80.0),
        {"predicted_class": base.predicted_class, "status": base.status},
        policy=policy,
    )
    assert review2.recommended_class == "shoulder_press" and review2.applied is False
    out2 = classify_rep(rep, signals, _a10_avail(), model, review=review2.to_dict())
    assert out2.predicted_class == "bench"  # A10's final class is unchanged
    assert out2.probabilities == base.probabilities
    assert "a06_review_conflict" in out2.conflict_flags
    assert out2.review["applied"] is False
    assert out2.review["recommended_class"] == "shoulder_press"
    assert out2.review["conflict"] is True
