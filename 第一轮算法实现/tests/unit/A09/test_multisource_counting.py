"""A09-03: multi-source same-event dedupe, side counting and dropout."""

from __future__ import annotations

from smartmuscle.repetitions import RepetitionLedger
from a09_helpers import candidate, main_candidate


def _multi_source_ledger() -> RepetitionLedger:
    ledger = RepetitionLedger(session_id="sess-multi", set_id="set-multi")
    ledger.ingest_candidates(
        main=[
            main_candidate(
                "arm-ring-1",
                1000,
                3000,
                source="arm-ring",
                measurement_point="right_upper_arm",
                start_uncertainty_ms=15.0,
                end_uncertainty_ms=20.0,
                evidence_ids=["ev-main-1"],
            )
        ],
        vision=[
            candidate("cam1-1", 1000, 3010, origin="vision", source="camera-1"),
            candidate("cam2-1", 1005, 2995, origin="vision", source="camera-2"),
        ],
    )
    return ledger


def test_two_cameras_and_arm_ring_observe_one_event_once():
    ledger = _multi_source_ledger()
    view = ledger.active_reps()
    assert view.counts.completed_roundtrip == 1
    assert view.counts.event_units == 1
    assert view.counts.by_side["right"]["completed_roundtrip"] == 1
    (event,) = view.events
    assert event.id == "rep-arm-ring-1"
    assert set(event.candidate_ids) == {"arm-ring-1", "cam1-1", "cam2-1"}
    assert event.source_ids == ("arm-ring", "camera-1", "camera-2")
    # provenance keeps each source, site, interval, uncertainty and evidence id
    assert len(event.provenance) == 3
    ring = next(item for item in event.provenance if item.candidate_id == "arm-ring-1")
    assert ring.source_key == "arm-ring"
    assert ring.measurement_point == "right_upper_arm"
    assert ring.start_uncertainty_ms == 15.0 and ring.end_uncertainty_ms == 20.0
    assert ring.evidence_ids == ("ev-main-1",)
    assert event.start_uncertainty_ms == 15.0 and event.end_uncertainty_ms == 20.0


def test_every_candidate_belongs_to_at_most_one_event():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(
        main=[
            main_candidate("a-ring-1", 0, 1000, source="arm-ring"),
            main_candidate("b-ring-1", 1200, 2200, source="arm-ring"),
        ],
        vision=[
            candidate("a-cam1", 0, 1010, origin="vision", source="camera-1"),
            candidate("a-cam2", 5, 995, origin="vision", source="camera-2"),
            candidate("b-cam1", 1200, 2210, origin="vision", source="camera-1"),
        ],
    )
    view = ledger.active_reps()
    seen: list[str] = []
    for event in view.events:
        seen.extend(event.candidate_ids)
    assert len(seen) == len(set(seen)) == 5
    assert view.counts.completed_roundtrip == 2
    assert [e.id for e in view.events] == ["rep-a-ring-1", "rep-b-ring-1"]


def test_same_source_copies_collapse_and_keep_all_evidence_ids():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(
        main=[
            main_candidate("a", 0, 1000, source="arm-ring", evidence_ids=["ev-1"]),
            main_candidate("a-copy", 0, 1000, source="arm-ring", evidence_ids=["ev-2"]),
        ]
    )
    assert result.counts.completed_roundtrip == 1
    assert result.duplicate_candidate_ids == ("a-copy",)
    (event,) = result.events
    assert event.candidate_ids == ("a", "a-copy")
    assert event.evidence_ids == ("ev-1", "ev-2")
    assert len(event.provenance) == 1


def test_one_long_versus_two_short_views_is_pending_not_summed():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(
        main=[main_candidate("long", 0, 3000, source="arm-ring")],
        vision=[
            candidate("v1", 0, 1000, origin="vision", source="camera-1"),
            candidate("v2", 1500, 2500, origin="vision", source="camera-1"),
        ],
    )
    assert result.counts.completed_roundtrip == 0
    assert result.counts.event_units == 0
    assert result.counts.pending == 1
    assert result.review_event_ids == ("rep-long",)
    (event,) = result.events
    assert "ambiguous_one_to_many" in event.flags
    assert event.reason == "one_to_many_candidate_review"
    assert "t2_freeze_reference_update" in event.flags
    # no invented sum of the two cameras or views
    assert len(result.events) == 1


