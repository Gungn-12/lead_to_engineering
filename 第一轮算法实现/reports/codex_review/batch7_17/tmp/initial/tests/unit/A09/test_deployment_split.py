"""A09-02: three deployment decisions on the same FLEX gap + repeated messages."""

from __future__ import annotations

from smartmuscle.repetitions import RepetitionLedger
from a09_helpers import (
    direction_evidence,
    flex_evidence,
    flex_for_gap,
    flex_segments,
    main_candidate,
)


def _ledger() -> RepetitionLedger:
    return RepetitionLedger(session_id="sess-dep", set_id="set-dep")


def test_top_hold_same_gap_is_not_split_and_hands_off_to_a11():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[flex_evidence("top_hold", interval=(600, 800))],
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert len(result.events) == 1
    event = result.events[0]
    assert event.id == "rep-m"
    assert event.countable is True and event.count_class == "completed_roundtrip"
    assert event.split_decision == "top_hold_route_a11"
    assert event.handoff == "A11"
    assert "top_hold_route_a11" in event.flags
    assert result.new_replacements == ()
    assert len(result.handoffs) == 1
    handoff = result.handoffs[0]
    assert handoff.target == "A11"
    assert handoff.event_id == "rep-m"
    assert (handoff.start_ms, handoff.end_ms) == (600.0, 800.0)
    assert handoff.reason == "top_hold_route_a11"
    assert handoff.evidence_ids


def test_bottom_release_plus_roundtrip_same_gap_splits_atomically():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(True, interval=(600, 800)),
        ],
    )
    assert result.counts.completed_roundtrip == 2
    assert result.counts.event_units == 2
    assert [(e.start_ms, e.end_ms) for e in result.events] == [(0.0, 600.0), (800.0, 3000.0)]
    assert [e.id for e in result.events] == ["rep-m-s1", "rep-m-s2"]
    assert all(e.countable and e.split_branch == "deployment" for e in result.events)
    assert all(e.supersedes == ("rep-m",) for e in result.events)
    assert all(e.rest_intervals == ((600.0, 800.0),) for e in result.events)

    parent_history = ledger.history_events("rep-m")
    assert [e.status for e in parent_history] == ["superseded"]
    parent = parent_history[-1]
    assert parent.countable is False
    assert parent.replaced_by == ("rep-m-s1", "rep-m-s2")
    assert parent.split_branch == "deployment"

    assert len(result.new_replacements) == 1
    replacement = result.new_replacements[0]
    assert replacement.parent_id == "rep-m"
    assert replacement.parent_revision == parent.revision
    assert replacement.previous_parent_revision is None
    assert replacement.child_ids == ("rep-m-s1", "rep-m-s2")
    assert replacement.rest_intervals == ((600.0, 800.0),)
    assert replacement.branch == "deployment"
    assert replacement.reason == "deployment_bottom_release_roundtrip_split"
    assert replacement.earliest_affected_ms == 0.0
    assert set(replacement.affected_ids) == {"rep-m", "rep-m-s1", "rep-m-s2"}

    (notice,) = result.new_notices
    assert notice.set_revision == 0
    assert notice.earliest_affected_ms == 0.0
    assert set(notice.affected_ids) == {"rep-m", "rep-m-s1", "rep-m-s2"}
    assert {item["rep_id"] for item in notice.creates} == {"rep-m-s1", "rep-m-s2"}


def test_flex_uncalibrated_same_gap_refuses_split_and_keeps_single_event():
    ledger = _ledger()
    evidence = flex_evidence(
        "unavailable",
        interval=(600, 800),
        split_allowed=False,
        status="unavailable",
        directional=False,
        calibration_version=None,
        reason="flex_polarity_conflict",
    )
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[evidence],
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.pending == 0
    (event,) = result.events
    assert event.countable is True
    assert event.split_decision == "no_split_uncalibrated"
    assert "split_refused_uncalibrated" in event.flags
    assert result.handoffs == ()
    assert result.new_replacements == ()


