"""A04 · update_calibration 有状态场景：重复/切换场次/断流/乱序/换位重置。"""

from __future__ import annotations

import pytest

from builders import (
    bottom_cycle_deltas,
    chunk,
    make_binding,
    make_calibration,
    make_flex_samples,
    make_rest,
    make_trials,
    top_hold_deltas,
)
from smartmuscle.calibration import (
    CalibrationState,
    CalibrationStateError,
    FlexTracker,
    calibrate,
    update_calibration,
)


def _state(polarity: int = 1):
    cal = make_calibration(polarity)
    return cal, CalibrationState.from_calibration(cal)


def _feed_cycle_to_pending(state):
    """Feed loading + valley (no reload) → snapshot must be pending_release."""

    deltas, _interval = bottom_cycle_deltas()
    u1 = update_calibration(state, chunk(message_id="m-load", deltas=deltas[:35], start_ms=0.0))
    assert u1.accepted is True
    u2 = update_calibration(state, chunk(message_id="m-valley", deltas=deltas[35:50], start_ms=700.0))
    assert u2.accepted is True
    return u2


# --------------------------------------------------------------------------
# 重复消息：同一 message_id 不重复累计
# --------------------------------------------------------------------------


def test_duplicate_message_is_noop_and_does_not_double_count():
    cal, state = _state()
    c = chunk(message_id="m-1", deltas=[0, 10, 20, 30, 30])
    u1 = update_calibration(state, c)
    assert u1.accepted is True and u1.duplicate is False
    snap1 = state.snapshot()
    n1 = state.flex_tracker.n_samples if state.flex_tracker else None
    last1 = state.last_t_ms
    emitted1 = state.events_emitted

    u2 = update_calibration(state, c)
    assert u2.accepted is False
    assert u2.duplicate is True
    assert u2.reason == "duplicate_message"
    assert u2.events == ()
    assert state.last_t_ms == last1
    assert state.flex_tracker is not None and state.flex_tracker.n_samples == n1
    assert state.snapshot() == snap1
    assert state.events_emitted == emitted1


def test_duplicate_reload_message_does_not_change_decision_or_samples():
    cal, state = _state()
    _feed_cycle_to_pending(state)
    deltas, _ = bottom_cycle_deltas()
    reload_chunk = chunk(message_id="m-reload", deltas=deltas[50:], start_ms=1000.0)
    u = update_calibration(state, reload_chunk)
    assert u.flex_snapshot["decision"] == "bottom_release"
    assert u.flex_snapshot["split_allowed"] is True
    n = state.flex_tracker.n_samples
    u2 = update_calibration(state, reload_chunk)
    assert u2.duplicate is True
    assert state.flex_tracker.n_samples == n
    assert u2.flex_snapshot["decision"] == "bottom_release"


# --------------------------------------------------------------------------
# 切换场次 / 换 binding / 主动重戴：旧标定作废并上报 A00
# --------------------------------------------------------------------------


def test_session_switch_invalidates_calibration_and_clears_rolling_state():
    cal, state = _state()
    _feed_cycle_to_pending(state)
    assert state.snapshot()["decision"] == "pending_release"

    switch = chunk(
        message_id="m-switch",
        deltas=None,
        session_id="sess-a04-2",
        binding_segment_id="bind-a04-2",
    )
    u = update_calibration(state, switch)
    assert state.calibration is None
    assert u.calibration is None
    assert u.calibration_status == "uncalibrated"
    assert state.flex_tracker is None
    assert state.last_t_ms is None
    assert state.session_id == "sess-a04-2"
    assert state.binding_segment_id == "bind-a04-2"
    assert cal.calibration_id in state.frozen_calibration_ids
    assert len(u.events) == 1
    ev = u.events[0]
    assert ev["event_type"] == "session_switch"
    assert ev["owner"] == "A00"
    assert ev["local_state_reset"] is True
    assert ev["action"] == "end_old_binding_reset_local_state_start_new_session"
    assert ev["calibration_id"] == cal.calibration_id
    assert ev["session_id"] == "sess-a04-2"


def test_binding_change_within_session_invalidates_old_calibration():
    cal, state = _state()
    u = update_calibration(
        state,
        chunk(message_id="m-bind", deltas=None, binding_segment_id="bind-a04-new"),
    )
    assert state.calibration is None
    assert state.binding_segment_id == "bind-a04-new"
    assert state.last_t_ms is None
    assert cal.calibration_id in state.frozen_calibration_ids
    assert u.events[0]["event_type"] == "binding_changed"
    assert u.events[0]["reason"] == "binding_segment_id_changed"
    assert u.events[0]["owner"] == "A00"


