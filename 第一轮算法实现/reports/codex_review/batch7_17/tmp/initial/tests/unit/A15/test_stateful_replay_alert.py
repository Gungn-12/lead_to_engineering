"""Repair14 regressions for replay-alert membership tracking (A15-B7-13-F01).

The alert belongs to a change of the currently settled match set, not to a
cumulative history of every match ever seen.  These are all synthetic state
ledger tests; no A09 count/store is changed by A15.
"""

from __future__ import annotations

import pytest

from a15_helpers import CLOCK_GROUP, SESSION_ID, SET_ID, side_event
from smartmuscle.coordination import CoordinationLedger

REPLAY = "requires_replay: prior matched receipt membership changed"
NEW_RECEIPTS = "new_finalized_receipts_available"


def _ledger() -> CoordinationLedger:
    return CoordinationLedger(
        session_id=SESSION_ID,
        set_id=SET_ID,
        mode="synchronous",
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK_GROUP},
    )


def _revision_event(index: int = 1, start: float = 3020.0, revision: int = 2):
    return {
        **side_event("left", index, start),
        "revision": revision,
    }


def _settled_revision_case():
    """Initial L1@1+R1@1 -> watermark 5000 -> L1@2+R2@1 (real T4 change)."""

    ledger = _ledger()
    ledger.ingest(side_event("right", 1, 1000.0), message_id="r1")
    ledger.ingest(side_event("right", 2, 3000.0), message_id="r2")
    ledger.ingest(side_event("left", 1, 1020.0), message_id="l1")
    initial = ledger.advance_watermark(5000.0)
    revised = ledger.ingest(_revision_event(), message_id="l1-rev2", seq=10)
    return ledger, initial, revised


def _has_replay(update) -> bool:
    return any(REPLAY in note for note in update.notes)


def _pairs(update):
    return [
        (m.left_id, m.left_revision, m.right_id, m.right_revision)
        for m in update.pairing.matches
    ]


def _noop(ledger: CoordinationLedger, name: str):
    if name == "duplicate_message":
        return ledger.ingest(_revision_event(), message_id="l1-rev2", seq=10)
    if name == "duplicate_event":
        return ledger.ingest(_revision_event(), message_id="l1-rev2-copy", seq=11)
    if name == "same_watermark":
        return ledger.advance_watermark(5000.0)
    if name == "stale_revision":
        return ledger.ingest(side_event("left", 1, 1020.0), message_id="l1-v1-late", seq=12)
    raise AssertionError(name)


def test_first_finalize_has_no_replay_and_first_real_reassignment_does():
    ledger, initial, revised = _settled_revision_case()

    assert not _has_replay(initial)
    assert len(initial.new_receipts) == 2
    assert _has_replay(revised)
    assert revised.revision_updated is True
    assert _pairs(revised) == [("L1", 2, "R2", 1)]


@pytest.mark.parametrize(
    "name", ["duplicate_message", "duplicate_event", "same_watermark", "stale_revision"]
)
def test_each_noop_after_real_reassignment_does_not_repeat_replay(name):
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)
    before = ledger.snapshot().to_dict()

    update = _noop(ledger, name)

    assert update.changed is False
    assert update.new_receipt_ids == ()
    assert ledger.snapshot().to_dict() == before
    assert not _has_replay(update)


def test_consecutive_noops_after_real_reassignment_stay_silent():
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)
    before = ledger.snapshot().to_dict()

    updates = [
        _noop(ledger, name)
        for name in (
            "duplicate_message",
            "duplicate_event",
            "same_watermark",
            "stale_revision",
        )
    ]

    assert all(update.changed is False for update in updates)
    assert all(update.new_receipt_ids == () for update in updates)
    assert all(not _has_replay(update) for update in updates)
    assert ledger.snapshot().to_dict() == before


def test_watermark_advance_without_new_maturity_does_not_replay():
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)
    before_version = ledger.snapshot().pairing.pairing_version
    before_pending = ledger.snapshot().pending_event_ids

    update = ledger.advance_watermark(5100.0)

    assert update.changed is True  # watermark cursor changed
    assert update.new_receipt_ids == ()  # no new maturity/receipt
    assert update.pending_event_ids == ()
    assert before_pending == ()
    assert ledger.snapshot().pairing.pairing_version == before_version
    assert not _has_replay(update)


def test_first_finalize_set_after_revision_is_silent_and_repeat_is_noop():
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)

    first_finalize = ledger.finalize_set()
    assert first_finalize.changed is True  # finalized_set False -> True
    assert first_finalize.new_receipt_ids == ()
    assert not _has_replay(first_finalize)
    before = ledger.snapshot().to_dict()

    repeat_finalize = ledger.finalize_set()
    assert repeat_finalize.changed is False
    assert repeat_finalize.new_receipt_ids == ()
    assert not _has_replay(repeat_finalize)
    assert ledger.snapshot().to_dict() == before


