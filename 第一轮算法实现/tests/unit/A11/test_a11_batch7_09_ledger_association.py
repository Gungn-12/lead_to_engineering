"""A11 batch7.09: ledger next-rep association, split replacement and session."""

from __future__ import annotations

import pytest

import test_a11_batch7_07_next_rep as next_case
from a11_helpers import hold_signals, top_hold_evidence
from smartmuscle.core import validate_record
from smartmuscle.phase import PhaseInputError, PhaseLedger, resolve_phases, turn_candidates


def _current_formal_record():
    rep, _ = next_case._current_case()
    helpers, ledger = next_case._next_ledger(rep)
    ledger.ingest_candidates(main=[helpers.main_candidate("r", 0, 4000)])
    current = ledger.active_reps().events[0].to_record()
    assert validate_record(current).valid and "session_id" not in current
    candidates = turn_candidates(
        current,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    return rep, current, candidates


def _session_event(rep, session):
    helpers, ledger = next_case._next_ledger({**rep, "session_id": session})
    ledger.ingest_candidates(main=[helpers.main_candidate("x", 4500, 7500)])
    event = ledger.active_reps().events[0]
    assert event.session_id == session and validate_record(event.to_record()).valid
    return event


def _rest(ledger, rep):
    return next_case._rest_record(ledger.active_phases()[0].to_a01_records(rep))


def test_late_insert_reassociates_earlier_next_and_increments_only_once():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    a09.ingest_candidates(main=[helpers.main_candidate("x", 8000, 11000)])
    x_record = a09.active_reps().events[0].to_record()
    a09.ingest_candidates(main=[helpers.main_candidate("y", 4500, 7500)])
    active = list(a09.active_reps().events)
    assert [event.id for event in active] == ["rep-y", "rep-x"]
    y_record = min(active, key=lambda event: event.start_ms).to_record()
    assert x_record["id"] == "rep-x" and y_record["id"] == "rep-y"
    assert y_record["revision"] == x_record["revision"] == 1
    assert validate_record(y_record).valid

    ledger = PhaseLedger()
    first = ledger.observe(
        rep, candidates, next_rep=x_record, message_id="m0", observed_at_ms=11500.0
    )
    assert first.changed and first.accepted and first.revision == 1
    assert first.resolution.next_rep_ref["rep_id"] == "rep-x"
    distinct = next_case._rest_record(first.resolution.to_a01_records(rep))
    assert distinct["end_ms"] == 8000.0 and distinct["before_rep_id"] == "rep-x"

    inserted = ledger.observe(
        rep, candidates, next_rep=y_record, message_id="m1", observed_at_ms=11600.0
    )
    assert inserted.changed and inserted.accepted and inserted.reason is None
    assert inserted.revision == 2
    assert inserted.resolution.supersedes_revision == 1
    assert inserted.resolution.next_rep_ref["rep_id"] == "rep-y"
    assert inserted.resolution.next_rep_ref["revision"] == 1
    assert inserted.resolution.next_rep_ref["available_at_ms"] == 7600.0
    assert inserted.resolution.next_rep_ref["session_id"] == rep["session_id"]
    assert inserted.resolution.available_at_ms == 7600.0
    assert [item.revision for item in ledger.revision_history(rep["id"])] == [1, 2]
    assert ledger.watermark_ms == 11600.0
    rest = next_case._rest_record(inserted.resolution.to_a01_records(rep))
    assert rest["revision"] == 2
    assert rest["end_ms"] == 4500.0 and rest["before_rep_id"] == "rep-y"
    assert rest["available_at_ms"] == 7600.0
    assert rest["source_ids"] == ["sensor-1", "arm-ring"]
    assert validate_record(rest).valid
    direct = resolve_phases(rep, candidates, next_rep=y_record)
    assert direct.next_rep_ref["rep_id"] == "rep-y"
    assert direct.rest_interval.end_ms == rest["end_ms"] == 4500.0
    assert direct.rest_interval.start_ms == rest["start_ms"]
    by_identity = {
        (entry["next_rep_id"], entry["revision"])
        for entry in ledger.snapshot()["next_rep_revisions"]
    }
    assert by_identity == {("rep-x", 1), ("rep-y", 1)}

    duplicate = ledger.observe(
        rep, candidates, next_rep=y_record, message_id="m2", observed_at_ms=11650.0
    )
    assert duplicate.changed is False and duplicate.reason == "duplicate_content"
    assert duplicate.revision == 2
    assert [item.revision for item in ledger.revision_history(rep["id"])] == [1, 2]
    assert ledger.watermark_ms == 11600.0
    baseline = ledger.snapshot()
    old_association = ledger.observe(
        rep, candidates, next_rep=x_record, message_id="m3", observed_at_ms=11700.0
    )
    assert old_association.changed is False and old_association.accepted is False
    assert old_association.reason == "next_association_conflict"
    assert ledger.snapshot() == baseline
    assert ledger.watermark_ms == 11600.0
    # Replaying the original message id is still an idempotent no-op and
    # reports the currently active resolution rather than resurrecting x.
    old_message = ledger.observe(
        rep, candidates, next_rep=x_record, message_id="m0", observed_at_ms=0.0
    )
    assert old_message.changed is False and old_message.reason == "duplicate_message"
    assert old_message.revision == 2
    assert old_message.resolution is inserted.resolution
    assert ledger.snapshot() == baseline


def test_other_next_id_cannot_be_accepted_without_earlier_or_replacement_relation():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    a09.ingest_candidates(main=[helpers.main_candidate("x", 8000, 11000)])
    x_record = a09.active_reps().events[0].to_record()
    unrelated_helpers, unrelated_ledger = next_case._next_ledger(rep)
    unrelated_ledger.ingest_candidates(
        main=[unrelated_helpers.main_candidate("z", 9000, 11000)]
    )
    z_record = unrelated_ledger.active_reps().events[0].to_record()
    assert z_record["id"] == "rep-z" and validate_record(z_record).valid
    assert not z_record.get("supersedes")

    ledger = PhaseLedger()
    first = ledger.observe(
        rep, candidates, next_rep=x_record, message_id="m0", observed_at_ms=11500.0
    )
    baseline = ledger.snapshot()
    unrelated = ledger.observe(
        rep, candidates, next_rep=z_record, message_id="m1", observed_at_ms=12000.0
    )
    assert unrelated.changed is False and unrelated.accepted is False
    assert unrelated.reason == "next_association_conflict"
    assert unrelated.revision == first.revision == 1
    assert ledger.snapshot() == baseline
    assert ledger.watermark_ms == 11500.0


def test_split_child_superseding_parent_is_accepted_and_parent_replay_cannot_revive():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    a09.ingest_candidates(main=[helpers.main_candidate("x", 4500, 7500)])
    parent = a09.active_reps().events[0].to_record()
    a09.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7500, revision=2)],
        flex=helpers.flex_for_gap(5100, 5300, start=4500, end=7500),
        evidence=[
            helpers.flex_evidence("bottom_release", interval=(5100.0, 5300.0)),
            helpers.direction_evidence(True, interval=(5100.0, 5300.0)),
        ],
    )
    active = list(a09.active_reps().events)
    assert [event.id for event in active] == ["rep-x-s1", "rep-x-s2"]
    child = min(active, key=lambda event: event.start_ms)
    sibling = next(event for event in active if event.id != child.id)
    child_record = child.to_record()
    assert child.id == "rep-x-s1" and child_record["supersedes"] == ["rep-x"]
    assert child_record["revision"] == 1 and child_record["status"] == "confirmed"
    assert a09.history_events("rep-x")[-1].status == "superseded"
    assert validate_record(child_record).valid

    ledger = PhaseLedger()
    first = ledger.observe(
        rep, candidates, next_rep=parent, message_id="m0", observed_at_ms=8000.0
    )
    assert first.changed and first.revision == 1
    assert first.resolution.next_rep_ref["rep_id"] == "rep-x"
    split = ledger.observe(
        rep, candidates, next_rep=child_record, message_id="m1", observed_at_ms=8100.0
    )
    assert split.changed and split.accepted and split.reason is None
    assert split.revision == 2 and split.resolution.supersedes_revision == 1
    assert split.resolution.next_rep_ref["rep_id"] == "rep-x-s1"
    assert split.resolution.next_rep_ref["revision"] == 1
    assert split.resolution.next_rep_ref["supersedes"] == ["rep-x"]
    assert split.resolution.next_rep_ref["available_at_ms"] == 7600.0
    assert [item.revision for item in ledger.revision_history(rep["id"])] == [1, 2]
    assert ledger.watermark_ms == 8100.0
    rest = next_case._rest_record(split.resolution.to_a01_records(rep))
    assert rest["revision"] == 2
    assert rest["end_ms"] == 4500.0 and rest["before_rep_id"] == "rep-x-s1"
    assert rest["available_at_ms"] == 7600.0
    assert rest["source_ids"] == ["sensor-1", "arm-ring"]
    assert validate_record(rest).valid
    direct = resolve_phases(rep, candidates, next_rep=child_record)
    assert direct.next_rep_ref["rep_id"] == "rep-x-s1"
    assert direct.rest_interval.end_ms == rest["end_ms"] == 4500.0

    baseline = ledger.snapshot()
    parent_message = ledger.observe(
        rep, candidates, next_rep=parent, message_id="m0", observed_at_ms=0.0
    )
    assert parent_message.changed is False and parent_message.reason == "duplicate_message"
    assert parent_message.revision == 2 and parent_message.resolution is split.resolution
    assert ledger.snapshot() == baseline and ledger.watermark_ms == 8100.0

    # Old parent as a brand-new message must not replace the active child.
    old_parent = ledger.observe(
        rep, candidates, next_rep=parent, message_id="parent-new", observed_at_ms=8200.0
    )
    assert old_parent.changed is False and old_parent.accepted is False
    assert old_parent.reason == "next_rep_superseded"
    assert ledger.snapshot() == baseline

    # The A09 history snapshot is already superseded: validation rejects it.
    superseded_parent = a09.history_events("rep-x")[-1].to_record()
    with pytest.raises(PhaseInputError) as caught:
        ledger.observe(
            rep,
            candidates,
            next_rep=superseded_parent,
            message_id="parent-superseded",
            observed_at_ms=8200.0,
        )
    assert caught.value.code == "next_rep_replaced"
    assert ledger.snapshot() == baseline

    # The second child supersedes the old parent, not the current first child.
    sibling_record = sibling.to_record()
    assert sibling_record["supersedes"] == ["rep-x"]
    sibling_rejected = ledger.observe(
        rep, candidates, next_rep=sibling_record, message_id="sibling", observed_at_ms=8200.0
    )
    assert sibling_rejected.changed is False and sibling_rejected.accepted is False
    assert sibling_rejected.reason == "next_association_conflict"
    assert ledger.snapshot() == baseline


