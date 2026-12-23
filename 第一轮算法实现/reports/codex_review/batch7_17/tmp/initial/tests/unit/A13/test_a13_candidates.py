"""Event-independent visual candidates (A01 candidate + visual_candidate evidence)."""

from __future__ import annotations

import numpy as np
import pytest

from a13_helpers import (
    curl_frame,
    curl_series,
    lateral_raise_series,
    mirror_frames,
)
from smartmuscle.core import validate_record, validate_records
from smartmuscle.vision import extract_trajectory, visual_candidates


def _twelve_cycles():
    amplitudes = [(45.0, 165.0)] * 12
    frames = curl_series(amplitudes)
    return extract_trajectory(frames, "side", "right")


def test_visual_candidates_do_not_need_confirmed_events_or_labels():
    traj = _twelve_cycles()
    found = visual_candidates(traj)
    assert found.status == "available"
    assert found.signal == "elbow_angle_deg"
    assert len(found.candidates) == 12
    assert [c["start_ms"] for c in found.candidates] == [1200.0 * i for i in range(12)]
    assert [c["end_ms"] for c in found.candidates] == [1200.0 * (i + 1) for i in range(12)]
    for candidate in found.candidates:
        assert candidate["schema_version"] == "1.0.0"
        assert candidate["record_type"] == "candidate"
        assert candidate["kind"] == "visual_repetition"
        assert candidate["status"] == "tentative"
        assert candidate["countable"] is False
        assert candidate["side"] == "right"
        assert candidate["source_path"] == "vision"
        assert candidate["event_time_ms"] == candidate["start_ms"]
        assert candidate["available_at_ms"] == candidate["end_ms"]
        assert 0.0 <= candidate["score"] <= 1.0
    assert len({c["id"] for c in found.candidates}) == 12
    for candidate in found.candidates:
        assert len(candidate["evidence_ids"]) == 1
    evidence_ids = {e["id"] for e in found.evidence}
    assert all(c["evidence_ids"][0] in evidence_ids for c in found.candidates)


def test_candidates_and_evidence_validate_against_a01_contract():
    traj = _twelve_cycles()
    found = visual_candidates(traj)
    for record in found.candidates + found.evidence:
        result = validate_record(record)
        assert result.valid, result.to_dict()
    collection = validate_records(list(found.candidates) + list(found.evidence))
    assert collection.valid, collection.to_dict()


def test_terminal_extension_without_a_following_reversal_is_detected():
    # Regression for the development finding: the final returned extension
    # ends the series before a reversal can confirm it.  The terminal running
    # extreme must close the last candidate.
    frames = curl_series([(45.0, 165.0)])[:-1]  # no frame at the exact end (1200 ms)
    traj = extract_trajectory(frames, "side", "right")
    found = visual_candidates(traj)
    assert len(found.candidates) == 1
    assert found.candidates[0]["start_ms"] == 0.0
    assert found.candidates[0]["end_ms"] == pytest.approx(traj.t_ms[-1])
    assert found.turns[0]["time_ms"] == pytest.approx(600.0)


def test_elbow_turn_angles_confidence_and_a11_handoff():
    traj = _twelve_cycles()
    found = visual_candidates(traj)
    assert len(found.turns) == 12
    assert [round(t["time_ms"], 6) for t in found.turns] == [600.0 + 1200.0 * i for i in range(12)]
    assert all(abs(t["elbow_angle_deg"] - 45.0) < 1e-6 for t in found.turns)
    assert all(t["confidence"] == pytest.approx(0.95) for t in found.turns)
    assert all(t["prominence_deg"] > 100.0 for t in found.turns)
    assert found.a11_elbow is not None
    assert found.a11_elbow["qualified"] is True
    assert len(found.a11_elbow["t_ms"]) == traj.n_frames

    from smartmuscle.phase.config import PhaseConfig
    from smartmuscle.phase.vision import coerce_elbow_trajectory, evaluate_elbow_minimum

    coerced = coerce_elbow_trajectory(found.a11_elbow)
    assert coerced.view == "side" and coerced.side == "right" and coerced.qualified is True
    rep = {"id": "rep-0", "start_ms": 0, "end_ms": 1200, "side": "right"}
    evaluation = evaluate_elbow_minimum(found.a11_elbow, rep, predicted_class="curl", cfg=PhaseConfig())
    assert evaluation.status == "available"
    assert evaluation.candidate is not None
    assert evaluation.candidate.time_ms == pytest.approx(600.0)
    assert evaluation.candidate.confidence == pytest.approx(0.95)


