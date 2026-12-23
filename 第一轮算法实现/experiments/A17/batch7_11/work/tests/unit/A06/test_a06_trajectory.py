"""A06 ``describe_orientation``: known rotations, q/-q, null axis, mount fallback."""

from __future__ import annotations

import math

import pytest

from a06_helpers import (
    IDENTITY_MOUNT,
    feed_rest,
    gravity_trajectory,
    make_calibration_record,
    make_sample,
    make_state,
    quaternion_trajectory,
)
from smartmuscle.orientation import (
    describe_orientation,
    quaternion_from_axis_angle,
    quaternion_multiply,
)


def _times(n=100, dt=10.0):
    return [i * dt for i in range(n)]


def _cal_with_mount(matrix=IDENTITY_MOUNT):
    return make_calibration_record(bias=None, matrix=matrix)


def test_static_quaternion_trajectory_is_stable_and_zero_rotation_axis_is_null():
    n = 100
    t = _times(n)
    q = [(1.0, 0.0, 0.0, 0.0)] * n
    cal = _cal_with_mount()
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        quaternion_trajectory(t, q, quality=[1.0] * n),
        calibration=cal,
    )
    assert f.status == "available" and f.mode == "quaternion"
    assert f.rotation_angle_deg == pytest.approx(0.0, abs=1e-9)
    assert f.relative_quaternion_wxyz == pytest.approx((1.0, 0.0, 0.0, 0.0), abs=1e-12)
    assert f.rotation_axis_world is None
    assert f.rotation_axis_device is None and f.rotation_axis_body is None
    assert f.axis_gravity_angle_deg is None
    assert f.axis_reason == "null_rotation_axis_low_motion"
    assert f.motion_level == "low"
    assert "low_motion_amplitude" in f.reasons
    assert f.start_tilt_deg == pytest.approx(0.0, abs=1e-9)
    assert f.end_tilt_deg == pytest.approx(0.0, abs=1e-9)
    assert f.tilt_change_deg == pytest.approx(0.0, abs=1e-9)
    assert f.peak_tilt_deg == pytest.approx(0.0, abs=1e-9)
    assert f.mount_used is True
    assert f.start_up_sensor == pytest.approx((0.0, 0.0, 1.0), abs=1e-12)


def test_known_90_degree_rotation_maps_the_upper_arm_axis_by_convention():
    n = 100
    t = _times(n)
    q90 = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    qs = [(1.0, 0.0, 0.0, 0.0)] * 50 + [q90] * 50
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        quaternion_trajectory(t, qs, quality=[1.0] * n),
        calibration=_cal_with_mount(),
    )
    assert f.status == "available" and f.mode == "quaternion"
    assert f.start_quaternion_wxyz == pytest.approx((1.0, 0.0, 0.0, 0.0), abs=1e-12)
    assert f.end_quaternion_wxyz == pytest.approx(q90, abs=1e-12)
    # documented convention: R_y(+90) maps the body long axis (0,0,1) to (1,0,0)
    assert f.trajectory["long_axis_world"][-1] == pytest.approx([1.0, 0.0, 0.0], abs=1e-9)
    assert f.start_tilt_deg == pytest.approx(0.0, abs=1e-9)
    assert f.end_tilt_deg == pytest.approx(90.0, abs=1e-9)
    assert f.tilt_change_deg == pytest.approx(90.0, abs=1e-9)
    assert f.rotation_angle_deg == pytest.approx(90.0, abs=1e-9)
    assert f.rotation_axis_world == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    assert f.rotation_axis_device == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    assert f.rotation_axis_body == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    assert f.axis_gravity_angle_deg == pytest.approx(90.0, abs=1e-9)
    assert f.gravity_change_deg == pytest.approx(90.0, abs=1e-9)
    assert f.peak_tilt_deg == pytest.approx(90.0, abs=1e-9)
    assert f.minimal_rotation_axis_sensor == pytest.approx((0.0, -1.0, 0.0), abs=1e-9)
    assert f.motion_level == "adequate"
    assert f.mount_used is True


