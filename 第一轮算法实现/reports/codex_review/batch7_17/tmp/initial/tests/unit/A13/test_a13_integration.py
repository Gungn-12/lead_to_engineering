"""Integration adapters: A01 contract, A09 ledger, A11 elbow handoff, config."""

from __future__ import annotations

import copy
import json

import pytest

from a13_helpers import curl_series
from smartmuscle.core import validate_record
from smartmuscle.repetitions import RepetitionLedger
from smartmuscle.vision import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    VisionConfig,
    config_to_dict,
    extract_trajectory,
    load_config,
    visual_candidates,
)


def test_config_file_and_dataclass_defaults_do_not_drift():
    cfg = load_config()
    assert cfg == VisionConfig()
    payload = json.loads(
        (__import__("pathlib").Path(__file__).resolve().parents[3] / "configs" / "A13" / "vision.v1.json").read_text()
    )
    assert payload["config_version"] == CONFIG_VERSION
    assert payload["algorithm_version"] == ALGORITHM_VERSION
    assert payload["values"] == config_to_dict(cfg)["values"]
    assert set(payload["values"]) == set(config_to_dict(cfg)["values"])
    assert set(payload["action_contract"]) == {"bench", "curl", "fly", "lateral_raise", "shoulder_press"}


def test_a09_accepts_visual_candidates_and_dedupes_with_main_path():
    traj = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    found = visual_candidates(traj)
    candidate = found.candidates[0]

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a13-synth")
    main = {
        "id": "main-candidate-1",
        "side": "right",
        "start_ms": 0.0,
        "end_ms": 1200.0,
        "event_time_ms": 0.0,
        "available_at_ms": 1200.0,
        "source_path": "arm-ring",
        "source_device_id": "arm-ring",
        "source_ids": ["arm-ring"],
        "kind": "activity",
        "score": 1.0,
    }
    first = ledger.ingest_candidates(main=[main])
    assert first.counts.completed_roundtrip == 1
    merged = ledger.ingest_visual_candidates([candidate], list(found.evidence))
    assert merged.counts.completed_roundtrip == 1
    assert merged.counts.event_units == 1
    events = ledger.active_reps().events
    assert len(events) == 1
    assert set(events[0].candidate_ids) == {"main-candidate-1", candidate["id"]}
    assert candidate["id"] in ledger.active_reps().events[0].candidate_ids

    # Replaying the same candidate + evidence is idempotent.
    replay = ledger.ingest_visual_candidates([candidate], list(found.evidence))
    assert replay.counts.completed_roundtrip == 1
    assert replay.counts.event_units == 1
    assert len(replay.duplicate_candidate_ids) >= 1


def test_occluded_evidence_is_explicit_unavailable_and_never_counts():
    occluded_frames = curl_series([(45.0, 165.0)], occluded_cycles=[0])
    traj = extract_trajectory(occluded_frames, "side", "right")
    found = visual_candidates(traj)
    assert found.candidates == ()
    assert found.evidence[0]["status"] == "unavailable"
    assert found.evidence[0]["reason"] == "visual_occluded"
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a13-synth")
    result = ledger.ingest_visual_candidates([], list(found.evidence))
    assert result.counts.completed_roundtrip == 0
    assert ledger.active_reps().events == ()


def test_candidate_and_evidence_are_a01_valid_and_reference_each_other():
    traj = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    found = visual_candidates(traj)
    candidate = found.candidates[0]
    evidence = found.evidence[0]
    assert validate_record(candidate).valid
    assert validate_record(evidence).valid
    assert candidate["evidence_ids"] == [evidence["id"]]
    assert evidence["kind"] == "visual_candidate"
    assert evidence["status"] == "available"
    assert evidence["payload"]["candidate_id"] == candidate["id"]
    assert evidence["payload"]["elbow_angle_deg"] == pytest.approx(45.0, abs=1e-6)
    assert evidence["payload"]["elbow_confidence"] == pytest.approx(0.95)
    assert evidence["payload"]["a11_turn_hint"]["time_ms"] == pytest.approx(600.0)


def test_visual_candidates_do_not_read_event_or_label_inputs():
    # The function signature has no event/class/target parameter: call it with
    # a bare trajectory only.  The candidate is provisional (countable=False).
    traj = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    found = visual_candidates(traj)
    assert found.candidates[0]["countable"] is False
    assert found.candidates[0]["status"] == "tentative"
    assert found.candidates[0]["kind"] == "visual_repetition"
    assert "predicted_class" not in found.candidates[0]


def test_two_vision_sources_on_the_same_segment_count_once_in_a09():
    frames = curl_series([(45.0, 165.0)])
    other = copy.deepcopy(frames)
    for frame in other:
        frame["source_id"] = "video-cam-2"
    first = visual_candidates(extract_trajectory(frames, "side", "right"))
    second = visual_candidates(extract_trajectory(other, "side", "right"))
    assert len(first.candidates) == len(second.candidates) == 1
    assert first.candidates[0]["id"] != second.candidates[0]["id"]
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="set-a13-synth")
    result = ledger.ingest_visual_candidates(
        list(first.candidates) + list(second.candidates),
        list(first.evidence) + list(second.evidence),
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    events = ledger.active_reps().events
    assert len(events) == 1
    assert set(events[0].candidate_ids) == {
        first.candidates[0]["id"], second.candidates[0]["id"],
    }
