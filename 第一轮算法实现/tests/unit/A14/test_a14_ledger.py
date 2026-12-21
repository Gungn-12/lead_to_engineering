"""A14 optional stateful PerformanceLedger: duplicates, session, reset, order."""

from __future__ import annotations


import pytest

from a14_helpers import tempo_goal, tempo_rep, tempo_snapshot, velocity_trajectory
from smartmuscle.performance import PerformanceLedger, PerformanceStateError


def _vl_message(message_id="m1", *, available=5000.0, velocity=0.4, session="sess-1"):
    return {
        "message_id": message_id,
        "kind": "velocity_loss",
        "session_id": session,
        "available_at_ms": available,
        "event_time_ms": available - 100.0,
        "trajectory": velocity_trajectory(velocity),
        "reference": tempo_snapshot(),
    }


def test_ledger_accepts_message_and_exposes_latest_result():
    ledger = PerformanceLedger("sess-1")
    out = ledger.ingest(_vl_message())
    assert out.accepted is True and out.changed is True
    assert out.status == "accepted"
    assert out.reason is None
    assert out.epoch == 0
    assert out.watermark_ms == 5000.0
    assert out.result is not None
    assert out.result["status"] == "available"
    assert out.result["velocity_loss_pct"] == pytest.approx(20.0, abs=1e-9)
    assert ledger.latest_result("velocity_loss")["message_id"] == "m1"
    snap = ledger.snapshot()
    assert snap["n_results"] == 1 and snap["n_processed"] == 1
    assert snap["n_seen_messages"] == 1 and snap["n_seen_contents"] == 1


def test_ledger_duplicate_message_does_not_change_state():
    ledger = PerformanceLedger("sess-1")
    message = _vl_message()
    first = ledger.ingest(message)
    assert first.accepted is True
    snapshot = ledger.snapshot()
    again = ledger.ingest(_vl_message())
    assert again.accepted is False and again.changed is False
    assert again.status == "duplicate_message"
    assert again.reason == "same_message_id_and_content"
    assert ledger.snapshot() == snapshot


def test_ledger_same_message_id_different_content_is_conflict():
    ledger = PerformanceLedger("sess-1")
    ledger.ingest(_vl_message())
    conflict = ledger.ingest(_vl_message(velocity=0.6))
    assert conflict.accepted is False
    assert conflict.status == "duplicate_conflict"
    assert conflict.reason == "same_message_id_different_content"
    assert ledger.snapshot()["n_results"] == 1


def test_ledger_same_content_with_new_message_id_is_duplicate_content():
    ledger = PerformanceLedger("sess-1")
    first = _vl_message("m1")
    ledger.ingest(first)
    second = _vl_message("m1-copy")
    out = ledger.ingest(second)
    assert out.accepted is False
    assert out.status == "duplicate_content"
    assert out.diagnostics["original_message_id"] == "m1"
    assert ledger.snapshot()["n_results"] == 1


def test_ledger_out_of_order_arrival_is_rejected_without_moving_watermark():
    ledger = PerformanceLedger("sess-1")
    ledger.ingest(_vl_message("m1", available=5000.0))
    late = ledger.ingest(_vl_message("m2", available=4000.0, velocity=0.6))
    assert late.accepted is False
    assert late.status == "out_of_order"
    assert late.reason == "available_at_ms_before_watermark"
    assert ledger.watermark_ms == 5000.0
    assert ledger.snapshot()["n_results"] == 1

    later = ledger.ingest(_vl_message("m3", available=6000.0, velocity=0.6))
    assert later.accepted is True
    assert ledger.watermark_ms == 6000.0


