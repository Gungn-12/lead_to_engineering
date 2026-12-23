"""A06 state machine: warm-up, gaps, duplicates, order, reset, bias, magnetic gate."""

from __future__ import annotations

import pytest

from a06_helpers import (
    CLOCK,
    DEVICE,
    G0,
    feed_rest,
    make_calibration_record,
    make_factory,
    make_sample,
    make_state,
)
from smartmuscle.orientation import (
    OrientationInputError,
    OrientationState,
    OrientationStateError,
    update_imu,
)


def _feed(state, n=30, **kwargs):
    return feed_rest(state, n, **kwargs)


def test_warmup_requires_both_sample_count_and_elapsed_time_and_resets_quality():
    state = make_state()
    rows = feed_rest(state, 25)
    for i, r in enumerate(rows):
        if i < 20:  # samples 0..190 ms: warm-up not done
            assert r.status == "pending" and r.reason == "warmup"
            assert r.warmup is True
            assert r.quality == 0.0
            assert 0.0 <= r.warmup_progress <= 1.0
        else:  # t=200 ms: count=21 >= 20 and elapsed=200 >= 200
            assert r.status == "available" and r.reason is None
            assert r.warmup is False
            assert r.quality == 1.0
    assert rows[19].warmup_progress < 1.0
    assert rows[20].warmup_progress == 1.0


def test_static_gravity_and_zero_gyro_keep_the_attitude_stable():
    state = make_state()
    rows = feed_rest(state, 60)
    qs = [r.quaternion_wxyz for r in rows[20:]]
    assert all(q is not None for q in qs)
    for q in qs:
        assert q == pytest.approx(qs[0], abs=1e-12)
        assert q == pytest.approx((1.0, 0.0, 0.0, 0.0), abs=1e-12)
    last = rows[-1]
    assert last.gravity_reference is not None and last.gravity_reference.valid
    assert last.gravity_reference.up_sensor == pytest.approx((0.0, 0.0, 1.0), abs=1e-12)
    assert last.quality == 1.0
    assert last.six_axis is True and last.mag_used is False
    # consecutive quaternions have dot >= 0 (sign continuity is the consumer's job too)
    for a, b in zip(qs, qs[1:]):
        assert sum(x * y for x, y in zip(a, b)) > 0


def test_time_gap_resets_filter_and_does_not_continue_previous_confidence():
    state = make_state()
    rows = feed_rest(state, 25)
    assert rows[-1].status == "available"
    before_hist = len(state.trajectory().t_ms)

    r = state.update(make_sample(400.0))  # previous t=240 -> dt=160 ms > max_gap 50 ms
    assert r.status == "pending"
    assert "gap_reset" in r.reasons and "warmup" in r.reasons
    assert r.warmup is True and r.quality == 0.0
    assert r.warmup_progress < 1.0
    assert r.dropped_samples >= 15
    assert any(e["event"] == "gap_reset" for e in state.events)
    assert state.status()[0]["warmup_count"] == 1
    assert len(state.trajectory().t_ms) == before_hist + 1

    # warm-up has to finish again after the gap
    again = [state.update(make_sample(400.0 + i * 10.0)) for i in range(1, 25)]
    assert again[-1].status == "available"
    assert all(x.status == "pending" for x in again[:19])


def test_sample_index_jump_is_a_gap_even_when_dt_is_nominal():
    state = make_state()
    feed_rest(state, 25)  # indices 0..24
    r = state.update(make_sample(250.0, index=40))
    assert "gap_reset" in r.reasons
    assert r.status == "pending"
    assert r.dropped_samples == 15  # 40 - 24 - 1
    assert any(e["event"] == "gap_reset" for e in state.events)