def test_rewear_event_invalidates_and_requests_recalibration():
    cal, state = _state()
    _feed_cycle_to_pending(state)
    u = update_calibration(state, chunk(message_id="m-rewear", deltas=None, event="rewear"))
    assert u.accepted is False
    assert u.reason == "rewear_detected"
    assert state.calibration is None
    assert state.flex_tracker is None
    assert state.last_t_ms is None
    assert state.calibration_status == "uncalibrated"
    ev = u.events[0]
    assert ev["event_type"] == "calibration_invalidated"
    assert ev["reason"] == "rewear_detected"
    assert ev["action"] == "end_binding_reset_local_state_recalibrate"
    assert ev["owner"] == "A00"
    assert ev["local_state_reset"] is True
    assert cal.calibration_id in state.frozen_calibration_ids


def test_attach_new_calibration_after_reset_and_gate_again():
    cal, state = _state()
    update_calibration(state, chunk(message_id="m-rewear", deltas=None, event="rewear"))
    assert state.calibration is None
    new_cal = calibrate(
        make_rest(),
        make_trials(1),
        make_binding(binding_id="bind-a04-1", session_id="sess-a04-1"),
    )
    state.attach_calibration(new_cal)
    assert state.calibration is new_cal
    assert state.last_t_ms is None
    assert state.snapshot()["decision"] == "unavailable"
    assert state.snapshot()["status"] == "pending"
    u = update_calibration(
        state,
        chunk(message_id="m-after-attach", deltas=[0, 10, 20, 30, 30], start_ms=0.0),
    )
    assert u.calibration is new_cal
    assert u.flex_snapshot["features"]["delta_peak_adc"] == pytest.approx(30.0)
    assert u.flex_snapshot["status"] in {"pending", "available"}


def test_attach_calibration_rejects_mismatched_binding():
    cal, state = _state()
    update_calibration(
        state,
        chunk(
            message_id="m-switch",
            deltas=None,
            session_id="sess-a04-2",
            binding_segment_id="bind-a04-2",
        ),
    )
    with pytest.raises(CalibrationStateError):
        state.attach_calibration(cal)


# --------------------------------------------------------------------------
# 断流 / continuity 改变：清空旧谷底（不沿用），但标定本身保留
# --------------------------------------------------------------------------


def test_stream_lost_resets_rolling_valley_but_keeps_calibration():
    cal, state = _state()
    _feed_cycle_to_pending(state)
    assert state.snapshot()["features"]["delta_valley_adc"] == pytest.approx(20.0)

    u = update_calibration(
        state,
        chunk(message_id="m-lost", deltas=None, event="stream_lost"),
    )
    assert u.accepted is False
    assert state.calibration is not None  # calibration survives a stream loss
    assert state.flex_tracker is not None
    assert state.last_t_ms is None
    assert u.events[0]["event_type"] == "stream_loss_reset"
    snap = state.snapshot()
    assert snap["decision"] == "unavailable" and snap["status"] == "pending"
    assert snap["features"]["delta_valley_adc"] is None
    assert snap["features"]["delta_peak_adc"] is None

    # new samples start from scratch: old peak 100 / valley 20 must NOT appear
    u2 = update_calibration(
        state,
        chunk(message_id="m-after-loss", deltas=[0, 10, 5, 3], start_ms=0.0),
    )
    assert u2.accepted is True
    snap2 = state.snapshot()
    assert snap2["features"]["delta_peak_adc"] == pytest.approx(10.0)
    assert snap2["features"]["delta_valley_adc"] == pytest.approx(3.0)


def test_continuity_change_resets_rolling_state_without_old_valley():
    cal, state = _state()
    _feed_cycle_to_pending(state)
    u = update_calibration(
        state,
        chunk(
            message_id="m-cont",
            deltas=[0, 8, 5],
            start_ms=0.0,
            continuity_id="cont-2",
        ),
    )
    assert u.accepted is True
    assert any(e["event_type"] == "continuity_reset" for e in u.events)
    snap = state.snapshot()
    assert snap["features"]["delta_peak_adc"] == pytest.approx(8.0)
    assert snap["features"]["delta_valley_adc"] == pytest.approx(5.0)
    assert state.last_t_ms == pytest.approx(40.0)


