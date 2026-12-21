"""A00-B4: adapter coverage for the real A09 RecomputeNotice shapes.

A09's full notice has ``set_revision``/``affected_ids`` and may legitimately
emit ``creates=[]`` for a retraction or for a same-id content revision.
"""

from __future__ import annotations

from smartmuscle.pipeline import build_pipeline
from smartmuscle.repetitions import RepetitionLedger
from tests.unit.A09.a09_helpers import (
    direction_evidence,
    flex_evidence,
    flex_for_gap,
    flex_segments,
    main_candidate,
)


def _evidence():
    return [
        flex_evidence("bottom_release", interval=(600.0, 800.0)),
        direction_evidence(True, interval=(600.0, 800.0)),
    ]


def test_real_a09_retraction_and_late_split_notice_sequence_can_replay() -> None:
    a09 = RepetitionLedger(session_id="sess-a09-adapter", set_id="set-a09-adapter")
    pipeline = build_pipeline()

    pending = a09.ingest_candidates(
        main=[main_candidate("m", 0.0, 3000.0)],
        flex=flex_for_gap(600.0, 800.0),
    )
    notice0 = pending.new_notices[0]
    first = pipeline.apply_revision(notice0.to_dict())
    assert first.status == "applied"
    assert [r.rep_id for r in pipeline.repetition_view("set-a09-adapter")] == ["rep-m"]

    pipeline.cache_derived("downstream:rep-m", ["rep-m"], {"value": 1})
    refused = a09.resolve_pending(None)
    retraction = refused.new_notices[0]
    assert retraction.set_revision == 1
    assert retraction.replaces == ("rep-m",)
    assert retraction.creates == ()
    retract_result = pipeline.apply_revision(retraction.to_dict())
    assert retract_result.status == "applied"
    assert retract_result.invalidated == ("downstream:rep-m",)
    assert pipeline.repetition_view("set-a09-adapter") == ()

    # A09 may later receive the late evidence and split the formerly retracted
    # id; its new notice names a now-inactive (but childless) record in replaces.
    late = a09.ingest_candidates(evidence=_evidence())
    late_notice = late.new_notices[0]
    assert late_notice.set_revision == 2
    assert late_notice.replaces == ("rep-m",)
    assert {item["rep_id"] for item in late_notice.creates} == {
        "rep-m-s1",
        "rep-m-s2",
    }
    late_result = pipeline.apply_revision(late_notice.to_dict())
    assert late_result.status == "applied"
    assert [r.rep_id for r in pipeline.repetition_view("set-a09-adapter")] == [
        "rep-m-s1",
        "rep-m-s2",
    ]
    duplicate = pipeline.apply_revision(late_notice.to_dict())
    assert duplicate.status == "duplicate"


def test_real_a09_same_id_content_revision_without_creates_invalidates_affected_ids() -> None:
    a09 = RepetitionLedger(session_id="sess-a09-adapter", set_id="set-a09-same-id")
    pipeline = build_pipeline()
    initial = a09.ingest_candidates(main=[main_candidate("m", 0.0, 1000.0)])
    pipeline.apply_revision(initial.new_notices[0].to_dict())
    pipeline.cache_derived("downstream:rep-m", ["rep-m"], {"value": 1})

    changed = a09.ingest_candidates(
        main=[main_candidate("m", 0.0, 1000.0, revision=2, end_ms=1100.0)]
    )
    notice = changed.new_notices[0]
    assert notice.set_revision == 1
    assert notice.replaces == ()
    assert notice.creates == ()
    assert notice.affected_ids == ("rep-m",)
    applied = pipeline.apply_revision(notice.to_dict())
    assert applied.status == "applied"
    assert applied.revision == 1
    assert applied.affected_rep_ids == ("rep-m",)
    assert applied.invalidated == ("downstream:rep-m",)
    # Same-id content revision does not change identity/active leaf set; the
    # A09 ledger remains the authority for its changed boundary values.
    assert [r.rep_id for r in pipeline.repetition_view("set-a09-same-id")] == [
        "rep-m"
    ]
    assert pipeline.apply_revision(notice.to_dict()).status == "duplicate"


def test_real_a09_single_ingest_split_accepts_transient_affected_parent() -> None:
    """A within-call split can expose a parent in affected_ids but not replaces."""

    a09 = RepetitionLedger(
        session_id="sess-a09-adapter", set_id="set-a09-one-shot", branch="historical"
    )
    result = a09.ingest_candidates(
        main=[main_candidate("m-long", 0.0, 3000.0)],
        flex=flex_segments([(0.0, 600.0), (800.0, 1500.0), (1700.0, 3000.0)]),
    )
    notice = result.new_notices[0]
    assert notice.replaces == ()
    assert notice.creates and len(notice.creates) == 3
    assert "rep-m-long" in notice.affected_ids
    assert "rep-m-long" not in {item["rep_id"] for item in notice.creates}

    pipeline = build_pipeline()
    applied = pipeline.apply_revision(notice.to_dict())
    assert applied.status == "applied"
    assert [record.rep_id for record in pipeline.repetition_view("set-a09-one-shot")] == [
        "rep-m-long-s1",
        "rep-m-long-s2",
        "rep-m-long-s3",
    ]
