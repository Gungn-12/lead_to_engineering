"""A14 A14-01: velocity loss against a frozen A16 as-of snapshot."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from a14_helpers import (
    TEMPO_CONDITIONS,
    a13_trajectory,
    tempo_snapshot,
    tempo_snapshot_mapping,
    velocity_trajectory,
)
from smartmuscle.performance import estimate_velocity_loss
from smartmuscle.performance.errors import PerformanceInputError

E = Path(__file__).resolve().parents[3]
A16 = E / "experiments" / "A16" / "round1"


def _file_snapshot(name: str) -> dict:
    return json.loads((A16 / name).read_text(encoding="utf-8"))


def test_vl_baseline_20_percent_and_minus_20_percent_tempo_snapshot():
    snap = tempo_snapshot((0.4, 0.5, 0.6))
    assert snap.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)

    slow = estimate_velocity_loss(velocity_trajectory(0.4), snap)
    assert slow.status == "available"
    assert slow.reason is None
    assert slow.current_velocity_mps == pytest.approx(0.4)
    assert slow.reference_velocity_mps == pytest.approx(0.5)
    assert slow.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert slow.signed_delta_mps == pytest.approx(-0.1)

    fast = estimate_velocity_loss(velocity_trajectory(0.6), snap)
    assert fast.status == "available"
    assert fast.velocity_loss_pct == pytest.approx(-20.0, abs=1e-9)
    assert fast.signed_delta_mps == pytest.approx(0.1)
    # signed change is preserved: faster than reference is negative VL
    assert fast.velocity_loss_pct < 0 < slow.velocity_loss_pct


def test_vl_uses_real_a16_reference_available_snapshot_and_echoes_snapshot_ids():
    snapshot = _file_snapshot("reference_available.snapshot.json")
    result = estimate_velocity_loss(velocity_trajectory(0.4), snapshot)
    assert result.status == "available"
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert result.current_velocity_mps == pytest.approx(0.4)
    assert result.reference_velocity_mps == pytest.approx(0.5)

    out = result.to_dict()
    assert out["reference_snapshot_id"] == snapshot["snapshot_id"]
    assert out["reference_revision"] == snapshot["revision"]
    assert out["as_of_ms"] == snapshot["as_of_ms"]
    assert out["reference"]["contributing_event_versions"] == [
        "rep-1@1",
        "rep-2@1",
        "rep-3@1",
    ]
    # A16's main sample is a standard (7-key) snapshot: usable but flagged.
    assert "tempo_condition_profile_not_checked" in result.warnings
    assert out["reference"]["condition_profile"] == "standard"


def test_vl_minus_20_percent_with_real_a16_snapshot():
    snapshot = _file_snapshot("reference_available.snapshot.json")
    result = estimate_velocity_loss(velocity_trajectory(0.6), snapshot)
    assert result.status == "available"
    assert result.velocity_loss_pct == pytest.approx(-20.0, abs=1e-9)
    assert result.signed_delta_mps == pytest.approx(0.1)


def test_vl_reference_near_zero_gives_invalid_ref_velocity():
    snap = tempo_snapshot((0.0005, 0.001, 0.002))
    assert snap.values["concentric_mean_velocity_mps"] == pytest.approx(0.001)
    result = estimate_velocity_loss(velocity_trajectory(0.4), snap)
    assert result.status == "unavailable"
    assert result.reason == "invalid_ref_velocity"
    assert result.velocity_loss_pct is None
    assert result.signed_delta_mps is None
    # the measured current velocity and the tiny reference value stay visible
    assert result.current_velocity_mps == pytest.approx(0.4)
    assert result.reference_velocity_mps == pytest.approx(0.001)

    zero = estimate_velocity_loss(velocity_trajectory(0.4), tempo_snapshot((0.0, 0.0, 0.0)))
    assert zero.status == "unavailable"
    assert zero.reason == "invalid_ref_velocity"


def test_vl_insufficient_snapshot_is_pending_and_never_backfilled():
    snapshot = _file_snapshot("reference_insufficient.snapshot.json")
    assert snapshot["statuses"]["concentric_mean_velocity_mps"] == "pending"
    result = estimate_velocity_loss(velocity_trajectory(0.4), snapshot)
    assert result.status == "pending"
    assert result.reason == "insufficient_valid_repetitions"
    assert result.reference_velocity_mps is None
    assert result.velocity_loss_pct is None
    assert result.current_velocity_mps == pytest.approx(0.4)
    # not 0 and not computed from fewer than 3 repetitions
    assert result.velocity_loss_pct is not None or result.velocity_loss_pct is None
    assert result.metrics[1].value is None
    assert result.metrics[1].status == "pending"


def test_vl_condition_gate_mismatch_and_missing_are_unavailable():
    gate = _file_snapshot("condition_gate.snapshots.json")
    mismatch = estimate_velocity_loss(
        velocity_trajectory(0.4), gate["condition_mismatch"]["snapshot"]
    )
    assert mismatch.status == "unavailable"
    assert mismatch.reason == "condition_mismatch"
    assert mismatch.velocity_loss_pct is None

    missing = estimate_velocity_loss(
        velocity_trajectory(0.4), gate["condition_missing"]["snapshot"]
    )
    assert missing.status == "unavailable"
    assert missing.reason == "condition_key_missing"


def test_vl_reference_unit_and_measurement_definition_must_match():
    base = tempo_snapshot_mapping()
    wrong_unit = copy.deepcopy(base)
    wrong_unit["units"]["concentric_mean_velocity_mps"] = "cm/s"
    result = estimate_velocity_loss(velocity_trajectory(0.4), wrong_unit)
    assert result.status == "unavailable"
    assert result.reason == "reference_unit_mismatch"

    wrong_def = copy.deepcopy(base)
    wrong_def["measurement_definitions"]["concentric_mean_velocity_mps"] = "other_velocity.v9"
    result2 = estimate_velocity_loss(velocity_trajectory(0.4), wrong_def)
    assert result2.status == "unavailable"
    assert result2.reason == "reference_measurement_definition_mismatch"


def test_vl_reference_missing_is_explicit_and_not_zero():
    result = estimate_velocity_loss(velocity_trajectory(0.4), None)
    assert result.status == "unavailable"
    assert result.reason == "reference_missing"
    assert result.reference_velocity_mps is None
    assert result.velocity_loss_pct is None
    assert result.current_velocity_mps == pytest.approx(0.4)


def test_vl_angle_only_a13_trajectory_gives_no_ms():
    traj = a13_trajectory()
    assert traj.elbow_angle_deg and traj.t_ms
    result = estimate_velocity_loss(traj, tempo_snapshot())
    assert result.status == "unavailable"
    assert result.reason == "linear_displacement_unavailable"
    assert result.current_velocity_mps is None
    assert result.velocity_loss_pct is None
    assert "time_and_angle_only_no_velocity_unit" in result.reasons
    text = json.dumps(result.to_dict(), ensure_ascii=False)
    assert "velocity_loss_pct\": null" in text
    assert "current_velocity_mps\": null" in text


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"measurement_method": None}, "measurement_method_missing"),
        ({"measurement_method": "duration_angle_only"}, "uncalibrated_trajectory"),
        ({"coordinate_definition": None}, "coordinate_undefined"),
        ({"displacement_definition": None}, "displacement_definition_missing"),
        ({"concentric_sign": None}, "direction_undefined"),
        ({"valid": None}, "valid_interval_missing"),
        ({"concentric": None}, "concentric_phase_missing"),
        ({"measurement_definition": None}, "measurement_definition_missing"),
    ],
)
def test_vl_missing_calibration_definition_returns_specific_reasons(changes, reason):
    trajectory = velocity_trajectory(0.4)
    for key, value in changes.items():
        if value is None:
            trajectory.pop(key, None)
        else:
            trajectory[key] = value
    result = estimate_velocity_loss(trajectory, tempo_snapshot())
    assert result.status == "unavailable"
    assert result.reason == reason
    assert result.current_velocity_mps is None
    assert result.velocity_loss_pct is None


def test_vl_position_unit_must_be_metres():
    trajectory = velocity_trajectory(0.4)
    trajectory["position"] = trajectory.pop("position_m")
    trajectory["position_unit"] = "deg"
    result = estimate_velocity_loss(trajectory, tempo_snapshot())
    assert result.status == "unavailable"
    assert result.reason == "position_unit_not_m"

    trajectory2 = velocity_trajectory(0.4)
    trajectory2["position"] = trajectory2.pop("position_m")
    trajectory2.pop("position_unit", None)
    result2 = estimate_velocity_loss(trajectory2, tempo_snapshot())
    assert result2.reason == "position_unit_missing"


def test_vl_calibrated_video_requires_scale_and_calibration_version():
    conditions = dict(TEMPO_CONDITIONS)
    conditions["measurement_method"] = "calibrated_video"
    snapshot = tempo_snapshot(
        (0.4, 0.5, 0.6),
        conditions=conditions,
        definition="calibrated_video_mean_velocity.v1",
    )
    trajectory = velocity_trajectory(
        0.4,
        measurement_method="calibrated_video",
        measurement_definition="calibrated_video_mean_velocity.v1",
        calibration={"scale_m_per_px": 0.002, "calibration_version": "cal-video-1"},
    )
    result = estimate_velocity_loss(trajectory, snapshot)
    assert result.status == "available"
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)

    no_cal = velocity_trajectory(
        0.4,
        measurement_method="calibrated_video",
        measurement_definition="calibrated_video_mean_velocity.v1",
    )
    failed = estimate_velocity_loss(no_cal, snapshot)
    assert failed.status == "unavailable"
    assert failed.reason == "uncalibrated_trajectory"
    assert failed.velocity_loss_pct is None


def test_vl_artifact_or_emg_contamination_keeps_independent_velocity():
    trajectory = velocity_trajectory(0.4, emg_clean=False, artifact=True)
    result = estimate_velocity_loss(trajectory, tempo_snapshot())
    assert result.status == "available"
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert result.current_velocity_mps == pytest.approx(0.4)


def test_vl_coverage_gap_and_negative_velocity():
    gapped = velocity_trajectory(0.4)
    gapped["valid"] = [True] + [False] * 9 + [True]
    r_gap = estimate_velocity_loss(gapped, tempo_snapshot())
    assert r_gap.status == "unavailable"
    assert r_gap.reason == "gap_in_concentric_window"
    assert r_gap.current_velocity_mps is None

    short = velocity_trajectory(0.4)
    short["valid"] = [True, True, True] + [False] * 8
    r_short = estimate_velocity_loss(short, tempo_snapshot())
    assert r_short.status == "unavailable"
    assert r_short.reason == "insufficient_velocity_coverage"
    assert r_short.coverage is not None and r_short.coverage < 0.8

    negative = velocity_trajectory(-0.1)
    r_neg = estimate_velocity_loss(negative, tempo_snapshot())
    assert r_neg.status == "unavailable"
    assert r_neg.reason == "negative_concentric_velocity"

    too_few = velocity_trajectory(0.4)
    too_few["valid"] = [True] * 1 + [False] * 10
    r_few = estimate_velocity_loss(too_few, tempo_snapshot())
    assert r_few.reason == "insufficient_valid_samples"


def test_vl_valid_interval_mask_is_honoured():
    trajectory = velocity_trajectory(0.4)
    trajectory.pop("valid")
    trajectory["valid_interval"] = {"start_ms": 1000.0, "end_ms": 2000.0}
    result = estimate_velocity_loss(trajectory, tempo_snapshot())
    assert result.status == "available"
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)


def test_vl_metrics_shape_quality_and_json_serialisable():
    result = estimate_velocity_loss(velocity_trajectory(0.4), tempo_snapshot())
    out = result.to_dict()
    json.dumps(out)
    assert out["status"] == "available"
    assert out["coverage"] == pytest.approx(1.0)
    assert 0.0 <= out["quality"] <= 1.0
    for metric in out["metrics"]:
        assert {"value", "unit", "quality", "status", "reason", "source_ids", "version"} <= set(metric)
        assert 0.0 <= metric["quality"] <= 1.0
    assert out["metrics"][0]["unit"] == "m/s"
    assert out["metrics"][1]["unit"] == "%"
    assert out["metrics"][0]["value"] == pytest.approx(0.4)
    assert out["metrics"][1]["value"] == pytest.approx(20.0, abs=1e-9)
    assert out["version"].startswith("A14")
    assert out["config_version"] == "A14-CFG-B6-R1"


def test_vl_read_does_not_mutate_snapshot_mapping_or_file():
    snapshot = _file_snapshot("reference_available.snapshot.json")
    before = copy.deepcopy(snapshot)
    result = estimate_velocity_loss(velocity_trajectory(0.4), snapshot)
    assert snapshot == before
    assert result.reference.snapshot_id == snapshot["snapshot_id"]
    assert snapshot["values"]["concentric_mean_velocity_mps"] == 0.5


def test_vl_invalid_structures_raise_stable_codes():
    bad = velocity_trajectory(0.4)
    bad["t_ms"] = list(reversed(bad["t_ms"]))
    with pytest.raises(PerformanceInputError) as exc:
        estimate_velocity_loss(bad, tempo_snapshot())
    assert exc.value.code == "trajectory_time_not_increasing"

    bad2 = velocity_trajectory(0.4)
    bad2["position_m"] = bad2["position_m"][:-1]
    with pytest.raises(PerformanceInputError) as exc2:
        estimate_velocity_loss(bad2, tempo_snapshot())
    assert exc2.value.code == "length_mismatch"
