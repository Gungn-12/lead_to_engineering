"""A11 batch7.10: superseded-parent replay and rejected session switches."""

from __future__ import annotations

import pytest

import test_a11_batch7_07_next_rep as next_case
from a11_helpers import base_rep, elbow_trajectory, hold_signals, top_hold_evidence
from smartmuscle.core import validate_record
from smartmuscle.phase import PhaseInputError, PhaseLedger, resolve_phases, turn_candidates


def _rest_record(records):
    return next_case._rest_record(records)


def _split_case(original_start: float):
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    a09.ingest_candidates(main=[helpers.main_candidate("x", original_start, 7500)])
    old_parent = a09.active_reps().events[0].to_record()
    a09.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7500, revision=2)],
        flex=helpers.flex_for_gap(5100, 5300, start=4500, end=7500),
        evidence=[
            helpers.flex_evidence("bottom_release", interval=(5100.0, 5300.0)),
            helpers.direction_evidence(True, interval=(5100.0, 5300.0)),
        ],
    )
    children = list(a09.active_reps().events)
    child = next(event for event in children if event.id == "rep-x-s1")
    assert [event.id for event in children] == ["rep-x-s1", "rep-x-s2"]
    assert a09.history_events("rep-x")[-1].status == "superseded"
    assert validate_record(old_parent).valid and validate_record(child.to_record()).valid
    assert child.to_record()["supersedes"] == ["rep-x"]
    return rep, candidates, old_parent, child.to_record()


@pytest.mark.parametrize("original_start", [4500.0, 4200.0])
def test_superseded_parent_replay_is_rejected_for_same_or_earlier_start(original_start):
    rep, candidates, old_parent, child = _split_case(original_start)
    ledger = PhaseLedger()
    first = ledger.observe(
        rep, candidates, next_rep=old_parent, message_id="old-1", observed_at_ms=8000.0
    )
    assert first.changed and first.accepted and first.revision == 1
    assert first.active[0].next_rep_ref["rep_id"] == "rep-x"
    first_rest = _rest_record(first.active[0].to_a01_records(rep))
    assert first_rest["end_ms"] == original_start and first_rest["before_rep_id"] == "rep-x"
    split = ledger.observe(
        rep, candidates, next_rep=child, message_id="split", observed_at_ms=8100.0
    )
    assert split.changed and split.accepted and split.revision == 2
    assert split.resolution.supersedes_revision == 1
    assert split.active[0].next_rep_ref["rep_id"] == "rep-x-s1"
    baseline = ledger.snapshot()
    history = [item.revision for item in ledger.revision_history(rep["id"])]

    replay = ledger.observe(
        rep, candidates, next_rep=old_parent, message_id="old-replay", observed_at_ms=8200.0
    )
    assert replay.changed is False and replay.accepted is False
    assert replay.reason == "next_rep_superseded"
    assert ledger.snapshot() == baseline
    assert ledger.watermark_ms == 8100.0
    assert [item.revision for item in ledger.revision_history(rep["id"])] == history == [1, 2]
    active = replay.active[0]
    assert active.revision == 2
    assert active.next_rep_ref["rep_id"] == "rep-x-s1"
    rest = _rest_record(active.to_a01_records(rep))
    assert rest["before_rep_id"] == "rep-x-s1"
    assert rest["end_ms"] == 4500.0
    assert rest["available_at_ms"] == 7600.0
    assert validate_record(rest).valid
    assert any(
        row["session_id"] == rep["session_id"]
        and row["rep_id"] == rep["id"]
        and row["next_rep_id"] == "rep-x"
        for row in ledger.snapshot()["superseded_next_ids"]
    )
    # Direct resolution remains stateless and still uses its explicit next input.
    direct = resolve_phases(rep, candidates, next_rep=child)
    assert direct.next_rep_ref["rep_id"] == "rep-x-s1"
    assert direct.rest_interval.end_ms == 4500.0


