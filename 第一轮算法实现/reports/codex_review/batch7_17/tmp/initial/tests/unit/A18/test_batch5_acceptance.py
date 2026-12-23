"""A18 第 5 批独立验收：A06/A07/A12/A13 编号 + A09/A10/A11 回接 + 三种 MDF / 时间轴 / 行程。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch5
from tests.integration.a18_acceptance.batch5 import CHECKLIST_ORDER, PRIMARY_ORDER, RETURN_ORDER, run_batch5_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch5_acceptance(ROOT)


def test_batch5_summary_16_pass_1_blocked_primary_13_pass(result):
    assert result["summary"] == {
        "total": 17, "pass": 16, "fail": 0, "blocked": 1, "not_run": 0, "not_applicable": 0
    }
    assert result["primary_summary"] == {
        "total": 13, "pass": 13, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0
    }
    assert list(result["by_id"]) == list(CHECKLIST_ORDER)
    assert result["return_link_summary"]["status"]["A09-04"] == "blocked"
    assert all(result["by_id"][i]["status"] == "pass" for i in CHECKLIST_ORDER if i != "A09-04")
    assert len(result["blockers"]) == 1 and result["blockers"][0]["checklist_id"] == "A09-04"
    assert result["minimal_failure_examples"] == []


def test_batch5_a06_values_and_truth_independent_review(result):
    b = result["by_id"]
    a1 = b["A06-01"]["subchecks"][0]["actual"]
    assert a1["static_all_identity"] is True
    assert a1["known_90_angle_deg"] == 90.0 and a1["known_90_axis_world"] == [0.0, 1.0, 0.0]
    assert a1["neg_q_same_features"] is True
    a2 = b["A06-02"]["subchecks"][0]["actual"]
    assert a2["jump_mag_state"] == "rejected_disturbance" and a2["jump_six_axis"] is True
    assert a2["reacquire_states"] == ["reacquiring", "reacquiring", "reacquiring", "reacquiring", "used"]
    assert a2["removal_mag_state"] == "missing" and a2["removal_six_axis"] is True
    assert a2["zero_axis_world"] is None and a2["zero_axis_reason"] == "null_rotation_axis_low_motion"
    assert a2["gap_status"] == "pending" and a2["gap_quality"] == 0.0
    assert a2["gap_dropped_samples"] == 15
    a3 = b["A06-03"]["subchecks"][0]["actual"]
    assert a3["truth_pollution_same_result"] is True
    assert a3["negative_gain_class_conflict"] is True
    assert a3["negative_gain_recommended_class"] == "bench"
    assert a3["negative_gain_override_enabled"] is False
    assert a3["a10_final_equals_primary"] is True
    assert a3["a10_conflict_flags"] == 428 and a3["a10_override_applied"] == 0


def test_batch5_a07_mdf_gap_envelope_and_profile_distinctness(result):
    b = result["by_id"]
    a1 = b["A07-01"]["subchecks"][0]["actual"]
    assert a1["window_counts"] == {"255": 0, "256": 1, "384": 2}
    assert a1["mdf_768_hz"] == pytest.approx(79.986515758, abs=1e-9)
    assert a1["abs_error_hz"] < 0.05 and a1["band_sum_abs_error"] < 1e-12
    a2 = b["A07-02"]["subchecks"][0]["actual"]
    assert a2["gap_valid_samples"] == 400 and a2["gap_n_windows"] == 0
    assert a2["gap_valid_runs"] == [[0, 200], [300, 500]]
    assert a2["artifact_phase_status"] == "unavailable" and a2["other_phase_status"] == "available"
    assert a2["zero_reason"] == "zero_power"
    a3 = b["A07-03"]["subchecks"][0]["actual"]
    assert a3["same_energy"] is True
    assert a3["uniform_top10"] == 0.1 and a3["burst_top10"] == 1.0
    assert a3["phase_has_progress_or_template_param"] is False
    a4 = b["A07-04"]["subchecks"][0]["actual"]
    assert a4["profiles"] == ["app_legacy", "history_bin256", "welch_v04"]
    assert a4["contract_interchangeable"] is False
    assert a4["fixed_vector_fields_compared"] == 528 and a4["fixed_vector_mismatches"] == 0
    assert a4["history_3173"]["n_match"] == 3173
    assert a4["history_3173"]["table_sha_matches"] is True


def test_batch5_a12_onset_progress_and_diagnostics(result):
    b = result["by_id"]
    a1 = b["A12-01"]["subchecks"][0]["actual"]
    assert a1["difference_ms"] == 30.0 and a1["uncertainty_ms"] == 35.0
    assert a1["interval_lower_ms"] == -5.0 and a1["interval_upper_ms"] == 65.0
    assert a1["includes_zero"] is True and a1["order"] == "uncertain"
    a2 = b["A12-02"]["subchecks"][0]["actual"]
    assert a2["p_2s_250"] == 12.5 and a2["p_4s_500"] == 12.5
    assert a2["p_2s_600_equals_4s_1200"] is True
    assert a2["inverse_roundtrip"] is True
    assert a2["digest_same_after_emg_change"] is True and a2["emg_participated_in_fit"] is False
    a3 = b["A12-03"]["subchecks"][0]["actual"]
    assert a3["two_reps_status"] == "unavailable" and a3["two_reps_reason"] == "insufficient_qualified_reps"
    assert a3["two_reps_provided"] == 2 and a3["two_reps_required"] == 3 and a3["two_reps_template"] is None
    assert a3["contaminated_excluded_reason"] == "contaminated_window"
    assert a3["missing_sync_excluded_reason"] == "sync_missing"
    assert a3["monotonicity_reason"] == "non_monotonic_anchors"
    assert a3["unfrozen_parameter_count"] == 19


def test_batch5_a13_geometry_summary_and_half_rom(result):
    b = result["by_id"]
    a1 = b["A13-01"]["subchecks"][0]["actual"]
    assert a1["opposite_deg"] == 180.0 and a1["orthogonal_deg"] == 90.0
    assert a1["scale_max_abs_diff"] == 0.0 and a1["mirror_max_abs_diff"] == 0.0
    assert a1["zero_angle"] is None and a1["zero_visible"] is False
    a2 = b["A13-02"]["subchecks"][0]["actual"]
    assert a2["base"]["achieved"] == 9 and a2["base"]["judgeable"] == 11
    assert a2["base"]["fractions"] == {"achieved_rate": "9/11", "coverage": "11/12"}
    assert a2["with_failed_attempts"]["failed_attempts"] == 2
    assert a2["with_failed_attempts"]["total_roundtrips"] == 12
    assert a2["all_occluded"]["coverage"] == 0.0 and a2["all_occluded"]["achieved_rate"] is None
    assert a2["empty"]["reason"] == "no_reps"
    a3 = b["A13-03"]["subchecks"][0]["actual"]
    assert a3["half_status"] == "achieved" and a3["half_rom"] == 60.0
    assert a3["duplicate_merged"] == 1 and a3["duplicate_total"] == 12
    assert a3["hip_trunk_all_none"] is True and a3["hip_status"] == "achieved"


def test_batch5_time_axis_three_mdf_and_rom_special_checks(result):
    t = result["special_checks"]["time_axis"]
    assert t["status"] == "pass"
    assert t["actual"]["replay_equal"] is True
    assert t["actual"]["phase_has_progress_or_template_param"] is False
    assert t["actual"]["whole_session_has_progress_or_template_param"] is False
    assert t["actual"]["envelope_first_ms"] == 10325.0 and t["actual"]["envelope_last_ms"] == 11175.0
    assert t["actual"]["envelope_samples"] == 86
    assert t["actual"]["window_start_ms"] == [10300.0, 10556.0]
    assert t["actual"]["mdf_window_progress_attached"] is True
    assert t["actual"]["a13_native_len"] == 37 and t["actual"]["a13_native_equal"] is True
    assert result["special_checks"]["three_mdf"]["profiles"] == ["app_legacy", "history_bin256", "welch_v04"]
    assert result["special_checks"]["three_mdf"]["all_distinct"] is True


def test_batch5_a09_a13_receipt_and_a10_retrain(result):
    b = result["by_id"]
    a09 = b["A09-04"]["subchecks"][0]["actual"]
    assert a09["vision_only_events"] == 1 and a09["vision_only_event_units"] == 1
    assert a09["after_main_sources"] == ["arm-ring", "video-cam-1"]
    assert a09["after_second_camera_sources"] == ["arm-ring", "video-cam-1", "video-cam-2"]
    assert a09["after_second_camera_candidate_count"] == 3
    assert a09["after_second_camera_event_units"] == 1 and a09["replay_changed"] is False
    assert b["A09-04"]["status"] == "blocked"
    a10 = b["A10-04"]["subchecks"][0]["actual"]
    assert a10["new_model_count"] == 21 and a10["root_model_count"] == 126
    assert a10["new_weights_unique"] is True and a10["new_old_hash_overlap"] == 0
    assert a10["old_weight_reused"] is False and a10["old_105_unchanged"] is True
    assert a10["primary"]["n"] == 3125 and a10["primary"]["errors"] == 1037
    assert a10["primary"]["accuracy"] == pytest.approx(0.66816, abs=1e-15)
    assert a10["plan_control"]["accuracy"] == pytest.approx(0.7305389221556886, abs=1e-15)
    assert a10["coverage"]["double_boundary_coverage"] == pytest.approx(0.9697447210841474, abs=1e-15)
    assert a10["nested_a08_retraining"] is False
    assert a10["old_lr_reject_code"] == "model_feature_contract_mismatch:mdf_profile"


def test_batch5_a11_real_upstream_and_historical_mae(result):
    b = result["by_id"]
    a11 = b["A11-B5"]["subchecks"][0]["actual"]
    assert a11["frames"] == 37 and a11["a13_ok"] is True
    assert a11["turn_ms"] == 600.0 and a11["turn_confidence"] == 0.95
    assert a11["a09_event_count"] == 1 and a11["a09_event_units"] == 1
    assert a11["a11_candidate_status"] == "axis_degenerate"
    assert a11["a11_resolution_status"] == "pending"
    assert a11["a11_turn_candidate"] == "vision_elbow_minimum"
    assert a11["phase_intervals"] == [["concentric", 0.0, 600.0], ["eccentric", 600.0, 1200.0]]
    assert a11["four_stage_complete"] is False and a11["vision_used"] is True
    assert a11["a01_phase_records_valid"] is True
    hist = b["A11-03"]["subchecks"][0]["actual"]
    assert hist["n"] == 3106 and hist["curl_n"] == 628 and hist["noncurl_n"] == 2478
    assert hist["b5_csv_sha_equals_b4"] is True
    assert hist["overall_mae_ms"] == pytest.approx(13.457823567289118, abs=1e-9)


def test_batch5_batch4_closure_and_h01_h07_remain(result):
    b4 = result["batch4_regression"]
    assert b4["summary"]["pass"] == 11 and b4["summary"]["fail"] == 0
    assert b4["historical_summary"]["pass"] == 7
    assert b4["defect_count"] == 0
    assert b4["closed_defect_ids"] == ["A18-B4-D01"]
    assert b4["closed_defect_status"] == ["closed"]
    assert "affected_ids" in b4["notice_defect_to_a00_keys"]
    assert b4["notice_apply_statuses"] == ["applied", "applied"]


def test_batch5_json_serializable_and_evidence_paths_exist(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for iid in CHECKLIST_ORDER:
        assert result["by_id"][iid]["evidence"]
        for ev in result["by_id"][iid]["evidence"]:
            if ev.get("sha256") is not None:
                assert len(ev["sha256"]) == 64
            else:
                # missing is allowed only as an explicit flagged path; none expected in this batch
                assert ev.get("missing") is True


def test_batch5_tampered_expected_detected(monkeypatch):
    real_load = batch5.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch5/expected.v1.json"):
            data = copy.deepcopy(data)
            data["checklist"]["A13-02"]["base"]["achieved"] = 8
        return data

    monkeypatch.setattr(batch5, "load_json", tampered)
    result = run_batch5_acceptance(ROOT)
    assert result["by_id"]["A13-02"]["status"] == "fail"
    assert result["summary"]["fail"] == 1
    assert any(x.get("checklist_id") == "A13-02" for x in result["minimal_failure_examples"])