def test_late_insert_after_same_id_revision_does_not_compare_revision_numbers_across_ids():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    a09.ingest_candidates(main=[helpers.main_candidate("x", 8000, 11000)])
    x1 = a09.active_reps().events[0].to_record()
    a09.ingest_candidates(
        main=[helpers.main_candidate("x", 8000, 11500, revision=2)]
    )
    x2 = a09.active_reps().events[0].to_record()
    assert x2["id"] == "rep-x" and x2["revision"] == 2
    a09.ingest_candidates(main=[helpers.main_candidate("y", 4500, 7500)])
    y = min(a09.active_reps().events, key=lambda event: event.start_ms).to_record()
    assert y["id"] == "rep-y" and y["revision"] == 1

    ledger = PhaseLedger()
    first = ledger.observe(
        rep, candidates, next_rep=x1, message_id="m0", observed_at_ms=11100.0
    )
    second = ledger.observe(
        rep, candidates, next_rep=x2, message_id="m1", observed_at_ms=11600.0
    )
    assert first.changed and second.changed
    assert second.revision == 2 and second.resolution.next_rep_ref["revision"] == 2
    # y is revision 1 while the previous associated next was revision 2: these
    # are different identities and must not be compared as revision regressions.
    inserted = ledger.observe(
        rep, candidates, next_rep=y, message_id="m2", observed_at_ms=11700.0
    )
    assert inserted.changed and inserted.accepted and inserted.reason is None
    assert inserted.revision == 3 and inserted.resolution.supersedes_revision == 2
    assert inserted.resolution.next_rep_ref["rep_id"] == "rep-y"
    assert inserted.resolution.next_rep_ref["revision"] == 1
    assert [item.revision for item in ledger.revision_history(rep["id"])] == [1, 2, 3]
    by_identity = {
        (entry["next_rep_id"], entry["revision"])
        for entry in ledger.snapshot()["next_rep_revisions"]
    }
    assert by_identity == {("rep-x", 2), ("rep-y", 1)}
    assert ledger.snapshot()["next_source_revisions"] == [
        {"session_id": rep["session_id"], "rep_id": rep["id"], "revision": 2}
    ]


