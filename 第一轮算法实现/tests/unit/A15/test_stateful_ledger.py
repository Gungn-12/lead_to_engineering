"""A15 stateful requirements: duplicates, switch/reset, out-of-order and T3/T4."""

from __future__ import annotations

import copy

import pytest

from a15_helpers import CLOCK_GROUP, SESSION_ID, SET_ID, side_event
from smartmuscle.coordination import (
    CoordinationConflictError,
    CoordinationLedger,
    CoordinationSessionError,
    CoordinationWatermarkError,
)


def _ledger() -> CoordinationLedger:
    return CoordinationLedger(
        session_id=SESSION_ID,
        set_id=SET_ID,
        mode="synchronous",
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK_GROUP},
    )


def test_duplicate_message_is_idempotent_conflict_raises_and_same_content_other_message_is_duplicate():
    ledger = _ledger()
    right = side_event("right", 1, 1_000.0)
    first = ledger.ingest(right, message_id="msg-1", seq=1)
    assert first.action == "accepted" and first.changed is True
    version = first.pairing.pairing_version
    assert len(first.pairing.unpaired) == 1
    assert first.pairing.unpaired[0].reason == "counterpart_side_empty"

    replay = ledger.ingest(copy.deepcopy(right), message_id="msg-1", seq=1)
    assert replay.action == "duplicate_message"
    assert replay.duplicate_message is True and replay.changed is False
    assert replay.pairing.pairing_version == version
    assert len(ledger.snapshot().events) == 1
    assert replay.new_receipts == ()

    with pytest.raises(CoordinationConflictError) as caught:
        ledger.ingest(
            {**right, "start_ms": 1_100.0, "end_ms": 2_300.0}, message_id="msg-1"
        )
    assert caught.value.code == "message_id_conflict"
    assert len(ledger.snapshot().events) == 1

    other_message = ledger.ingest(right, message_id="msg-2", seq=2)
    assert other_message.action == "duplicate_event"
    assert other_message.changed is False
    assert other_message.pairing.pairing_version == version
    assert len(ledger.snapshot().events) == 1


def test_t3_wait_is_bounded_then_event_finalizes_unpaired_and_repeat_is_idempotent():
    ledger = _ledger()
    right = side_event("right", 1, 1_000.0)  # end 2200 ms, deadline 2700 ms
    ledger.ingest(right, message_id="right-1", seq=1)
    before = ledger.advance_watermark(2_699.0)
    assert before.action == "watermark"
    assert before.new_receipts == ()
    assert before.pending_event_ids == ("R1",)
    assert ledger.snapshot().finalized_receipts == ()

    at_deadline = ledger.advance_watermark(2_700.0)
    assert at_deadline.pending_event_ids == ()
    assert len(at_deadline.new_receipts) == 1
    receipt = at_deadline.new_receipts[0]
    assert receipt["payload"]["pairing_status"] == "unpaired"
    assert receipt["payload"]["member_ids"] == ["R1"]
    assert receipt["payload"]["reason"] == "counterpart_side_empty"
    assert receipt["status"] == "available"

    repeated = ledger.advance_watermark(2_700.0)
    assert repeated.changed is False
    assert repeated.new_receipts == ()
    assert len(repeated.new_receipt_ids) == 0
    with pytest.raises(CoordinationWatermarkError):
        ledger.advance_watermark(2_699.0)

    final = ledger.finalize_set()
    assert final.changed is True and final.new_receipts == ()
    assert ledger.snapshot().finalized_set is True
    assert ledger.snapshot().pending_event_ids == ()
    repeated_final = ledger.finalize_set()
    assert repeated_final.changed is False and repeated_final.new_receipts == ()


