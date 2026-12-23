"""A18 第7批整体独立验收：官方 A17 四编号、无秤 18 算法回归、第八批基线。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance.batch7_overall import run_batch7_overall_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch7_overall_acceptance(ROOT)


def test_batch7_overall_checklist_summary(result):
    assert result["summary"] == {"total": 4, "pass": 2, "fail": 0, "blocked": 2, "not_run": 0, "not_applicable": 0}
    assert {k: v["status"] for k, v in result["official_checklist"].items()} == {
        "A17-01": "blocked", "A17-02": "pass", "A17-03": "blocked", "A17-04": "pass"}
    assert result["overall_pass"] is False and result["overall_decision"] == "blocked_not_all_passed"
    assert result["full_no_scale_chain_complete"] is False
    assert result["first_divergence"] is None
    assert result["defects"] == []


def test_batch7_overall_round_summaries(result):
    assert result["round_summaries"]["7A"]["summary"] == {"total": 10, "pass": 10, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0}
    assert result["round_summaries"]["7B"]["summary"] == {"total": 11, "pass": 10, "fail": 0, "blocked": 0, "not_run": 1, "not_applicable": 0}
    assert result["round_summaries"]["7C"]["summary"] == {"total": 11, "pass": 8, "fail": 0, "blocked": 1, "not_run": 2, "not_applicable": 0}
    assert result["round_parities"]["7A"]["passed"] == 86
    assert result["round_parities"]["7B"]["passed"] == 29
    assert result["round_parities"]["7C"]["passed"] == 23
    assert result["round_parities"]["all_first_divergence_null"] is True


def test_batch7_overall_a1701_blocked_full_chain(result):
    it = result["official_checklist"]["A17-01"]
    assert it["status"] == "blocked"
    assert it["subchecks"][0]["status"] == "pass"
    assert it["subchecks"][0]["actual"] == {"7A": 86, "7B": 29, "7C": 23, "all_first_divergence_null": True}
    b = it["subchecks"][1]["actual"]
    assert b["js_a09_repetition_ledger"] is False and b["js_a11_phase"] is False
    assert b["js_a16_reference_review_update"] is False and b["7B_11"] == "not_run" and b["7C_10"] == "not_run"


def test_batch7_overall_a1702_layered_pass(result):
    it = result["official_checklist"]["A17-02"]
    assert it["status"] == "pass"
    assert it["subchecks"][0]["actual"] == {"7A-05": "pass", "7A-06": "pass", "7A-08": "pass",
                                             "7C-05": "pass", "7C-06": "pass"}
    assert "production takeover" in (it.get("notes") or "")


def test_batch7_overall_a1703_blocked_threshold_chain(result):
    it = result["official_checklist"]["A17-03"]
    assert it["status"] == "blocked"
    assert it["subchecks"][0]["actual"] == {"W_files_match_7a": True}
    b = it["subchecks"][1]["actual"]
    assert b["short_800ms_candidate_test"] is False and b["low_20deg_candidate_test"] is False
    assert b["not_returned_145deg_visual_test"] is False and b["W_wired"] is False
    assert b["W_hashes_unchanged"] is True


def test_batch7_overall_a1704_three_rounds_and_boundary(result):
    it = result["official_checklist"]["A17-04"]
    assert it["status"] == "pass"
    assert it["subchecks"][0]["actual"] == {"7A": 86, "7B": 29, "7C": 23, "node": "v24.15.0"}
    assert it["subchecks"][1]["actual"]["wrong_mdf_code"] == "model_compatibility_mismatch"
    assert it["subchecks"][2]["actual"]["production_qualified_paths"] == []
    assert it["subchecks"][2]["actual"]["production_request_blocked"] is True


def test_batch7_overall_all_no_scale_algorithms_resolve(result):
    inv = result["algorithm_inventory"]
    assert inv["algorithm_count"] == 18
    assert inv["algorithm_ids"] == [f"{i:02d}" for i in range(1, 19)]
    assert inv["entry_symbol_count"] == 51 == inv["callable_entry_count"]
    assert inv["all_entry_points_resolve"] is True and inv["all_test_dirs_exist"] is True
    ns = result["no_scale"]
    assert ns["smartmuscle_submodule_count"] == 16
    assert ns["scale_or_a19_named_files_in_smartmuscle"] == []
    assert ns["smartmuscle_scale_module_spec"] is False and ns["smartmuscle_support_module_spec"] is False
    assert ns["a19_included"] is False and ns["scale_input_present"] is False
    assert ns["a00_full_no_scale_chain_complete"] is False


def test_batch7_overall_tests_and_minimal_failure_example(result):
    t = result["tests"]
    assert t["A18_7c_new_tests"]["tests"] == 11 and t["A18_7c_new_tests"]["failures"] == 0
    assert t["A18_all_tests"]["tests"] == 126 and t["A18_all_tests"]["failures"] == 0
    assert t["node_tests_mirror"] == {"tests": 65, "pass": 65, "fail": 0, "log": "experiments/A18/batch7_7c/node_tests_7c_mirror.log"}
    assert t["all_excluding_A17"]["tests"] == 1294 and t["all_excluding_A17"]["failures"] == 1
    assert t["all_excluding_A17_and_stale_A11"]["tests"] == 1293 and t["all_excluding_A17_and_stale_A11"]["failures"] == 0
    assert t["combined_coverage"] == {"tests": 1316, "passed": 1315, "failed": 1, "note": "1293 passed non-A17 + 22 passed A17 mirror; 1 failed A11 stale pin. Not one single pytest command; partition run."}
    n = result["minimal_failure_examples"][0]
    assert n["id"] == "A18-B6-D01" and n["expected"] == "A09-B5-R1" and n["actual"] == "A09-B6-R1"
    assert "test_a11_batch5_integration.py" in n["location"] and "test_a11_batch5_integration.py" in n["nodeid"]


def test_batch7_overall_baseline_digest_verified(result):
    b = result["batch8_baseline"]
    assert b["validated_path_refs"] == 21 and b["all_refs_ok"] is True
    assert b["missing"] == [] and b["mismatched"] == []
    assert b["bundle_count"] == 8 and b["fixture_count"] == 2
    assert b["versions"]["A17_final"] == "A17-B7C-R1"
    assert b["versions"]["a19_included"] is False and b["versions"]["scale_input_present"] is False
    assert len(b["parameters_sha256"]) == 4
    assert b["digest"]["parameters"]["configs_A17_tree"]["files"] == 3
    assert len(b["outputs_sha256"]) == 12
    assert result["batch8_digest_digest_sha"] == b["sha256"]


def test_batch7_overall_blockers_scope_and_json(result):
    ids = [b["id"] for b in result["blockers"]]
    assert "OVERALL-B7-JS-FULL-CHAIN" in ids and "OVERALL-B7-A17-03" in ids
    assert "OVERALL-B7-PRODUCTION-TAKEOVER" in ids and "A18-B6-D01" in ids
    assert result["not_claims"]["full_batch7_pass"] is False
    assert result["not_claims"]["production_takeover"] is False and result["not_claims"]["a19_included"] is False
    json.dumps(result, ensure_ascii=False, allow_nan=False)
