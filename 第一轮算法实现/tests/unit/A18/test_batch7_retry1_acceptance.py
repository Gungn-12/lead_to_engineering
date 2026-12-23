"""A18 第七批返修后独立复验：旧失败反例→当前修复、动态重判官方编号。"""
from __future__ import annotations

import json
from pathlib import Path
import pytest
from tests.integration.a18_acceptance.batch7_retry1 import ORDER, run_batch7_retry1_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch7_retry1_acceptance(ROOT)


def test_retry1_summary_is_dynamic_current_not_r1_copy(result):
    assert result["summary"] == {"total": 14, "pass": 11, "fail": 0, "blocked": 3, "not_run": 0, "not_applicable": 0}
    assert list(result["by_id"]) == list(ORDER)
    assert result["official_a17"] == {"A17-01": "blocked", "A17-02": "pass", "A17-03": "blocked", "A17-04": "pass"}
    assert result["related"] == {"A00-04": "blocked", "A16-02": "pass", "A11-P6": "pass", "A09-P4": "pass"}
    assert result["overall_pass"] is False and result["overall_decision"] == "not_passed_full_chain_still_blocked"
    assert result["old_snapshot"]["head"] == "70ed4398d5bb51ee665fe14149fc9ef69159ed5d"
    assert result["previous_r1_reference"].startswith("reports/acceptance/A18_batch7_overall_round1/")


def test_retry1_s1_s2_s4_old_failed_current_fixed(result):
    for k in ("S1", "S2", "S3", "S4", "P2", "P3"):
        b = result["by_id"][k]
        assert b["status"] == "pass", k
        assert b["old_version_failed_as_expected"] is True, k
        assert b["current_fixed_pass"] is True, k
    s1 = result["counterexamples"]["S1"]
    assert s1["old_observed"]["nonEmptySet_mode"] == "takeover" and s1["old_observed"]["mutatedSet_mode"] == "takeover"
    assert s1["current_observed"]["all_outputs_zero"] is True
    s2 = result["counterexamples"]["S2"]
    assert s2["old_observed"]["calls"]["rep"] == 1 and s2["old_observed"]["calls"]["feedback"] == 1
    assert s2["current_observed"]["second_code"] == "A17_TAKEOVER_ALREADY_ACTIVE"
    assert s2["current_observed"]["calls_after_rollback"] == {"feedback": 0, "rep": 0, "legacy": 0, "readOld": 0}
    s3 = result["counterexamples"]["S3"]["current_observed"]
    assert s3["uncalibrated"]["mode"] == "emg_imu" and s3["uncalibrated"]["modelSource"] == "sibling"
    assert s3["negative"]["flexPolarity"] == -1 and s3["negative"]["candidates"] == 0
    s4 = result["counterexamples"]["S4"]["current_observed"]
    assert s4["absent"]["closed"] is False and s4["absent"]["reason"] == "residual_box"
    assert all(x["right"] == 1200 and x["first"] == 1100 for x in s4["clockJump"])


def test_retry1_p2_p3_current_probes_and_old_controls(result):
    p2 = result["counterexamples"]["P2"]
    p3 = result["counterexamples"]["P3"]
    assert p2["old_observed"]["load"]["improved"] is True and p2["old_observed"]["time"]["improved"] is True
    assert p2["current_observed"]["load"]["status"] == "not_comparable" and p2["current_observed"]["load"]["improved"] is None
    assert p2["current_observed"]["time"]["status"] == "not_comparable" and p2["current_observed"]["time"]["improved"] is None
    assert p2["current_observed"]["control"]["improved"] is True
    assert p3["old_observed"]["unit"]["improved"] is True
    assert p3["current_observed"]["unit"]["status"] == "pending" and p3["current_observed"]["unit"]["improved"] is None
    assert "compensation:metric_unit_mismatch" in p3["current_observed"]["unit"]["reasons"]


def test_retry1_a1701_blocked_on_single_full_chain_only(result):
    b = result["by_id"]["A17-01"]
    assert b["status"] == "blocked"
    assert b["conditions"] == {"round_subsets_pass": True, "narrow_ports_present": True, "single_full_chain": False}
    chain = b["actual"]
    assert (chain["7a_checks"], chain["7b_checks"], chain["7c_checks"], chain["round2_checks"]) == (86, 29, 23, 33)
    assert all(chain["js_narrow_ports"].values())
    assert chain["a00_candidate_ready"] is False and chain["a00_dispatch_enabled"] is False
    assert "projection" in chain["comparison_mode"]