def test_out_of_order_late_left_event_recomputes_by_time_not_sequence_and_finalizes_match():
    ledger = _ledger()
    ledger.ingest(side_event("right", 1, 1_000.0), message_id="r1", seq=10)
    ledger.advance_watermark(2_700.0)  # R1 was already finalized as unpaired
    snapshot_before = ledger.snapshot()
    assert len(snapshot_before.finalized_receipts) == 1

    # Arrives late both by sequence and by start axis; it is accepted, not dropped.
    left = side_event("left", 1, 1_020.0)
    update = ledger.ingest(left, message_id="l1", seq=3)
    assert update.action == "accepted" and update.out_of_order is True
    assert update.changed is True
    assert [(m.left_id, m.right_id) for m in update.pairing.matches] == [("L1", "R1")]
    # L1 deadline is 2720, so it is not yet mature at 2700.
    assert update.new_receipts == ()
    assert update.pending_event_ids == ("L1",)

    finalized = ledger.advance_watermark(2_720.0)
    assert finalized.pending_event_ids == ()
    assert len(finalized.new_receipts) == 1
    assert finalized.new_receipts[0]["payload"]["pairing_status"] == "paired"
    assert finalized.new_receipts[0]["payload"]["member_ids"] == ["L1", "R1"]
    assert finalized.new_receipts[0]["payload"]["left_revision"] == 1
    assert "accepted_out_of_order" in update.notes[0]
    # The old single-member unmatched receipt id is not reissued or mutated.
    assert (
        snapshot_before.finalized_receipts[0]["id"] != finalized.new_receipts[0]["id"]
    )


def test_t4_newer_revision_rematches_and_marks_a09_replay_requirement():
    ledger = _ledger()
    ledger.ingest(side_event("right", 1, 1_000.0), message_id="r1", seq=1)
    ledger.ingest(side_event("right", 2, 3_000.0), message_id="r2", seq=2)
    ledger.ingest(side_event("left", 1, 1_020.0), message_id="l1", seq=3)
    first = ledger.advance_watermark(5_000.0)
    assert len(first.new_receipts) == 2
    assert [
        (m.left_id, m.left_revision, m.right_id, m.right_revision)
        for m in first.pairing.matches
    ] == [("L1", 1, "R1", 1)]
    old_version = first.pairing.pairing_version
    first_match_receipt = next(
        item
        for item in first.new_receipts
        if item["payload"]["pairing_status"] == "paired"
    )

    # Correct L1's time on revision 2: it now belongs to R2 instead of R1.
    revised = {**side_event("left", 1, 3_020.0), "revision": 2}
    update = ledger.ingest(revised, message_id="l1-rev2", seq=4)
    assert update.action == "revision_updated"
    assert update.revision_updated is True and update.changed is True
    assert update.out_of_order is False
    assert update.pairing.pairing_version != old_version
    assert [
        (m.left_id, m.left_revision, m.right_id, m.right_revision)
        for m in update.pairing.matches
    ] == [("L1", 2, "R2", 1)]
    assert "requires_replay: prior matched receipt membership changed" in update.notes
    assert all(
        receipt["payload"]["pairing_version"] == update.pairing.pairing_version
        for receipt in update.new_receipts
    )
    assert first_match_receipt["payload"]["pairing_version"] == old_version
    assert any(item["payload"]["left_revision"] == 2 for item in update.new_receipts)
    assert all(
        item["payload"]["pairing_status"] in ("paired", "unpaired")
        for item in update.new_receipts
    )

    # Lower revision is ignored; same revision with different content conflicts.
    stale = ledger.ingest(
        {**side_event("left", 1, 1_020.0), "revision": 1}, message_id="stale-l1"
    )
    assert stale.action == "stale_revision" and stale.changed is False
    assert ledger.snapshot().events[0].revision >= 1
    newest_left = next(e for e in ledger.snapshot().events if e.side == "left")
    assert newest_left.revision == 2 and newest_left.start_ms == 3_020.0
    with pytest.raises(CoordinationConflictError):
        ledger.ingest(
            {**revised, "start_ms": 3_300.0, "end_ms": 4_500.0},
            message_id="rev2-conflict",
        )


