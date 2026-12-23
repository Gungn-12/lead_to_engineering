"""Check the checked-in A11 experiment evidence against the taskbook targets."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A11"


def _load(name: str):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def test_historical_single_turn_3106_evidence_matches_frozen_targets():
    metrics = _load("historical_single_turn_metrics.json")
    assert metrics["status"] == "pass"
    assert metrics["module_version"] == "A11-B4-R1"
    assert metrics["is_online_causal"] is False
    assert metrics["is_independent_measurement"] is False
    actual = metrics["actual"]
    assert actual["overall"]["n"] == 3106
    assert actual["non_curl"]["n"] == 2478
    assert actual["curl"]["n"] == 628
    assert round(actual["overall"]["mae_ms"], 2) == 13.46
    assert round(actual["non_curl"]["mae_ms"], 2) == 7.38
    assert round(actual["curl"]["mae_ms"], 2) == 37.42
    assert all(metrics["target_checks"].values())
    assert actual["curl"]["over_100ms"] == 24
    assert actual["non_curl"]["over_100ms"] == 0
    # Five-exercise counts sum to the double-boundary matched denominator.
    assert sum(item["n"] for item in actual["by_exercise"].values()) == 3106
    assert sum(item["over_100ms"] for item in actual["by_exercise"].values()) == 24
    assert len(actual["by_subject"]) == 20
    assert sum(item["n"] for item in actual["by_subject"].values()) == 3106
    assert sum(item["over_100ms"] for item in actual["by_subject"].values()) == 24
    assert round(min(item["mae_ms"] for item in actual["by_subject"].values()), 2) == 7.63
    assert round(max(item["mae_ms"] for item in actual["by_subject"].values()), 2) == 25.36
    # Four-stage labels are absent; this must remain an explicit not-run gap.
    assert metrics["four_stage_validation"]["status"] == "not_run"


def test_historical_prediction_csv_is_complete_and_matches_metrics():
    with (OUT / "historical_single_turn_predictions.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3106
    errors = [float(row["absolute_error_ms"]) for row in rows]
    assert sum(errors) / len(errors) == metrics_mae()
    assert all(float(row["start_ms"]) < float(row["end_ms"]) for row in rows)
    assert all(float(row["start_ms"]) <= float(row["predicted_turn_ms"]) < float(row["end_ms"]) for row in rows)
    digest = hashlib.sha256((OUT / "historical_single_turn_predictions.csv").read_bytes()).hexdigest()
    assert digest == _load("historical_single_turn_metrics.json")["prediction_csv_sha256"]


def metrics_mae() -> float:
    return _load("historical_single_turn_metrics.json")["actual"]["overall"]["mae_ms"]


def test_synthetic_cycle_and_hold_evidence_both_pass_with_explicit_limits():
    synthetic = _load("synthetic_checks.json")
    assert synthetic["pass"] is True
    asym = synthetic["asymmetric_1s_up_5s_down"]
    assert asym["pass"] is True
    assert asym["baseline_turn_ms"] >= 1200.0
    assert abs(asym["extended_turn_ms"] - 1000.0) <= 40.0
    hold = synthetic["top_hold_and_next_onset"]
    assert hold["pass"] is True
    assert hold["top_hold_phase_count"] == 1
    assert hold["with_a04_top_hold"]["four_stage_complete"] is True
    assert hold["with_a04_top_hold"]["status"] == "available"
    assert hold["without_a04"]["status"] == "pending"
    assert "a04_crosscheck_not_available" in hold["without_a04"]["reasons"]
    edge = synthetic["phase_denominator_and_flex_terminal_anchor"]
    assert edge["pass"] is True
    assert edge["last_t_ms"] == 37450.0
    assert edge["last_phase"] == 450.0 / 452.0
    assert edge["flex_last_anchor_ms"] == 37440.0
    assert edge["flex_interpolated_unchanged_when_index_1873_changes"] is True


def test_minimal_failures_are_negative_controls_not_fabricated_phases():
    failures = _load("minimal_failures.json")
    assert failures["pass"] is True
    assert failures["known_algorithm_bias"]["first_deviation_ms"] >= 200.0
    controls = failures["negative_controls"]
    assert controls["missing_flex"]["four_stage_complete"] is False
    assert controls["missing_flex"]["status"] == "pending"
    assert controls["zero_motion_axis"]["status"] == "axis_degenerate"
    assert controls["zero_motion_axis"]["phases"] == []
    assert controls["occluded_vision_plus_zero_axis"]["status"] == "axis_degenerate"
    assert controls["occluded_vision_plus_zero_axis"]["phases"] == []
    assert controls["bottom_not_closed"]["four_stage_complete"] is False
    assert all(
        boundary["time_ms"] is None
        for boundary in controls["bottom_not_closed"]["boundaries"]
        if boundary["name"] == "next_onset"
    )


def test_minimal_example_output_has_required_entry_and_a01_validation():
    output = _load("minimal_example_output.json")
    assert output["evidence_level"].endswith("not_performance")
    assert output["historical"]["selected_candidate"] == "axis_plus_flex"
    assert output["historical"]["turn_time_ms"] >= 1200.0
    assert output["extended"]["selected_candidate"] == "adaptive_axis_plus_flex"
    assert abs(output["extended"]["turn_time_ms"] - 1000.0) <= 40.0
    assert output["a01_records_valid"] == [True, True]
    assert all(phase["status"] == "pending" for phase in output["historical"]["phases"])