def test_ledger_start_session_clears_state_and_rejects_old_session():
    ledger = PerformanceLedger("sess-1")
    ledger.ingest(_vl_message())
    switched = ledger.start_session("sess-2")
    assert switched.accepted is True
    assert switched.status == "session_switched"
    assert switched.epoch == 1
    snap = ledger.snapshot()
    assert snap["n_results"] == 0
    assert snap["watermark_ms"] is None
    assert snap["n_seen_messages"] == 0

    old = ledger.ingest(_vl_message("m2", session="sess-1"))
    assert old.accepted is False
    assert old.status == "session_mismatch"

    new = ledger.ingest(_vl_message("m1", session="sess-2"))
    assert new.accepted is True  # message ids are fresh after a session switch
    assert ledger.session_id == "sess-2"


def test_ledger_reset_stream_clears_watermark_and_results_but_keeps_seen():
    ledger = PerformanceLedger("sess-1")
    message = _vl_message()
    ledger.ingest(message)
    reset = ledger.reset_stream("stream_gap")
    assert reset.accepted is True
    assert reset.status == "stream_reset"
    assert reset.epoch == 1
    assert ledger.watermark_ms is None
    assert ledger.snapshot()["n_results"] == 0

    # replayed message after a reset is still a duplicate (never counted twice)
    replay = ledger.ingest(_vl_message())
    assert replay.accepted is False
    assert replay.status == "duplicate_message"
    assert ledger.snapshot()["n_results"] == 0

    # watermark was reset, so an older-available new message is now acceptable
    earlier = ledger.ingest(_vl_message("m2", available=1000.0, velocity=0.6))
    assert earlier.accepted is True
    assert ledger.watermark_ms == 1000.0


def test_ledger_rejects_invalid_messages_and_invalid_input_without_state_change():
    ledger = PerformanceLedger("sess-1")
    assert ledger.ingest({"kind": "unknown", "message_id": "x"}).status == "invalid_message"
    no_time = {"kind": "velocity_loss", "message_id": "x2", "trajectory": {}, "reference": None}
    out = ledger.ingest(no_time)
    assert out.status == "invalid_message"
    assert out.reason == "available_at_ms_missing"

    bad_ref = _vl_message("bad-ref")
    bad_ref["reference"] = object()
    invalid = ledger.ingest(bad_ref)
    assert invalid.accepted is False
    assert invalid.status == "invalid_input"
    assert invalid.reason == "invalid_reference"
    assert ledger.watermark_ms is None
    assert ledger.snapshot()["n_results"] == 0

    with pytest.raises(PerformanceStateError):
        ledger.ingest("not a mapping")
    with pytest.raises(PerformanceStateError):
        ledger.start_session("")


def test_ledger_dispatches_tempo_and_moment_messages():
    ledger = PerformanceLedger("sess-1")
    tempo_message = {
        "message_id": "t1",
        "kind": "tempo",
        "session_id": "sess-1",
        "available_at_ms": 3000.0,
        "event_time_ms": 2900.0,
        "rep": tempo_rep(),
        "goal": tempo_goal(),
        "reference": tempo_snapshot(),
    }
    out = ledger.ingest(tempo_message)
    assert out.accepted is True
    assert out.result["status"] == "available"
    assert out.result["phase_deviations"][0]["deviation_ms"] == pytest.approx(0.0)

    from a14_helpers import moment_geometry, moment_phase

    moment_message = {
        "message_id": "r1",
        "kind": "moment_review",
        "session_id": "sess-1",
        "available_at_ms": 4000.0,
        "event_time_ms": 3900.0,
        "load": 10.0,
        "geometry": moment_geometry(),
        "phases": moment_phase(),
    }
    out2 = ledger.ingest(moment_message)
    assert out2.accepted is True
    assert out2.result["max_moment_nm"] == pytest.approx(29.41995, rel=1e-9)
    assert {item["kind"] for item in ledger.results()} == {"tempo", "moment_review"}


def test_two_ledgers_are_independent_no_module_level_default_state():
    a = PerformanceLedger("sess-1")
    b = PerformanceLedger("sess-1")
    a.ingest(_vl_message())
    assert a.snapshot()["n_results"] == 1
    assert b.snapshot()["n_results"] == 0
    assert b.epoch == 0