def test_reset_stream_drops_watermark_keeps_complete_history_dedupe_and_does_not_recount():
    ledger = _ledger()
    ledger.ingest(side_event("right", 1, 1_000.0), message_id="r1", seq=5)
    ledger.ingest(side_event("left", 1, 1_020.0), message_id="l1", seq=4)
    before = ledger.advance_watermark(3_000.0)
    assert len(before.new_receipts) == 1
    assert len(ledger.snapshot().events) == 2

    reset = ledger.reset_stream("left_link_lost", stream_ids=["left-arm"])
    assert reset.action == "stream_reset" and reset.changed is True
    snapshot = ledger.snapshot()
    assert snapshot.generation == 1
    assert snapshot.watermark_ms is None
    assert snapshot.finalized_pairing is None
    assert (
        len(snapshot.events) == 2
    )  # complete retained history; missing not fabricated
    assert snapshot.pending_event_ids == ("L1", "R1")
    assert "no ordinal pairing after interruption" in reset.notes[1]

    # Replaying a pre-reset message stays a duplicate due to retained message dedupe.
    replay = ledger.ingest(side_event("right", 1, 1_000.0), message_id="r1", seq=5)
    assert replay.action == "duplicate_message" and replay.changed is False
    assert len(ledger.snapshot().events) == 2

    # A new continuity may use a lower watermark/sequence; full history is re-evaluated.
    recovered = ledger.advance_watermark(2_720.0)
    assert recovered.generation == 1
    assert [(m.left_id, m.right_id) for m in recovered.pairing.matches] == [
        ("L1", "R1")
    ]
    # Same pairing version/receipt id as already offered: no double emission.
    assert recovered.new_receipts == ()
    assert recovered.pairing.pairing_version == before.pairing.pairing_version

    # A newly recovered event joins recomputation over all three retained events.
    ledger.ingest(side_event("left", 2, 2_520.0), message_id="l2-after-recovery", seq=0)
    ledger.ingest(
        side_event("right", 2, 2_500.0), message_id="r2-after-recovery", seq=1
    )
    new = ledger.advance_watermark(4_220.0)
    assert [(m.left_id, m.right_id) for m in new.pairing.matches] == [
        ("L1", "R1"),
        ("L2", "R2"),
    ]
    assert all(
        item["payload"]["pairing_status"] == "paired" for item in new.new_receipts
    )


def test_session_and_set_switches_clear_state_and_reject_old_session_messages():
    ledger = _ledger()
    old = side_event("right", 1, 1_000.0)
    ledger.ingest(old, message_id="msg")
    ledger.advance_watermark(3_000.0)
    switched = ledger.start_session("session-two", "set-two")
    assert switched.generation == 1
    assert switched.events == ()
    assert switched.pairing.status == "empty"
    assert switched.finalized_receipts == ()
    with pytest.raises(CoordinationSessionError) as caught:
        ledger.ingest(old, message_id="msg")
    assert caught.value.code == "session_mismatch"
    # New session identity works and the same message id is now fresh.
    new_event = side_event(
        "right", 1, 1_000.0, session_id="session-two", set_id="set-two"
    )
    accepted = ledger.ingest(new_event, message_id="msg")
    assert accepted.action == "accepted"
    assert ledger.snapshot().set_id == "set-two"
    set_switched = ledger.start_set("set-three")
    assert set_switched.generation == 2 and set_switched.events == ()
    with pytest.raises(CoordinationSessionError) as caught:
        ledger.ingest(new_event, message_id="new-id")
    assert caught.value.code == "set_mismatch"
    cleared = ledger.reset()
    assert cleared.events == () and cleared.pairing.status == "empty"


def test_start_earlier_but_higher_sequence_event_is_still_reported_out_of_order():
    ledger = _ledger()
    ledger.ingest(side_event("right", 2, 2_000.0), message_id="r2", seq=1)
    late_start = ledger.ingest(side_event("right", 1, 1_000.0), message_id="r1", seq=99)
    assert late_start.out_of_order is True
    assert late_start.action == "accepted"
    assert [e.id for e in late_start.pairing.unpaired] == ["R1", "R2"]