def test_stream_switch_resets_rolling_state():
    cal, state = _state()
    _feed_cycle_to_pending(state)
    u = update_calibration(
        state,
        chunk(
            message_id="m-stream2",
            deltas=[0, 12, 12],
            start_ms=0.0,
            stream_id="flex-stream-2",
        ),
    )
    assert any(e["event_type"] == "stream_switched" for e in u.events)
    snap = state.snapshot()
    assert snap["features"]["delta_peak_adc"] == pytest.approx(12.0)


# --------------------------------------------------------------------------
# 乱序：早于已见末尾拒绝；部分重叠只取新样本
# --------------------------------------------------------------------------


def test_out_of_order_chunk_is_ignored_without_changing_state():
    cal, state = _state()
    update_calibration(state, chunk(message_id="m-1", deltas=bottom_cycle_deltas()[0][:35], start_ms=0.0))
    last = state.last_t_ms
    n = state.flex_tracker.n_samples
    snap = state.snapshot()
    u = update_calibration(state, chunk(message_id="m-stale", deltas=[0, 10, 20], start_ms=0.0))
    assert u.accepted is False
    assert u.reason == "out_of_order_ignored"
    assert any(e["event_type"] == "out_of_order_ignored" for e in u.events)
    assert u.flex_snapshot == snap
    assert state.last_t_ms == last
    assert state.flex_tracker.n_samples == n


def test_partially_overlapping_chunk_is_clipped_to_new_samples_only():
    cal, state = _state()
    update_calibration(
        state, chunk(message_id="m-1", deltas=[0, 10, 20, 30, 40, 40], start_ms=0.0)
    )  # t=0..100, last_t=100
    n_before = state.flex_tracker.n_samples
    # values at t=80 and t=100 overlap (must be discarded); t=120,140 are new
    u = update_calibration(
        state,
        chunk(message_id="m-2", deltas=[999, 999, 50, 22], start_ms=80.0),
    )
    assert u.accepted is True
    assert u.reason == "out_of_order_partially_clipped"
    assert state.last_t_ms == pytest.approx(140.0)
    assert state.flex_tracker.n_samples == n_before + 2
    snap = state.snapshot()
    assert snap["features"]["delta_peak_adc"] == pytest.approx(50.0)
    assert snap["features"]["delta_valley_adc"] == pytest.approx(22.0)  # 999 was clipped


# --------------------------------------------------------------------------
# 静息漂移 / 疑似滑移：超阈 → 作废标定、清空滚动、上报 A00
# --------------------------------------------------------------------------


def _rest_chunk(message_id: str, adc_values: list[float]):
    c = chunk(message_id=message_id, deltas=None, context="rest")
    c["samples"] = {
        "flex": {
            "t_ms": [i * 20.0 for i in range(len(adc_values))],
            "adc": adc_values,
        }
    }
    return c


def test_rest_drift_invalidates_calibration_and_reports_A00():
    cal, state = _state()
    shifted = [150.0 + (0.4 if i % 2 == 0 else -0.4) for i in range(30)]
    u = update_calibration(state, _rest_chunk("m-rest-drift", shifted))
    assert state.calibration is None
    assert state.flex_tracker is None
    assert state.calibration_status == "uncalibrated"
    assert cal.calibration_id in state.frozen_calibration_ids
    inv = [e for e in u.events if e["reason"] == "rest_drift_detected"]
    assert len(inv) == 1
    ev = inv[0]
    assert ev["event_type"] == "calibration_invalidated"
    assert ev["owner"] == "A00"
    assert ev["action"] == "end_binding_reset_local_state_recalibrate"
    assert ev["local_state_reset"] is True
    assert ev["detail"]["modality"] == "flex"
    assert ev["detail"]["value"] > ev["detail"]["limit"]
    assert u.calibration is None
    assert u.flex_snapshot is None


def test_small_rest_fluctuation_keeps_calibration_valid():
    cal, state = _state()
    values = [100.0 + (0.4 if i % 2 == 0 else -0.4) for i in range(30)]
    u = update_calibration(state, _rest_chunk("m-rest-ok", values))
    assert state.calibration is not None
    assert not any(e["reason"] == "rest_drift_detected" for e in u.events)


def test_uncalibrated_state_update_accepts_but_returns_no_evidence():
    state = CalibrationState()
    u = update_calibration(state, chunk(message_id="m-u", deltas=[0, 10, 20], start_ms=0.0))
    assert u.accepted is True
    assert u.calibration is None
    assert u.calibration_status == "uncalibrated"
    assert u.flex_snapshot is None
    assert u.split_allowed is False