def test_duplicate_message_is_ignored_without_advancing_the_filter():
    state = make_state()
    rows = feed_rest(state, 30)  # indices 0..29, t up to 290
    last = rows[-1]
    dup = state.update(make_sample(290.0, index=29))
    assert dup.duplicate is True
    assert dup.reason == "duplicate_sample_ignored"
    assert dup.status == last.status == "available"
    assert dup.quaternion_wxyz == last.quaternion_wxyz
    assert dup.quality == last.quality
    assert state.status()[0]["duplicates"] == 1
    assert state.status()[0]["total_samples"] == 30
    assert len(state.trajectory().t_ms) == 30
    # the next genuinely new sample continues normally (no warm-up restart)
    nxt = state.update(make_sample(300.0, index=30))
    assert nxt.status == "available" and nxt.duplicate is False


def test_out_of_order_message_is_ignored_and_state_is_unchanged():
    state = make_state()
    feed_rest(state, 30)  # indices 0..29
    before = state.status()[0]

    r = state.update(make_sample(280.0, index=28))
    assert r.out_of_order is True
    assert r.status == "unavailable"
    assert r.reason == "out_of_order_sample_ignored"
    assert r.quality == 0.0 and r.quaternion_wxyz is None
    after = state.status()[0]
    assert after["out_of_order"] == before["out_of_order"] + 1
    assert after["total_samples"] == before["total_samples"]
    assert after["last_t_ms"] == before["last_t_ms"] == 290.0
    assert len(state.trajectory().t_ms) == 30

    # the stream is not poisoned: next in-order sample is still available
    nxt = state.update(make_sample(300.0, index=30))
    assert nxt.status == "available" and not nxt.out_of_order


def test_new_clock_segment_has_its_own_filter_and_warmup():
    state = make_state()
    feed_rest(state, 25)
    r = state.update(make_sample(250.0, clock_segment_id="clk-second", index=0))
    assert r.status == "pending" and r.warmup is True
    assert r.clock_segment_id == "clk-second"
    assert len(state.status()) == 2
    # the first segment keeps its old state
    first = [s for s in state.status() if s["clock_segment_id"] == CLOCK][0]
    assert first["warmup_count"] == 25 and first["total_samples"] == 25
    assert len(state.trajectory(DEVICE, CLOCK).t_ms) == 25


def test_session_switch_resets_epoch_and_logs_event():
    state = make_state()
    feed_rest(state, 25, session_id="sess-a")
    assert state.status()[0]["session_id"] == "sess-a"
    r = state.update(make_sample(250.0, index=25, session_id="sess-b"))
    assert r.status == "pending"
    assert "session_switched" in r.reasons and "warmup" in r.reasons
    assert r.warmup is True and r.quality == 0.0
    assert state.status()[0]["session_id"] == "sess-b"
    assert any(e["event"] == "session_switched" for e in state.events)


def test_explicit_reset_clears_state_and_forces_warmup_again():
    state = make_state()
    feed_rest(state, 25)
    assert state.status()[0]["total_samples"] == 25
    cleared = state.reset(DEVICE, CLOCK, reason="stream_lost")
    assert cleared == 1
    assert state.status() == []
    r = state.update(make_sample(260.0, index=25))
    assert r.status == "pending" and r.warmup is True
    assert any(e["event"] == "manual_reset" for e in state.events)
    # no ids -> clears every segment
    state.reset()
    assert state.status() == []


def test_a04_static_bias_is_subtracted_once_and_internal_estimator_disabled():
    created: list = []
    state = OrientationState(backend_factory=make_factory(created=created))
    bias = (0.01, -0.02, 0.005)
    cal = make_calibration_record(bias=bias)
    rows = [state.update(make_sample(i * 10.0, gyro=bias, index=i), cal) for i in range(30)]
    last = rows[-1]
    assert last.status == "available"
    assert last.bias_source == "a04_static"
    assert last.gyro_bias_rad_s == pytest.approx(bias)
    assert last.vqf_bias_estimate_rad_s == pytest.approx((0.0, 0.0, 0.0))
    # zero net rotation proves the A04 bias was removed before the filter
    assert last.quaternion_wxyz == pytest.approx((1.0, 0.0, 0.0, 0.0), abs=1e-12)
    assert created[0]["bias_estimation_enabled"] is False
    backend = state._segments[(DEVICE, CLOCK)].backend
    assert backend.gyro_seen[0][0] == pytest.approx((0.0, 0.0, 0.0), abs=1e-12)


