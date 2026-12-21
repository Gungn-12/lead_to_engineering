"""A09 revisions, pending/watermark resolution and stateful resets."""

from __future__ import annotations

import pytest

from smartmuscle.repetitions import (
    CandidateInputError,
    CandidateRevisionConflict,
    CandidateRevisionOrderError,
    RepetitionLedger,
    SessionMismatchError,
    WatermarkOrderError,
)
from a09_helpers import (
    direction_evidence,
    flex_evidence,
    flex_for_gap,
    main_candidate,
)


def _valid_evidence(interval=(600.0, 800.0)):
    return [
        flex_evidence("bottom_release", interval=interval),
        direction_evidence(True, interval=interval),
    ]


def test_evidence_late_confirms_pending_split_with_atomic_revision():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    first = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800)
    )
    assert first.counts.pending == 1 and first.counts.completed_roundtrip == 0
    assert first.events[0].revision == 1
    assert [n.set_revision for n in first.recompute_notices] == [0]

    second = ledger.ingest_candidates(evidence=_valid_evidence())
    assert second.changed is True
    assert second.counts.completed_roundtrip == 2 and second.counts.pending == 0
    assert [e.id for e in second.events] == ["rep-m-s1", "rep-m-s2"]
    assert [n.set_revision for n in second.recompute_notices] == [0, 1]
    notice = second.new_notices[0]
    assert notice.replaces == ("rep-m",)
    assert {item["rep_id"] for item in notice.creates} == {"rep-m-s1", "rep-m-s2"}
    assert notice.earliest_affected_ms == 0.0
    assert set(notice.affected_ids) == {"rep-m", "rep-m-s1", "rep-m-s2"}

    history = ledger.history_events("rep-m")
    assert [(e.revision, e.status) for e in history] == [(1, "provisional"), (2, "superseded")]
    assert history[-1].countable is False
    assert history[-1].replaced_by == ("rep-m-s1", "rep-m-s2")
    replacement = second.new_replacements[0]
    assert replacement.previous_parent_revision == 1
    assert replacement.parent_revision == 2
    assert replacement.reason == "deployment_bottom_release_roundtrip_split"


def test_evidence_first_then_candidates_splits_without_extra_revision():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    first = ledger.ingest_candidates(evidence=_valid_evidence())
    assert first.changed is False
    assert first.events == ()
    assert first.counts.completed_roundtrip == 0
    second = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800)
    )
    assert second.counts.completed_roundtrip == 2
    assert len(second.recompute_notices) == 1
    assert second.recompute_notices[0].set_revision == 0


def test_late_flex_after_a_counted_event_supersedes_parent():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    first = ledger.ingest_candidates(main=[main_candidate("m", 0, 3000)])
    assert first.counts.completed_roundtrip == 1
    assert first.events[0].status == "confirmed"
    second = ledger.ingest_candidates(
        flex=flex_for_gap(600, 800), evidence=_valid_evidence()
    )
    assert second.counts.completed_roundtrip == 2
    assert [n.set_revision for n in second.recompute_notices] == [0, 1]
    assert second.new_notices[0].replaces == ("rep-m",)
    parent_history = ledger.history_events("rep-m")
    assert [e.status for e in parent_history] == ["confirmed", "superseded"]
    assert second.new_replacements[0].previous_parent_revision == 1


def test_resolve_pending_watermark_waits_for_window_then_refuses():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800))
    early = ledger.resolve_pending(1000)
    assert early.changed is False and early.counts.pending == 1
    almost = ledger.resolve_pending(5999.999)
    assert almost.changed is False and almost.counts.pending == 1

    due = ledger.resolve_pending(6000)
    assert due.changed is True
    assert due.counts.pending == 0 and due.counts.refused == 1
    assert due.events == ()
    refused = ledger.active_reps().refused_events
    assert len(refused) == 1
    assert refused[0].status == "retracted"
    assert refused[0].reason == "pending_refused:pending_window_timeout"
    assert refused[0].countable is False
    assert due.watermark_ms == 6000

    again = ledger.resolve_pending(6000)
    assert again.changed is False and again.counts.refused == 1


