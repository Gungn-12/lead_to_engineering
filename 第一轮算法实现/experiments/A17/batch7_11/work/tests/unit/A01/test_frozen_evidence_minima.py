"""Pre-batch-4 minima for visual candidate, pose review, whole-session EMG,
bilateral receipt, and optional-evidence absence."""

from __future__ import annotations

import copy

from smartmuscle.core import validate_record


def test_four_frozen_evidence_families_exist(valid_records):
    evidence = [r for r in valid_records if r["record_type"] == "evidence"]
    kinds = {r["kind"] for r in evidence}
    assert {
        "visual_candidate",
        "pose_review",
        "whole_session_emg_features",
        "bilateral_relation_receipt",
    } <= kinds


def test_whole_session_emg_evidence_carries_full_feature_mdf_identity(valid_by_id):
    evidence = valid_by_id["ev-whole-session-emg-1"]
    spec = evidence["feature_spec"]
    assert evidence["status"] == "available"
    assert spec["feature_scope"] == "whole_session"
    assert spec["feature_id"] == "emg_stats_14d"
    assert spec["feature_version"] == "1.0.0"
    assert spec["mdf_profile"] == "welch_v04"
    assert spec["branch"] == "raw"
    assert spec["sampling_rate_hz"] == 500.0
    assert spec["window_type"] == "hann_periodic"
    assert spec["window_samples"] == 256
    assert spec["overlap_samples"] == 128
    assert spec["band_hz"] == [20, 210]
    assert spec["algorithm_version"] == "welch_v04"
    assert evidence["payload"]["feature_scope"] == "whole_session"
    assert evidence["payload"]["feature_version"] == "1.0.0"


def test_pose_review_and_bilateral_receipt_are_minimal_available_examples(valid_by_id):
    pose = valid_by_id["ev-pose-review-1"]
    assert pose["kind"] == "pose_review"
    assert pose["status"] == "available"
    assert pose["payload"]["initial_class"] == "curl"
    assert pose["payload"]["reviewed_class"] == "curl"

    receipt = valid_by_id["ev-bilateral-receipt-1"]
    group = valid_by_id["bil-group-1"]
    assert receipt["kind"] == "bilateral_relation_receipt"
    assert receipt["status"] == "available"
    assert receipt["payload"]["group_event_id"] == group["group_event_id"] == "bg-1"
    assert receipt["payload"]["member_ids"] == group["member_ids"]
    assert receipt["payload"]["member_roles"] == group["member_roles"]


def test_optional_evidence_may_be_absent_or_explicitly_unavailable(valid_by_id):
    # A candidate is valid without evidence_ids; absence is not invented as a
    # negative detection or a zero score.
    candidate = copy.deepcopy(valid_by_id["cand-base-1"])
    candidate["evidence_ids"] = []
    candidate.pop("evidence_ids")
    assert validate_record(candidate).valid

    # An unavailable visual candidate keeps an explicit reason and no fabricated
    # candidate payload; optional payload removal is still schema-valid.
    visual = copy.deepcopy(valid_by_id["ev-visual-occluded-1"])
    assert visual["status"] == "unavailable" and visual["reason"] == "visual_occluded"
    visual.pop("payload")
    result = validate_record(visual)
    assert result.valid, [e.to_dict() for e in result.errors]