def test_superseded_parent_stays_blocked_after_later_update_and_reset():
    rep, candidates, old_parent, child = _split_case(4200.0)
    ledger = PhaseLedger()
    ledger.observe(
        rep, candidates, next_rep=old_parent, message_id="old-1", observed_at_ms=8000.0
    )
    split = ledger.observe(
        rep, candidates, next_rep=child, message_id="split", observed_at_ms=8100.0
    )
    assert split.accepted and split.revision == 2
    later = ledger.observe(
        rep,
        candidates,
        predicted_class="curl",
        vision=elbow_trajectory(turn_ms=800.0, end_ms=3000.0),
        next_rep=child,
        message_id="later-current",
        observed_at_ms=8200.0,
    )
    assert later.changed and later.accepted and later.revision == 3
    baseline = ledger.snapshot()
    old_after_change = ledger.observe(
        rep, candidates, next_rep=old_parent, message_id="old-after-change", observed_at_ms=8300.0
    )
    assert old_after_change.accepted is False
    assert old_after_change.reason == "next_rep_superseded"
    assert ledger.snapshot() == baseline

    reset = ledger.reset_stream("test_gap", observed_at_ms=9000.0)
    assert reset.changed and reset.accepted and reset.active == ()
    assert ledger.watermark_ms is None and ledger.epoch == 1
    after_reset = ledger.snapshot()
    old_after_reset = ledger.observe(
        rep, candidates, next_rep=old_parent, message_id="old-after-reset", observed_at_ms=9000.0
    )
    assert old_after_reset.accepted is False
    assert old_after_reset.reason == "next_rep_superseded"
    assert ledger.snapshot() == after_reset
    assert ledger.watermark_ms is None and ledger.active_phases() == ()