def test_occlusion_breaks_candidates_and_all_occluded_emits_unavailable_evidence():
    frames = curl_series([(45.0, 165.0)] * 3, occluded_cycles=[1])
    traj = extract_trajectory(frames, "side", "right")
    found = visual_candidates(traj)
    assert len(found.candidates) == 2
    assert [c["start_ms"] for c in found.candidates] == [0.0, 2400.0]
    # The occluded boundary frame is not usable, so cycle 0 ends at the last
    # visible frame before the cut (1166.67 ms), not at the hidden boundary.
    assert found.candidates[0]["end_ms"] == pytest.approx(traj.t_ms[35])
    assert found.candidates[1]["end_ms"] == 3600.0
    assert all(not (c["start_ms"] < 1800.0 < c["end_ms"]) for c in found.candidates)

    occluded_frames = curl_series([(45.0, 165.0)], occluded_cycles=[0])
    occluded = extract_trajectory(occluded_frames, "side", "right")
    assert sum(occluded.visible) == 0
    ocs = visual_candidates(occluded)
    assert ocs.status == "unavailable"
    assert ocs.reason == "visual_occluded"
    assert ocs.candidates == ()
    assert len(ocs.evidence) == 1
    evidence = ocs.evidence[0]
    assert evidence["kind"] == "visual_candidate"
    assert evidence["status"] == "unavailable"
    assert evidence["reason"] == "visual_occluded"
    assert evidence["quality"] == 0.0
    assert validate_record(evidence).valid


def test_long_gap_breaks_candidates():
    first = curl_series([(45.0, 165.0)])
    second = curl_series([(45.0, 165.0)])
    for frame in second:
        frame["t_ms"] += 2000.0
    frames = first + second
    traj = extract_trajectory(frames, "side", "right")
    assert "long_gap" in traj.break_before
    found = visual_candidates(traj)
    assert len(found.candidates) == 2
    assert [c["start_ms"] for c in found.candidates] == [0.0, 2000.0]
    assert all(not (c["start_ms"] < 1500.0 < c["end_ms"]) for c in found.candidates)


def test_view_qualification_gates_auto_signal_choice():
    side = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    wrong = visual_candidates(side, signal="upper_arm_trunk_deg")
    assert wrong.status == "unavailable"
    assert wrong.reason == "view_not_qualified"
    assert wrong.candidates == ()
    assert wrong.evidence[0]["reason"] == "view_not_qualified"

    front_frames = lateral_raise_series(low_deg=5.0, high_deg=95.0, cycles=2)
    front = extract_trajectory(front_frames, "front", "right")
    found = visual_candidates(front)
    assert found.status == "available"
    assert found.signal == "upper_arm_trunk_deg"
    assert len(found.candidates) == 2
    assert found.candidates[0]["start_ms"] == 0.0
    assert found.candidates[0]["end_ms"] == pytest.approx(1200.0, abs=1e-6)

    unknown = extract_trajectory(curl_series([(45.0, 165.0)]), "unknown_corner", "right")
    assert unknown.projection == "unknown"
    unknown_found = visual_candidates(unknown)
    assert unknown_found.status == "unavailable"
    assert unknown_found.reason == "view_not_qualified"
    assert unknown_found.signal is None


def test_constant_series_has_no_roundtrip_candidate():
    frames = [curl_frame(33.0 * i, 120.0) for i in range(20)]
    traj = extract_trajectory(frames, "side", "right")
    found = visual_candidates(traj)
    assert found.status == "unavailable"
    assert found.reason == "no_roundtrip_detected"
    assert found.candidates == ()
    assert found.evidence[0]["status"] == "unavailable"
    assert found.evidence[0]["reason"] == "no_roundtrip_detected"
    assert found.evidence[0]["quality"] == 0.0
    assert validate_record(found.evidence[0]).valid


def test_mirror_preserves_candidates_intervals_and_angles():
    frames = curl_series([(45.0, 165.0), (45.0, 165.0)])
    base = visual_candidates(extract_trajectory(frames, "side", "right"))
    mirrored = visual_candidates(extract_trajectory(mirror_frames(frames), "side", "right"))
    assert len(mirrored.candidates) == len(base.candidates) == 2
    assert [c["start_ms"] for c in mirrored.candidates] == [c["start_ms"] for c in base.candidates]
    assert [c["end_ms"] for c in mirrored.candidates] == [c["end_ms"] for c in base.candidates]
    assert np.allclose(
        [t["elbow_angle_deg"] for t in mirrored.turns],
        [t["elbow_angle_deg"] for t in base.turns],
        atol=1e-9,
    )
    assert [t["confidence"] for t in mirrored.turns] == pytest.approx([t["confidence"] for t in base.turns])


def test_repeated_call_is_deterministic_and_input_not_mutated():
    frames = curl_series([(45.0, 165.0)] * 2)
    before = [dict(frame) for frame in frames]
    traj = extract_trajectory(frames, "side", "right")
    first = visual_candidates(traj).to_dict()
    second = visual_candidates(traj).to_dict()
    assert first == second
    assert [frame["t_ms"] for frame in frames] == [frame["t_ms"] for frame in before]
