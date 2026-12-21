"""Verify batch-5 evidence against the real A13/A09/A10 bridge and old baseline."""

from __future__ import annotations

import json
from pathlib import Path

from smartmuscle.core import validate_record

E = Path(__file__).resolve().parents[3]
B5 = E / "experiments/A11/batch5"


def _json(name: str):
    return json.loads((B5 / name).read_text(encoding="utf-8"))


def test_batch5_noncurl_historical_snapshot_is_exactly_unchanged_from_batch4():
    current = _json("historical_single_turn_metrics.json")
    previous = json.loads(
        (E / "experiments/A11/historical_single_turn_metrics.json").read_text(encoding="utf-8")
    )
    assert current["status"] == "pass" and current["batch"] == 5
    assert current["module_version"] == "A11-B5-R1"
    assert current["actual"] == previous["actual"]
    assert current["comparison_to_batch4"]["same_actual_metrics"] is True
    assert current["comparison_to_batch4"]["same_prediction_csv_sha256"] is True
    assert current["actual"]["non_curl"]["n"] == 2478
    assert round(current["actual"]["non_curl"]["mae_ms"], 2) == 7.38
    assert current["non_curl_historical_regression"]["status"] == "pass"
    assert current["upstream_versions"] == {
        "A09": "A09-B5-R1",
        "A10": "A10-B5-R1",
        "A13": "A13-B5-R1",
    }


def test_batch5_integration_has_38_real_upstream_checks_and_covers_all_gates():
    evidence = _json("batch5_integration_checks.json")
    assert evidence["module_version"] == "A11-B5-R1"
    assert evidence["checks_total"] == evidence["checks_passed"] == 38
    assert all(check["pass"] for check in evidence["checks"])
    names = {check["name"] for check in evidence["checks"]}
    for required in (
        "zero axis + real A13 has vision turn 600 ms",
        "zero axis + occluded vision has zero phases",
        "missing vision falls back pending with vision_unavailable",
        "A11 refuses elbow minimum across position_change break",
        "A13 long_gap / >250 ms cut prevents bridging",
        "real A10 non-curl payload preserves single-turn baseline",
        "real A10 non-curl never reads A13 vision",
    ):
        assert required in names
    assert evidence["is_real_video"] is False
    assert evidence["is_independent_measurement"] is False
    assert evidence["upstream_versions"] == {
        "A09": "A09-B5-R1", "A10": "A10-B5-R1", "A13": "A13-B5-R1"
    }
    assert evidence["inputs"]["a10_curl_row"]["predicted_class"] == "curl"
    assert evidence["inputs"]["a10_noncurl_payload"]["predicted_class"] == "lateral_raise"


def test_batch5_minimal_output_records_sources_quality_and_valid_a01_phases():
    output = _json("minimal_example_output.json")
    resolution = output["resolution"]
    assert output["checks_passed"] is True
    assert resolution["status"] == "pending"
    assert resolution["turn_time_ms"] == 600.0
    assert resolution["quality"] == 0.95
    assert resolution["source_ids"] == ["arm-ring", "video-cam-1"]
    assert resolution["four_stage_complete"] is False
    assert [phase["phase_type"] for phase in resolution["phases"]] == [
        "concentric",
        "eccentric",
    ]
    assert all(phase["status"] == "pending" for phase in resolution["phases"])
    assert resolution["vision"]["coverage"] == 1.0
    assert resolution["vision"]["median_confidence"] == 0.95
    assert output["input"]["a13"]["turn_hint_ms"] == 600.0
    assert output["input"]["a10_curl_prediction"]["predicted_class"] == "curl"
    assert len(output["a01_phase_records"]) == 2
    for record in output["a01_phase_records"]:
        assert validate_record(record).valid
        assert record["source_ids"] == ["arm-ring", "video-cam-1"]


def test_batch5_current_config_v2_keeps_v1_as_historical_snapshot():
    v1 = json.loads((E / "configs/A11/phase.v1.json").read_text(encoding="utf-8"))
    v2 = json.loads((E / "configs/A11/phase.v2.json").read_text(encoding="utf-8"))
    assert v1["config_version"] == "A11-CFG-B4-R1"
    assert v1["algorithm_version"] == "A11-B4-R1"
    assert v2["config_version"] == "A11-CFG-B5-R1"
    assert v2["algorithm_version"] == "A11-B5-R1"
    assert v2["values"]["elbow_max_gap_ms"] == 250.0
    assert v2["parameter_registry"]["elbow_max_gap_ms"]["validation_status"] == "example_not_frozen"
    assert "elbow_max_gap_ms" not in v1["values"]  # snapshot remains batch-4 bytes