def test_watermark_rewind_rejected_and_new_continuity_restarts_baseline():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800))
    ledger.resolve_pending({"watermark_ms": 6000, "continuity_id": "cont-1"})
    with pytest.raises(WatermarkOrderError) as excinfo:
        ledger.resolve_pending({"watermark_ms": 5000, "continuity_id": "cont-1"})
    assert excinfo.value.code == "WATERMARK_ORDER"
    # a new continuity may legitimately start lower
    result = ledger.resolve_pending({"watermark_ms": 100, "continuity_id": "cont-2"})
    assert result.watermark_ms == 100
    assert ledger.active_reps().applied_watermark_ms == 100
    with pytest.raises(SessionMismatchError):
        ledger.resolve_pending({"watermark_ms": 200, "session_id": "other-session"})


def test_set_end_refusal_then_t4_late_evidence_revises_and_notifies_root():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800))
    refused = ledger.resolve_pending(None)
    assert refused.counts.refused == 1 and refused.counts.pending == 0
    assert ledger.active_reps().events == ()
    assert ledger.active_reps().refused_events[0].reason == "pending_refused:set_end_no_more_evidence"

    late = ledger.ingest_candidates(evidence=_valid_evidence())
    assert late.counts.completed_roundtrip == 2
    assert late.counts.refused == 0
    notice = late.new_notices[-1]
    assert notice.replaces == ("rep-m",)
    assert {item["rep_id"] for item in notice.creates} == {"rep-m-s1", "rep-m-s2"}
    # invalidation starts at the original parent start, all affected ids present
    assert notice.earliest_affected_ms == 0.0
    assert set(notice.affected_ids) == {"rep-m", "rep-m-s1", "rep-m-s2"}
    statuses = [e.status for e in ledger.history_events("rep-m")]
    assert statuses == ["provisional", "retracted", "superseded"]


def test_session_switch_resets_state_and_rejects_old_session_messages():
    ledger = RepetitionLedger(session_id="s1", set_id="set-1")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 1000, session_id="s1")])
    assert ledger.counts().completed_roundtrip == 1
    ledger.start_session("s2", "set-2")
    view = ledger.active_reps()
    assert view.events == () and view.counts.completed_roundtrip == 0
    assert view.recompute_notices == ()
    with pytest.raises(SessionMismatchError):
        ledger.ingest_candidates(main=[main_candidate("old", 0, 1000, session_id="s1")])
    result = ledger.ingest_candidates(main=[main_candidate("new", 0, 1000, session_id="s2")])
    assert result.counts.completed_roundtrip == 1
    assert result.events[0].set_id == "set-2"

    ledger.start_set("set-3")
    assert ledger.counts().completed_roundtrip == 0
    assert ledger.active_reps().set_id == "set-3"


def test_stream_reset_refuses_pending_keeps_confirmed_and_restarts_watermark():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("ok", 0, 1000)])
    ledger.ingest_candidates(main=[main_candidate("m", 2000, 5000)], flex=flex_for_gap(2600, 2800, start=2000, end=5000))
    assert ledger.counts().completed_roundtrip == 1 and ledger.counts().pending == 1
    ledger.resolve_pending(3000)
    reset = ledger.reset_stream("left_arm_lost")
    assert reset.counts.refused == 1
    assert reset.counts.pending == 0
    assert reset.counts.completed_roundtrip == 1
    assert [e.id for e in reset.events] == ["rep-ok"]
    assert ledger.active_reps().applied_watermark_ms is None
    # lower watermark is accepted again on the new continuity baseline
    ledger.resolve_pending(100)
    # replaying the confirmed candidate after reset does not double count
    replay = ledger.ingest_candidates(main=[main_candidate("ok", 0, 1000)])
    assert replay.changed is False
    assert replay.counts.completed_roundtrip == 1


def test_out_of_order_candidate_arrival_matches_sorted_arrival():
    candidates = [
        main_candidate("c", 2000, 3000),
        main_candidate("a", 0, 1000),
        main_candidate("b", 1000, 2000),
    ]
    first = RepetitionLedger(session_id="s", set_id="t")
    first.ingest_candidates(main=list(reversed(candidates)))
    second = RepetitionLedger(session_id="s", set_id="t")
    second.ingest_candidates(main=candidates)
    assert [e.to_dict() for e in first.active_reps().events] == [
        e.to_dict() for e in second.active_reps().events
    ]
    assert first.counts().to_dict() == second.counts().to_dict()


