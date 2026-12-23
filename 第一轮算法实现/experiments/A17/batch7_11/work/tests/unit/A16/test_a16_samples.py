"""Validate the frozen round-1 samples handed to A14 (files in experiments/A16)."""

from __future__ import annotations

import json
from pathlib import Path

from smartmuscle.core import validate_record

ROUND = Path(__file__).resolve().parents[3] / "experiments" / "A16" / "round1"


def _load(name: str) -> dict:
    return json.loads((ROUND / name).read_text(encoding="utf-8"))


def test_available_sample_is_contract_valid_and_history_is_before_current_action() -> None:
    doc = _load("reference_available.snapshot.json")
    assert validate_record(doc["record"]).valid
    assert doc["as_of_ms"] == 30000.0
    assert doc["revision"] == 1
    assert doc["values"] == {
        "concentric_mean_velocity_mps": 0.5,
        "elbow_rom_deg": 98.0,
        "emg_rms_concentric_uv": 108.0,
    }
    assert set(doc["statuses"].values()) == {"available"}
    assert doc["comparability"]["comparable"] is True
    assert doc["comparability"]["cross_day"] is True
    for metric in doc["metrics"].values():
        assert metric["aggregation"] == "median"
        assert metric["n_required"] == 3
        assert [c["rep_id"] for c in metric["contributions"]] == ["rep-1", "rep-2", "rep-3"]
    assert doc["contributing_event_versions"]["concentric_mean_velocity_mps"] == [
        "rep-1@1",
        "rep-2@1",
        "rep-3@1",
    ]
    assert "rep-current" not in json.dumps(doc["metrics"])
    assert "rep-current" not in json.dumps(doc["visible_history"])
    assert doc["usage"]["expected"] == doc["values"]


def test_insufficient_sample_has_null_values_and_specific_reasons() -> None:
    doc = _load("reference_insufficient.snapshot.json")
    assert validate_record(doc["record"]).valid
    assert doc["statuses"]["concentric_mean_velocity_mps"] == "pending"
    assert doc["values"]["concentric_mean_velocity_mps"] is None
    assert doc["reasons"]["concentric_mean_velocity_mps"] == "insufficient_valid_repetitions"
    assert doc["metrics"]["concentric_mean_velocity_mps"]["n_valid"] == 2
    assert doc["statuses"]["elbow_rom_deg"] == "unavailable"
    assert doc["reasons"]["elbow_rom_deg"] == "no_observations_visible"


def test_condition_gate_samples_show_missing_and_mismatch_with_visible_history() -> None:
    doc = _load("condition_gate.snapshots.json")
    missing = doc["condition_missing"]
    mismatch = doc["condition_mismatch"]
    assert missing["status"] == "condition_missing"
    assert missing["missing_keys"] == ["load_kg"]
    assert missing["entry"]["status"] == "unavailable"
    assert missing["entry"]["value"] is None
    assert missing["snapshot"]["comparability"]["comparable"] is False
    assert missing["visible_history_count"] == 4
    assert mismatch["status"] == "condition_mismatch"
    assert mismatch["mismatched_keys"] == ["load_kg"]
    assert mismatch["entry"]["reason"] == "condition_mismatch"
    assert mismatch["snapshot"]["comparability"]["comparable"] is False
    assert validate_record(missing["snapshot"]["record"]).valid
    assert validate_record(mismatch["snapshot"]["record"]).valid


def test_revision_invalidation_sample_keeps_old_snapshot_unchanged() -> None:
    before = _load("revision_invalidation.before.snapshot.json")
    after = _load("revision_invalidation.after.snapshot.json")
    log = _load("revision_invalidation.log.json")
    assert validate_record(before["record"]).valid
    assert validate_record(after["record"]).valid
    assert before["snapshot_id"] == after["snapshot_id"]
    assert (before["revision"], after["revision"]) == (1, 2)
    assert before["values"]["emg_rms_concentric_uv"] == 120.0
    assert after["values"]["emg_rms_concentric_uv"] == 140.0
    assert after["metrics"]["emg_rms_concentric_uv"]["n_valid"] == 3
    assert [c["event_version"] for c in after["metrics"]["emg_rms_concentric_uv"]["contributions"]] == [
        "rep-1@1",
        "rep-3@1",
        "rep-4@1",
    ]
    assert any(
        item["reason"] == "emg_contaminated"
        for item in after["metrics"]["emg_rms_concentric_uv"]["excluded"]
    )
    assert any(
        item["event_version"] == "rep-2@1"
        for item in after["metrics"]["emg_rms_concentric_uv"]["superseded"]
    )
    assert log["old_snapshot_unchanged"] is True
    assert log["old_snapshot_sha256"] == log["old_snapshot_sha256_after"]
    assert log["record_valid_before"] and log["record_valid_after"]
    assert [item["snapshot_revision"] for item in log["sequence"] if "snapshot_revision" in item] == [1, 2]
    step4 = log["sequence"][-1]
    assert step4["same_object_as_before"] is True and step4["matches_original"] is True


def test_condition_key_document_lists_all_three_profiles_and_example_keys() -> None:
    doc = _load("condition_keys.v1.json")
    assert doc["version"] == "A16-COND-1.0.0"
    assert len(doc["profile_keys"]["standard"]) == 7
    assert len(doc["profile_keys"]["tempo"]) == 10
    assert len(doc["profile_keys"]["support"]) == 9
    assert "action_variant=" in doc["example_context_key"]
    assert "target_tempo=" in doc["example_tempo_context_key"]
    assert "support_task=" in doc["example_support_context_key"]


def test_sample_check_summary_reports_all_snapshots_valid() -> None:
    summary = _load("sample_check.json")
    assert summary["all_expected_snapshots_contract_valid"] is True
    assert summary["synthetic_not_measured"] is True
    assert len(summary["checks"]) == 6
    assert all(item["record_valid"] for item in summary["checks"])
    assert summary["expectations"]["invalidation_sequence_values"] == [120.0, 140.0]
    assert summary["expectations"]["invalidation_revisions"] == [1, 2]
