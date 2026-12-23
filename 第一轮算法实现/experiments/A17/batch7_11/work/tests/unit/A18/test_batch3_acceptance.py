"""A18 第 3 批独立验收：按 02_验收清单 A04/A05/A08 编号的独立探针。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch3
from tests.integration.a18_acceptance.batch3 import CHECKLIST_ORDER, run_batch3_acceptance

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch3_acceptance(ROOT)


def test_batch3_summary_11_pass_1_blocked_no_fail(result):
    assert result["summary"] == {
        "total": 12, "pass": 11, "fail": 0, "blocked": 1, "not_run": 0, "not_applicable": 0
    }
    assert list(result["by_id"]) == list(CHECKLIST_ORDER)
    assert result["by_id"]["A05-03"]["status"] == "blocked"
    assert all(result["by_id"][i]["status"] == "pass" for i in CHECKLIST_ORDER if i != "A05-03")
    assert result["minimal_failure_examples"] == []
    assert len(result["blockers"]) == 1
    assert result["blockers"][0]["checklist_id"] == "A05-03"
    assert result["blockers"][0]["subcheck"] == "auto_boundary_coverage_false_positive"


def test_batch3_required_checks_all_pass(result):
    required = result["required_checks"]
    for key in ("uncalibrated_degradation", "raw_emg_09_branch", "packet_80ms_to_bins_100ms",
                "causal_prefix_invariance", "model_manifests"):
        assert required[key]["status"] == "pass", key
    raw = required["raw_emg_09_branch"]["actual"]
    assert raw["filtered"] is False
    assert raw["sample_rate_hz"] == 500.0
    assert raw["emg_points"] == 1222
    assert raw["probability"] == pytest.approx(0.012124305782424044, abs=1e-15)
    assert raw["probability_matches_saved_oof"] is True
    assert raw["t1_hit_status"] == "suspected"
    assert raw["t1_protected_metrics_affected"] == {
        "rep.count": False, "rep.status": False, "pace.rhythm": False,
        "video.rom": False, "encoder.speed": False,
    }


def test_batch3_required_check_values(result):
    required = result["required_checks"]
    packets = required["packet_80ms_to_bins_100ms"]["checks"][0]["actual"]
    assert packets["counts_per_packet"] == {"emg": 40, "imu": 8, "flex": 4}
    assert packets["last_sample_times_ms_last_packet"] == {"emg": 398.0, "imu": 390.0, "flex": 380.0}
    assert packets["boxes_per_packet"] == [0, 1, 1, 1, 1]
    assert packets["first_box_available_at_ms"] == 160.0
    assert packets["watermark_ms_after_five_packets"] == 400.0

    prefix = required["causal_prefix_invariance"]
    assert prefix["a08"]["prefix_message_count"] == 480
    assert prefix["a08"]["prefix_messages_sha256"] == (
        "98725a8d493c65cb3290b69fc0564f2022ca5ec739e5900310c1aaf6c6b78fb7"
    )
    assert prefix["a08"]["prefix_messages_unchanged_after_suffix"] is True
    assert prefix["a08"]["offline_baseline_model_rejected_code"] == "offline_model_not_streamable"
    assert prefix["a05"]["unchanged_after_future_branches"] is True

    manifests = required["model_manifests"]
    assert manifests["A05"]["actual"]["total_models"] == 63
    assert manifests["A05"]["actual"]["bad_hash_count"] == 0
    assert manifests["A05"]["actual"]["streaming_eligible"] is False
    assert manifests["A08"]["actual"]["root_model_count_total"] == 294
    assert manifests["A08"]["actual"]["total_joblib_on_disk"] == 294
    assert manifests["A08"]["actual"]["config_summary_matches_root"] is True
    assert manifests["A08"]["actual"]["profiles"]["causal_streaming"]["flags"] == [[True, False]]
    assert manifests["A08"]["actual"]["profiles"]["offline_baseline"]["flags"] == [[False, True]]


def test_batch3_result_is_strict_json_and_has_evidence_paths(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for item_id in CHECKLIST_ORDER:
        item = result["by_id"][item_id]
        assert item["evidence"], item_id
        for ev in item["evidence"]:
            assert ev["path"] and len(ev["sha256"]) == 64, (item_id, ev)
        assert item["status"] != "fail"
        assert all(sub.get("first_deviation") is None for sub in item["subchecks"] if sub["status"] == "pass")


def test_batch3_tampered_expected_is_detected_with_first_deviation(monkeypatch):
    real_load = batch3.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch3/expected.v1.json"):
            data = copy.deepcopy(data)
            data["checklist"]["A04-02"]["relative_drop"] = 0.9
        return data

    monkeypatch.setattr(batch3, "load_json", tampered)
    result = run_batch3_acceptance(ROOT)
    assert result["by_id"]["A04-02"]["status"] == "fail"
    assert result["summary"]["fail"] == 1
    assert result["minimal_failure_examples"]
    assert result["minimal_failure_examples"][0]["checklist_id"] == "A04-02"


def test_batch3_expected_fixture_is_pinned():
    expected = json.loads(
        (ROOT / "tests/fixtures/acceptance/batch3/expected.v1.json").read_text(encoding="utf-8")
    )
    assert expected["acceptance_version"] == "A18-B3-R1"
    assert set(expected["checklist"]) == set(CHECKLIST_ORDER)
    assert expected["required_checks"]["causal_prefix_invariance"]["a08_prefix_messages_sha256"] == (
        "98725a8d493c65cb3290b69fc0564f2022ca5ec739e5900310c1aaf6c6b78fb7"
    )
