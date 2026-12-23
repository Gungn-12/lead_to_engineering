"""A18 第 6 批独立验收：A14/A15/A16 + A09 回接、场景 A/B、写入顺序、01–18 清单。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch6
from tests.integration.a18_acceptance.batch6 import PRIMARY_ORDER, run_batch6_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch6_acceptance(ROOT)


def test_batch6_summary_10_pass_no_checklist_fail(result):
    assert result["summary"] == {
        "total": 10, "pass": 10, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0
    }
    assert list(result["by_id"]) == list(PRIMARY_ORDER)
    assert all(result["by_id"][i]["status"] == "pass" for i in PRIMARY_ORDER)
    assert result["previous_batch5_supersession"]["A09-04"]["current_status"] == "pass"
    assert result["previous_batch5_supersession"]["A09-04"]["previous_status"] == "blocked"
    assert len(result["defects"]) == 3
    assert [d["status"] for d in result["defects"]] == ["open", "open", "open"]


def test_batch6_a14_velocity_moment_tempo(result):
    b = result["by_id"]
    a1 = b["A14-01"]["subchecks"][0]["actual"]
    assert a1["reference_median_mps"] == 0.5
    assert a1["reference_contributor_count"] == 3
    assert a1["vl_at_0_4_pct"] == 20.0 and a1["vl_at_0_6_pct"] == -20.0
    assert a1["signed_delta_at_0_4"] == -0.1 and a1["signed_delta_at_0_6"] == 0.1
    assert a1["near_zero_status"] == "unavailable" and a1["near_zero_reason"] == "invalid_ref_velocity"
    assert a1["near_zero_vl"] is None
    a2 = b["A14-02"]["subchecks"][0]["actual"]
    assert a2["max_moment_nm"] == pytest.approx(29.41995, abs=1e-9)
    assert a2["absolute_status"] == "available"
    assert a2["uncalibrated_status"] == "unavailable" and a2["uncalibrated_reason"] == "uncalibrated_scale"
    assert a2["uncalibrated_max_moment_nm"] is None and a2["uncalibrated_basis"] == "relative_lever"
    assert a2["wrist_only_reason"] == "com_unavailable_wrist_not_com"
    assert a2["no_load_reason"] == "load_missing"
    a3 = b["A14-03"]["subchecks"][0]["actual"]
    assert a3["slow_cycle_total_deviation_ms"] == 4000.0
    assert a3["slow_cycle_candidate_status"] == "evidence_conflict"
    assert a3["slow_cycle_candidate_reason"] == "mdf_decline_without_velocity_loss"
    assert a3["artifact_velocity_status"] == "available" and a3["artifact_velocity_loss_pct"] == 20.0
    assert a3["moment_high_peak_times"] == [300.0]
    assert a3["deceleration_peak_times"] == [500.0]
    assert a3["emg_peak_times"] == [700.0]


def test_batch6_a15_pairing_delays_synergy(result):
    b = result["by_id"]
    a1 = b["A15-01"]["subchecks"][0]["actual"]
    assert a1["missing_fifth_status"] == "partial" and a1["missing_fifth_match_count"] == 9
    assert a1["missing_fifth_pairs"][4] == ["L6", "R6"]
    assert a1["missing_fifth_unpaired"] == [
        {"id": "R5", "side": "right", "reason": "no_compatible_counterpart_within_limits"}
    ]
    assert a1["tie_status"] == "ambiguous" and a1["tie_match_count"] == 0
    assert a1["tie_best_alignment"] == [["L1", "R9"]]
    assert a1["tie_runner_up_alignment"] == [["L2", "R9"]]
    a2 = b["A15-02"]["subchecks"][0]["actual"]
    assert a2["onset_value"] == 120.0 and a2["onset_lower"] == 80.0 and a2["onset_upper"] == 160.0
    assert a2["onset_claim"] == "left_started_later" and a2["top_entry_status"] == "undetermined"
    assert a2["up_duration_lower"] == -30.0 and a2["up_duration_upper"] == 90.0
    assert a2["up_duration_claim"] is None and a2["confirmed_claims"] == ["left_started_later"]
    assert a2["swapped_onset_value"] == -120.0 and a2["swapped_onset_claim"] == "right_started_later"
    a3 = b["A15-03"]["subchecks"][0]["actual"]
    assert a3["iou"] == pytest.approx(1.0 / 3.0, abs=1e-15)
    assert a3["intersection_ms"] == 50.0 and a3["union_ms"] == 150.0
    assert a3["empty_iou"] is None and a3["empty_union"] is True
    assert a3["disjoint_iou"] == 0.0 and a3["disjoint_active_disjoint"] is True
    assert a3["two_arms_status"] == "unavailable" and a3["two_arms_reason"] == "not_shoulder_arm_pair"


def test_batch6_a16_priority_mdc_and_prompt_immutability(result):
    b = result["by_id"]
    a1 = b["A16-01"]["subchecks"][0]["actual"]
    assert a1["selected"] == "rom_short" and a1["feedback_priority"] == 10
    assert a1["feedback_count"] == 1 and a1["compensation_eligible"] is True
    assert a1["compensation_suppression"] == "lower_priority_than_selected"
    assert a1["missing_amp_selected"] == "compensation_obvious"
    assert a1["missing_amp_rom_eligible"] is False
    assert a1["missing_amp_rom_reason"] == "amplitude_evidence_missing"
    a2 = b["A16-02"]["subchecks"][0]["actual"]
    assert a2["good_status"] == "short_term_improvement_observed"
    assert a2["good_delta_forward"] == 6.0 and a2["good_delta_lean"] == 0.0
    assert a2["lean_reasons"] == ["lean_back_increased"]
    assert a2["shrink_reasons"] == ["rom_shrunk"]
    assert a2["equal_status"] == "not_confirmed" and a2["equal_reasons"] == ["delta_not_above_mdc"]
    assert a2["equal_delta_forward"] == 4.0
    a3 = b["A16-03"]["subchecks"][0]["actual"]
    assert a3["one_post_status"] == "pending" and a3["one_post_improved"] is None
    assert "insufficient_followup_valid_reps" in a3["one_post_reasons"]
    assert a3["hip_status"] == "pending"
    assert "compensation_evidence_unavailable" in a3["hip_reasons"]
    assert a3["prompt_count_before"] == a3["prompt_count_after"] == 1
    assert a3["prompt_content_unchanged"] is True
    assert a3["prompt_time_unchanged"] is True and a3["prompt_id_unchanged"] is True
    assert a3["children_statuses"] == ["suppressed_cooldown", "suppressed_cooldown"]
    assert a3["reupload_duplicate"] is True


def test_batch6_a09_real_a15_receipt_and_alternating(result):
    a = result["by_id"]["A09-04"]["subchecks"][0]["actual"]
    assert a["before_event_units"] == 19 and a["before_completed_roundtrip"] == 19
    assert a["a15_pairing_status"] == "partial" and a["a15_match_count"] == 9
    assert a["a15_unpaired_count"] == 1 and a["a15_unpaired_id"] == "rep-R5"
    assert a["a15_all_receipts_valid"] is True
    assert a["after_completed_roundtrip"] == 19 and a["after_event_units"] == 10
    assert a["after_bilateral_groups"] == 9 and a["after_by_side_left"] == 9
    assert a["after_by_side_right"] == 10 and a["after_alternating_relations"] == 0
    assert a["boundaries_preserved"] is True and a["replacement_records_count"] == 0
    assert a["group_members_match_pairs"] is True and a["all_groups_valid"] is True
    assert a["replay_changed"] is False and a["reversed_replay_changed"] is False
    assert a["replay_duplicate_evidence_count"] == 10 and a["replay_new_group_ids"] == 0
    assert a["alternating_pairing_status"] == "matched" and a["alternating_match_count"] == 2
    assert a["alternating_after_event_units"] == 4 and a["alternating_after_completed_roundtrip"] == 4
    assert a["alternating_groups"] == 0 and a["alternating_relations"] == 2


def test_batch6_write_order_normal_and_frozen(result):
    w = result["write_order"]
    assert w["status"] == "pass"
    a = w["actual"]
    assert a["cycle_equals_saved"] is True and a["frozen_equals_saved"] is True
    assert a["calls"] == ["get_reference", "decide_feedback", "update_reference"]
    assert a["order"] == ["get_reference", "decide_feedback", "update_reference"]
    assert a["selected"] == "rom_short" and a["feedback_count"] == 1
    assert a["decision_snapshot_matches_frozen_snapshot"] is True
    assert a["decision_feedback_reference_snapshot_matches"] is True
    assert a["old_snapshot_unchanged"] is True
    assert a["feedback_log_unchanged_after_read_and_review"] is True
    assert a["snapshot_before"]["revision"] == 1 and a["snapshot_after"]["revision"] == 2
    assert a["snapshot_before"]["n_valid"] == 3 and a["snapshot_after"]["n_valid"] == 4
    assert a["frozen_order"] == ["get_reference", "decide_feedback", "update_reference_skipped"]
    assert a["frozen_decision_status"] == "frozen_suspected_merge"
    assert a["frozen_feedback_count"] == 0 and a["frozen_n_observations"] == 0


def test_batch6_algorithm_inventory_01_to_18_and_scenarios_not_run(result):
    inv = result["algorithm_inventory"]
    assert inv["algorithm_count"] == 18
    assert inv["algorithm_ids"] == [f"{i:02d}" for i in range(1, 19)]
    assert inv["all_entry_points_resolve"] is True and inv["entry_symbol_count"] == 51
    assert inv["all_test_dirs_exist"] is True
    assert all(r["entry_resolves"] and r["tests_dir_exist"] for r in inv["algorithms"])
    assert {r["id"] for r in inv["algorithms"]} == {f"{i:02d}" for i in range(1, 19)}
    assert all(r["entry"] and r["tests"] and r["validated"] and r["missing"] for r in inv["algorithms"])
    sa = result["scenario_audit"]["A"]
    sb = result["scenario_audit"]["B"]
    assert sa["expected_count"] == 16 and sa["all_expected_entries_present"] is True
    assert sa["expected_algorithm_ids"] == [f"{i:02d}" for i in list(range(1, 15)) + [16, 17]]
    assert sb["expected_count"] == 18 and sb["all_expected_entries_present"] is True
    assert sa["end_to_end_status"] == sb["end_to_end_status"] == "not_run_no_single_scenario_run"
    assert sa["independently_accepted"] is False and sb["independently_accepted"] is False
    assert result["scenario_audit"]["summary"] == {"A": "not_run", "B": "not_run"}


def test_batch6_known_defects_and_minimal_examples(result):
    d = result["defects"]
    assert d[0]["defect_id"] == "A18-B6-D01" and d[0]["owner"] == "A11"
    assert d[0]["expected_by_test"] == "A09-B5-R1" and d[0]["actual"] == "A09-B6-R1"
    assert 83 in d[0]["source_lines"]
    assert d[1]["id"] == "A15-B6-GAP-01" and d[1]["status"] == "open"
    assert "member_already_grouped" in d[1]["rejected_reasons"]
    assert d[1]["after_revision_event_units"] == 2 and d[1]["after_revision_bilateral_groups"] == 1
    assert d[2]["id"] == "A15-B6-GAP-02" and d[2]["status"] == "open"
    assert "body_site" in d[2]["missing_leaf_fields"]
    assert result["minimal_failure_examples"]
    assert result["minimal_failure_examples"][0]["defect_id"] == "A18-B6-D01"


def test_batch6_json_serializable_and_evidence_paths_exist(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for iid in PRIMARY_ORDER:
        assert result["by_id"][iid]["evidence"]
        for ev in result["by_id"][iid]["evidence"]:
            assert ev.get("sha256") is not None and len(ev["sha256"]) == 64


def test_batch6_tampered_expected_detected(monkeypatch):
    real_load = batch6.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch6/expected.v1.json"):
            data = copy.deepcopy(data)
            data["checklist"]["A15-01"]["missing_fifth_match_count"] = 8
        return data

    monkeypatch.setattr(batch6, "load_json", tampered)
    result = run_batch6_acceptance(ROOT)
    assert result["by_id"]["A15-01"]["status"] == "fail"
    assert result["summary"]["fail"] == 1
    assert any(x.get("checklist_id") == "A15-01" for x in result["minimal_failure_examples"])
