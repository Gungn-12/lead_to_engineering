"""assess_rom: confirmed action/variant/side/target, half-ROM and occlusion."""

from __future__ import annotations

import copy

import pytest

from a13_helpers import (
    curl_series,
    full_target,
    half_target,
    lateral_raise_series,
    press_series,
    rep,
)
from smartmuscle.vision import VisionInputError, assess_rom, extract_trajectory


def _curl_traj(lo: float = 45.0, hi: float = 165.0, **kwargs):
    frames = curl_series([(lo, hi)], **kwargs)
    return extract_trajectory(frames, "side", "right")


def _simple_target(**kwargs):
    target = {
        "target_id": "tgt-simple",
        "action": "curl",
        "variant": "full",
        "side": "right",
        "metric": "elbow_angle_deg",
        "unit": "deg",
        "confirmed": True,
    }
    target.update(kwargs)
    return target


def test_full_rom_target_achieved_with_start_end_and_rom_checks():
    traj = _curl_traj()
    result = assess_rom(rep("rep-0", 0.0, 1200.0), full_target(), traj)
    assert result.status == "achieved"
    assert result.count_class == "achieved"
    assert result.reason == "ok"
    assert result.rom == pytest.approx(120.0, abs=1e-6)
    assert result.unit == "deg"
    assert result.coverage == pytest.approx(1.0)
    assert result.quality == pytest.approx(0.95)
    assert result.measured["elbow_min_deg"] == pytest.approx(45.0, abs=1e-6)
    assert result.measured["elbow_max_deg"] == pytest.approx(165.0, abs=1e-6)
    assert result.measured["start_value"] == pytest.approx(165.0, abs=1e-6)
    assert result.measured["end_value"] == pytest.approx(45.0, abs=1e-6)
    assert [check["name"] for check in result.checks] == ["rom", "start", "end"]
    assert all(check["pass"] for check in result.checks)
    assert result.target_id == "tgt-curl-full-right-v1"
    assert result.rep_id == "rep-0"
    assert result.action == "curl" and result.variant == "full" and result.side == "right"


def test_below_target_when_rom_is_short_of_confirmed_full_target():
    traj = _curl_traj(75.0, 165.0)
    result = assess_rom(rep("rep-short", 0.0, 1200.0), full_target(), traj)
    assert result.status == "below_target"
    assert result.reason == "rom_below_target"
    assert result.rom == pytest.approx(90.0, abs=1e-6)
    assert result.details["failure_codes"][0] == "rom_below_target"
    assert result.checks[0]["pass"] is False


def test_deliberate_half_rom_matches_its_own_target_and_not_the_full_target():
    traj = _curl_traj(105.0, 165.0)
    half_rep = rep("rep-half", 0.0, 1200.0, variant="half")
    result = assess_rom(half_rep, half_target(), traj)
    assert result.status == "achieved"
    assert result.rom == pytest.approx(60.0, abs=1e-6)
    assert result.measured["end_value"] == pytest.approx(105.0, abs=1e-6)
    assert all(check["pass"] for check in result.checks)

    # The same half movement against the full target is below_target.
    below = assess_rom(rep("rep-half-b", 0.0, 1200.0, variant="full"), full_target(), traj)
    assert below.status == "below_target"
    # ... and a half rep cannot silently borrow the full target.
    mismatch = assess_rom(half_rep, full_target(), traj)
    assert mismatch.status == "unknown"
    assert mismatch.reason == "variant_mismatch"


def test_custom_target_below_the_old_145_degree_gate_can_be_achieved():
    traj = _curl_traj(60.0, 130.0)
    target = _simple_target(
        variant="custom_low_range",
        comparator="range",
        target_low=55.0,
        target_high=70.0,
        tolerance=3.0,
        start={"low": 120.0, "high": 135.0},
        end={"low": 55.0, "high": 65.0},
    )
    result = assess_rom(rep("rep-custom", 0.0, 1200.0, variant="custom_low_range"), target, traj)
    assert result.status == "achieved"
    assert result.rom == pytest.approx(70.0, abs=1e-6)


def test_short_rep_is_not_filtered_by_old_800ms_rule():
    frames = curl_series([(45.0, 165.0)], duration_ms=400.0, samples=16)
    traj = extract_trajectory(frames, "side", "right")
    result = assess_rom(rep("rep-fast", 0.0, 400.0), full_target(), traj)
    assert result.status == "achieved"
    assert result.rom == pytest.approx(120.0, abs=1e-6)
    assert result.end_ms - result.start_ms == 400.0