def test_retry1_a1702_a1704_pass_after_real_current_tests(result):
    assert result["by_id"]["A17-02"]["status"] == "pass"
    assert all(result["by_id"]["A17-02"]["conditions"].values())
    assert result["by_id"]["A17-04"]["status"] == "pass"
    assert all(result["by_id"]["A17-04"]["conditions"].values())
    ts = result["tests_current"]
    assert ts["node_tests_current"] == {"tests": 82, "pass": 82, "fail": 0, "skipped": 0,
                                        "log": "experiments/A18/batch7_retry1/logs/node_tests_current.log"}
    assert ts["pytest_A17"]["passed"] == 26 and ts["pytest_A16"]["passed"] == 139
    assert ts["pytest_A11"]["passed"] == 69 and ts["pytest_A09"]["passed"] == 99


def test_retry1_a1703_synthetic_boundary_passes_but_full_blocked(result):
    b = result["by_id"]["A17-03"]
    assert b["status"] == "blocked"
    assert b["conditions"] == {"synthetic_boundary_reachable": True, "w_files_unchanged": True,
                               "full_chain": False, "real_video": False}
    # the boundary local evidence is genuinely current, not historical R1
    from tests.integration.a18_acceptance.batch7_retry1 import RETRY1_VERSION
    assert result["acceptance_version"] == RETRY1_VERSION
    assert b["subchecks"][0]["status"] == "pass" and b["subchecks"][1]["status"] == "blocked"
    assert "short_400ms" in b["subchecks"][0]["detail"] or "400" in b["subchecks"][0]["detail"]


def test_retry1_related_a00_a16_a11_a09(result):
    assert result["by_id"]["A00-04"]["status"] == "blocked"
    assert result["by_id"]["A00-04"]["conditions"]["candidate_not_ready"] is True
    assert result["by_id"]["A16-02"]["status"] == "pass"
    assert all(result["by_id"]["A16-02"]["conditions"].values())
    assert result["by_id"]["A11-P6"]["status"] == "pass"
    assert result["by_id"]["A11-P6"]["conditions"]["functional_pin_removed"] is True
    assert result["by_id"]["A11-P6"]["conditions"]["a09_is_b7"] is True
    assert result["by_id"]["A11-P6"]["conditions"]["snapshot_is_stale"] is True
    assert result["by_id"]["A09-P4"]["status"] == "pass"
    assert result["by_id"]["A09-P4"]["conditions"]["fresh_rebuild_equal"] is True


def test_retry1_level_matrix_is_explicit(result):
    m = result["level_matrix"]
    assert set(m) == {"synthetic_fixed_vector", "local_injection", "raw_input_replay", "complete_chain", "real_device"}
    assert m["complete_chain"]["status"] == "blocked" and m["real_device"]["status"] == "not_run"
    assert "local" in m["local_injection"]["status"]
    assert result["replay100"] == {"sessions": 100, "complete": 100, "packets": 450000,
                                  "acceptedSteps": 450000, "decodeErrors": 0, "boxes": 360000,
                                  "candidates": 3165, "writes": 0}


def test_retry1_old_probe_matches_codex_review_files(result):
    old_node = json.loads((ROOT / "experiments/A18/batch7_retry1/codex_probe_node_old.json").read_text())
    old_py = json.loads((ROOT / "experiments/A18/batch7_retry1/codex_probe_py_old.json").read_text())
    assert old_node == json.loads((ROOT / "reports/codex_review/batch7_01/probes_node.json").read_text())
    assert old_py == json.loads((ROOT / "reports/codex_review/batch7_01/probes_py.json").read_text())
    assert result["old_snapshot"]["old_probe_node_equals_reviewed"] is True
    assert result["old_snapshot"]["old_probe_py_equals_reviewed"] is True


def test_retry1_current_full_suite_failures_are_reported_not_hidden(result):
    f = result["tests_current"]["current_full_isolated"]
    assert f["failed"] == 10 and f["passed"] == 1362
    assert any("test_batch7_prepare.py" in x for x in f["failed_nodeids"])
    assert any("test_batch7_7c_acceptance" in x for x in f["failed_nodeids"])
    assert result["blockers"]


def test_retry1_result_json_serializable(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
