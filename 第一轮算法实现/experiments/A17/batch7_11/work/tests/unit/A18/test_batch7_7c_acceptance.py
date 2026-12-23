"""A18 第7批 7C 独立验收：prompt parity / 抑制 / 历史 / audio / takeover rollback。"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch7_7c
from tests.integration.a18_acceptance.batch7_7c import ORDER, run_batch7_7c_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch7_7c_acceptance(ROOT)


def test_batch7c_summary_scope_and_no_false_end_to_end(result):
    assert result["summary"] == {"total": 11, "pass": 8, "fail": 0, "blocked": 1, "not_run": 2, "not_applicable": 0}
    assert list(result["by_id"]) == list(ORDER)
    assert all(result["by_id"][x]["status"] == "pass" for x in ORDER[:8])
    assert result["by_id"]["7C-09"]["status"] == "blocked"
    assert result["by_id"]["7C-10"]["status"] == "not_run"
    assert result["by_id"]["7C-11"]["status"] == "not_run"
    assert result["full_7c_complete"] is False and result["production_takeover_open"] is False
    assert result["7c_prompt_and_rollback_layer_verified"] is True
    assert result["not_claims"]["full_end_to_end"] is False and result["not_claims"]["production_takeover"] is False
    assert result["first_divergence"] is None
    assert result["defects"] == [] and result["minimal_failure_examples"] == []


def test_batch7c_versions_thresholds_and_config(result):
    a = result["by_id"]["7C-01"]["subchecks"][0]["actual"]
    assert a["delivery_version"] == "A17-B7C-R1" and a["contract_version"] == "1.0.0"
    assert a["a16_config_version"] == "A16-CFG-B6-R2" and a["a16_algorithm_version"] == "A16-B6-R2"
    assert a["thresholds"] == {"feedback_min_evidence_quality": 0.6, "feedback_cooldown_ms": 8000.0,
                              "feedback_cooldown_min_rep_gap": 1, "compensation_trunk_lean_deg": 15.0,
                              "compensation_arm_forward_deg": 25.0, "fast_lowering_ratio_max": 0.8}
    assert a["thresholds_equal_a16"] is True
    assert a["qualified_takeover_paths"] == []
    assert a["test_only_qualification_path"] == "fixture:test-only-qualified"
    assert a["parity_check_count"] == 23 and a["mode_controller_check_count"] == 30


def test_batch7c_14_decisions_deep_equal_python(result):
    a = result["by_id"]["7C-02"]["subchecks"][0]["actual"]
    assert a["decision_count"] == 14
    assert a["case_ids"] == ["priority_select_rom", "duplicate_dedupe_key", "suppressed_cooldown_only_rom",
                              "cooldown_fallback_to_lowering_fast", "after_cooldown_issued_rom",
                              "frozen_suspected_merge", "pending_confirmation", "invalid_rep",
                              "tempo_only_lowering_fast", "no_evidence_missing_amplitude",
                              "message_id_first", "duplicate_message_id", "quality_below_threshold",
                              "evidence_forward_copy_dedupe"]
    assert a["node_equals_python_deep"] is True and a["decision_deep_equal_count"] == 14
    assert a["decision_first_difference"] is None
    assert a["status_counts"] == {"issued": 6, "duplicate": 2, "suppressed_cooldown": 1,
                                  "frozen_suspected_merge": 1, "pending_confirmation": 1,
                                  "not_eligible": 1, "no_actionable_candidate": 2}
    assert a["parity_summary"] == {"total_checks": 23, "passed": 23, "failed": 0, "ok": True, "first_divergence": None}
    assert a["decision_parity_check_count"] == 14 and a["non_decision_parity_check_count"] == 9


def test_batch7c_suppression_priority_and_fallback_semantics(result):
    a = result["by_id"]["7C-03"]["subchecks"][0]["actual"]
    assert a["priority_select_rom"]["status"] == "issued" and a["priority_select_rom"]["selected"] == "rom_short"
    assert a["priority_select_rom"]["feedback_id"] == "a16fb-8fc2b348bad8a07f7823"
    s = a["suppressed_cooldown_only_rom"]
    assert s["status"] == "suppressed_cooldown" and s["reason"] == "cooldown_active"
    assert s["feedback_present"] is False and s["selected"] is None
    assert s["cooldown_active"] is True and s["cooldown_elapsed_ms"] == 5000.0 and s["cooldown_window_ms"] == 8000.0
    f = a["cooldown_fallback_to_lowering_fast"]
    assert f["status"] == "issued" and f["selected"] == "lowering_fast" and f["cooldown_active"] is True
    assert a["duplicate_dedupe_key"]["status"] == "duplicate" and a["duplicate_dedupe_key"]["duplicate"] is True
    assert a["frozen_suspected_merge"]["feedback_present"] is False
    assert a["pending_confirmation"]["status"] == "pending_confirmation"
    assert a["no_evidence_missing_amplitude"]["reason"] == "amplitude_evidence_missing"
    assert a["quality_below_threshold"]["reason"] == "evidence_quality_below_threshold"
    assert a["duplicate_message_id"]["status"] == "duplicate" and a["duplicate_message_id"]["reason"] == "duplicate_message_id"


def test_batch7c_ledger_and_history(result):
    a = result["by_id"]["7C-04"]["subchecks"][0]["actual"]
    assert a["ledger_flow_equals_reference"] is True
    assert [r["id"] for r in a["ledger_flow_summary"]] == ["flow_1_issue", "flow_2_duplicate",
                                                            "flow_3_suppressed", "flow_4_fallback", "flow_5_after"]
    assert [(r["decision_log_len"], r["feedback_log_len"]) for r in a["ledger_flow_summary"]] == [(1, 1), (1, 1), (2, 1), (3, 2), (4, 3)]
    assert a["ledger_before_switch"] == {"decision_log_len": 4, "feedback_log_len": 3,
                                          "feedback_ids": ["a16fb-8fc2b348bad8a07f7823",
                                                           "a16fb-17d73abde58c32a4bfd9",
                                                           "a16fb-93c80485ffd8d5dbe7fc"]}
    assert a["archive_survives_session_switch"] is True
    assert a["readonly_message_after_mutate"] == "下一次动作恢复目标幅度，把动作做完整。"
    assert a["history_checks_all_ok"] is True and len(a["history_check_ids"]) == 3


def test_batch7c_audio_speak_once_and_no_audio_side_effects(result):
    a = result["by_id"]["7C-05"]["subchecks"][0]["actual"]
    assert len(a["audio_log"]) == 4
    assert [r["spoken"] for r in a["audio_log"]] == [True, False, True, False]
    assert a["audio_log"][1]["reason"] == "already_spoken"
    assert a["audio_log"][3]["reason"] == "not_issued_feedback"
    assert len(a["spoken_ids"]) == 2 and len(set(a["spoken_ids"])) == 2
    assert a["audio_checks_all_ok"] is True and len(a["audio_check_ids"]) == 5
    assert a["static_audio_api_symbol_hits"] == 0 and a["static_file_write_symbol_hits"] == 0


def test_batch7c_mode_failclosed_and_rollback(result):
    a = result["by_id"]["7C-06"]["subchecks"][0]["actual"]
    assert a["mode_summary"] == {"total_checks": 30, "passed": 30, "failed": 0, "ok": True}
    assert a["first_failure"] is None and a["testOnlyHarness"] is True
    assert a["production_qualified_paths"] == []
    assert all(a["key_checks"].values()) is True
    assert len(a["key_checks"]) == 16
    i = a["independent"]
    assert i["production_request_blocked_code"] == "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH"
    assert i["production_mode_after"] == "closed" and i["production_default_mode"] == "closed"
    assert i["override_forbidden_code"] == "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN"
    assert i["non_explicit_code"] == "A17_TAKEOVER_NOT_EXPLICIT" and i["mode_after_non_explicit"] == "shadow"
    assert i["missing_outlets_code"] == "A17_TAKEOVER_BLOCKED_OUTLET_MISSING"
    assert i["takeover_mode"] == "takeover" and i["rollback"]["mode_after"] == "shadow"
    assert i["emit_after_rollback"] == {"emitted": False, "reason": "not_in_takeover"}
    assert i["calls_after_rollback"] == {"repetition": 1, "feedback": 1, "readOldSession": 1, "legacyWrites": 0}
    assert i["second_takeover_mode"] == "takeover" and i["final_mode"] == "closed"
    assert i["rollback_when_closed_code"] == "A17_ROLLBACK_NOT_ACTIVE"


def test_batch7c_regressions_and_W_unchanged(result):
    a = result["by_id"]["7C-07"]["subchecks"][0]["actual"]
    assert a["node_version"] == "v24.15.0"
    assert a["node_tests"] == {"tests": 65, "pass": 65, "fail": 0, "skipped": 0}
    assert a["pytest_a17_passed"] == 22
    assert a["7a_parity"]["passed"] == 86 and a["7b_parity"]["passed"] == 29
    assert a["local_injection_7b"]["passed"] == 18
    assert a["export_check"] == {"checked": 16, "problems": 0, "ok": True}
    assert a["mirror_results_equal_a17_original"] is True and a["rebuilt_python_reference_equals_original"] is True
    w = result["by_id"]["7C-08"]["subchecks"][0]["actual"]
    assert w == {"w_files_checked": 5, "w_hashes_match_7a": True, "w_record_all_unchanged": True,
                 "patch_shadow_dryrun_exit": 0, "patch_prompt_dryrun_exit": 0}


def test_batch7c_blocked_missing_scope(result):
    blocked = result["by_id"]["7C-09"]["subchecks"][0]
    assert blocked["status"] == "blocked"
    assert blocked["actual"]["production_request_blocked_code"] == "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH"
    m = result["by_id"]["7C-10"]["subchecks"][0]["actual"]
    assert m == {"has_RepetitionLedger": False, "has_turn_candidates": False, "has_get_reference": False,
                 "has_update_reference": False, "has_review_response": False}
    assert result["by_id"]["7C-11"]["status"] == "not_run"
    assert result["not_claims"]["a19_included"] is False


def test_batch7c_tampered_expected_detected(monkeypatch):
    real_load = batch7_7c.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch7_7c/expected.v1.json"):
            data = copy.deepcopy(data)
            data["7C-02"]["decision_deep_equal_count"] = 0
        return data

    monkeypatch.setattr(batch7_7c, "load_json", tampered)
    r = run_batch7_7c_acceptance(ROOT)
    assert r["by_id"]["7C-02"]["status"] == "fail"
    assert r["summary"]["fail"] == 1
    assert len(r["minimal_failure_examples"]) == 1


def test_batch7c_json_serializable_and_evidence_paths_exist(result):
    import json
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for iid in ORDER:
        assert result["by_id"][iid]["evidence"]
        for e in result["by_id"][iid]["evidence"]:
            assert e.get("sha256") is not None and len(e["sha256"]) == 64