def test_goal_and_rep_must_be_confirmed():
    traj = _curl_traj()
    r = assess_rom(rep("rep-0", 0.0, 1200.0), full_target(confirmed=False), traj)
    assert r.status == "unknown" and r.reason == "goal_not_confirmed" and r.rom is None
    r2 = assess_rom(rep("rep-0", 0.0, 1200.0), full_target(confirmed=False, status="pending"), traj)
    assert r2.reason == "goal_not_confirmed"
    provisional = rep("rep-p", 0.0, 1200.0, status="provisional")
    r3 = assess_rom(provisional, full_target(), traj)
    assert r3.status == "unknown" and r3.reason == "rep_not_confirmed" and r3.rom is None
    no_status = rep("rep-n", 0.0, 1200.0, status=None)
    assert assess_rom(no_status, full_target(), traj).reason == "rep_not_confirmed"


def test_action_variant_side_mismatches_are_unknown_not_false_measurements():
    traj = _curl_traj()
    mismatch = assess_rom(rep("rep-0", 0.0, 1200.0, action="shoulder_press"), full_target(), traj)
    assert mismatch.status == "unknown" and mismatch.reason == "action_mismatch"
    side = assess_rom(rep("rep-0", 0.0, 1200.0, side="left"), full_target(), traj)
    assert side.status == "unknown" and side.reason == "side_mismatch"
    variant = assess_rom(rep("rep-0", 0.0, 1200.0, variant="half"), full_target(), traj)
    assert variant.status == "unknown" and variant.reason == "variant_mismatch"
    no_variant = rep("rep-0", 0.0, 1200.0)
    del no_variant["variant"]
    assert assess_rom(no_variant, full_target(), traj).reason == "variant_missing"
    no_class = rep("rep-0", 0.0, 1200.0)
    del no_class["predicted_class"]
    assert assess_rom(no_class, full_target(), traj).reason == "class_not_confirmed"
    assert all(x.rom is None for x in (mismatch, side, variant))


def test_incompatible_metric_target_is_rejected_for_curl():
    traj = _curl_traj()
    target = full_target(metric="upper_arm_trunk_deg", unit="deg")
    r = assess_rom(rep("rep-0", 0.0, 1200.0), target, traj)
    assert r.status == "unknown"
    assert r.reason == "metric_not_supported_for_action"


def test_full_occlusion_is_unknown_with_zero_coverage_and_no_zero_rom():
    traj = _curl_traj(occluded_cycles=[0])
    result = assess_rom(rep("rep-occ", 0.0, 1200.0), full_target(), traj)
    assert result.status == "unknown"
    assert result.reason == "visual_occluded"
    assert result.rom is None
    assert result.coverage == 0.0
    assert result.quality == 0.0
    assert result.n_frames == 36 and result.n_visible == 0


def test_partial_occlusion_is_unknown_not_below_target():
    frames = curl_series([(45.0, 165.0)])
    for index in (10, 11, 12, 13):
        frames[index]["keypoints"]["right_elbow"]["confidence"] = 0.10
    traj = extract_trajectory(frames, "side", "right")
    result = assess_rom(rep("rep-partial", 0.0, 1200.0), full_target(), traj)
    assert result.status == "unknown"
    assert result.reason == "partial_occlusion"
    assert result.rom is None
    assert result.coverage == pytest.approx(32.0 / 36.0)
    assert result.n_frames == 36 and result.n_visible == 32


def test_hip_occlusion_keeps_trusted_elbow_assessment():
    traj = _curl_traj(hip_confidence=0.10)
    assert all(value is None for value in traj.trunk_from_vertical_deg)
    result = assess_rom(rep("rep-hip", 0.0, 1200.0), full_target(), traj)
    assert result.status == "achieved"
    assert result.rom == pytest.approx(120.0, abs=1e-6)


def test_projection_insufficient_views_return_unknown():
    curl_front = extract_trajectory(curl_series([(45.0, 165.0)]), "front", "right")
    r = assess_rom(rep("rep-front", 0.0, 1200.0), full_target(), curl_front)
    assert r.status == "unknown" and r.reason == "projection_insufficient"
    assert r.rom is None

    lr_side = extract_trajectory(
        lateral_raise_series(low_deg=5.0, high_deg=95.0, cycles=1, duration_ms=1200.0),
        "side",
        "right",
    )
    lr_target = _simple_target(
        action="lateral_raise", metric="upper_arm_trunk_deg", comparator="range",
        target_low=80.0, target_high=100.0, tolerance=3.0, start=None, end=None,
    )
    r2 = assess_rom(rep("rep-lr", 0.0, 1200.0, action="lateral_raise"), lr_target, lr_side)
    assert r2.status == "unknown" and r2.reason == "projection_insufficient"