def test_rotation_axis_is_reported_in_world_and_device_frames_consistently():
    q_start = quaternion_from_axis_angle((1.0, 0.0, 0.0), math.radians(30.0))
    q_delta = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    q_end = quaternion_multiply(q_delta, q_start)
    n = 50
    t = _times(n)
    qs = [q_start] * 25 + [q_end] * 25
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 500.0},
        quaternion_trajectory(t, qs, quality=[1.0] * n),
        calibration=_cal_with_mount(),
    )
    assert f.status == "available"
    assert f.rotation_angle_deg == pytest.approx(90.0, abs=1e-9)
    assert f.rotation_axis_world == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    # R(q_start)^T * (0,1,0) with q_start = R_x(30 deg)
    assert f.rotation_axis_device == pytest.approx((0.0, math.cos(math.radians(30)), -0.5), abs=1e-9)
    assert f.rotation_axis_body == pytest.approx(f.rotation_axis_device, abs=1e-9)
    # angle to the world gravity vector (-z) is 90 deg
    assert f.axis_gravity_angle_deg == pytest.approx(90.0, abs=1e-9)


def test_quaternion_and_negative_quaternion_give_identical_features():
    n = 60
    t = _times(n)
    qs = [quaternion_from_axis_angle((0.2, 0.3, 0.9), i * 0.02) for i in range(n)]
    cal = _cal_with_mount()
    rep = {"start_ms": 0.0, "end_ms": 600.0}
    f1 = describe_orientation(rep, quaternion_trajectory(t, qs, quality=[1.0] * n), calibration=cal)
    neg = [tuple(-c for c in q) for q in qs]
    f2 = describe_orientation(rep, quaternion_trajectory(t, neg, quality=[1.0] * n), calibration=cal)
    assert f1.to_dict() == f2.to_dict()
    # per-sample sign flips (antipodal representations) also give the same features
    alt = [q if i % 2 == 0 else tuple(-c for c in q) for i, q in enumerate(qs)]
    f3 = describe_orientation(rep, quaternion_trajectory(t, alt, quality=[1.0] * n), calibration=cal)
    assert f1.to_dict() == f3.to_dict()


def test_unnormalised_quaternions_give_the_same_features_as_unit_quaternions():
    n = 60
    t = _times(n)
    qs = [quaternion_from_axis_angle((0.2, 0.3, 0.9), i * 0.02) for i in range(n)]
    scaled = [tuple(c * 3.5 for c in q) for q in qs]
    rep = {"start_ms": 0.0, "end_ms": 600.0}
    f1 = describe_orientation(rep, quaternion_trajectory(t, qs), calibration=_cal_with_mount())
    f2 = describe_orientation(rep, quaternion_trajectory(t, scaled), calibration=_cal_with_mount())
    # normalisation differs only by floating rounding: compare the numeric fields
    assert f1.rotation_angle_deg == pytest.approx(f2.rotation_angle_deg, abs=1e-9)
    assert f1.rotation_axis_world == pytest.approx(f2.rotation_axis_world, abs=1e-9)
    assert f1.start_quaternion_wxyz == pytest.approx(f2.start_quaternion_wxyz, abs=1e-12)
    assert f1.end_quaternion_wxyz == pytest.approx(f2.end_quaternion_wxyz, abs=1e-12)
    assert f1.start_tilt_deg == pytest.approx(f2.start_tilt_deg, abs=1e-9)
    assert f1.end_tilt_deg == pytest.approx(f2.end_tilt_deg, abs=1e-9)
    assert f1.peak_tilt_deg == pytest.approx(f2.peak_tilt_deg, abs=1e-9)


def test_half_turn_angle_handling_does_not_raise_domain_error():
    n = 40
    t = _times(n)
    qs = [(1.0, 0.0, 0.0, 0.0)] * 20 + [(0.0, 1.0, 0.0, 0.0)] * 20
    f = describe_orientation({"start_ms": 0.0, "end_ms": 400.0}, quaternion_trajectory(t, qs), calibration=_cal_with_mount())
    assert f.status == "available"
    assert f.rotation_angle_deg == pytest.approx(180.0, abs=1e-9)
    assert f.rotation_axis_world == pytest.approx((1.0, 0.0, 0.0), abs=1e-9)
    assert f.axis_gravity_angle_deg == pytest.approx(90.0, abs=1e-9)


