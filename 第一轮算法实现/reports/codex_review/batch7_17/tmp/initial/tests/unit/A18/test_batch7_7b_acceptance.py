"""A18 第7批 7B 独立验收：解码/水位/流式候选/影子只读/差异/未完成端侧修订分相。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import batch7_7b
from tests.integration.a18_acceptance.batch7_7b import (
    ORDER, _first_difference, run_batch7_7b_acceptance,
)

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def result():
    return run_batch7_7b_acceptance(ROOT)


def test_batch7b_summary_and_scope(result):
    assert result["summary"] == {"total": 11, "pass": 10, "fail": 0, "blocked": 0, "not_run": 1, "not_applicable": 0}
    assert list(result["by_id"]) == list(ORDER)
    assert all(result["by_id"][i]["status"] == "pass" for i in ORDER[:10])
    assert result["by_id"]["7B-11"]["status"] == "not_run"
    assert result["full_7b_complete"] is False
    assert result["not_claims"]["shadow_candidate_path_verified"] is True
    assert result["not_claims"]["full_7b_verified"] is False
    assert result["not_claims"]["js_a09_ledger"] is False
    assert result["not_claims"]["js_a11_phase"] is False
    assert result["not_claims"]["7c"] is False and result["not_claims"]["takeover"] is False
    assert result["defects"] == []
    assert result["minimal_failure_examples"] == []
    assert result["a17_checklist"]["A17-01"]["full_status"] == "not_run"
    assert result["a17_checklist"]["A17-01"]["7b_subset"] == "partial_decode_to_candidate_only"


def test_batch7b_fixed_stream_identity_and_decode_parity(result):
    a1 = result["by_id"]["7B-01"]["subchecks"][0]["actual"]
    assert a1["line_stream_sha256"] == a1["declared_stream_sha256"] == a1["reference_stream_sha256"]
    assert a1["n_lines"] == 75 == a1["n_bins"]
    assert a1["session_id"] == "a17-7b-demo" and a1["mode"] == "emg_imu"
    assert a1["synthetic"] is True and a1["not_real_human_data"] is True
    assert a1["arrival_first_ms"] == 100 and a1["arrival_last_ms"] == 7500
    a2 = result["by_id"]["7B-02"]["subchecks"][0]["actual"]
    assert a2["summary_count"] == 75 and a2["summary_leaf_values"] == 1500
    assert a2["summary_first_difference"] is None and a2["channel_hash_first_difference"] is None
    assert a2["channel_hash_fields"] == 450
    assert a2["first_block"]["crc16"] == 37815 and a2["first_block"]["byte_length"] == 450
    assert a2["first_block"]["t0_us"] == 0 and a2["first_block"]["seq"] == {"emg": 0, "imu": 0, "flex": 0}
    assert a2["last_block"]["t0_us"] == 7400000
    assert a2["last_block"]["seq"] == {"emg": 3700, "imu": 740, "flex": 370}
    assert a2["last_block"]["crc16"] == 36102


def test_batch7b_ingest_watermarks_time_and_metadata(result):
    a = result["by_id"]["7B-03"]["subchecks"][0]["actual"]
    assert a["status_counts"] == {"accepted": 75}
    assert a["accepted_channel_records"] == 225
    assert a["ingest_projection_first_difference"] is None
    assert a["accepted_metadata_first_difference"] is None
    assert a["first_watermark_ms"] == 100 and a["last_watermark_ms"] == 7500
    assert a["first_available_at_ms"] == 100 and a["last_available_at_ms"] == 7500
    assert a["first_coverage_right_ms"] == {"emg": 100, "imu": 100, "flex": 100}
    assert a["last_coverage_right_ms"] == {"emg": 7500, "imu": 7500, "flex": 7500}
    assert a["first_path_available_ms"] == 100 and a["last_path_available_ms"] == 7500
    assert a["gap_records"] == 0 and a["diagnostics_records"] == 0
    assert a["max_time_abs_diff"] == 0.0 and a["first_time_difference"] is None


def test_batch7b_detector_boxes_candidate_and_state(result):
    a = result["by_id"]["7B-04"]["subchecks"][0]["actual"]
    assert a["state_counts"] == {"prep": 50, "active": 7, "rest": 18}
    assert a["state_change_steps"] == [50, 57]
    assert a["box_count"] == 75 and a["boxes_with_probability"] == 25 and a["candidate_count"] == 1
    assert a["box50"]["probability"] == pytest.approx(0.6856902356902358, abs=1e-15)
    assert a["box50"]["state"] == "active" and a["box50"]["reason"] == "enter_confirmed"
    assert a["box57"]["probability"] == pytest.approx(0.2243436347603014, abs=1e-15)
    assert a["box57"]["state"] == "rest" and a["box57"]["reason"] == "exit_confirmed"
    c = a["candidate"]
    assert c["candidate_id"] == "a08:emg_imu:a17-7b-demo:c1"
    assert (c["start_ms"], c["end_ms"], c["available_at_ms"], c["onset_available_at_ms"]) == (5000.0, 5700.0, 5800.0, 5100.0)
    assert c["status"] == "closed" and c["complete"] is True and c["reason"] == "hysteresis_exit_confirmed"
    assert c["n_bins"] == 7 and c["score"] == pytest.approx(0.6856902356902358, abs=1e-15)
    assert a["max_abs_probability_diff"] == 0.0
    assert a["detector_projection_first_difference"] is None
    assert a["first_feature_difference"] is None and a["first_event_difference"] is None


def test_batch7b_final_flush_and_snapshot(result):
    a = result["by_id"]["7B-05"]["subchecks"][0]["actual"]
    assert a["final"] == {"status": "finalized", "candidates": [], "complete": True, "coverage_complete": True,
                          "state": "rest", "watermark_ms": 7500, "available_at_ms": 7500, "pending": None,
                          "diagnostics": []}
    assert a["final_snapshot_projection_first_difference"] is None
    assert a["snapshot"]["machine_state"] == "rest"
    assert a["snapshot"]["next_box_index"] == 75 and a["snapshot"]["last_closed_box_index"] == 74
    assert a["snapshot"]["candidate_seq"] == 1 and a["snapshot"]["rest_ready"] is True
    assert a["snapshot"]["flushed"] is True and a["snapshot"]["has_partial_samples"] is False
    assert a["ingest_sample_counts"] == {"emg": 3750, "imu": 750, "flex": 375}
    assert a["ingest_first_sample_indices"] == {"emg": 0, "imu": 0, "flex": 0}
    assert a["ingest_summary"]["n_pending"] == {"emg": 0, "imu": 0, "flex": 0}
    assert a["ingest_availability_basis"] == {"emg": "arrival_ms", "imu": "arrival_ms", "flex": "arrival_ms"}


def test_batch7b_shadow_no_duplicate_count_or_audio(result):
    a = result["by_id"]["7B-06"]["subchecks"][0]["actual"]
    s = a["main_stats"]
    assert s == {"blocksDecoded": 75, "decodeErrors": 0, "acceptedSteps": 75, "duplicateSteps": 0,
                 "sessionMismatchSteps": 0, "boxes": 75, "candidates": 1, "ledgerWrites": 0,
                 "countWrites": 0, "promptWrites": 0, "audioCalls": 0}
    assert a["duplicate_first"] == {"status": "ok", "ingest_status": "accepted", "boxes": 1, "candidates": 0}
    assert a["duplicate_second"] == {"status": "ok", "ingest_status": "duplicate", "boxes": 0, "candidates": 0}
    d = a["duplicate_stats"]
    assert (d["acceptedSteps"], d["duplicateSteps"], d["boxes"], d["candidates"]) == (1, 1, 1, 0)
    assert (d["ledgerWrites"], d["countWrites"], d["promptWrites"], d["audioCalls"]) == (0, 0, 0, 0)
    assert a["duplicate_final"] == {"status": "finalized", "duplicate": False, "candidates": 0, "complete": True}
    assert a["duplicate_final_again"] == {"status": "duplicate", "duplicate": True}
    assert a["after_final_error_code"] == "shadow_set_finalized"
    assert a["snapshot_stats_equal_duplicate_stats"] is True


def test_batch7b_shadow_guard_no_takeover_exports(result):
    a = result["by_id"]["7B-07"]["subchecks"][0]["actual"]
    assert a["unconfigured_code"] == "A17_SHADOW_NOT_CONFIGURED"
    assert a["configured_shadow"] == {"process_status": "ok", "ingest_status": "accepted", "runtime_mode": "shadow",
                                      "read_only": True, "finalized": False, "session_id": "a17-7b-demo"}
    e = a["export_audit"]
    assert e["takeover_audio_prompt_ledger_related_names"] == []
    assert e["has_RepetitionLedger"] is False and e["has_phase_resolver"] is False
    assert e["has_processBlock"] is True and e["has_configureShadowRuntime"] is True


def test_batch7b_mirror_tests_parity_logs(result):
    a = result["by_id"]["7B-08"]["subchecks"][0]["actual"]
    assert a["node_version"] == "v24.15.0"
    assert a["parity_summary"] == {"total_checks": 29, "passed": 29, "failed": 0, "ok": True,
                                   "first_divergence": None, "max_abs_diff_any_float": 0}
    assert a["check_group_counts"] == {"decode": 7, "ingest": 9, "detector": 7, "routing": 6}
    assert a["node_tests_mirror"] == {"tests": 51, "pass": 51, "fail": 0, "skipped": 0}
    assert a["pytest_a17_mirror_passed"] == 17
    assert a["7a_parity_after_7b"] == {"total_checks": 86, "passed": 86, "failed": 0, "ok": True}
    assert a["mirror_node_equals_a17_original"] is True and a["mirror_parity_equals_a17_original"] is True
    assert a["a17_file_manifest_entries"] == 108 and a["a17_file_manifest_all_ok"] is True
    assert a["a17_final_all_exit_zero"] is True and a["a17_final_step_count"] == 7


def test_batch7b_routing_and_local_injection_scope(result):
    r = result["by_id"]["7B-09"]["subchecks"][0]["actual"]
    assert r["routing_check_count"] == 6 and r["routing_checks_ok"] == 6
    assert r["primary_by_id"]["no_calibration__emg_imu_flex"] == "emg_imu"
    assert r["primary_by_id"]["a04_02_three_trials__emg_imu_flex"] == "emg_imu_flex"
    assert r["primary_by_id"]["a04_05_uncalibrated__emg_imu_flex"] == "emg_imu"
    assert r["a04_05_emg_imu_flex_disabled"] == "flex_gate_closed:flex_polarity_conflict"
    assert r["a04_05_emg_imu_flex_allowed_modes"] == ["imu", "emg_imu"]
    assert r["a04_02_emg_imu_flex_primary"] == "emg_imu_flex"
    l = result["by_id"]["7B-10"]["subchecks"][0]["actual"]
    assert l["local_injection_summary"] == {"total_checks": 18, "passed": 18, "failed": 0, "ok": True}
    assert l["local_injection_method"] == "INJECTED_INTERMEDIATE_LOCAL_ONLY"
    assert l["local_injection_not_end_to_end"] is True and l["local_injection_equals_original"] is True
    assert l["not_in_js_scope_count"] == 3
    assert l["js_has_RepetitionLedger"] is False and l["js_has_phase_resolver"] is False


def test_batch7b_difference_audit_is_null_and_tamper_is_located(result):
    d = result["difference_audit"]
    assert d["first_any_difference"] is None
    assert d["earliest_time_difference"] is None and d["earliest_feature_difference"] is None
    assert d["earliest_event_difference"] is None and d["earliest_difference_time_ms"] is None
    assert all(v is None for v in d["layers"].values())
    assert d["max_abs_diff_any_float"] == 0.0
    # negative control: mutate exactly one probability in the step-level projection.
    probe = json.loads((ROOT / "experiments/A18/batch7_7b/independent_replay_7b.json").read_text(encoding="utf-8"))
    ref = json.loads((ROOT / "experiments/A17/7b/python_reference_7b.v1.json").read_text(encoding="utf-8"))
    actual_steps = []
    for i, s in enumerate(probe["replay"]["steps"]):
        actual_steps.append({"step": i, "state": s["state"], "watermark_ms": s["watermark_ms"],
                             "available_at_ms": s["available_at_ms"], "n_boxes": len(s["boxes"]),
                             "n_candidates": len(s["candidates"]), "boxes": copy.deepcopy(s["boxes"]),
                             "candidates": copy.deepcopy(s["candidates"])})
    actual_steps[57]["boxes"][0]["probability"] += 1e-6
    fd = _first_difference(actual_steps, ref["detector"]["steps"], "detector.steps")
    assert fd is not None
    assert fd["path"] == "detector.steps[57].boxes[0].probability"


def test_batch7b_tampered_expected_detected(monkeypatch):
    real_load = batch7_7b.load_json

    def tampered(path):
        data = real_load(path)
        if str(path).endswith("batch7_7b/expected.v1.json"):
            data = copy.deepcopy(data)
            data["checks"]["7B-04"]["box50"]["probability"] = 0.0
        return data

    monkeypatch.setattr(batch7_7b, "load_json", tampered)
    r = run_batch7_7b_acceptance(ROOT)
    assert r["by_id"]["7B-04"]["status"] == "fail"
    assert r["summary"]["fail"] == 1
    assert len(r["minimal_failure_examples"]) == 1


def test_batch7b_json_serializable_and_evidence_paths_exist(result):
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    for iid in ORDER:
        assert result["by_id"][iid]["evidence"]
        for ev in result["by_id"][iid]["evidence"]:
            assert ev.get("sha256") is not None and len(ev["sha256"]) == 64
