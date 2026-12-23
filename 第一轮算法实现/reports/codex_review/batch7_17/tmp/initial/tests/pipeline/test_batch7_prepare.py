"""A00 batch-7 preparation: fixed replay input, Python nodes, source models, deps."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "experiments" / "A00" / "batch7_prepare"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def _load(name: str):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def test_preparation_files_and_no_a19_are_present():
    for name in (
        "fixed_replay_input.v1.json",
        "python_expected_outputs.v1.json",
        "frozen_source_models.v1.json",
        "contract_dependency_status.v1.json",
        "verification_result.v1.json",
    ):
        assert (HERE / name).is_file(), name
    fixed = _load("fixed_replay_input.v1.json")
    status = _load("contract_dependency_status.v1.json")
    assert fixed["contract_version"] == "1.0.0"
    assert fixed["not_included"]["A19"].startswith("not included in batch 7")
    assert status["a19_included"] is False
    assert status["contract"]["version"] == "1.0.0"
    assert status["node"]["available_for_offline_7A_parity"] is True


def test_fixed_input_hashes_and_declared_versions_are_current():
    fixed = _load("fixed_replay_input.v1.json")
    digest = hashlib.sha256((HERE / "fixed_replay_input.v1.json").read_bytes()).hexdigest()
    expected = _load("python_expected_outputs.v1.json")
    assert expected["fixed_replay_input_sha256"] == digest
    assert fixed["a02_decode"]["line_sha256"] == hashlib.sha256(
        fixed["a02_decode"]["line"].encode("utf-8")
    ).hexdigest()
    assert fixed["a08_causal_streaming"]["n_bins"] == 55
    assert fixed["a08_causal_streaming"]["bin_ms"] == 100.0
    assert len(fixed["a08_causal_streaming"]["models"]) == 7
    status = _load("contract_dependency_status.v1.json")
    assert status["contract"]["mdf_profiles"] == ["history_bin256", "app_legacy", "welch_v04"]
    assert status["contract"]["mdf_profiles_interchangeable"] is False
    assert status["contract"]["files"]["contracts/v1/INTERFACES.md"]["sha256"] == (
        "cb114e0f801e0cdbc5b241fb6568e0f03cae5d51fb9e75dedf412103f3134246"
    )
    assert status["contract"]["files"]["contracts/v1/mdf_profiles.json"]["sha256"] == (
        "9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71"
    )
    assert status["node"]["version"] == "v24.15.0"


def test_source_model_inventory_keeps_real_vs_offline_lookahead_vs_fixtures_separate():
    inv = _load("frozen_source_models.v1.json")
    summary = inv["classification_summary"]
    assert summary["real_causal_streaming_model"] == 147
    assert summary["real_frozen_deployment_backup_model"] == 21
    assert summary["offline_lookahead_model"] == 147
    assert summary["offline_research_model"] == 231
    assert sum(summary.values()) == 546
    assert inv["verification"]["weights_checked"] == 546
    assert inv["verification"]["cards_checked"] == 546
    assert inv["verification"]["all_weight_hashes_match"] is True
    assert inv["verification"]["all_card_hashes_match"] is True
    assert inv["verification"]["all_refs_found"] is True
    assert inv["a10_freeze_record"]["critical_artifacts_checked"] == 54
    assert inv["a10_freeze_record"]["critical_artifacts_mismatches"] == 0
    shortlist = inv["deployment_candidate_shortlist"]
    assert shortlist["a10_full"]["model_id"] == "a10_emg_flex_ws_full"
    assert len(shortlist["a08_causal_deployment_full"]) == 7
    # Offline lookahead is never in the deployment candidate shortlist.
    for item in shortlist["a08_causal_deployment_full"]:
        assert "causal_streaming" in item["weights_path"]
        assert "offline_baseline" not in item["weights_path"]


def test_python_expected_nodes_reproduce_on_this_machine():
    import verify_batch7_prepare

    result = verify_batch7_prepare.verify_all()
    assert result["all_checks_ok"] is True, result
    assert result["a08_modes"] == 7
    expected = _load("python_expected_outputs.v1.json")
    nodes = expected["nodes"]
    assert nodes["a02_decode"]["counts"] == {"emg": 40, "imu": 8, "flex": 4}
    assert nodes["a07_filter"]["app_legacy_mdf_hz"] == 80.078125
    cls = nodes["a07_whole_session_features_and_a10_classification"]["probability_class_node"]
    assert cls["predicted_class"] == "lateral_raise"
    assert cls["model_id"] == "a10_emg_flex_ws_full"
    assert cls["path"] == "emg_flex_whole_session"
    assert cls["confidence"] == pytest.approx(0.5746001341702144, abs=1e-12)
    assert nodes["downstream_anchors"]["scenario_status"]["independently_accepted"] is False
