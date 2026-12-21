"""Batch-5 A06/A07 integration, frozen backup provenance and end-side contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from smartmuscle.classification import (
    CLASSES,
    PATH_WHOLESESSION,
    ClassificationResult,
    FeatureVector,
    ModelCompatibilityError,
    apply_a06_review,
    classify_for_a11,
    classify_rep,
    default_a07_feature_provider,
    extract_features,
    get_feature_spec,
    load_classifier_model,
)
from smartmuscle.classification.specs import MODULE_VERSION
from smartmuscle.orientation import review_class
from smartmuscle.core import validate_record

from a10_helpers import make_model

E = Path(__file__).resolve().parents[3]
BATCH = E / "experiments" / "A10" / "batch5"
B5_MANIFEST = E / "models" / "A10" / "manifest.v2.json"
B5_FAMILY = E / "models" / "A10" / "deployment_backup" / "2.0.0" / "manifest.json"
B5_FREEZE = E / "models" / "A10" / "FREEZE-B5-R1.json"
B5_CONFIG = E / "configs" / "A10" / "classification.v2.json"
END_CONTRACT = E / "models" / "A10" / "end_side_input_contract.v1.json"
B5_METRICS = BATCH / "deployment_backup_metrics.json"
B5_A06 = BATCH / "a06_review_integration_metrics.json"
A07_SAMPLE = E / "experiments" / "A07" / "samples" / "a10_whole_session_feature_sample.v1.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _no_imu_availability() -> dict:
    return {
        "imu_available": False,
        "mag_valid": False,
        "emg_available": True,
        "flex_available": True,
        "flex_calibrated": True,
        "emg_artifact": False,
    }


def _a06_features(peak: float = 80.0) -> dict:
    return {
        "status": "available",
        "mode": "gravity_reference",
        "quality": 1.0,
        "coverage": 1.0,
        "motion_level": "adequate",
        "peak_tilt_deg": peak,
        "gravity_change_deg": 40.0,
        "n_samples": 100,
        "start_ms": 0.0,
        "end_ms": 1000.0,
    }


def _a06_policy(*, positive: bool) -> dict:
    gain = (
        {"same_fold": True, "same_segments": True, "truth_fields_used_for_routing": False, "n_reviewable": 200, "corrected": 20, "new_wrong": 8, "net_gain": 12, "coverage": 0.25}
        if positive
        else {"same_fold": True, "same_segments": True, "truth_fields_used_for_routing": False, "n_reviewable": 10, "corrected": 1, "new_wrong": 5, "net_gain": -4, "coverage": 0.25}
    )
    return {
        "policy_version": "A10-B5-SYNTHETIC-A06-REVIEW-TEST-ONLY",
        "frozen": True,
        "rule": {"kind": "tilt_threshold", "feature": "peak_tilt_deg", "threshold_deg": 70.0, "above_class": "shoulder_press", "below_class": "bench", "min_quality": 0.5, "min_coverage": 0.5},
        "gain_report": gain,
    }


def test_batch5_manifest_config_freeze_and_new_weight_provenance():
    old_file_manifest = (BATCH / "batch4_file_manifest.snapshot.sha256").read_text(encoding="utf-8").splitlines()
    old_weights = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in old_file_manifest if line.strip() and line.split("  ", 1)[1].startswith("models/A10/") and line.endswith("model.joblib")}
    assert len(old_weights) == 105
    assert all(sha256(E / rel) == h for rel, h in old_weights.items())
    old_root_snapshot = load(BATCH / "batch4_root_manifest.snapshot.json")
    # Do not replace the batch-4 root manifest: the delivered A18 batch-4 audit reads it as immutable history.
    assert load(E / "models/A10/manifest.json") == old_root_snapshot
    assert load(E / "models/A10/manifest.json")["model_count"] == 105
    assert sha256(E / "configs/A10/classification.v1.json") == sha256(BATCH / "batch4_config.snapshot.json")

    root = load(B5_MANIFEST)
    family = load(B5_FAMILY)
    assert root["schema_version"] == "a10.model_root_manifest.v2"
    assert root["module_version"] == "A10-B5-R1"
    assert root["model_count"] == 126 == old_root_snapshot["model_count"] + family["model_count"]
    assert len(root["families"]) == 3
    assert family["model_count"] == 21 and family["loso_model_count"] == 20 and family["full_model_count"] == 1
    assert family["status"] == "FROZEN_BATCH5" and family["freeze_id"] == "A10-FREEZE-B5-R1"
    assert root["deployment_backup"]["available"] is True
    assert root["deployment_backup"]["weights_reused_from_previous_versions"] is False
    new_hashes = [entry["weights_sha256"] for entry in family["entries"]]
    assert len(new_hashes) == len(set(new_hashes)) == 21
    assert set(new_hashes).isdisjoint(set(old_weights.values()))
    assert root["families"]["deployment_backup_emg_flex_whole_session"]["sha256"] == sha256(B5_FAMILY)
    assert root["config"]["sha256"] == sha256(B5_CONFIG)
    assert root["deployment_backup"]["end_side_input_contract"]["sha256"] == sha256(END_CONTRACT)

    freeze = load(B5_FREEZE)
    assert freeze["freeze_id"] == "A10-FREEZE-B5-R1" and freeze["status"] == "FROZEN"
    assert freeze["root_manifest"]["sha256"] == sha256(B5_MANIFEST)
    assert freeze["family_manifest"]["sha256"] == sha256(B5_FAMILY)
    assert freeze["config"]["sha256"] == sha256(B5_CONFIG)
    assert freeze["verification"]["fresh_retrain"] is True
    assert freeze["verification"]["old_weights_reused"] is False
    assert freeze["verification"]["old_new_weight_hash_overlap"] == 0
    assert freeze["verification"]["a06_override_applied"] == 0
    for item in freeze["critical_artifacts"]:
        path = E / item["path"]
        assert path.is_file() and sha256(path) == item["sha256"] and path.stat().st_size == item["bytes"], item["path"]
    for entry in family["entries"]:
        assert sha256(E / entry["weights"]) == entry["weights_sha256"]
        card = load(E / entry["card"])
        assert card["model_version"] == "2.0.0"
        assert card["module_version"] == MODULE_VERSION
        assert card["feature_spec"] == get_feature_spec("EMG_FLEX_WS").card_dict()
        assert card["applicable_path"] == "frozen_deployment_backup_emg_flex_whole_session_a07_welch_v04"
        assert card["training"]["training_run_id"] == "A10-B5-EMGWS-OOF-20261221"
        assert card["training"]["test_subject_used_in_fit"] is False
        a01 = card["a01_model_manifest"]
        assert validate_record(a01, record_type="model_manifest").valid
        assert a01["mdf_profile"] == "welch_v04" and a01["feature_scope"] == "whole_session"
        assert a01["algorithm_version"] == "welch_v04" and a01["feature_version"] == "2.0.0+welch-v04"
        if entry["role"] == "loso":
            assert entry["held_out_subject"] not in card["training"]["train_subject_ids"]
            assert card["training"]["test_subject_ids"] == [entry["held_out_subject"]]
            assert len(card["training"]["train_subject_ids"]) == 19
        else:
            assert entry["role"] == "full" and card["training"]["train_example_count"] == 3125


def test_batch5_config_and_end_side_input_contract_are_consistent():
    cfg = load(B5_CONFIG)
    endpoint = load(END_CONTRACT)
    card = load(E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json")
    spec = get_feature_spec("EMG_FLEX_WS")
    assert cfg["config_version"] == "A10-CFG-B5-R1" and cfg["module_version"] == MODULE_VERSION
    assert cfg["deployment_backup"]["available"] is True
    assert cfg["deployment_backup"]["freeze_id"] == "A10-FREEZE-B5-R1"
    assert cfg["deployment_backup"]["feature_version"] == "2.0.0+welch-v04"
    assert cfg["deployment_backup"]["mdf_profile"] == "welch_v04"
    assert cfg["deployment_backup"]["feature_scope"] == "whole_session"
    assert cfg["a06_review_integration"]["override_applied"] == 0
    assert cfg["a06_review_integration"]["historical_folds_positive_gain"] == 0
    assert cfg["feature_specs"]["EMG_FLEX_WS"] == spec.card_dict()
    assert cfg["mdf_profiles"]["interchangeable"] is False
    assert endpoint["status"].startswith("FROZEN_REFERENCE_CONTRACT")
    assert endpoint["feature_provider_reference"]["python_entry"] == "smartmuscle.emg_features.whole_session_features"
    assert endpoint["feature_provider_reference"]["feature_version"] == "2.0.0+welch-v04"
    assert endpoint["feature_provider_reference"]["feature_scope"] == "whole_session"
    assert endpoint["feature_provider_reference"]["mdf_profile"] == "welch_v04"
    assert endpoint["feature_provider_reference"]["feature_dimension"] == 14
    assert endpoint["model_input_vector"]["order"] == list(spec.names)
    assert endpoint["model_input_vector"]["units"] == list(spec.units)
    assert endpoint["full_deployment_model"]["weights_sha256"] == card["weights_sha256"]
    assert endpoint["full_deployment_model"]["model_id"] == card["model_id"]
    assert endpoint["full_deployment_model"]["classes_probability_order"] == list(CLASSES)
    assert endpoint["end_side_status"] == {
        "implemented_in_A10": False,
        "js_bundle_exported": False,
        "end_side_test": "not_run",
        "owner": "A17 for export/adapter; A10 provides frozen contract and source weights only",
    }
    assert endpoint["runtime_inputs"]["emg"]["sampling_rate_hz"] == 500.0
    assert endpoint["runtime_inputs"]["flex"]["sampling_rate_hz"] == 50.0
    assert endpoint["runtime_inputs"]["availability_gates"]["flex_calibrated"] is True
    assert endpoint["runtime_inputs"]["availability_gates"]["emg_artifact"] is False
    assert "historical table RMS/MDF" in endpoint["runtime_inputs"]["unsupported_or_forbidden_inference_inputs"]
    assert endpoint["runtime_inputs"]["emg"]["window_rule"] == "i0=ceil(start_ms/2 - 1e-9), i1=ceil(end_ms/2 - 1e-9); raw_emg = emg[i0:i1]"
    assert endpoint["computation"]["relative_epsilon"] == 1e-8


def test_batch5_backup_metrics_factures_and_coverage():
    m = load(B5_METRICS)
    assert m["module_version"] == MODULE_VERSION
    assert m["deployment_model_version"] == "2.0.0"
    assert m["mdf_profile"] == "welch_v04" and m["feature_scope"] == "whole_session"
    p = m["primary"]
    assert (p["n"], p["errors"]) == (3125, 1037)
    assert p["accuracy"] == pytest.approx(0.66816)
    assert p["macro_f1"] == pytest.approx(0.6622984347043509)
    assert sum(p["errors_by_action"].values()) == 1037
    assert sum(v["errors"] for v in p["per_fold"]) == 1037
    assert len(p["per_fold"]) == 20
    assert p["rejection_count_features"] == 0 and p["rejection_rate_features"] == 0.0
    c = m["same_fold_control_a07_plan"]
    assert (c["n"], c["errors"]) == (3173, 855)
    assert c["accuracy"] == pytest.approx(0.7305389221556886)
    assert c["historical_given_lr_comparison"]["old_historical_lr_errors"] == 846
    assert c["historical_given_lr_comparison"]["old_historical_lr_accuracy"] == pytest.approx(0.7333753545540498)
    assert c["historical_given_lr_comparison"]["accuracy_delta_new_minus_old"] == pytest.approx(-0.0028364323983611772)
    assert c["historical_given_lr_comparison"]["old_to_new_prediction_changes"] == 158
    assert c["historical_given_lr_comparison"]["new_corrected_old_wrong"] == 61
    assert c["historical_given_lr_comparison"]["old_correct_new_wrong"] == 70
    cov = m["coverage"]
    assert cov["feature_scope"] == "whole_session" and cov["mdf_profile"] == "welch_v04"
    assert cov["inputs"]["plan_reference_intervals"] == {"n": 3173, "feature_available": 3173, "rejected": 0, "coverage_rate": 1.0}
    assert cov["inputs"]["no_imu_a09_split_intervals"] == {"n": 3125, "feature_available": 3125, "rejected": 0, "coverage_rate": 1.0}
    assert cov["inputs"]["no_imu_emg_flex_raw_intervals"] == {"n": 3085, "feature_available": 3085, "rejected": 0, "coverage_rate": 1.0}
    assert cov["no_imu_boundary_coverage"]["start_tp_split"] == 3125
    assert cov["no_imu_boundary_coverage"]["double_boundary_tp_split"] == 3077
    assert cov["no_imu_boundary_coverage"]["start_coverage_split"] == pytest.approx(3125 / 3173)
    assert cov["no_imu_boundary_coverage"]["double_boundary_coverage_split"] == pytest.approx(3077 / 3173)
    assert cov["rejection_reasons"] == {}
    parity = m["a07_sample_parity"]
    assert parity["values_bitwise_equal"] is True and parity["fields_equal"] is True
    assert parity["feature_version"] == "2.0.0+welch-v04"
    assert parity["rms_uv"] == pytest.approx(14.142135623730946)
    assert parity["mdf_hz"] == pytest.approx(79.98651575314055)


def test_batch5_a06_review_integration_metrics_replay_negative_gain_keeps_primary():
    m = load(B5_A06)
    assert m["n_reviewable"] == 1239
    assert m["base_a10_correct"] == 1184 and m["base_a10_errors"] == 55
    assert m["a06_folds_with_training_positive_gain"] == 0
    r = m["a10_candidate_replay"]
    assert r["n_candidate_conflicts_from_pose_class"] == 428
    assert r["n_a06_review_conflict_flags"] == 428
    assert r["n_override_enabled_reviews"] == 0
    assert r["n_a10_override_applied"] == 0
    assert r["corrected"] == 0 and r["new_wrong"] == 0 and r["net_gain"] == 0
    assert r["after_errors"] == 55
    assert m["truth_fields_used_for_routing"] is False
    assert m["same_fold"] is True and m["same_segments"] is True
    d = m["a10_default_no_policy"]
    assert d["review_status_counts"] == {"advisory": 1239}
    assert d["review_reason_counts"] == {"review_rule_not_frozen": 1239}
    assert d["a06_review_conflict_flags"] == 0


def test_a06_actual_review_class_negative_and_positive_gate_keep_primary():
    base = ClassificationResult(
        status="available",
        predicted_class="bench",
        probabilities={"bench": 0.7, "curl": 0.1, "fly": 0.1, "lateral_raise": 0.05, "shoulder_press": 0.05},
        path="imu9_bp",
        confidence=0.7,
        class_order=CLASSES,
        feature_version="1.0.0+imu-bp",
        model_version="1.0.0",
    )
    neg = review_class(_a06_features(), base, policy=_a06_policy(positive=False))
    assert neg.class_conflict is True and neg.pose_class == "shoulder_press"
    assert neg.recommended_class == "bench" and neg.override_enabled is False and neg.applied is False
    out = apply_a06_review(base, neg)
    assert out.predicted_class == "bench" and out.primary_predicted_class == "bench"
    assert out.review_applied is False and out.probabilities == base.probabilities
    assert out.review["recommended_class"] == "bench" and out.review["pose_class"] == "shoulder_press"
    assert out.review["class_conflict"] is True and out.review["override_enabled"] is False
    assert "a06_review_conflict" in out.conflict_flags
    assert "a06_review_conflict" not in apply_a06_review(base, review_class(_a06_features(), base)).conflict_flags
    # Reapplying the same evidence must not duplicate the A06 flag.
    again = apply_a06_review(out, neg)
    assert again.to_dict() == out.to_dict()
    assert list(again.conflict_flags).count("a06_review_conflict") == 1

    pos = review_class(_a06_features(), base, policy=_a06_policy(positive=True))
    assert pos.override_enabled is True and pos.recommended_class == "shoulder_press"
    out_pos = apply_a06_review(base, pos)
    # Deliberate batch-5 guard: a caller-supplied positive synthetic A06 test
    # policy does not independently justify replacing the primary class; the
    # delivered A06 historical report is negative and A18 has not accepted it.
    assert out_pos.predicted_class == base.predicted_class == "bench"
    assert out_pos.review_applied is False and out_pos.probabilities == base.probabilities
    assert out_pos.review["override_enabled"] is True
    assert "a06_review_conflict" in out_pos.conflict_flags


def test_a06_review_dict_through_classify_rep_uses_new_fields_and_keeps_primary(signals):
    model = {"BP": make_model("BP", chosen="bench")}
    base = classify_rep({"start_ms": 5000, "end_ms": 5400}, signals, {"mag_valid": True}, model)
    neg = review_class(_a06_features(), base, policy=_a06_policy(positive=False))
    out = classify_rep({"start_ms": 5000, "end_ms": 5400}, signals, {"mag_valid": True}, model, review=neg.to_dict())
    assert out.status == "available" and out.predicted_class == base.predicted_class == "bench"
    assert out.review["pose_class"] == "shoulder_press" and out.review["class_conflict"] is True
    assert out.review["override_enabled"] is False and out.review["applied"] is False
    assert out.review_applied is False and out.primary_predicted_class == "bench"
    assert out.conflict_flags.count("a06_review_conflict") == 1
    assert classify_for_a11({"start_ms": 5000, "end_ms": 5400}, signals, {"mag_valid": True}, model, review=neg.to_dict())["primary_predicted_class"] == "bench"


def test_unknown_a06_review_object_fields_do_not_crash_or_change_class(signals):
    model = {"BP": make_model("BP", chosen="curl")}
    r = classify_rep({"start_ms": 5000, "end_ms": 5400}, signals, {"mag_valid": True}, model, review={"recommended_class": "shoulder_press", "override_enabled": True, "class_conflict": True})
    assert r.predicted_class == "curl" and r.review_applied is False
    assert "a06_review_conflict" in r.conflict_flags
    # A06's legitimately-null recommendation for an unavailable initial classification is not "invalid".
    r2 = classify_rep({"start_ms": 5000, "end_ms": 5400}, signals, {"mag_valid": True}, model, review={"recommended_class": None, "status": "not_applicable", "class_conflict": False, "override_enabled": False})
    assert r2.predicted_class == "curl" and r2.review["recommended_class"] is None
    assert "a06_review_invalid" not in r2.conflict_flags


def test_batch5_real_a07_provider_default_and_frozen_full_model_on_fixed_sample():
    sample = load(A07_SAMPLE)
    rep = sample["input"]["rep"]
    signals = sample["input"]["signals"]
    model = load_classifier_model(E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json")
    assert model.model_version == "2.0.0" and model.spec == get_feature_spec("EMG_FLEX_WS")
    assert model.classes == CLASSES

    provider_out = default_a07_feature_provider(rep, signals)
    expected = sample["provider_output"]
    assert provider_out["profile"] == expected["profile"] == "EMG_FLEX_WS"
    assert provider_out["feature_version"] == expected["feature_version"] == "2.0.0+welch-v04"
    assert provider_out["feature_scope"] == expected["feature_scope"] == "whole_session"
    assert provider_out["mdf_profile"] == expected["mdf_profile"] == "welch_v04"
    assert provider_out["names"] == expected["names"] == list(get_feature_spec("EMG_FLEX_WS").names)
    assert provider_out["values"] == expected["values"]

    result = classify_rep(rep, signals, _no_imu_availability(), {"EMG_FLEX_WS": model})
    assert result.status == "available", result.to_dict()
    assert result.path == PATH_WHOLESESSION
    assert result.feature_version == "2.0.0+welch-v04" and result.model_version == "2.0.0"
    assert result.diagnostics["a07_provider"] == "smartmuscle.emg_features.whole_session_features"
    assert result.predicted_class in CLASSES
    assert sum(result.probabilities.values()) == pytest.approx(1.0)
    fv = FeatureVector(spec=get_feature_spec("EMG_FLEX_WS"), values=tuple(expected["values"]))
    assert result.probabilities == pytest.approx(model.predict_proba(fv))
    # Same point through the thin A11 view; no hidden state or file-driven category.
    payload = classify_for_a11(rep, signals, _no_imu_availability(), {"EMG_FLEX_WS": model})
    assert payload["predicted_class"] == result.predicted_class
    assert payload["path"] == PATH_WHOLESESSION and payload["review_applied"] is False


def test_new_welch_model_rejects_history_bin256_rep_vector(signals, rep):
    old = extract_features(rep, signals, "LR")
    model = make_model("EMG_FLEX_WS", chosen="curl")
    with pytest.raises(ModelCompatibilityError) as error:
        model.predict_proba(old)
    assert error.value.issues[0].field == "mdf_profile"
    assert error.value.code == "model_feature_contract_mismatch:mdf_profile"
    assert {"mdf_profile", "feature_scope", "feature_version", "algorithm_version"} <= {i.field for i in error.value.issues}


def test_train_classifier_accepts_emg_flex_ws_a07_feature_table():
    import csv
    from smartmuscle.classification import FeatureTable, train_classifier

    rows = list(csv.DictReader((BATCH / "emg_flex_ws_features_no_imu.csv").open(encoding="utf-8")))
    picked = []
    for cls in CLASSES:
        candidate = next(row for row in rows if row["exercise"] == cls)
        picked.append(candidate)
    spec = get_feature_spec("EMG_FLEX_WS")
    table = FeatureTable(
        spec=spec,
        values=tuple(tuple(float(row[name]) for name in spec.names) for row in picked),
        subjects=tuple("S1" for _ in picked),
        labels=tuple(row["exercise"] for row in picked),
    )
    fitted = train_classifier(["S1"], table, profile="EMG_FLEX_WS", n_jobs=1)
    assert fitted.spec == spec
    assert fitted.classes == CLASSES
    assert fitted.training_metadata["feature_profile"] == "EMG_FLEX_WS"
    assert fitted.estimator.max_features == "sqrt" and fitted.estimator.min_samples_leaf == 2