def test_same_id_revision_conflict_and_order_are_rejected():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 1000)])
    with pytest.raises(CandidateInputError):
        ledger.ingest_candidates(main=[main_candidate("m", 0, 1000, revision=0)])
    with pytest.raises(CandidateRevisionConflict):
        ledger.ingest_candidates(main=[main_candidate("m", 0, 1000, revision=1, end_ms=1100)])
    # a higher revision with a changed boundary is a new event revision
    updated = ledger.ingest_candidates(main=[main_candidate("m", 0, 1000, revision=2, end_ms=1100)])
    assert updated.changed is True
    assert [e.revision for e in ledger.history_events("rep-m")] == [1, 2]
    assert updated.events[0].end_ms == 1100
    assert updated.counts.completed_roundtrip == 1
    with pytest.raises(CandidateRevisionOrderError):
        ledger.ingest_candidates(main=[main_candidate("m", 0, 1000, revision=1)])


def test_a00_revision_ledger_can_apply_our_notice_sequence_for_a_split():
    from smartmuscle.pipeline.revisions import RevisionLedger

    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800))
    ledger.ingest_candidates(evidence=_valid_evidence())
    a00 = RevisionLedger()
    results = [a00.apply(n.to_a00_notice()) for n in ledger.recompute_notices()]
    assert [r.status for r in results] == ["applied", "applied"]
    assert [record.rep_id for record in a00.active()] == ["rep-m-s1", "rep-m-s2"]
    assert a00.latest_revision("t") == 1
    # replaying the same notice is a duplicate, not another count
    duplicate = a00.apply(ledger.recompute_notices()[-1].to_a00_notice())
    assert duplicate.status == "duplicate"


def test_to_a00_notice_carries_full_fields_and_a00_b5_adapter_accepts_it():
    """A00-B4 feedback: to_a00_notice must carry affected_ids/reason/time too."""

    from smartmuscle.pipeline import build_pipeline

    ledger = RepetitionLedger(session_id="s", set_id="t-notice-full")
    pending = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800)
    )
    notice = pending.new_notices[0]
    serial = notice.to_a00_notice()
    assert set(serial) == set(notice.to_dict()) | {"revision"}
    assert serial["revision"] == serial["set_revision"] == 0
    assert serial["affected_ids"] == list(notice.affected_ids)
    assert serial["reason"] == notice.reason
    assert serial["revision_time_ms"] == notice.revision_time_ms

    pipeline = build_pipeline()
    assert pipeline.apply_revision(serial).status == "applied"
    refused = ledger.resolve_pending(None)
    retraction = refused.new_notices[0]
    assert retraction.creates == ()
    refused_result = pipeline.apply_revision(retraction.to_a00_notice())
    assert refused_result.status == "applied"
    assert pipeline.repetition_view("t-notice-full") == ()
    late = ledger.ingest_candidates(evidence=_valid_evidence())
    assert pipeline.apply_revision(late.new_notices[0].to_a00_notice()).status == "applied"
    assert [r.rep_id for r in pipeline.repetition_view("t-notice-full")] == [
        "rep-m-s1",
        "rep-m-s2",
    ]


def test_to_a00_notice_same_id_content_revision_is_accepted_after_a00_adapter():
    from smartmuscle.pipeline import build_pipeline

    ledger = RepetitionLedger(session_id="s", set_id="t-notice-sameid")
    pipeline = build_pipeline()
    initial = ledger.ingest_candidates(main=[main_candidate("m", 0, 1000)])
    pipeline.apply_revision(initial.new_notices[0].to_a00_notice())
    changed = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 1000, revision=2, end_ms=1100)]
    )
    notice = changed.new_notices[0]
    assert notice.replaces == () and notice.creates == ()
    assert notice.affected_ids == ("rep-m",)
    applied = pipeline.apply_revision(notice.to_a00_notice())
    assert applied.status == "applied"
    assert applied.affected_rep_ids == ("rep-m",)
    assert [r.rep_id for r in pipeline.repetition_view("t-notice-sameid")] == ["rep-m"]