# --------------------------------------------------------------------------
# FlexTracker T1 滚动：pending → 再加载后 confirmed；高位平台给 A11
# --------------------------------------------------------------------------


def test_flex_tracker_rolls_from_pending_to_bottom_release_after_reload():
    cal = make_calibration(1)
    deltas, _interval = bottom_cycle_deltas()
    tracker = FlexTracker(cal)
    all_samples = make_flex_samples(deltas)
    def part(lo, hi):
        return {"t_ms": all_samples["t_ms"][lo:hi], "adc": all_samples["adc"][lo:hi]}
    snap_load = tracker.push(part(0, 35))
    assert snap_load["features"]["delta_peak_adc"] == pytest.approx(100.0)
    snap_valley = tracker.push(part(35, 50))
    assert snap_valley["decision"] == "pending_release"
    assert snap_valley["split_allowed"] is False
    assert snap_valley["features"]["delta_peak_adc"] == pytest.approx(100.0)
    assert snap_valley["features"]["delta_valley_adc"] == pytest.approx(20.0)
    assert snap_valley["features"]["relative_drop"] == pytest.approx(0.8, abs=1e-9)
    snap_reload = tracker.push(part(50, len(deltas)))
    assert snap_reload["decision"] == "bottom_release"
    assert snap_reload["split_allowed"] is True
    assert snap_reload["handoff"] == "A09"


def test_flex_tracker_top_hold_after_peak_is_not_split():
    cal = make_calibration(1)
    deltas, _ = top_hold_deltas()
    tracker = FlexTracker(cal)
    # stop while the high plateau is still holding (before the later release)
    snap = tracker.push(make_flex_samples(deltas[:61]))
    assert snap["decision"] == "top_hold"
    assert snap["split_allowed"] is False
    assert snap["handoff"] == "A11"
    assert snap["features"]["plateau_dwell_ms"] >= 150.0


def test_flex_tracker_reset_clears_peak_valley_dwell_and_time():
    cal = make_calibration(1)
    deltas, _ = bottom_cycle_deltas()
    tracker = FlexTracker(cal)
    tracker.push(make_flex_samples(deltas[:50]))
    assert tracker.peak_delta_adc is not None
    tracker.reset("gap")
    assert tracker.peak_delta_adc is None
    assert tracker.valley_delta_adc is None
    assert tracker.peak_t_ms is None
    assert tracker.last_t_ms is None
    assert tracker.reset_reason == "gap"
    assert tracker.reset_count == 1
    snap = tracker.snapshot()
    assert snap["features"]["delta_valley_adc"] is None
    assert snap["reason"] == "awaiting_samples"


def test_two_bindings_keep_independent_calibration_states():
    """每个测点/绑定各自一份校准状态：互不覆盖，极性也不混用。"""

    cal_right = make_calibration(1, binding_id="bind-right", session_id="sess-multi")
    cal_left = make_calibration(-1, binding_id="bind-left", session_id="sess-multi")
    assert cal_right.flex_polarity == 1 and cal_left.flex_polarity == -1
    st_right = CalibrationState.from_calibration(cal_right)
    st_left = CalibrationState.from_calibration(cal_left)

    update_calibration(
        st_right,
        chunk(
            message_id="right-1",
            deltas=[0, 10, 20, 30, 30],
            start_ms=0.0,
            binding_segment_id="bind-right",
            session_id="sess-multi",
        ),
    )
    snap_left = st_left.snapshot()
    assert snap_left["decision"] == "unavailable" and snap_left["status"] == "pending"
    assert snap_left["features"]["delta_peak_adc"] is None
    assert st_right.snapshot()["features"]["delta_peak_adc"] == pytest.approx(30.0)
    assert st_right.calibration.calibration_id == cal_right.calibration_id
    assert st_left.calibration.calibration_id == cal_left.calibration_id


def test_dedupe_cache_is_bounded_by_config_max_seen_messages():
    from smartmuscle.calibration import default_config, merge_config

    cfg = merge_config(default_config(), state__max_seen_messages=2)
    cal = make_calibration(1)
    state = CalibrationState.from_calibration(cal, config=cfg)
    for i in range(3):
        update_calibration(
            state,
            chunk(message_id=f"cap-{i}", deltas=[0, 1, 2], start_ms=i * 100.0),
        )
    assert len(state.seen_message_ids) <= 2
    assert state.flex_tracker is not None and state.flex_tracker.n_samples == 9