def test_missing_mount_reports_only_sensor_measurable_quantities():
    n = 100
    t = _times(n)
    q90 = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    qs = [(1.0, 0.0, 0.0, 0.0)] * 50 + [q90] * 50
    for calibration in (None, make_calibration_record(bias=None, matrix=None)):
        f = describe_orientation(
            {"start_ms": 0.0, "end_ms": 1000.0},
            quaternion_trajectory(t, qs, quality=[1.0] * n),
            calibration=calibration,
        )
        assert f.status == "available" and f.mode == "quaternion"
        assert f.mount_used is False
        assert f.start_tilt_deg is None and f.end_tilt_deg is None and f.tilt_change_deg is None
        assert f.tilt_reason == "mount_reference_unavailable"
        assert "mount_reference_unavailable" in f.reasons
        assert f.rotation_axis_world == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
        assert f.rotation_axis_body is None
        assert f.rotation_axis_device == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
        assert f.axis_gravity_angle_deg == pytest.approx(90.0, abs=1e-9)
        assert "long_axis_world" not in f.trajectory
        assert "upper_arm_tilt_deg" not in f.trajectory


def test_gravity_reference_mode_gives_tilt_trajectory_without_claiming_heading():
    n = 100
    t = _times(n)
    theta = [i * (math.pi / 2.0) / (n - 1) for i in range(n)]
    ups = [(math.sin(a), 0.0, math.cos(a)) for a in theta]
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        gravity_trajectory(t, ups, gravity_quality=[1.0] * n),
        calibration=_cal_with_mount(),
    )
    assert f.status == "available"
    assert f.mode == "gravity_reference"
    assert f.peak_tilt_deg == pytest.approx(90.0, abs=1e-6)
    assert f.gravity_change_deg == pytest.approx(90.0, abs=1e-6)
    assert f.start_tilt_deg == pytest.approx(0.0, abs=1e-6)
    assert f.end_tilt_deg == pytest.approx(90.0, abs=1e-6)
    assert f.tilt_change_deg == pytest.approx(90.0, abs=1e-6)
    assert f.rotation_axis_world is None and f.rotation_angle_deg is None
    assert f.axis_gravity_angle_deg is None
    assert f.axis_reason == "requires_quaternion_orientation"
    assert f.minimal_rotation_axis_sensor == pytest.approx((0.0, 1.0, 0.0), abs=1e-6)
    assert f.start_up_sensor == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)
    assert f.mount_used is True
    assert f.heading_reliable is False
    assert "quaternion_unavailable" in f.reasons
    assert f.quality == pytest.approx(1.0)


def test_gravity_reference_without_mount_has_no_tilt_but_keeps_sensor_gravity():
    n = 50
    t = _times(n)
    ups = [(0.0, 0.0, 1.0)] * n
    f = describe_orientation({"start_ms": 0.0, "end_ms": 500.0}, gravity_trajectory(t, ups))
    assert f.status == "available" and f.mode == "gravity_reference"
    assert f.mount_used is False
    assert f.start_tilt_deg is None and f.end_tilt_deg is None
    assert f.tilt_reason == "mount_reference_unavailable"
    assert f.start_up_sensor == pytest.approx((0.0, 0.0, 1.0))
    assert f.motion_level == "low"  # peak tilt 0 < 5 deg


def test_low_motion_amplitude_gives_null_axis():
    n = 100
    t = _times(n)
    q_small = quaternion_from_axis_angle((0.0, 0.0, 1.0), math.radians(2.0))
    qs = [(1.0, 0.0, 0.0, 0.0)] * 50 + [q_small] * 50
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        quaternion_trajectory(t, qs, quality=[1.0] * n),
        calibration=_cal_with_mount(),
    )
    assert f.status == "available"
    assert f.rotation_angle_deg == pytest.approx(2.0, abs=1e-6)
    assert f.motion_level == "low"
    assert f.rotation_axis_world is None
    assert f.axis_gravity_angle_deg is None
    assert f.axis_reason == "null_rotation_axis_low_motion"
    assert "low_motion_amplitude" in f.reasons

    # gravity-reference low motion (peak tilt 1 deg)
    ups = [
        (math.sin(math.radians(i / (n - 1))), 0.0, math.cos(math.radians(i / (n - 1))))
        for i in range(n)
    ]
    g = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        gravity_trajectory(t, ups, gravity_quality=[1.0] * n),
        calibration=_cal_with_mount(),
    )
    assert g.mode == "gravity_reference"
    assert g.motion_level == "low"
    assert "low_motion_amplitude" in g.reasons