def test_without_valid_a04_calibration_vqf_internal_bias_is_used_not_double_subtracted():
    created: list = []
    state = OrientationState(backend_factory=make_factory(created=created))
    raw = (0.01, -0.02, 0.005)
    rows = [state.update(make_sample(i * 10.0, gyro=raw, index=i)) for i in range(25)]
    last = rows[-1]
    assert last.bias_source == "vqf_internal"
    assert last.gyro_bias_rad_s is None
    assert created[0]["bias_estimation_enabled"] is True
    backend = state._segments[(DEVICE, CLOCK)].backend
    assert backend.gyro_seen[0][0] == pytest.approx(raw)


def test_backend_that_cannot_disable_internal_estimation_never_gets_pre_subtracted_gyro():
    state = make_state(controllable=False)
    bias = (0.01, -0.02, 0.005)
    cal = make_calibration_record(bias=bias)
    rows = [state.update(make_sample(i * 10.0, gyro=bias, index=i), cal) for i in range(25)]
    last = rows[-1]
    assert last.bias_source == "vqf_internal"
    assert last.gyro_bias_rad_s is None  # A04 bias not applied -> no double subtraction
    backend = state._segments[(DEVICE, CLOCK)].backend
    assert backend.gyro_seen[0][0] == pytest.approx(bias)


def test_calibration_expiry_switches_bias_mode_and_restarts_warmup():
    state = make_state()
    bias = (0.01, -0.02, 0.005)
    cal = make_calibration_record(bias=bias, valid_from_ms=0.0, valid_to_ms=250.0)
    for i in range(25):
        r = state.update(make_sample(i * 10.0, gyro=bias, index=i), cal)
    assert r.bias_source == "a04_static" and r.status == "available"
    # t=250 is outside [valid_from, valid_to)
    r = state.update(make_sample(250.0, gyro=bias, index=25), cal)
    assert r.bias_source == "vqf_internal"
    assert "bias_mode_changed" in r.reasons
    assert r.status == "pending" and r.warmup is True and r.quality == 0.0
    assert any(e["event"] == "bias_mode_changed" for e in state.events)


def test_calibration_outside_time_or_device_is_not_used():
    state = make_state()
    cal = make_calibration_record(bias=(0.01, -0.02, 0.005), device_id="some-other-device")
    r = state.update(make_sample(0.0), cal)
    assert r.bias_source == "vqf_internal"
    assert r.gyro_bias_rad_s is None

    state2 = make_state()
    cal2 = make_calibration_record(bias=(0.01, -0.02, 0.005), valid_from_ms=1000.0)
    r2 = state2.update(make_sample(0.0), cal2)
    assert r2.bias_source == "vqf_internal"


def test_magnetic_disturbance_is_rejected_then_reacquired_after_stable_streak():
    state = make_state()
    mag = (20.0, -10.0, 30.0)  # 37.4 uT
    rows = [state.update(make_sample(i * 10.0, mag=mag, index=i)) for i in range(30)]
    assert rows[-1].mag_state == "used"
    assert rows[-1].mag_used is True and rows[-1].six_axis is False
    backend = state._segments[(DEVICE, CLOCK)].backend
    used_before = len(backend.mag_seen)
    assert used_before == 30

    # sudden norm jump: 200,-100,300 -> 374 uT
    r = state.update(make_sample(300.0, mag=(200.0, -100.0, 300.0), index=30))
    assert r.mag_state == "rejected_disturbance"
    assert r.mag_used is False and r.six_axis is True
    assert r.rejected_mag_samples >= 1
    assert r.status == "available"  # attitude estimate itself survives
    assert len(backend.mag_seen) == used_before  # rejected magnetometer not fed
    assert any(e["event"] == "mag_disturbance_rejected" for e in state.events)

    states = []
    for k in range(1, 6):
        rr = state.update(make_sample(300.0 + k * 10.0, mag=mag, index=30 + k))
        states.append(rr.mag_state)
    assert states == ["reacquiring", "reacquiring", "reacquiring", "reacquiring", "used"]
    assert any(e["event"] == "mag_reacquired" for e in state.events)
    final = state.update(make_sample(360.0, mag=mag, index=36))
    assert final.mag_used is True and final.six_axis is False
    assert len(backend.mag_seen) == used_before + 2  # reacquired + final used


