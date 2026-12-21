"""A18 第7批 7A 独立验收：模型清单/列序/MDF/阈值等号/平票/数值误差/Node 日志。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch7_7a
from tests.integration.a18_acceptance.batch7_7a import ORDER, run_batch7_7a_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch7_7a_acceptance(ROOT)


def test_batch7a_summary_and_scope(result):
    assert result["summary"] == {"total": 10, "pass": 10, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0}
    assert list(result["by_id"]) == list(ORDER)
    assert all(result["by_id"][i]["status"] == "pass" for i in ORDER)
    assert result["defects"] == [] and result["minimal_failure_examples"] == []
    assert result["not_claims"]["7A_complete"] is True
    assert result["not_claims"]["7B"] is False and result["not_claims"]["7C"] is False
    assert result["not_claims"]["whole_A17_checklist_complete"] is False
    assert result["a17_checklist"]["A17-01"]["full_status"] == "not_run"
    assert result["a17_checklist"]["A17-01"]["7a_subset"] == "pass"
    assert result["a17_checklist"]["A17-02"]["7a_subset"] == "pass"
    assert result["a17_checklist"]["A17-03"]["7a_subset"] == "not_run"
    assert result["a17_checklist"]["A17-04"]["7a_subset"] == "pass"


def test_batch7a_model_inventory_and_real_fixture_split(result):
    a = result["by_id"]["7A-01"]["subchecks"][0]["actual"]
    assert a["bundle_count"] == 8 and a["fixture_count"] == 2 and a["exported_rows"] == 10
    assert len(a["real_ids"]) == 8 and len(a["fixture_ids"]) == 2
    assert "a10_emg_flex_ws_full" in a["real_ids"]
    assert all(f.startswith("a08_causal_streaming_") for f in a["real_ids"] if f != "a10_emg_flex_ws_full")
    assert a["fixture_ids"] == ["a17_fixed_tree_fixture_v1", "a17_tie_fixture_v1"]
    assert a["a05_exportable_for_end_side"] is False and a["a05_no_bundle_written"] is True
    assert a["a05_reason_code"] == "no_deployable_frozen_model"
    assert "offline_lookahead_model_permanently_banned_from_t1" in a["not_exported_reason_codes"]
    assert a["source_model_total_entries"] == 546 and a["source_weights_checked"] == 546
    assert a["source_weight_hash_mismatches"] == 0 and a["source_card_hash_mismatches"] == 0


def test_batch7a_bundle_integrity(result):
    a = result["by_id"]["7A-02"]["subchecks"][0]["actual"]
    for k in ("manifest_hash_matches_index", "forest_hash_matches_index", "manifest_sha256_sidecar_matches",
              "forest_size_matches", "source_weights_hashes_match", "source_card_hashes_match",
              "source_weights_index_consistent", "forest_counts_match", "leaf_probability_sums_within_1e-12",
              "a17_file_manifest_all_ok"):
        assert a[k] is True, k
    assert a["export_check_checked"] == 16 and a["export_check_problems"] == 0
    assert a["a17_file_manifest_entries"] == 75


def test_batch7a_feature_order_dimension_and_class_order(result):
    a = result["by_id"]["7A-03"]["subchecks"][0]["actual"]
    assert a["a10_dimension"] == 14
    assert a["a10_feature_names_equal_python"] and a["a10_feature_units_equal_python"]
    assert a["a10_class_order"] == ["bench", "curl", "fly", "lateral_raise", "shoulder_press"]
    assert a["a10_n_estimators"] == 100 and a["a10_streaming_eligible"] is False
    assert a["a08_dims"] == {"emg": 10, "imu": 35, "flex": 10, "emg_imu": 45,
                              "emg_flex": 20, "imu_flex": 45, "emg_imu_flex": 55}
    assert a["a08_feature_names_units_equal_python"] is True
    assert a["a08_offsets"] == [-8, -6, -4, -2, 0]
    assert a["a08_offsets_equal_python"] is True and a["a08_any_positive_offset"] is False
    assert a["a08_all_streaming_eligible"] is True and a["a08_class_order_same_all"] is True
    assert a["a08_feature_dimension_matches_forest"] and a["a10_feature_dimension_matches_forest"]


def test_batch7a_mdf_version_and_rejection(result):
    a = result["by_id"]["7A-04"]["subchecks"][0]["actual"]
    assert a["a10_mdf_profile"] == "welch_v04"
    assert a["a10_feature_scope"] == "whole_session"
    assert a["a10_feature_version"] == "2.0.0+welch-v04"
    assert a["a08_mdf_profiles_all_none"] is True
    assert a["mismatch_rejected"] is True
    assert a["mismatch_code"] == "model_compatibility_mismatch"
    assert a["mismatch_issue_field"] == "feature_spec.mdf_profile"
    assert a["mismatch_issue_expected"] == "history_bin256"
    assert a["mismatch_issue_actual"] == "welch_v04"


def test_batch7a_threshold_equality_and_next_float32(result):
    a = result["by_id"]["7A-05"]["subchecks"][0]["actual"]
    assert a["equality_predicted_class"] == "alpha"
    assert a["equality_probabilities"] == pytest.approx([0.5, 1 / 6, 1 / 3], abs=1e-15)
    assert a["equality_tie"] is False and a["equality_top_gap"] == pytest.approx(1 / 6, abs=1e-15)
    assert a["next_float32_up_class"] == "gamma"
    assert a["next_float32_up_probabilities"] == pytest.approx([1 / 12, 5 / 12, 0.5], abs=1e-15)
    assert a["next_float32_down_class"] == "alpha"
    assert a["next_float32_down_same_as_equal"] is True and a["float64_next_same_as_equal"] is True
    assert a["beta_eq_predicted_class"] == "beta" and a["beta_eq_probability"] == pytest.approx(7 / 12, abs=1e-15)
    assert a["y_next_up_class"] == "gamma" and a["y_next_up_changed"] is True
    assert a["real_case_count"] == 2 and a["real_all_threshold_float32_exact"] is True
    assert a["real_equal_equals_down"] is True and a["real_up_changed"] is True
    assert a["a10_max_abs_probability_diff_vs_python"] <= 1e-12
    assert a["a08_max_abs_probability_diff_vs_python"] <= 1e-12
    assert a["a10_predicted_classes_match_python"] is True


def test_batch7a_exact_class_tie_first_class_and_epsilon(result):
    a = result["by_id"]["7A-06"]["subchecks"][0]["actual"]
    assert a["x_eq_1_predicted"] == "alpha" and a["x_eq_1_index"] == 0
    assert a["x_eq_1_probabilities"] == [0.5, 0.5] and a["x_eq_1_tie"] is True
    assert a["x_eq_1_top_gap"] == 0.0
    assert a["x_eq_2_predicted"] == "alpha" and a["x_eq_2_probabilities"] == [1.0, 0.0]
    assert a["x_eq_2_tie"] is False
    assert a["argmax_gap_exact_tie_true"] is True and a["argmax_gap_2e12_true"] is False
    assert a["argmax_equal_first_class"] == "a" and a["class_tie_epsilon"] == 1e-12


def test_batch7a_python_js_parity_and_numeric_error(result):
    a = result["by_id"]["7A-07"]["subchecks"][0]["actual"]
    assert a["checks_total"] == 86 and a["passed"] == 86 and a["failed"] == 0 and a["ok"] is True
    assert a["first_divergence"] is None
    assert a["check_kinds"] == {"discrete": 69, "float_array": 16, "float_scalar": 1}
    assert a["max_abs_diff_any_float"] <= 1e-12
    assert a["a10_feature_max_abs_diff"] <= 1e-12 and a["a10_probability_max_abs_diff"] <= 1e-12
    assert a["a08_float_max_abs_diff"] == 0.0
    assert a["python_feature_max_abs_diff_vs_gold"] <= 1e-12
    assert a["python_probability_max_abs_diff_vs_gold"] <= 1e-12
    assert a["node_vs_python_feature_max_abs_diff"] <= 1e-12
    assert a["node_vs_python_probability_max_abs_diff"] <= 1e-12
    assert a["node_a10_predicted_class"] == "lateral_raise"
    assert a["node_a10_confidence"] == pytest.approx(0.5746001341702143, abs=1e-15)
    assert a["node_a10_n_windows"] == 2 and a["node_a10_window_start_ms"] == [1000, 1256]
    assert a["node_a10_class_order"] == ["bench", "curl", "fly", "lateral_raise", "shoulder_press"]
    assert a["node_parity_equals_a17_saved"] is True


def test_batch7a_rejection_guards_and_node_logs(result):
    a8 = result["by_id"]["7A-08"]["subchecks"][0]["actual"]
    assert a8["fixture_default_rejected_code"] == "bundle_not_deployable"
    assert a8["process_block_code"] == "A17_7B_NOT_IMPLEMENTED"
    assert a8["finalize_set_code"] == "A17_7B_NOT_IMPLEMENTED"
    assert a8["failure_input_case_count"] == 14
    assert {"forest_truncated", "forest_digest_mismatch", "feature_spec_inconsistent",
            "model_compatibility_mismatch"} <= set(a8["failure_input_unique_codes"])
    a9 = result["by_id"]["7A-09"]["subchecks"][0]["actual"]
    assert a9["node_version"] == "v24.15.0" and a9["node_platform"] == "darwin-arm64"
    assert a9["node_test_copy_pass"] == 31 and a9["node_test_copy_fail"] == 0
    assert a9["a17_node_log_pass"] == 31 and a9["a17_node_log_fail"] == 0
    assert a9["a17_pytest_log_passed"] == 11
    assert a9["a17_final_all_exit_zero"] is True and a9["a17_final_step_count"] == 6
    assert a9["export_check_checked"] == 16 and a9["export_check_problems"] == 0


def test_batch7a_w_readonly_hashes(result):
    a = result["by_id"]["7A-10"]["subchecks"][0]["actual"]
    assert a["w_files_checked"] == 5 and a["w_hashes_match_audit"] is True
    assert a["w_filter_band_equal"] is True and a["w_filter_notch50_equal"] is True
    assert a["w_filter_notch60_equal"] is True and a["w_index_src_sha_matches"] is True


def test_batch7a_json_serializable_and_evidence_paths_exist(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for iid in ORDER:
        assert result["by_id"][iid]["evidence"]
        for ev in result["by_id"][iid]["evidence"]:
            assert ev.get("sha256") is not None and len(ev["sha256"]) == 64


def test_batch7a_tampered_expected_detected(monkeypatch):
    real_load = batch7_7a.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch7_7a/expected.v1.json"):
            data = copy.deepcopy(data)
            data["checks"]["7A-06"]["x_eq_1_predicted"] = "beta"
        return data

    monkeypatch.setattr(batch7_7a, "load_json", tampered)
    result = run_batch7_7a_acceptance(ROOT)
    assert result["by_id"]["7A-06"]["status"] == "fail"
    assert result["summary"]["fail"] == 1
    assert len(result["minimal_failure_examples"]) == 1