def test_insufficient_samples_or_coverage_is_unavailable_with_reason():
    t = _times(10)  # 0..90 ms
    qs = [(1.0, 0.0, 0.0, 0.0)] * 10
    traj = quaternion_trajectory(t, qs, quality=[1.0] * 10)
    wide = describe_orientation({"start_ms": 0.0, "end_ms": 1000.0}, traj)
    assert wide.status == "unavailable"
    assert wide.reason == "insufficient_orientation_coverage"
    short = describe_orientation({"start_ms": 0.0, "end_ms": 30.0}, traj)
    assert short.status == "unavailable"
    assert short.reason == "insufficient_orientation_samples"
    empty = describe_orientation({"start_ms": 5000.0, "end_ms": 6000.0}, traj)
    assert empty.status == "unavailable"
    assert empty.reason == "no_samples_in_interval"
    assert empty.mode == "none"


def test_rep_interval_is_half_open():
    n = 40
    t = _times(n)  # 0..390
    qs = [(1.0, 0.0, 0.0, 0.0)] * n
    f = describe_orientation(
        {"start_ms": 100.0, "end_ms": 200.0},
        quaternion_trajectory(t, qs, quality=[1.0] * n),
    )
    assert f.n_samples == 10
    assert f.expected_samples == 10
    assert f.coverage == pytest.approx(1.0)
    assert f.first_t_ms == 100.0 and f.last_t_ms == 190.0
    assert f.rep_id is None


def test_orientation_snapshots_from_state_end_to_end_show_known_90_degree_turn():
    state = make_state()
    feed_rest(state, 30)  # warm-up done at t=200
    gyro_y = (math.pi / 2.0) / 0.3
    for i in range(30):
        r = state.update(make_sample(300.0 + i * 10.0, gyro=(0.0, gyro_y, 0.0), index=30 + i))
    assert r.quaternion_wxyz == pytest.approx(
        quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0), abs=1e-6
    )
    for i in range(10):
        state.update(make_sample(600.0 + i * 10.0, index=60 + i))
    feats = describe_orientation(
        {"start_ms": 290.0, "end_ms": 600.0, "rep_id": "rep-rot90"},
        state.trajectory(),
        calibration=_cal_with_mount(),
    )
    assert feats.status == "available" and feats.mode == "quaternion"
    assert feats.rep_id == "rep-rot90"
    assert feats.rotation_angle_deg == pytest.approx(90.0, abs=1e-6)
    assert feats.rotation_axis_world == pytest.approx((0.0, 1.0, 0.0), abs=1e-6)
    assert feats.end_tilt_deg == pytest.approx(90.0, abs=1e-6)
    assert feats.start_tilt_deg == pytest.approx(0.0, abs=1e-6)
    assert feats.coverage == pytest.approx(1.0)
    assert feats.heading_reliable is False  # six-axis, mag_used all False
    # a quaternion at t reflects the interval ending at t: the last pre-turn
    # sample (t=290) is the start pose, the t=590 pose is the end pose.
    assert feats.first_t_ms == 290.0 and feats.last_t_ms == 590.0


def test_gap_rows_are_excluded_and_reduce_coverage():
    state = make_state()
    feed_rest(state, 30)  # available 200..290
    # gap of 150 ms -> reset, then warm up again
    for i in range(30):
        state.update(make_sample(450.0 + i * 10.0, index=30 + i))
    feats = describe_orientation({"start_ms": 0.0, "end_ms": 750.0}, state.trajectory())
    # valid quaternions only exist for the warm 200..290 window (10 samples)
    assert feats.status == "unavailable"
    assert feats.mode == "none"
    assert feats.reason in {"insufficient_orientation_coverage", "insufficient_orientation_samples"}
    assert feats.n_samples == 0