def test_reassignment_chain_alert_follows_current_settled_members_and_withdrawal():
    ledger, initial, first_change = _settled_revision_case()
    assert not _has_replay(initial)
    assert _has_replay(first_change)
    assert _pairs(first_change) == [("L1", 2, "R2", 1)]

    silent = ledger.advance_watermark(5000.0)
    assert not _has_replay(silent)

    # Second real reassignment: L1 rev3 moves back to R1. Must alert again.
    second_change = ledger.ingest(
        _revision_event(start=1020.0, revision=3),
        message_id="l1-rev3",
        seq=11,
    )
    assert second_change.changed is True
    assert _pairs(second_change) == [("L1", 3, "R1", 1)]
    assert _has_replay(second_change)
    silent_again = ledger.advance_watermark(5000.0)
    assert not _has_replay(silent_again)

    # True withdrawal of the settled pair: rev4 is too far to match either
    # right event. The prior matched relation disappearing is alert-worthy.
    withdrawal = ledger.ingest(
        _revision_event(start=9000.0, revision=4),
        message_id="l1-rev4-withdraw",
        seq=12,
    )
    assert withdrawal.changed is True
    assert withdrawal.pairing.matches == ()
    assert _has_replay(withdrawal)
    assert not _has_replay(ledger.advance_watermark(5000.0))

    # Adding a valid relation from the now-empty settled set is a new relation,
    # not replay of a previously matched receipt. Must not warn again.
    added = ledger.ingest(
        _revision_event(start=3020.0, revision=5),
        message_id="l1-rev5-add",
        seq=13,
    )
    assert _pairs(added) == [("L1", 5, "R2", 1)]
    assert added.new_receipt_ids != ()
    assert not _has_replay(added)
    assert not _has_replay(ledger.advance_watermark(5000.0))


def test_new_valid_relation_addition_preserves_existing_match_without_replay():
    ledger = _ledger()
    ledger.ingest(side_event("right", 1, 1000.0), message_id="r1")
    ledger.ingest(side_event("left", 1, 1020.0), message_id="l1")
    first = ledger.advance_watermark(5000.0)
    assert not _has_replay(first)
    assert _pairs(first) == [("L1", 1, "R1", 1)]

    add_r2 = ledger.ingest(side_event("right", 2, 3000.0), message_id="r2", seq=1)
    assert _pairs(add_r2) == [("L1", 1, "R1", 1)]
    assert not _has_replay(add_r2)

    add_l2 = ledger.ingest(side_event("left", 2, 3020.0), message_id="l2", seq=2)
    assert _pairs(add_l2) == [("L1", 1, "R1", 1), ("L2", 1, "R2", 1)]
    assert add_l2.new_receipts
    assert not _has_replay(add_l2)


def test_version_only_change_keeps_settled_members_and_does_not_replay():
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)
    before_version = ledger.snapshot().pairing.pairing_version
    before_matches = _pairs(revised)

    # New right event is not mature yet at watermark 5000. This first computes
    # the same finalized member set under a changed all-event draft; after the
    # next watermark only the finalized version/receipts change, not membership.
    new_event = ledger.ingest(side_event("right", 3, 6000.0), message_id="r3", seq=11)
    assert _pairs(new_event) == before_matches
    assert not _has_replay(new_event)

    mature = ledger.advance_watermark(7700.0)
    assert _pairs(mature) == before_matches
    assert mature.new_receipts
    assert mature.pairing.pairing_version != before_version
    assert not _has_replay(mature)


def test_reset_stream_same_membership_replans_silently_without_duplicate_receipts():
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)

    reset = ledger.reset_stream("left_link_lost", stream_ids=["left-arm"])
    assert reset.new_receipts == ()
    assert ledger.snapshot().finalized_pairing is None
    assert ledger.snapshot().watermark_ms is None

    again = ledger.advance_watermark(5000.0)
    assert _pairs(again) == [("L1", 2, "R2", 1)]
    assert again.new_receipts == ()  # emitted ids retained across reset
    assert not _has_replay(again)


def test_reset_stream_changed_membership_after_resettlement_emits_required_alert():
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)
    ledger.reset_stream("left_link_lost", stream_ids=["left-arm"])

    changed = ledger.ingest(
        _revision_event(start=1020.0, revision=3),
        message_id="l1-rev3-after-reset",
        seq=11,
    )
    assert _pairs(changed) == [("L1", 3, "R1", 1)]
    # No finalized watermark while reset: alert is determined when resettled.
    assert ledger.snapshot().finalized_pairing is None
    resettled = ledger.advance_watermark(5000.0)
    assert _pairs(resettled) == [("L1", 3, "R1", 1)]
    assert _has_replay(resettled)


@pytest.mark.parametrize("scope", ["set", "session"])
def test_set_or_session_switch_clears_previous_settled_alert_baseline(scope):
    ledger, _initial, revised = _settled_revision_case()
    assert _has_replay(revised)
    if scope == "set":
        switched = ledger.start_set("set-a15-new")
        context = {"session_id": SESSION_ID, "set_id": "set-a15-new"}
    else:
        switched = ledger.start_session("sess-a15-new", "set-a15-new")
        context = {"session_id": "sess-a15-new", "set_id": "set-a15-new"}
    assert switched.events == ()
    assert switched.finalized_receipts == ()

    ledger.ingest(side_event("right", 1, 1000.0, **context), message_id="new-r1")
    ledger.ingest(side_event("left", 1, 1020.0, **context), message_id="new-l1")
    first_new = ledger.advance_watermark(5000.0)
    assert _pairs(first_new) == [("L1", 1, "R1", 1)]
    assert first_new.new_receipts
    assert not _has_replay(first_new)
