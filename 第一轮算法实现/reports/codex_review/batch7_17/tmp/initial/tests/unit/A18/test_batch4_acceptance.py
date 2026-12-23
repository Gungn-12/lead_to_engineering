"""A18 第 4 批独立验收：按 02_验收清单 A09/A10/A11/A05 编号 + H01–H07 + 单场链。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch4
from tests.integration.a18_acceptance.batch4 import CHECKLIST_ORDER, H_ORDER, run_batch4_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch4_acceptance(ROOT)


def test_batch4_summary_11_pass_2_blocked_no_fail(result):
    assert result["summary"] == {
        "total": 13, "pass": 11, "fail": 0, "blocked": 2, "not_run": 0, "not_applicable": 0
    }
    assert list(result["by_id"]) == list(CHECKLIST_ORDER)
    assert result["by_id"]["A09-04"]["status"] == "blocked"
    assert result["by_id"]["A10-04"]["status"] == "blocked"
    assert all(result["by_id"][i]["status"] == "pass" for i in CHECKLIST_ORDER
               if i not in ("A09-04", "A10-04"))
    assert result["historical_summary"] == {
        "total": 7, "pass": 7, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0
    }
    assert list(result["historical"]) == list(H_ORDER)
    assert result["defects"] == [] and result["closed_defects"][0]["defect_id"] == "A18-B4-D01"
    assert result["closed_defects"][0]["status"] == "closed"


def test_batch4_historical_h01_h07_values(result):
    hist = result["historical"]
    assert hist["H01"]["subchecks"][0]["actual"]["blocks"] == 450000
    assert hist["H01"]["subchecks"][0]["actual"]["emg_samples"] == 18000000
    assert hist["H03"]["subchecks"][0]["actual"]["double_boundary_tp"] == 3106
    assert hist["H03"]["subchecks"][0]["actual"]["start_fn"] == 34
    assert hist["H03"]["subchecks"][0]["actual"]["double_boundary_fp"] == 33
    assert hist["H04"]["subchecks"][0]["actual"]["B_joint_correct"] == 3041
    assert hist["H04"]["subchecks"][0]["actual"]["BP_joint_correct"] == 3052
    assert hist["H04"]["subchecks"][0]["actual"]["BP_joint_f1_denominator"] == 6312
    assert hist["H05"]["subchecks"][0]["actual"]["n"] == 3106
    assert hist["H05"]["subchecks"][0]["actual"]["over_100ms"] == 24
    assert hist["H06"]["subchecks"][0]["actual"]["average_precision"]["6"] == pytest.approx(
        0.9233640297276305, abs=1e-12
    )
    assert hist["H07"]["subchecks"][0]["actual"]["LR_wrong"] == 846
    for hid in H_ORDER:
        assert hist[hid]["evidence"]
        assert hist[hid].get("evidence_level")


def test_batch4_a09_a10_a11_direct_probes(result):
    assert result["by_id"]["A09-01"]["subchecks"][0]["actual"]["main_segments"] == [
        [0.0, 600.0], [800.0, 1500.0], [1700.0, 3000.0]
    ]
    assert result["by_id"]["A09-01"]["subchecks"][0]["actual"]["left_499_segments"] == [[0.0, 1500.0]]
    assert result["by_id"]["A09-02"]["subchecks"][1]["actual"]["intervals"] == [
        [0.0, 600.0], [800.0, 3000.0]
    ]
    assert result["by_id"]["A09-02"]["subchecks"][3]["actual"]["split_decision"] == "no_split_uncalibrated"
    assert result["by_id"]["A09-03"]["subchecks"][2]["actual"]["after_n_pred"] == 3139
    assert result["by_id"]["A09-03"]["subchecks"][2]["actual"]["after_double_boundary_tp"] == 3106
    assert result["by_id"]["A10-01"]["subchecks"][0]["actual"]["quarters"]["10"] == [3, 3, 2, 2]
    assert result["by_id"]["A10-02"]["subchecks"][0]["actual"]["paths"] == {
        "nine_axis": "imu9_bp", "six_axis": "imu6_sp", "no_imu": "emg_flex_whole_session"
    }
    assert result["by_id"]["A10-02"]["subchecks"][0]["actual"]["no_imu_status"] == "unavailable"
    assert result["by_id"]["A10-04"]["subchecks"][0]["actual"]["error_code_prefix"] == (
        "model_feature_contract_mismatch:mdf_profile"
    )
    assert result["by_id"]["A11-01"]["subchecks"][0]["actual"]["extended_with_target_ms"] == 1020.0
    assert result["by_id"]["A11-04"]["subchecks"][0]["actual"]["last_t_ms"] == 37450.0
    assert result["by_id"]["A11-04"]["subchecks"][0]["actual"]["last_phase"] == pytest.approx(
        450.0 / 452.0, abs=1e-15
    )


def test_batch4_a05_auto_backtest_is_separate_and_passes(result):
    a = result["a05_auto_backtest"]
    assert a["status"] == "pass"
    assert a["actual"]["n_auto"] == 3139
    assert a["actual"]["match_status"] == {"tp": 3106, "tail": 33}
    assert a["actual"]["primary"]["average_precision"]["6"] == pytest.approx(
        0.8688773540092015, abs=1e-12
    )
    assert a["actual"]["primary"]["average_precision"]["9"] == pytest.approx(
        0.8783966287217114, abs=1e-12
    )
    assert a["actual"]["reference_without_any_auto_prediction"] == 34
    assert a["actual"]["reference_positive_without_any_auto_prediction"] == 1
    assert a["actual"]["given_segment_ap_reused"] is False
    assert result["by_id"]["A05-03"]["status"] == "pass"


def test_batch4_model_manifest_audit(result):
    m = result["model_manifest_audit"]
    assert m["status"] == "pass"
    assert m["A10"]["actual"]["model_count"] == 105
    assert m["A10"]["actual"]["auto_count"] == 63
    assert m["A10"]["actual"]["given_count"] == 42
    assert m["A10"]["actual"]["weights_bad_count"] == 0
    assert m["A10"]["actual"]["deployment_backup_available"] is False
    assert m["A05_auto"]["actual"]["model_count"] == 63
    assert m["A05_auto"]["actual"]["bad_hash_count"] == 0
    assert m["A05_auto"]["actual"]["boundary_source"] == "a09_auto"


def test_batch4_single_session_chain_sim06_curl(result):
    chain = result["single_session_chain"]
    assert chain["ok"] is True
    a = chain["actual"]
    assert a["subject"] == "SIM06" and a["exercise"] == "curl"
    assert a["raw"] == {"emg": 180000, "imu": 36000, "flex": 18000}
    assert a["labels"] == {"n": 32, "flags": 0}
    assert a["candidates"] == {"main": 31, "flex": 32}
    assert a["ledger"]["completed_roundtrip"] == 32
    assert a["ledger"]["event_units"] == 32
    assert a["split"]["n_children"] == 2
    assert a["split"]["gap_ms"] == [40200.0, 40400.0]
    assert a["classification"]["saved_mismatch"] == 0
    assert a["phase"]["saved_turn_mismatch"] == 0
    assert a["phase"]["status_pending"] == 32
    assert a["phase"]["four_stage_complete_false"] == 32
    assert a["quality"]["saved_probability_mismatch"] == 0
    assert a["quality"]["boundary_source"] == "a09_auto"
    assert chain["item"]["not_claims"]["online_causal"] is False


def test_batch4_a09_notice_defect_closed_after_A09_B5(result):
    # A09-B5-R1 fixed the B4 finding; the stale A18 assertion is updated by
    # A18-B5-R1 to assert closure, not the former failure.
    assert result["defects"] == []
    assert result["minimal_failure_examples"] == []
    d = result["closed_defects"][0]
    assert d["defect_id"] == "A18-B4-D01"
    assert d["status"] == "closed" and d["closed_in"] == "A09-B5-R1"
    assert d["owner"] == "A09"
    assert d["actual"]["to_a00_notice_has_affected_ids"] is True
    assert d["actual"]["to_a00_notice_has_reason"] is True
    assert d["actual"]["to_a00_notice_has_revision_time_ms"] is True
    assert d["actual"]["direct_apply_statuses"] == ["applied", "applied"]
    assert d["actual"]["pipeline_apply_statuses"] == ["applied", "applied"]
    assert d["actual"]["active_rep_ids"] == ["rep-m"]
    assert d["actual"]["notice_affected_ids"] == ["rep-m"]
    assert d["actual"]["notice_creates"] == 0
    assert d["first_deviation"] is None


def test_batch4_result_is_strict_json_and_evidence_paths_exist(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for item_id in CHECKLIST_ORDER:
        item = result["by_id"][item_id]
        assert item["evidence"], item_id
        for ev in item["evidence"]:
            assert ev["path"] and ev["sha256"] and len(ev["sha256"]) == 64, (item_id, ev)


def test_batch4_tampered_expected_is_detected_with_first_deviation(monkeypatch):
    real_load = batch4.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch4/expected.v1.json"):
            data = copy.deepcopy(data)
            data["historical"]["H03"]["n_pred"] = 9999
        return data

    monkeypatch.setattr(batch4, "load_json", tampered)
    result = run_batch4_acceptance(ROOT)
    assert result["historical"]["H03"]["status"] == "fail"
    assert any("H03" in (x.get("historical_id") or "") for x in result["minimal_failure_examples"])
    assert result["historical_summary"]["fail"] == 1