def test_magnetic_removal_falls_back_to_six_axis():
    state = make_state()
    mag = (20.0, -10.0, 30.0)
    rows = [state.update(make_sample(i * 10.0, mag=mag, index=i)) for i in range(30)]
    assert rows[-1].six_axis is False
    removed = state.update(make_sample(300.0, mag_valid=False, index=30))
    assert removed.mag_state == "missing"
    assert removed.mag_used is False and removed.six_axis is True
    assert "mag_missing" in removed.reasons
    assert any(e["event"] == "mag_removed" for e in state.events)
    # the filter keeps producing attitude (6-axis) without crashing
    nxt = state.update(make_sample(310.0, mag_valid=False, index=31))
    assert nxt.status == "available" and nxt.six_axis is True


def test_non_finite_sample_is_reported_unavailable_and_does_not_poison_state():
    state = make_state()
    feed_rest(state, 25)
    before = state.status()[0]["total_samples"]
    r = state.update(make_sample(250.0, gyro=(float("nan"), 0.0, 0.0), index=25))
    assert r.status == "unavailable"
    assert r.reason == "non_finite_imu_sample"
    assert r.quality == 0.0 and r.quaternion_wxyz is None
    assert state.status()[0]["total_samples"] == before
    # the bad sample interrupted the filter epoch: the next sample restarts warm-up
    # but is NOT treated as an out-of-order / gap event
    nxt = state.update(make_sample(260.0, index=26))
    assert nxt.status == "pending" and nxt.warmup is True
    assert "gap_reset" not in nxt.reasons
    assert state.status()[0]["total_samples"] == before + 1
    again = [state.update(make_sample(270.0 + k * 10.0, index=27 + k)) for k in range(24)]
    assert again[-1].status == "available"


def test_gravity_reference_high_dynamic_flag_and_warmup():
    state = make_state()
    rows = feed_rest(state, 25, acc=(0.0, 0.0, G0))
    assert rows[19].gravity_reference is not None
    assert rows[19].gravity_reference.valid is False  # warmup at t=190
    assert rows[20].gravity_reference.valid is True
    r = state.update(make_sample(250.0, acc=(0.0, 0.0, 12.0), index=25))
    assert r.gravity_reference is not None
    assert r.gravity_reference.valid is True
    assert r.gravity_reference.high_dynamic is True
    assert r.gravity_reference.quality == pytest.approx(0.5)
    assert r.gravity_reference.reason == "high_dynamic_acceleration"


def test_malformed_sample_raises_and_wrong_state_type_raises():
    state = make_state()
    with pytest.raises(OrientationInputError) as exc:
        state.update({"device_id": "d", "clock_segment_id": "c", "t_ms": 0.0, "gyro_rad_s": [0, 0]})
    assert exc.value.code == "malformed_sample"
    with pytest.raises(OrientationStateError):
        update_imu(make_sample(0.0), {"not": "a state"})  # type: ignore[arg-type]
    with pytest.raises(OrientationInputError):
        state.update({"device_id": "d", "clock_segment_id": "c", "gyro_rad_s": [0, 0, 0], "acc_m_s2": [0, 0, G0]})


def test_config_validation_rejects_invalid_values():
    from smartmuscle.orientation import resolve_config

    with pytest.raises(OrientationInputError):
        resolve_config({"timing": {"warmup_ms": -1}})
    with pytest.raises(OrientationInputError):
        resolve_config({"geometry": {"body_upper_arm_axis": [0, 0, 0]}})
