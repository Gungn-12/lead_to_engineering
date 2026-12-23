"""Single event publication and the four A09 counting classes."""

from __future__ import annotations

import pytest

from smartmuscle.core import validate_record
from smartmuscle.repetitions import (
    CandidateInputError,
    RepetitionLedger,
    make_event_id,
    normalize_candidate,
)
from a09_helpers import candidate, main_candidate, visual_evidence


def test_single_event_minimal_record_and_count():
    ledger = RepetitionLedger(session_id="sess-demo", set_id="set-demo")
    result = ledger.ingest_candidates(main=[main_candidate("main-1", 0, 1000)])
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert result.counts.attempts == result.counts.non_target == result.counts.pending == 0
    assert result.counts.by_side["right"]["completed_roundtrip"] == 1
    (event,) = result.events
    assert event.id == "rep-main-1"
    assert (event.start_ms, event.end_ms) == (0.0, 1000.0)
    assert event.side == "right"
    assert event.status == "confirmed" and event.countable is True
    assert event.count_class == "completed_roundtrip"
    record = event.to_record()
    assert validate_record(record).valid, validate_record(record).to_dict()
    assert record["event_time_ms"] == 1000.0
    assert record["available_at_ms"] >= record["event_time_ms"]
    assert record["revision_time_ms"] >= record["available_at_ms"]
    # exactly one initial notice, set revision starts at 0
    (notice,) = result.new_notices
    assert notice.set_revision == 0
    assert notice.replaces == ()
    assert [item["rep_id"] for item in notice.creates] == ["rep-main-1"]
    assert notice.earliest_affected_ms == 0.0


def test_candidate_change_does_not_mutate_input_mapping():
    original = main_candidate("main-1", 0, 1000)
    snapshot = dict(original)
    ledger = RepetitionLedger(session_id="sess", set_id="set")
    ledger.ingest_candidates(main=[original])
    assert original == snapshot


def test_invalid_interval_missing_id_and_nonfinite_are_rejected():
    with pytest.raises(CandidateInputError):
        normalize_candidate({"id": "x", "start_ms": 10, "end_ms": 10}, origin="main")
    with pytest.raises(CandidateInputError):
        normalize_candidate({"id": "x", "start_ms": 10, "end_ms": 20, "side": "up"}, origin="main")
    with pytest.raises(CandidateInputError):
        normalize_candidate({"start_ms": 0, "end_ms": 10}, origin="main")
    with pytest.raises(CandidateInputError):
        normalize_candidate({"id": "x", "start_ms": float("nan"), "end_ms": 10}, origin="main")
    with pytest.raises(CandidateInputError):
        normalize_candidate({"id": "x", "start_ms": 0, "end_ms": 10, "revision": 0}, origin="main")


def test_attempt_is_kept_visible_but_not_counted():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(main=[main_candidate("att-1", 0, 900, complete=False)])
    assert result.counts.attempts == 1
    assert result.counts.completed_roundtrip == 0
    assert result.counts.event_units == 0
    (event,) = result.events
    assert event.count_class == "attempt"
    assert event.countable is False and event.status == "confirmed"
    assert event.reason == "attempt_incomplete_roundtrip"
    assert validate_record(event.to_record()).valid


def test_non_target_is_kept_visible_but_not_counted():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(
        main=[
            main_candidate("nt-1", 0, 900, kind="non_target"),
            main_candidate("nt-2", 1000, 1900, outcome_hint="non_target"),
        ]
    )
    assert result.counts.non_target == 2
    assert result.counts.completed_roundtrip == 0
    assert all(e.count_class == "non_target" and not e.countable for e in result.events)
    assert all(validate_record(e.to_record()).valid for e in result.events)


def test_short_amplitude_or_duration_evidence_does_not_change_countable():
    """Amplitude classification belongs to A13/A16: A09 keeps the candidate counted."""

    ledger = RepetitionLedger(session_id="s", set_id="t")
    rom = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": "ev-rom-short-1",
        "revision": 1,
        "source_ids": ["camera-1"],
        "event_time_ms": 500.0,
        "available_at_ms": 600.0,
        "revision_time_ms": 600.0,
        "kind": "rom_assessment",
        "subject_ids": ["rep-short-1"],
        "interval": {"start_ms": 0.0, "end_ms": 500.0},
        "quality": 0.8,
        "status": "available",
        "payload": {"rom_class": "below_target", "classification_scope": "amplitude_only"},
    }
    # 500 ms < the 800 ms example threshold: A09 must still keep it as a candidate.
    result = ledger.ingest_candidates(main=[main_candidate("short-1", 0, 500)], evidence=[rom])
    assert result.counts.completed_roundtrip == 1
    (event,) = result.events
    assert event.count_class == "completed_roundtrip" and event.countable is True
    assert "below_target" not in str(event.to_dict())


def test_event_ids_are_deterministic_and_safe():
    assert make_event_id("abc_1.2:3-4") == "rep-abc_1.2:3-4"
    long_id = "a" * 200
    event_id = make_event_id(long_id)
    assert len(event_id) <= 128
    assert event_id == make_event_id(long_id)
    # one long candidate with two disjoint shorter candidates stays pending review
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(
        main=[main_candidate("long", 0, 3000)],
        vision=[
            candidate("v1", 0, 1000, origin="vision", source="cam-1"),
            candidate("v2", 1500, 2500, origin="vision", source="cam-1"),
        ],
    )
    assert result.counts.pending == 1
    assert result.review_event_ids == ("rep-long",)
    assert result.counts.completed_roundtrip == 0


def test_ordinals_are_sorted_by_start_ms():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    result = ledger.ingest_candidates(
        main=[main_candidate("b", 2000, 3000), main_candidate("a", 0, 1000)]
    )
    assert [e.ordinal for e in result.events] == [1, 2]
    assert [e.id for e in result.events] == ["rep-a", "rep-b"]


def test_visual_unavailable_evidence_blocks_count_and_does_not_invent_candidate():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    occluded = visual_evidence(
        "ev-visual-occluded-1", status="unavailable", reason="visual_occluded"
    )
    result = ledger.ingest_candidates(evidence=[occluded])
    assert result.events == ()
    assert result.counts.completed_roundtrip == 0
    # a visual candidate that cites unavailable visual evidence is not countable
    result = ledger.ingest_candidates(
        vision=[
            candidate(
                "vc-1", 1000, 3000, origin="vision", source="camera-1",
                evidence_ids=["ev-visual-occluded-1"],
            )
        ]
    )
    assert result.counts.pending == 1
    assert result.counts.completed_roundtrip == 0
    (event,) = result.events
    assert event.reason == "visual_evidence_unavailable"
    assert event.countable is False
    assert "t2_freeze_single_rep_prompt" in event.flags


def test_zero_length_boundary_is_invalid():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    with pytest.raises(CandidateInputError):
        ledger.ingest_candidates(main=[{"id": "x", "start_ms": 0, "end_ms": 0, "side": "right"}])
