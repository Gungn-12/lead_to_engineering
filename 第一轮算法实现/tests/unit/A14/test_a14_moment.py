"""A14 A14-02/03: external gravity moment, gating and three-peak review."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from a14_helpers import (
    MOMENT_ANGLES,
    MOMENT_ARM_M,
    MOMENT_T,
    moment_emg,
    moment_geometry,
    moment_phase,
)
from smartmuscle.performance import load_config, review_moment
from smartmuscle.performance.errors import PerformanceInputError


def _pixel_geometry(*, scale: float | None = 0.001) -> dict:
    mpp = 0.001 if scale is None else scale
    elbow = [50.0, 100.0]
    com = [[50.0 + m / mpp, 100.0] for m in MOMENT_ARM_M]
    geometry = {
        "t_ms": list(MOMENT_T),
        "dumbbell_center_px": com,
        "elbow_axis_px": elbow,
        "gravity_direction": [0.0, 1.0],
        "elbow_angle_deg": list(MOMENT_ANGLES),
        "action": "curl",
        "camera_fixed": True,
        "plane": "sagittal",
        "speed_class": "slow",
        "calibration_version": "cal-video-1",
        "source_ids": ["cal-video-1"],
    }
    if scale is not None:
        geometry["meters_per_pixel"] = scale
    return geometry


def test_moment_10kg_0_3m_is_29_42_nm():
    t = list(MOMENT_T)
    geometry = {
        "t_ms": t,
        "horizontal_arm_m": 0.3,
        "action": "curl",
        "camera_fixed": True,
        "plane": "sagittal",
        "speed_class": "slow",
    }
    result = review_moment({"mass_kg": 10.0, "unit": "kg"}, geometry, moment_phase())
    assert result.status == "available"
    assert result.absolute_moment_status == "available"
    assert result.absolute_moment_reason is None
    assert result.max_moment_nm == pytest.approx(29.41995, rel=1e-9)
    assert result.max_moment_nm == pytest.approx(29.42, abs=0.01)
    assert result.moment_high_intervals
    peak = result.moment_high_intervals[0]
    assert peak.unit == "N*m"
    assert peak.peak_value == pytest.approx(29.41995, rel=1e-9)
    assert result.metrics[0].unit == "N*m"
    assert result.metrics[0].value == pytest.approx(29.41995, rel=1e-9)
    assert "未计入前臂自重" in result.disclaimer
    assert "角加速度惯性项" in result.disclaimer
    assert "不是净关节力矩" in result.disclaimer
    # numeric truth: 10 * 9.80665 * 0.3
    assert result.gravity_m_s2 == pytest.approx(9.80665)


def test_moment_three_families_staggered_keep_each_position():
    geometry = moment_geometry()
    result = review_moment(10.0, geometry, moment_phase(), emg_activity=moment_emg(), emg_clean=True)
    assert result.status == "available"
    assert result.absolute_moment_status == "available"
    assert len(result.moment_high_intervals) == 1
    assert len(result.deceleration_intervals) == 1
    assert len(result.emg_peak_intervals) == 1

    m = result.moment_high_intervals[0]
    d = result.deceleration_intervals[0]
    e = result.emg_peak_intervals[0]
    assert (m.peak_time_ms, d.peak_time_ms, e.peak_time_ms) == (300.0, 500.0, 700.0)
    assert [round(m.peak_progress_pct), round(d.peak_progress_pct), round(e.peak_progress_pct)] == [30, 50, 70]
    assert m.peak_angle_deg == pytest.approx(95.0)
    assert d.peak_angle_deg == pytest.approx(121.0)
    assert e.peak_angle_deg == pytest.approx(145.0)
    assert m.peak_value == pytest.approx(10 * 9.80665 * 0.30)
    assert d.unit == "deg/s" and d.peak_value > 0
    assert e.unit == "uV" and e.peak_value == pytest.approx(80.0)

    by_pair = {(s["kind_a"], s["kind_b"]): s for s in result.peak_separations}
    assert by_pair[("moment_high", "deceleration")]["delta_ms"] == pytest.approx(200.0)
    assert by_pair[("moment_high", "emg_activity")]["delta_ms"] == pytest.approx(400.0)
    assert by_pair[("deceleration", "emg_activity")]["delta_ms"] == pytest.approx(200.0)
    assert by_pair[("moment_high", "deceleration")]["delta_progress_pct"] == pytest.approx(20.0)
    assert by_pair[("moment_high", "deceleration")]["delta_angle_deg"] == pytest.approx(26.0)
    # the three peaks are not collapsed into one shared position
    assert len({m.peak_time_ms, d.peak_time_ms, e.peak_time_ms}) == 3


def test_moment_pixel_geometry_calibrated_equals_direct_arm():
    direct = review_moment(10.0, moment_geometry(), moment_phase(), emg_activity=moment_emg())
    pixel = review_moment(10.0, _pixel_geometry(), moment_phase(), emg_activity=moment_emg())
    assert pixel.absolute_moment_status == "available"
    assert pixel.max_moment_nm == pytest.approx(direct.max_moment_nm, rel=1e-12)
    assert pixel.moment_high_intervals[0].peak_time_ms == pytest.approx(300.0)


def test_moment_uncalibrated_scale_is_relative_lever_only_never_nm():
    result = review_moment(10.0, _pixel_geometry(scale=None), moment_phase())
    assert result.status == "partial"
    assert result.absolute_moment_status == "unavailable"
    assert result.absolute_moment_reason == "uncalibrated_scale"
    assert result.max_moment_nm is None
    assert result.moment_high_basis == "relative_lever"
    assert result.moment_high_status == "available"
    assert result.moment_high_intervals
    peak = result.moment_high_intervals[0]
    assert peak.unit is None
    assert peak.peak_value is None
    assert peak.peak_relative_lever == pytest.approx(1.0)
    assert peak.peak_time_ms == pytest.approx(300.0)
    assert "scale_missing_relative_lever_only" in result.warnings
    assert result.metrics[0].value is None
    assert result.metrics[0].status == "unavailable"
    json.dumps(result.to_dict())


def test_moment_wrist_point_alone_is_never_the_dumbbell_com():
    geometry = _pixel_geometry()
    geometry.pop("dumbbell_center_px")
    geometry["wrist_px"] = [[100.0, 100.0]] * len(MOMENT_T)
    result = review_moment(10.0, geometry, moment_phase())
    assert result.absolute_moment_status == "unavailable"
    assert result.absolute_moment_reason == "com_unavailable_wrist_not_com"
    assert result.max_moment_nm is None
    assert result.moment_high_intervals == ()

    marked = _pixel_geometry()
    marked["com_source"] = "wrist_keypoint"
    result2 = review_moment(10.0, marked, moment_phase())
    assert result2.absolute_moment_status == "unavailable"
    assert result2.absolute_moment_reason == "com_unavailable_wrist_not_com"


def test_moment_missing_load_never_emits_absolute_moment():
    geometry = moment_geometry()
    for load in (None, {"mass_kg": None}, {"unit": "kg"}):
        result = review_moment(load, geometry, moment_phase())
        assert result.absolute_moment_status == "unavailable"
        assert result.absolute_moment_reason == "load_missing"
        assert result.max_moment_nm is None
        assert result.metrics[0].value is None
        assert result.metrics[0].unit == "N*m"

    wrong_unit = review_moment({"mass_kg": 10.0, "unit": "g"}, geometry, moment_phase())
    assert wrong_unit.absolute_moment_reason == "load_unit_not_kg"


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"action": "squat"}, "unsupported_action"),
        ({"action": None}, "action_unverified"),
        ({"camera_fixed": False}, "camera_not_fixed"),
        ({"camera_fixed": None}, "camera_fixed_unknown"),
        ({"plane": "frontal"}, "unsupported_view"),
        ({"plane": None}, "plane_unknown"),
        ({"speed_class": "fast"}, "not_slow_curl"),
        ({"speed_class": None}, "speed_class_unknown"),
    ],
)
def test_moment_absolute_gates(change, reason):
    geometry = moment_geometry()
    for key, value in change.items():
        if value is None:
            geometry.pop(key, None)
        else:
            geometry[key] = value
    result = review_moment(10.0, geometry, moment_phase())
    assert result.absolute_moment_status == "unavailable"
    assert result.absolute_moment_reason == reason
    assert result.max_moment_nm is None


def test_moment_emg_contamination_pauses_only_emg():
    result = review_moment(
        10.0, moment_geometry(), moment_phase(), emg_activity=moment_emg(), emg_clean=False
    )
    assert result.emg_activity_status == "paused_emg_contaminated"
    assert result.emg_peak_intervals == ()
    assert result.absolute_moment_status == "available"
    assert result.max_moment_nm == pytest.approx(29.41995, rel=1e-9)
    assert result.deceleration_status == "available"
    assert result.deceleration_intervals


def test_moment_families_can_be_absent_without_blocking_the_rest():
    geometry = moment_geometry()
    geometry.pop("elbow_angle_deg")
    result = review_moment(10.0, geometry, moment_phase())
    assert result.absolute_moment_status == "available"
    assert result.moment_high_intervals
    assert result.deceleration_status == "unavailable"
    assert result.deceleration_reason == "deceleration_signal_missing"
    assert result.deceleration_intervals == ()
    assert result.emg_activity_status == "unavailable"
    assert result.emg_activity_reason == "emg_activity_missing"
    assert result.emg_peak_intervals == ()


def test_moment_high_interval_not_detected_when_only_one_sample_above_threshold():
    arms = [0.05] * 11
    arms[3] = 0.30
    geometry = moment_geometry(horizontal_arm_m=arms)
    geometry.pop("elbow_angle_deg")
    result = review_moment(10.0, geometry, moment_phase())
    assert result.max_moment_nm == pytest.approx(29.41995, rel=1e-9)
    assert result.moment_high_status == "not_detected"
    assert result.moment_high_reason == "no_high_moment_interval"
    assert result.moment_high_intervals == ()


def test_moment_deceleration_excludes_start_and_end_and_requires_sustained_drop():
    cfg = replace(load_config(), deceleration_smoothing_samples=1)

    # The big speed drop is inside the excluded start region -> no detection.
    early = moment_geometry(speed_mps=[10, 20, 5, 5, 5, 5, 5, 5, 5, 5, 5])
    early.pop("elbow_angle_deg")
    r_early = review_moment(10.0, early, moment_phase(), config=cfg)
    assert r_early.deceleration_status == "not_detected"
    assert r_early.deceleration_intervals == ()

    # A sustained decline inside the mid-window is reported with its interval.
    mid = moment_geometry(speed_mps=[5, 5, 5, 30, 25, 15, 5, 10, 20, 20, 20])
    mid.pop("elbow_angle_deg")
    r_mid = review_moment(10.0, mid, moment_phase(), config=cfg)
    assert r_mid.deceleration_status == "available"
    d = r_mid.deceleration_intervals[0]
    assert (d.start_ms, d.end_ms, d.peak_time_ms) == (300.0, 600.0, 600.0)
    assert d.details["speed_drop_fraction"] == pytest.approx(25.0 / 30.0)


def test_moment_exclusion_fractions_are_reported_and_analysis_window_is_mid_phase():
    result = review_moment(10.0, moment_geometry(), moment_phase(), emg_activity=moment_emg())
    assert result.exclusion_start_fraction == pytest.approx(0.15)
    assert result.exclusion_end_fraction == pytest.approx(0.15)
    assert result.concentric_start_ms == 0.0
    assert result.concentric_end_ms == 1000.0
    assert result.analysis_start_ms == pytest.approx(150.0)
    assert result.analysis_end_ms == pytest.approx(850.0)
    assert result.moment_high_intervals[0].start_ms == pytest.approx(300.0)
    assert result.moment_high_intervals[0].end_ms == pytest.approx(500.0)


def test_moment_requires_concentric_phase():
    result = review_moment(10.0, moment_geometry(), None)
    assert result.status == "unavailable"
    assert result.reason == "concentric_phase_missing"
    assert result.absolute_moment_status == "unavailable"
    assert result.max_moment_nm is None


def test_moment_zero_mass_is_a_real_saved_zero_and_gravity_rotation_works():
    zero = review_moment(0.0, moment_geometry(), moment_phase())
    assert zero.absolute_moment_status == "available"
    assert zero.max_moment_nm == 0.0
    assert zero.moment_high_intervals
    assert zero.moment_high_intervals[0].peak_value == 0.0

    geometry = {
        "t_ms": [0.0, 100.0, 200.0],
        "dumbbell_center_px": [[10.0, 0.0], [10.0, 0.0], [10.0, 0.0]],
        "elbow_axis_px": [0.0, 0.0],
        "gravity_direction": [1.0, 1.0],
        "meters_per_pixel": 1.0,
        "calibration_version": "cal-1",
        "action": "curl",
        "camera_fixed": True,
        "plane": "sagittal",
        "speed_class": "slow",
    }
    rotated = review_moment(
        10.0,
        geometry,
        [{"phase_type": "concentric", "start_ms": 0.0, "end_ms": 200.0, "status": "available"}],
    )
    assert rotated.absolute_moment_status == "available"
    # perpendicular distance from (0,0) to the [1,1] gravity line through (10,0)
    assert rotated.max_moment_nm == pytest.approx(10.0 * 9.80665 * 10.0 / 2**0.5)


def test_moment_invalid_geometry_raises_stable_codes():
    geometry = moment_geometry()
    geometry["t_ms"] = list(reversed(geometry["t_ms"]))
    with pytest.raises(PerformanceInputError) as exc:
        review_moment(10.0, geometry, moment_phase())
    assert exc.value.code == "geometry_time_not_increasing"

    missing = moment_geometry()
    missing.pop("t_ms")
    with pytest.raises(PerformanceInputError) as exc2:
        review_moment(10.0, missing, moment_phase())
    assert exc2.value.code == "geometry_times_missing"

    mismatch = moment_geometry()
    mismatch["elbow_angle_deg"] = mismatch["elbow_angle_deg"][:-1]
    with pytest.raises(PerformanceInputError) as exc3:
        review_moment(10.0, mismatch, moment_phase())
    assert exc3.value.code == "geometry_length_mismatch"


def test_moment_dict_shape_metrics_and_applicability_checks():
    result = review_moment(10.0, moment_geometry(), moment_phase(), emg_activity=moment_emg())
    out = result.to_dict()
    json.dumps(out)
    assert out["status"] == "available"
    assert {"moment_high_intervals", "deceleration_intervals", "emg_peak_intervals"} <= set(out)
    checks = {item["name"]: item["status"] for item in out["applicability"]["checks"]}
    assert checks["load_known"] == "pass"
    assert checks["lever_available"] == "pass"
    assert checks["scale_calibrated"] == "pass"
    assert checks["action_curl"] == "pass"
    assert checks["camera_fixed"] == "pass"
    assert checks["slow_curl"] == "pass"
    for metric in out["metrics"]:
        assert {"value", "unit", "quality", "status", "reason", "source_ids", "version"} <= set(metric)
        assert 0.0 <= metric["quality"] <= 1.0
    assert out["version"].startswith("A14")
    assert out["config_version"] == "A14-CFG-B6-R1"
