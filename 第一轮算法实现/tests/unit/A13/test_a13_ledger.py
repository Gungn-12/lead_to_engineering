"""VisionLedger: duplicate messages, session switch, stream reset, out-of-order."""

from __future__ import annotations


import pytest

from a13_helpers import curl_series
from smartmuscle.vision import VisionInputError, VisionLedger, extract_trajectory


def _traj(cycles: int = 1, hi: float = 165.0):
    frames = curl_series([(45.0, hi)] * cycles)
    return extract_trajectory(frames, "side", "right")


def _message(traj, message_id: str, *, session_id: str = "sess-a13-synth",
             available_at_ms: float | None = None):
    msg = {"message_id": message_id, "session_id": session_id, "trajectory": traj}
    if available_at_ms is not None:
        msg["available_at_ms"] = available_at_ms
    return msg


def test_duplicate_message_id_same_content_is_idempotent():
    ledger = VisionLedger("sess-a13-synth")
    traj = _traj()
    msg = _message(traj, "m1")
    first = ledger.observe(msg)
    assert first.accepted is True and first.changed is True
    assert first.status == "accepted"
    assert len(first.candidates) == 1
    assert len(ledger.active_candidates()) == 1
    snapshot = ledger.snapshot()
    assert snapshot["n_processed"] == 1
    assert snapshot["watermark_ms"] == pytest.approx(traj.t_ms[-1])

    second = ledger.observe(msg)
    assert second.accepted is False
    assert second.changed is False
    assert second.status == "duplicate_message"
    assert second.candidates == () and second.evidence == ()
    assert ledger.snapshot() == snapshot


def test_same_content_with_another_message_id_is_duplicate_content():
    ledger = VisionLedger("sess-a13-synth")
    traj = _traj()
    assert ledger.observe(_message(traj, "m1")).accepted
    other = ledger.observe(_message(traj, "m2"))
    assert other.accepted is False
    assert other.status == "duplicate_content"
    assert other.changed is False
    assert len(ledger.active_candidates()) == 1


def test_same_message_id_with_different_content_is_a_conflict():
    ledger = VisionLedger("sess-a13-synth")
    assert ledger.observe(_message(_traj(cycles=1), "m1")).accepted
    conflict = ledger.observe(_message(_traj(cycles=2), "m1"))
    assert conflict.accepted is False
    assert conflict.status == "duplicate_conflict"
    assert conflict.changed is False
    assert len(ledger.active_candidates()) == 1


def test_session_switch_clears_state_and_rejects_old_session_messages():
    ledger = VisionLedger("sess-a13-synth")
    old_traj = _traj()
    old_msg = _message(old_traj, "m1")
    assert ledger.observe(old_msg).accepted
    epoch_before = ledger.epoch

    switched = ledger.start_session("sess-2")
    assert switched.status == "session_switched"
    assert switched.accepted and switched.changed
    assert ledger.session_id == "sess-2"
    assert ledger.epoch == epoch_before + 1
    assert ledger.active_candidates() == ()
    assert ledger.watermark_ms is None

    rejected = ledger.observe(old_msg)
    assert rejected.accepted is False
    assert rejected.status == "rejected"
    assert rejected.reason == "session_mismatch"
    assert ledger.active_candidates() == ()

    new_msg = _message(old_traj, "m1", session_id="sess-2")
    accepted = ledger.observe(new_msg)
    assert accepted.accepted is True
    assert len(accepted.candidates) == 1
    assert ledger.session_id == "sess-2"


def test_reset_stream_clears_active_state_and_keeps_seen_messages():
    ledger = VisionLedger("sess-a13-synth")
    traj = _traj()
    assert ledger.observe(_message(traj, "m1")).accepted
    epoch_before = ledger.epoch

    reset = ledger.reset_stream("stream_lost")
    assert reset.status == "stream_reset"
    assert reset.accepted and reset.changed
    assert ledger.epoch == epoch_before + 1
    assert ledger.active_candidates() == ()
    assert ledger.watermark_ms is None

    # Replaying an already consumed message after a stream reset stays a duplicate.
    replay = ledger.observe(_message(traj, "m1"))
    assert replay.status == "duplicate_message"
    assert replay.changed is False

    new_trajectory = _traj(cycles=2)
    fresh = ledger.observe(_message(new_trajectory, "m2"))
    assert fresh.accepted is True
    assert len(fresh.candidates) == 2
    assert len(ledger.active_candidates()) == 2


def test_out_of_order_arrival_is_rejected_without_state_change():
    ledger = VisionLedger("sess-a13-synth")
    first = _traj(cycles=1)
    assert ledger.observe(_message(first, "m1", available_at_ms=5000.0)).accepted
    snapshot = ledger.snapshot()

    late_traj = _traj(cycles=1, hi=150.0)  # different content
    late = ledger.observe(_message(late_traj, "m2", available_at_ms=3000.0))
    assert late.accepted is False
    assert late.status == "out_of_order_arrival"
    assert late.changed is False
    assert late.candidates == ()
    assert ledger.snapshot() == snapshot

    later = ledger.observe(_message(_traj(cycles=2), "m3", available_at_ms=6000.0))
    assert later.accepted is True
    assert ledger.watermark_ms == 6000.0


def test_first_message_requires_session_and_valid_availability():
    ledger = VisionLedger()
    traj = _traj()
    record = traj.to_dict()
    record["session_id"] = None
    with pytest.raises(VisionInputError) as exc:
        ledger.observe({"message_id": "m1", "trajectory": record})
    assert exc.value.code == "missing_session_id"

    ledger2 = VisionLedger("sess-a13-synth")
    with pytest.raises(VisionInputError) as exc:
        ledger2.observe(_message(traj, "m1", available_at_ms=10.0))
    assert exc.value.code == "available_before_trajectory_end"
    assert ledger2.snapshot()["n_processed"] == 0

    with pytest.raises(VisionInputError) as exc:
        ledger2.observe("not-a-mapping")  # type: ignore[arg-type]
    assert exc.value.code == "invalid_message"


def test_ledger_result_to_dict_and_active_candidates_sorted():
    ledger = VisionLedger("sess-a13-synth")
    traj = _traj(cycles=2)
    r = ledger.observe(_message(traj, "m1"))
    payload = r.to_dict()
    assert payload["status"] == "accepted"
    assert [c["start_ms"] for c in ledger.active_candidates()] == [0.0, 1200.0]
    assert payload["epoch"] == 0
    assert payload["watermark_ms"] is not None
    assert len(payload["diagnostics"]) >= 1

    # A fresh ledger is isolated: no module-level default state.
    other = VisionLedger("sess-a13-synth")
    assert other.active_candidates() == ()
    assert other.epoch == 0
    assert other.watermark_ms is None