def test_superseded_relationship_does_not_leak_across_current_actions_or_sessions():
    rep, candidates, old_parent, child = _split_case(4200.0)
    ledger = PhaseLedger()
    ledger.observe(
        rep, candidates, next_rep=old_parent, message_id="old-1", observed_at_ms=8000.0
    )
    split = ledger.observe(
        rep, candidates, next_rep=child, message_id="split", observed_at_ms=8100.0
    )
    assert split.accepted and split.revision == 2

    # Same session, a different current action must not inherit the retired set.
    other_rep = base_rep(rep_id="rep-2", end_ms=4000)
    other_candidates = turn_candidates(
        other_rep,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    other_action = ledger.observe(
        other_rep,
        other_candidates,
        next_rep=old_parent,
        message_id="other-action",
        observed_at_ms=8200.0,
    )
    assert other_action.accepted and other_action.changed
    assert other_action.revision == 1
    assert other_action.resolution.next_rep_ref["rep_id"] == "rep-x"
    assert {item.rep_id for item in other_action.active} == {"rep-1", "rep-2"}

    # A different session with its own same-id rep-x v1 is independent.
    session_rep = {**rep, "session_id": "session-2"}
    session_candidates = turn_candidates(
        session_rep,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    helpers, a09 = next_case._next_ledger(session_rep)
    a09.ingest_candidates(main=[helpers.main_candidate("x", 4200, 7500)])
    session_next = a09.active_reps().events[0].to_record()
    assert session_next["id"] == "rep-x" and validate_record(session_next).valid
    switched = ledger.observe(
        session_rep,
        session_candidates,
        next_rep=session_next,
        message_id="session-2",
        observed_at_ms=8300.0,
    )
    assert switched.changed and switched.accepted and switched.session_switched
    assert ledger.session_id == "session-2" and ledger.epoch == 1
    assert [item.session_id for item in ledger.active_phases()] == ["session-2"]
    assert switched.resolution.next_rep_ref["rep_id"] == "rep-x"


def _session_case(name: str):
    rep, _ = next_case._current_case()
    rep = dict(rep, session_id=name)
    helpers, a09 = next_case._next_ledger(rep)
    a09.ingest_candidates(
        main=[helpers.main_candidate("r", 0, 4000), helpers.main_candidate("x", 4500, 7500)]
    )
    active = list(a09.active_reps().events)
    current = next(event for event in active if event.start_ms == 0)
    next_rep = next(event for event in active if event.start_ms == 4500)
    assert current.session_id == next_rep.session_id == name
    assert all(validate_record(event.to_record()).valid for event in (current, next_rep))
    candidates = turn_candidates(
        current,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    return current, candidates, next_rep


def _two_sessions():
    ledger = PhaseLedger()
    a = _session_case("A")
    b = _session_case("B")
    first = ledger.observe(a[0], a[1], next_rep=a[2], message_id="m1", observed_at_ms=8000.0)
    second = ledger.observe(b[0], b[1], next_rep=b[2], message_id="m2", observed_at_ms=8000.0)
    assert first.accepted and first.session_switched is False
    assert second.accepted and second.session_switched is True
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8000.0
    return ledger, a, b


def test_replaying_old_session_message_does_not_switch_or_mutate_current_session():
    ledger, a, b = _two_sessions()
    baseline = ledger.snapshot()
    index_before = dict(ledger._message_index)
    replay = ledger.observe(a[0], a[1], next_rep=a[2], message_id="m1", observed_at_ms=8000.0)
    assert replay.changed is False and replay.accepted is False
    assert replay.reason == "duplicate_message"
    assert replay.session_switched is False
    assert replay.session_id == ledger.session_id == "B"
    assert replay.epoch == ledger.epoch == 1
    assert replay.watermark_ms == ledger.watermark_ms == 8000.0
    assert replay.active == ledger.active_phases()
    assert [item.session_id for item in replay.active] == ["B"]
    assert ledger.snapshot() == baseline
    assert ledger._message_index == index_before
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8000.0
    assert [item.session_id for item in ledger.active_phases()] == ["B"]


def test_old_session_conflicts_and_same_content_replays_are_state_neutral_and_valid_switch_survives():
    ledger, a, b = _two_sessions()
    baseline = ledger.snapshot()
    index_before = dict(ledger._message_index)

    conflict = ledger.observe(
        a[0],
        a[1],
        predicted_class="curl",
        next_rep=a[2],
        message_id="m1",
        observed_at_ms=8100.0,
    )
    assert conflict.changed is False and conflict.accepted is False
    assert conflict.reason == "duplicate_message_conflict"
    assert ledger.snapshot() == baseline
    assert conflict.session_switched is False
    assert conflict.session_id == ledger.session_id == "B"
    assert conflict.epoch == ledger.epoch == 1
    assert conflict.watermark_ms == ledger.watermark_ms == 8000.0
    assert conflict.active == ledger.active_phases()
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8000.0

    same_content = ledger.observe(
        a[0], a[1], next_rep=a[2], message_id="m1-again", observed_at_ms=8200.0
    )
    assert same_content.changed is False and same_content.accepted is False
    assert same_content.reason == "duplicate_content"
    assert ledger.snapshot() == baseline
    assert same_content.session_switched is False
    assert same_content.session_id == ledger.session_id == "B"
    assert same_content.epoch == ledger.epoch == 1
    assert same_content.watermark_ms == ledger.watermark_ms == 8000.0
    assert same_content.active == ledger.active_phases()
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8000.0
    assert ("A", "m1-again") not in ledger._message_index
    assert ledger._message_index == index_before

    invalid = next_case._retracted_next(next_case._current_case()[0])[1]
    with pytest.raises(PhaseInputError) as caught:
        ledger.observe(
            a[0],
            a[1],
            next_rep=invalid,
            message_id="old-invalid-next",
            observed_at_ms=8300.0,
        )
    assert caught.value.code == "next_rep_inactive"
    assert ledger.snapshot() == baseline
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8000.0

    # A genuinely new message/evidence is still allowed to switch back to A.
    returned = ledger.observe(
        a[0],
        a[1],
        predicted_class="curl",
        vision=elbow_trajectory(turn_ms=800.0, end_ms=3000.0),
        next_rep=a[2],
        message_id="m3",
        observed_at_ms=8400.0,
    )
    assert returned.changed and returned.accepted and returned.session_switched
    assert returned.reason == "session_switch"
    assert returned.session_id == ledger.session_id == "A"
    assert ledger.epoch == 2 and ledger.watermark_ms == 8400.0
    assert len(returned.active) == 1
    assert returned.active[0].session_id == "A"
    assert returned.revision == 2
    assert returned.active[0].supersedes_revision == 1
    assert {item.session_id for item in ledger.active_phases()} == {"A"}