def test_repeated_replacement_messages_never_accumulate_count():
    ledger = _ledger()
    main = [main_candidate("m", 0, 3000)]
    flex = flex_for_gap(600, 800)
    evidence = [
        flex_evidence("bottom_release", interval=(600, 800)),
        direction_evidence(True, interval=(600, 800)),
    ]
    first = ledger.ingest_candidates(main=main, flex=flex, evidence=evidence)
    assert first.counts.completed_roundtrip == 2
    assert len(first.recompute_notices) == 1
    assert len(first.replacement_records) == 1

    for _ in range(3):
        again = ledger.ingest_candidates(main=main, flex=flex, evidence=evidence)
        assert again.changed is False
        assert again.counts.completed_roundtrip == 2
        assert again.new_events == ()
        assert again.new_notices == ()
        assert len(again.recompute_notices) == 1
        assert len(again.replacement_records) == 1
        assert len(again.events) == 2

    # replaying just the evidence as well is idempotent
    again = ledger.ingest_candidates(evidence=evidence)
    assert again.changed is False and again.counts.completed_roundtrip == 2


def test_exactly_500ms_gap_is_split_in_deployment_with_valid_evidence():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 1800)],
        flex=flex_segments([(0, 500), (1300, 1800)]),
        evidence=[
            flex_evidence("bottom_release", interval=(500, 1300)),
            direction_evidence(True, interval=(500, 1300)),
        ],
    )
    assert [(e.start_ms, e.end_ms) for e in result.events] == [(0.0, 500.0), (1300.0, 1800.0)]


def test_499ms_gap_does_not_split_even_with_valid_evidence():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 1800)],
        flex=flex_segments([(0, 499), (1300, 1800)]),
        evidence=[
            flex_evidence("bottom_release", interval=(499, 1300)),
            direction_evidence(True, interval=(499, 1300)),
        ],
    )
    assert len(result.events) == 1
    assert result.counts.completed_roundtrip == 1
    assert result.counts.pending == 0
    assert result.events[0].split_decision is None


def test_pending_release_and_missing_direction_stay_pending_with_freeze_flags():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
        ],
    )
    assert result.counts.pending == 1
    assert result.counts.completed_roundtrip == 0
    (event,) = result.events
    assert event.status == "provisional" and event.countable is False
    assert event.reason == "direction_evidence_missing"
    assert {"t2_freeze_single_rep_prompt", "t2_freeze_reference_update"} <= set(event.flags)
    # no prompt/reference work may be scheduled for this frozen event
    assert result.counts.event_units == 0

    ledger2 = _ledger()
    pending = ledger2.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[flex_evidence("pending_release", interval=(600, 800))],
    )
    assert pending.counts.pending == 1
    assert pending.events[0].reason == "pending_release_wait_reload"


def test_conflicting_evidence_is_pending_not_a_guess():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            flex_evidence("top_hold", interval=(600, 800)),
        ],
    )
    assert result.counts.pending == 1
    assert result.counts.completed_roundtrip == 0
    (event,) = result.events
    assert event.reason == "evidence_conflict"
    assert "t2_freeze_single_rep_prompt" in event.flags


def test_conflicting_direction_roundtrip_evidence_is_pending():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(True, interval=(600, 800), evidence_id="rt-true"),
            direction_evidence(False, interval=(600, 800), evidence_id="rt-false"),
        ],
    )
    assert result.counts.pending == 1
    assert result.events[0].reason == "evidence_conflict"


def test_false_direction_trust_is_pending_not_counted():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(False, interval=(600, 800)),
        ],
    )
    assert result.counts.pending == 1
    assert result.events[0].reason == "direction_roundtrip_not_trusted"


def test_gap_without_any_evidence_is_pending_in_deployment():
    ledger = _ledger()
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800)
    )
    assert result.counts.pending == 1
    (event,) = result.events
    assert event.status == "provisional"
    assert event.reason == "release_evidence_missing"
    assert event.countable is False


def test_evidence_interval_tolerance_is_configurable_and_not_wild():
    from dataclasses import replace

    from smartmuscle.repetitions import RepetitionConfig

    config = replace(RepetitionConfig(), evidence_interval_tolerance_ms=50.0)
    ledger = RepetitionLedger(session_id="s", set_id="t", config=config)
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(610, 790)),
            direction_evidence(True, interval=(610, 790)),
        ],
    )
    assert result.counts.completed_roundtrip == 2
    # an evidence interval far away does not match this gap
    ledger2 = RepetitionLedger(session_id="s", set_id="t", config=config)
    result2 = ledger2.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(700, 900)),
            direction_evidence(True, interval=(700, 900)),
        ],
    )
    assert result2.counts.pending == 1
    assert result2.events[0].reason == "release_evidence_missing"