def test_alternating_training_counts_per_side_without_pairing():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(
        main=[
            main_candidate("L1", 0, 1000, side="left", source="left-arm"),
            main_candidate("R1", 1200, 2200, side="right", source="right-arm"),
            main_candidate("L2", 2400, 3400, side="left", source="left-arm"),
        ]
    )
    assert result.counts.completed_roundtrip == 3
    assert result.counts.event_units == 3
    assert result.counts.by_side["left"]["completed_roundtrip"] == 2
    assert result.counts.by_side["right"]["completed_roundtrip"] == 1
    assert result.counts.bilateral_groups == 0
    assert len(ledger.active_reps().side_leaves) == 3
    # no receipt -> no bilateral aggregate event
    assert result.bilateral_groups == ()


def test_left_arm_dropout_keeps_independent_right_arm_event_counted():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(
        main=[
            main_candidate("L1", 0, 1000, side="left", source="left-arm"),
            main_candidate("R1", 0, 1000, side="right", source="right-arm"),
        ]
    )
    assert ledger.counts().completed_roundtrip == 2
    ledger.reset_stream("left_arm_lost", stream_ids=["left-arm"])
    # after dropout the right event is still an independent valid leaf
    ledger.ingest_candidates(main=[main_candidate("R2", 2000, 3000, side="right", source="right-arm")])
    view = ledger.active_reps()
    assert view.counts.completed_roundtrip == 3
    assert view.counts.event_units == 3
    assert view.counts.bilateral_groups == 0
    right_ids = [e.id for e in view.side_leaves if e.side == "right"]
    assert right_ids == ["rep-R1", "rep-R2"]
    assert all(e.countable for e in view.events)


def test_candidate_order_does_not_change_merged_event_identity():
    main = [main_candidate("arm-ring-1", 1000, 3000, source="arm-ring")]
    vision = [
        candidate("cam1-1", 1000, 3010, origin="vision", source="camera-1"),
        candidate("cam2-1", 1005, 2995, origin="vision", source="camera-2"),
    ]
    first = RepetitionLedger(session_id="s", set_id="t")
    first.ingest_candidates(main=main, vision=vision)
    second = RepetitionLedger(session_id="s", set_id="t")
    second.ingest_candidates(main=main, vision=list(reversed(vision)))
    assert [e.to_dict() for e in first.active_reps().events] == [
        e.to_dict() for e in second.active_reps().events
    ]



def test_unknown_side_camera_attaches_to_the_single_overlapping_side_cluster():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(
        main=[main_candidate("ring-1", 0, 2000, side="right", source="arm-ring")],
        vision=[candidate("cam-unknown-1", 0, 2010, origin="vision", source="camera-1", side="unknown")],
    )
    view = ledger.active_reps()
    assert view.counts.completed_roundtrip == 1
    assert view.counts.event_units == 1
    assert view.events[0].side == "right"
    assert set(view.events[0].candidate_ids) == {"ring-1", "cam-unknown-1"}


def test_unknown_side_overlapping_both_left_and_right_is_pending_review_not_counted():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(
        main=[
            main_candidate("L1", 0, 1000, side="left", source="left-arm"),
            main_candidate("R1", 0, 1000, side="right", source="right-arm"),
        ],
        vision=[candidate("cam-unknown-1", 0, 1000, origin="vision", source="camera-1", side="unknown")],
    )
    view = ledger.active_reps()
    assert view.counts.completed_roundtrip == 2
    assert view.counts.pending == 1
    assert any(
        event.id == "rep-cam-unknown-1" and event.count_class == "pending"
        for event in view.events
    )
