"""A06 public surface, config alignment, contract records and serialisation."""

from __future__ import annotations

import inspect
import json

import pytest

from a06_helpers import (
    DEVICE,
    feed_rest,
    make_calibration_record,
    make_state,
)
from smartmuscle.orientation import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG,
    OrientationFeatures,
    OrientationTrajectory,
    PoseReview,
    calibration_context,
    describe_orientation,
    load_config,
    resolve_config,
    review_class,
    update_imu,
)


def test_frozen_public_names_signatures_and_versions():
    import smartmuscle.orientation as orientation

    assert set(orientation.__all__) >= {"update_imu", "describe_orientation", "review_class"}
    sig = inspect.signature(update_imu)
    assert list(sig.parameters)[:3] == ["sample", "state", "calibration"]
    sig2 = inspect.signature(describe_orientation)
    assert list(sig2.parameters)[:2] == ["rep", "trajectory"]
    assert sig2.parameters["calibration"].default is None
    sig3 = inspect.signature(review_class)
    assert list(sig3.parameters)[:2] == ["features", "initial"]
    assert sig3.parameters["policy"].default is None
    assert ALGORITHM_VERSION == "A06-B5-R1"
    assert CONFIG_VERSION == "A06-CFG-B5-R1"
    assert orientation.__contract_version__ == "1.0.0"
    assert CONTRACT_VERSION == "1.0.0"


def test_checked_in_config_equals_default_config_and_validates():
    loaded = load_config()
    assert loaded == resolve_config(None)
    assert loaded["config_version"] == CONFIG_VERSION
    assert loaded["algorithm_version"] == ALGORITHM_VERSION
    assert loaded["status"] == "example_default_unfrozen"
    assert loaded["geometry"]["body_upper_arm_axis"] == [0.0, 0.0, 1.0]
    raw = json.loads(open("configs/A06/orientation.v1.json", encoding="utf-8").read())
    assert raw["config"]["review"]["reviewable_classes"] == ["bench", "shoulder_press"]
    assert raw["parameter_registry"]["timing.sample_rate_hz"]["value"] == 100.0
    assert raw["parameter_registry"]["geometry.gravity_m_s2"]["unit"] == "m/s^2"
    assert len(raw["parameter_registry"]) == 26
    for key, entry in raw["parameter_registry"].items():
        assert set(entry) == {"value", "unit", "source", "validation_status"}, key


def test_default_config_is_not_mutated_by_calls():
    before = json.dumps(DEFAULT_CONFIG, sort_keys=True)
    cfg = resolve_config(None)
    cfg["timing"]["warmup_samples"] = 999
    cfg["geometry"]["body_upper_arm_axis"][0] = 7.0
    after = json.dumps(DEFAULT_CONFIG, sort_keys=True)
    assert before == after


def test_outputs_are_json_serialisable_without_nan():
    state = make_state()
    rows = feed_rest(state, 30)
    for row in rows:
        json.dumps(row.to_dict(), allow_nan=False)
    feats = describe_orientation({"start_ms": 0.0, "end_ms": 300.0}, state.trajectory())
    json.dumps(feats.to_dict(), allow_nan=False)
    assert feats.to_json()
    rev = review_class(feats, {"predicted_class": "bench", "status": "available"})
    json.dumps(rev.to_dict(), allow_nan=False)
    assert isinstance(feats, OrientationFeatures)
    assert isinstance(rev, PoseReview)


def test_trajectory_roundtrip_from_mapping_and_state():
    state = make_state()
    feed_rest(state, 30)
    traj = state.trajectory()
    assert isinstance(traj, OrientationTrajectory)
    mapping = traj.to_dict()
    again = OrientationTrajectory.from_mapping(mapping)
    assert list(again.t_ms) == list(traj.t_ms)
    assert again.quaternion_wxyz == traj.quaternion_wxyz
    feats_a = describe_orientation({"start_ms": 0.0, "end_ms": 300.0}, traj)
    feats_b = describe_orientation({"start_ms": 0.0, "end_ms": 300.0}, mapping)
    assert feats_a.to_dict() == feats_b.to_dict()


def test_calibration_context_accepts_a04_calibration_object_and_detects_mismatch():
    from smartmuscle.calibration import Calibration

    record = make_calibration_record(bias=(0.02, -0.01, 0.003))
    cal = Calibration.from_record(record)
    ctx = calibration_context(cal, t_ms=10.0, device_id=DEVICE)
    assert ctx.usable is True
    assert ctx.gyro_bias_rad_s == pytest.approx((0.02, -0.01, 0.003))
    assert ctx.mount_matrix is None  # no posture constraints in this fixture

    mismatch = calibration_context(cal, t_ms=10.0, device_id="other-device")
    assert mismatch.usable is False
    assert "calibration_device_mismatch" in mismatch.reasons
    assert mismatch.gyro_bias_rad_s is None

    none = calibration_context(None, t_ms=10.0, device_id=DEVICE)
    assert none.usable is False and "calibration_missing" in none.reasons


def test_a06_class_names_match_a10_classes():
    from smartmuscle.classification import CLASSES
    from smartmuscle.orientation.review import ALL_CLASSES

    assert tuple(ALL_CLASSES) == tuple(CLASSES)


def test_two_states_do_not_share_filter_state():
    s1 = make_state()
    s2 = make_state()
    feed_rest(s1, 30)
    assert s1.status()[0]["total_samples"] == 30
    assert s2.status() == []
    r = s2.update({"device_id": DEVICE, "clock_segment_id": "clk-a06-test", "t_ms": 0.0,
                   "gyro_rad_s": [0, 0, 0], "acc_m_s2": [0, 0, 9.80665]})
    assert r.status == "pending"
