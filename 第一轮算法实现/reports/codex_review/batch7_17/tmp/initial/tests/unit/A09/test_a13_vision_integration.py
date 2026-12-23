"""Batch 5: real A13 candidate/evidence output into the A09 ledger.

These tests call the real ``smartmuscle.vision.extract_trajectory`` and
``visual_candidates`` entry points with A13's deterministic synthetic keypoint
frames (the repository has no real video/keypoint recordings).  A13 emits
A01 candidate/evidence records only; the A09 ``RepetitionLedger`` is the sole
writer of countable leaves and aggregate counts.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from smartmuscle.core import validate_record
from smartmuscle.repetitions import RepetitionLedger
from smartmuscle.vision import extract_trajectory, visual_candidates

from a09_helpers import main_candidate

E = Path(__file__).resolve().parents[3]


def _load_a13_helpers():
    path = E / "tests" / "unit" / "A13" / "a13_helpers.py"
    spec = importlib.util.spec_from_file_location("a09_a13_helpers", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


a13_helpers = _load_a13_helpers()


def _curl_found(amplitudes, **kwargs):
    frames = a13_helpers.curl_series(amplitudes, **kwargs)
    trajectory = extract_trajectory(frames, "side", "right")
    return visual_candidates(trajectory), trajectory


def test_real_a13_curl_candidate_is_accepted_by_a09_and_counts_once():
    found, trajectory = _curl_found([(45.0, 165.0)])
    assert len(found.candidates) == 1
    candidate = found.candidates[0]
    assert candidate["kind"] == "visual_repetition"
    assert candidate["status"] == "tentative"
    assert candidate["countable"] is False
    assert candidate["source_ids"] == ["video-cam-1"]
    assert trajectory.source_ids == ("video-cam-1",)

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5")
    result = ledger.ingest_visual_candidates(
        list(found.candidates), list(found.evidence)
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert result.counts.pending == 0
    (event,) = result.events
    assert (event.start_ms, event.end_ms) == (0.0, 1200.0)
    assert event.side == "right"
    assert event.countable is True and event.count_class == "completed_roundtrip"
    assert event.candidate_ids == (candidate["id"],)
    assert event.evidence_ids == tuple(candidate["evidence_ids"])
    assert event.source_ids == ("video-cam-1",)
    assert event.provenance[0].source_key == "video-cam-1"
    assert event.provenance[0].source_path == "vision"
    assert validate_record(event.to_record()).valid

    replay = ledger.ingest_visual_candidates(
        list(found.candidates), list(found.evidence)
    )
    assert replay.changed is False
    assert replay.counts.completed_roundtrip == 1
    assert replay.counts.event_units == 1
    assert candidate["id"] in replay.duplicate_candidate_ids
    assert found.evidence[0]["id"] in replay.duplicate_evidence_ids


def test_a13_two_cameras_plus_arm_ring_observe_one_event_once():
    first_found, _ = _curl_found([(45.0, 165.0)], source_id="video-cam-1")
    second_found, _ = _curl_found([(45.0, 165.0)], source_id="video-cam-2")
    assert first_found.candidates[0]["id"] != second_found.candidates[0]["id"]

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5")
    ledger.ingest_candidates(
        main=[
            main_candidate(
                "main-candidate-1",
                0,
                1200,
                side="right",
                source="arm-ring",
                available_at=1200,
            )
        ]
    )
    result = ledger.ingest_visual_candidates(
        list(first_found.candidates) + list(second_found.candidates),
        list(first_found.evidence) + list(second_found.evidence),
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert len(result.events) == 1
    event = result.events[0]
    assert set(event.candidate_ids) == {
        "main-candidate-1",
        first_found.candidates[0]["id"],
        second_found.candidates[0]["id"],
    }
    assert set(event.source_ids) == {"arm-ring", "video-cam-1", "video-cam-2"}
    assert {item.source_key for item in event.provenance} == {
        "arm-ring",
        "video-cam-1",
        "video-cam-2",
    }
    assert result.duplicate_candidate_ids == ()
    assert len(result.events) == 1


def test_a13_two_vision_sources_without_main_still_count_once():
    first_found, _ = _curl_found([(45.0, 165.0)], source_id="video-cam-1")
    second_found, _ = _curl_found([(45.0, 165.0)], source_id="video-cam-2")
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-vision")
    result = ledger.ingest_visual_candidates(
        list(first_found.candidates) + list(second_found.candidates),
        list(first_found.evidence) + list(second_found.evidence),
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    (event,) = result.events
    assert set(event.candidate_ids) == {
        first_found.candidates[0]["id"],
        second_found.candidates[0]["id"],
    }
    assert event.source_ids == ("video-cam-1", "video-cam-2")


def test_a13_three_visible_cycles_are_three_distinct_events_not_merged():
    found, _ = _curl_found([(45.0, 165.0), (75.0, 165.0), (105.0, 165.0)])
    assert len(found.candidates) == 3
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-cycles")
    result = ledger.ingest_visual_candidates(
        list(found.candidates), list(found.evidence)
    )
    assert result.counts.completed_roundtrip == 3
    assert result.counts.event_units == 3
    assert [(e.start_ms, e.end_ms) for e in result.events] == [
        (0.0, 1200.0),
        (1200.0, 2400.0),
        (2400.0, 3600.0),
    ]


def test_a13_full_occlusion_emits_only_unavailable_evidence_and_main_path_counts():
    occluded, _ = _curl_found([(45.0, 165.0)], occluded_cycles=[0])
    assert occluded.candidates == ()
    assert len(occluded.evidence) == 1
    unavailable = occluded.evidence[0]
    assert unavailable["kind"] == "visual_candidate"
    assert unavailable["status"] == "unavailable"
    assert unavailable["reason"] == "visual_occluded"
    assert unavailable["quality"] == 0.0

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-occluded")
    initial = ledger.ingest_candidates(
        main=[main_candidate("main-1", 0, 1200, side="right", source="arm-ring")]
    )
    assert initial.counts.completed_roundtrip == 1
    result = ledger.ingest_visual_candidates([], list(occluded.evidence))
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert result.counts.pending == 0
    assert len(result.events) == 1
    assert result.events[0].id == "rep-main-1"
    assert result.new_events == ()
    assert result.review_event_ids == ()
    assert unavailable["id"] in result.accepted_evidence_ids


def test_a13_partial_occlusion_keeps_main_for_occluded_cycle_and_vision_for_visible():
    found, _ = _curl_found([(45.0, 165.0), (75.0, 165.0)], occluded_cycles=[0])
    assert len(found.candidates) == 1
    assert (found.candidates[0]["start_ms"], found.candidates[0]["end_ms"]) == (
        1200.0,
        2400.0,
    )
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-partial")
    ledger.ingest_candidates(
        main=[main_candidate("main-1", 0, 1200, side="right", source="arm-ring")]
    )
    result = ledger.ingest_visual_candidates(
        list(found.candidates), list(found.evidence)
    )
    assert result.counts.completed_roundtrip == 2
    assert result.counts.event_units == 2
    assert [(e.start_ms, e.end_ms) for e in result.events] == [
        (0.0, 1200.0),
        (1200.0, 2400.0),
    ]


def test_without_any_vision_input_main_path_counts_independently():
    ledger = RepetitionLedger(session_id="s", set_id="set-no-vision")
    result = ledger.ingest_candidates(main=[main_candidate("main-1", 0, 1000)])
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    no_vision = ledger.ingest_visual_candidates([])
    assert no_vision.changed is False
    assert no_vision.counts.completed_roundtrip == 1
    # main-only is the independent path; absence of vision is not a zero-rep vote
    assert [e.id for e in ledger.active_reps().events] == ["rep-main-1"]


def test_only_a09_ledger_writes_counts_a13_generation_does_not_touch_ledger_state():
    import smartmuscle.vision as vision_module

    assert "active_reps" not in vision_module.__all__
    assert "counts" not in vision_module.__all__

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a09-b5-owner")
    ledger.ingest_candidates(
        main=[main_candidate("main-candidate-1", 0, 1200, side="right", source="arm-ring")]
    )
    before = ledger.counts().to_dict()
    found, _ = _curl_found([(45.0, 165.0)])
    # Calling A13's pure candidate API must not modify A09's ledger state.
    assert ledger.counts().to_dict() == before
    assert found.candidates[0]["countable"] is False
    assert "count" not in found.to_dict()
    assert "counts" not in found.to_dict()
    merged = ledger.ingest_visual_candidates(list(found.candidates), list(found.evidence))
    assert merged.counts.to_dict() == before  # same event -> no double count
    assert len(merged.events) == 1