def test_lateral_raise_needs_the_frontal_abduction_plane_and_is_achieved_there():
    frames = lateral_raise_series(low_deg=5.0, high_deg=95.0, cycles=1, duration_ms=1200.0)
    front = extract_trajectory(frames, "front", "right")
    assert front.projection == "frontal"
    target = _simple_target(
        action="lateral_raise", metric="upper_arm_trunk_deg", comparator="range",
        target_low=80.0, target_high=100.0, tolerance=3.0,
        start={"low": 0.0, "high": 10.0}, end={"low": 88.0, "high": 100.0},
    )
    result = assess_rom(
        rep("rep-lr", 0.0, 1200.0, action="lateral_raise"), target, front
    )
    assert result.status == "achieved"
    assert result.rom == pytest.approx(90.0, abs=1e-6)


def test_shoulder_press_uses_wrist_above_shoulder_height():
    frames = press_series(cycles=1, duration_ms=1200.0)
    traj = extract_trajectory(frames, "front", "right")
    assert traj.wrist_above_shoulder[0] == pytest.approx(-1.0 / 3.0, abs=1e-9)
    target = _simple_target(
        action="shoulder_press", metric="wrist_above_shoulder", unit="1",
        comparator="range", target_low=0.70, target_high=0.95, tolerance=0.02,
        start={"low": -0.35, "high": -0.30}, end={"low": 0.40, "high": 0.60},
    )
    result = assess_rom(
        rep("rep-press", 0.0, 1200.0, action="shoulder_press"), target, traj
    )
    assert result.status == "achieved"
    assert result.rom == pytest.approx(5.0 / 6.0, abs=1e-6)
    assert result.unit == "1"


def test_bench_and_fly_have_no_validated_camera_position_in_batch5():
    traj = _curl_traj()
    for action in ("bench", "fly"):
        target = {
            "target_id": f"tgt-{action}",
            "action": action,
            "comparator": "gte",
            "target_value": 1.0,
            "confirmed": True,
        }
        result = assess_rom(rep("rep-0", 0.0, 1200.0, action=action), target, traj)
        assert result.status == "unknown"
        assert result.reason == "action_view_unvalidated"
        assert result.rom is None


def test_comparators_gte_lte_eq_use_tolerance_symmetrically():
    traj = _curl_traj()
    base = _simple_target(comparator="gte", target_value=110.0, tolerance=0.0)
    assert assess_rom(rep("rep-0", 0.0, 1200.0), base, traj).status == "achieved"
    harder = _simple_target(comparator="gte", target_value=130.0, tolerance=0.0)
    assert assess_rom(rep("rep-0", 0.0, 1200.0), harder, traj).reason == "rom_below_target"
    lte = _simple_target(comparator="lte", target_value=110.0, tolerance=0.0)
    assert assess_rom(rep("rep-0", 0.0, 1200.0), lte, traj).reason == "rom_above_target"
    eq_ok = _simple_target(comparator="eq", target_value=120.0, tolerance=3.0)
    assert assess_rom(rep("rep-0", 0.0, 1200.0), eq_ok, traj).status == "achieved"
    eq_bad = _simple_target(comparator="eq", target_value=130.0, tolerance=3.0)
    assert assess_rom(rep("rep-0", 0.0, 1200.0), eq_bad, traj).reason == "rom_out_of_tolerance"


def test_invalid_target_and_rep_raise_vision_input_error():
    traj = _curl_traj()
    with pytest.raises(VisionInputError) as exc:
        assess_rom(rep("rep-0", 0.0, 1200.0), full_target(comparator="weird"), traj)
    assert exc.value.code == "invalid_target"
    with pytest.raises(VisionInputError) as exc:
        assess_rom(rep("rep-0", 0.0, 1200.0), full_target(target_low=None), traj)
    assert exc.value.code == "invalid_target"
    with pytest.raises(VisionInputError) as exc:
        assess_rom(rep("rep-0", 1200.0, 0.0), full_target(), traj)
    assert exc.value.code == "invalid_rep"


def test_window_is_half_open_and_result_is_pure():
    traj = _curl_traj()
    rep_record = rep("rep-0", 0.0, 1200.0)
    before = copy.deepcopy(rep_record)
    target = full_target()
    first = assess_rom(rep_record, target, traj).to_dict()
    second = assess_rom(rep_record, target, traj).to_dict()
    assert first == second
    assert rep_record == before
    # [start, end) excludes the frame exactly at end (1200 ms): 36 of 37 frames.
    assert traj.n_frames == 37
    assert first["n_frames"] == 36