def test_known_ledger_session_rejects_other_session_before_mutating_state():
    rep, current, candidates = _current_formal_record()
    same_event = _session_event(rep, "session-1")
    other_event = _session_event(rep, "other-session")
    ledger = PhaseLedger("session-1")
    before = ledger.snapshot()
    with pytest.raises(PhaseInputError) as caught:
        ledger.observe(
            current,
            candidates,
            next_rep=other_event,
            message_id="0",
            observed_at_ms=8000.0,
        )
    assert caught.value.code == "next_rep_session_mismatch"
    assert ledger.snapshot() == before
    assert ledger.session_id == "session-1"
    assert ledger.watermark_ms is None and ledger.active_phases() == ()
    # The rejected id was not stored: the same id with the right session works.
    retry = ledger.observe(
        current,
        candidates,
        next_rep=same_event,
        message_id="0",
        observed_at_ms=8000.0,
    )
    assert retry.changed and retry.accepted and retry.revision == 1
    assert retry.resolution.session_id == "session-1"
    assert retry.resolution.next_rep_ref["session_id"] == "session-1"


@pytest.mark.parametrize("order", ["event_record", "record_event"])
def test_same_session_event_and_record_are_duplicate_content_both_ways(order):
    rep, current, candidates = _current_formal_record()
    event = _session_event(rep, "session-1")
    record = event.to_record()
    pair = (event, record) if order == "event_record" else (record, event)
    ledger = PhaseLedger("session-1")
    first = ledger.observe(
        current,
        candidates,
        next_rep=pair[0],
        message_id="first",
        observed_at_ms=8000.0,
    )
    assert first.changed and first.accepted and first.revision == 1
    assert first.resolution.session_id == "session-1"
    assert first.resolution.next_rep_ref["session_id"] == "session-1"
    assert ledger.watermark_ms == 8000.0
    baseline = ledger.snapshot()
    rest = next_case._rest_record(first.resolution.to_a01_records(current))
    assert rest is not None and validate_record(rest).valid

    second = ledger.observe(
        current,
        candidates,
        next_rep=pair[1],
        message_id="second",
        observed_at_ms=8100.0,
    )
    assert second.changed is False and second.accepted is False
    assert second.reason == "duplicate_content"
    assert second.revision == 1 and second.resolution is first.resolution
    assert ledger.watermark_ms == 8000.0
    assert ledger.snapshot() == baseline
    rest_again = _rest(ledger, current)
    assert validate_record(rest_again).valid

    # Serializer also carries the ledger's effective session; a wrong-session
    # event object cannot bypass the stored validated context.
    same_serialization = first.resolution.to_a01_records(current, next_rep=pair[1])
    assert all(validate_record(row).valid for row in same_serialization)
    other_event = _session_event(rep, "other-session")
    with pytest.raises(PhaseInputError) as caught:
        first.resolution.to_a01_records(current, next_rep=other_event)
    assert caught.value.code == "next_rep_session_mismatch"


def test_candidate_session_is_used_when_current_record_has_no_session():
    rep, current, _ = _current_formal_record()
    session_event = _session_event(rep, "session-1")
    other_event = _session_event(rep, "other-session")
    current_with_session = {**current, "session_id": "session-1"}
    candidates = turn_candidates(
        current_with_session,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    assert candidates.session_id == "session-1"
    direct = resolve_phases(current, candidates, next_rep=session_event)
    assert direct.next_rep_ref["session_id"] == "session-1"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(current, candidates, next_rep=other_event)
    assert caught.value.code == "next_rep_session_mismatch"
