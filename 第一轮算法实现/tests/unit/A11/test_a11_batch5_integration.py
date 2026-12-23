"""Current upstream contract/capability adapters: A13, A09 and A10 through A11.

The batch-5 test names and evidence paths are retained for traceability.  The
compatibility gates here are the A01 contract and actual public capabilities,
not a hard-coded upstream patch-version pin.
"""

from __future__ import annotations

import copy
import inspect
import re

import pytest

from a11_helpers import asymmetric_signals, base_rep
from a11_batch5_helpers import (
    a09_main_event,
    a09_visual_event,
    a13_curl,
    actual_a10_curl_output,
    actual_a10_noncurl_payload,
    fallback_signals,
    zero_axis_signals,
)
import smartmuscle.classification as a10_module
import smartmuscle.repetitions as a09_module
import smartmuscle.vision as a13_module
from smartmuscle.classification import CLASSES as A10_CLASSES
from smartmuscle.classification import MODULE_VERSION as A10_VERSION
from smartmuscle.core import CONTRACT_VERSION, validate_record
from smartmuscle.phase import (
    CLASS_NAMES,
    DEFAULT_CONFIG,
    coerce_elbow_trajectory,
    evaluate_elbow_minimum,
    resolve_phases,
    turn_candidates,
)
from smartmuscle.repetitions import (
    MODULE_VERSION as A09_VERSION,
    SCHEMA_VERSION as A09_SCHEMA_VERSION,
    RepetitionEvent,
    RepetitionLedger,
)
from smartmuscle.vision import (
    MODULE_VERSION as A13_VERSION,
    SCHEMA_VERSION as A13_SCHEMA_VERSION,
    extract_trajectory,
)


def _assert_version_series(version: str, role: str) -> None:
    """A current implementation series, not one transient patch number."""

    assert isinstance(version, str)
    assert re.fullmatch(rf"{role}-B\d+(?:-[A-Z0-9]+)?-R\d+", version), version


def _assert_a09_event_contract_and_capabilities(event) -> None:
    """Compatibility is proven by the public API + A01-valid actual event."""

    assert A09_SCHEMA_VERSION == CONTRACT_VERSION
    assert {"RepetitionLedger", "RepetitionEvent"} <= set(a09_module.__all__)
    assert "ingest_visual_candidates" in a09_module.__all__
    assert isinstance(event, RepetitionEvent)
    method = getattr(RepetitionLedger, "ingest_visual_candidates", None)
    assert callable(method)
    assert {"candidates", "evidence"} <= set(inspect.signature(method).parameters)
    record = event.to_record()
    check = validate_record(record)
    assert check.valid, check.to_dict()
    assert record["schema_version"] == CONTRACT_VERSION
    assert record["record_type"] == "repetition"
    assert record["id"] == event.id
    assert (record["start_ms"], record["end_ms"]) == (event.start_ms, event.end_ms)
    assert record["side"] == event.side
    assert record["status"] in {"provisional", "confirmed"} and record["countable"] is True
    assert record["source_ids"] and record["source_ids"] == list(event.source_ids)
    assert record["available_at_ms"] >= record["event_time_ms"]
    assert record["revision"] == event.revision >= 1


def _assert_a10_payload_capabilities(payload: dict) -> None:
    """The A10->A11 handoff has the same class vocabulary as A11 accepts."""

    assert tuple(A10_CLASSES) == tuple(CLASS_NAMES)
    assert payload["predicted_class"] in A10_CLASSES
    assert payload["primary_predicted_class"] == payload["predicted_class"]
    assert payload["status"] == "available"
    assert payload["class_order"] == list(A10_CLASSES)


def test_real_a13_b5_trajectory_and_a11_elbow_mapping_are_consumed():
    _, trajectory, found = a13_curl()
    _assert_version_series(A13_VERSION, "A13")
    assert A13_SCHEMA_VERSION == CONTRACT_VERSION
    assert {"extract_trajectory", "visual_candidates", "Trajectory", "VisualCandidateSet"} <= set(
        a13_module.__all__
    )
    assert found.status == "available" and len(found.candidates) == 1
    assert found.turns[0]["time_ms"] == pytest.approx(600.0)
    assert found.turns[0]["confidence"] == pytest.approx(0.95)
    assert found.a11_elbow is not None and found.a11_elbow["qualified"] is True
    assert {
        "t_ms",
        "elbow_angle_deg",
        "visible",
        "confidence",
        "view",
        "side",
        "qualified",
        "source_ids",
        "version",
    } <= set(found.a11_elbow)

    direct = coerce_elbow_trajectory(trajectory)
    assert direct.t_ms == trajectory.t_ms
    assert direct.trajectory_id == trajectory.trajectory_id
    assert direct.session_id == "sess-a13-synth"
    assert direct.projection == "sagittal"
    assert direct.break_before == trajectory.break_before
    assert direct.version == trajectory.version == A13_VERSION
    assert direct.source_ids == ("video-cam-1",)

    mapped = coerce_elbow_trajectory(found.a11_elbow)
    assert mapped.elbow_angle_deg == direct.elbow_angle_deg
    assert mapped.qualified is True and mapped.side == "right"
    assert mapped.break_before is None  # A13 a11_elbow keys are angle/visibility handoff only

    _, _, visual_event = a09_visual_event(found)
    evaluation = evaluate_elbow_minimum(
        trajectory, visual_event, predicted_class="curl", cfg=DEFAULT_CONFIG
    )
    assert evaluation.status == "available"
    assert evaluation.candidate is not None
    assert evaluation.candidate.time_ms == pytest.approx(600.0)
    assert evaluation.candidate.confidence == pytest.approx(0.95)
    assert evaluation.source_ids == ("video-cam-1",)
    assert evaluation.version == A13_VERSION
    assert evaluation.trajectory_id == trajectory.trajectory_id
    assert evaluation.coverage == pytest.approx(1.0)
    assert evaluation.median_confidence == pytest.approx(0.95)
    assert evaluation.break_metadata_present is True

    mapped_eval = evaluate_elbow_minimum(
        found.a11_elbow, visual_event, predicted_class="curl", cfg=DEFAULT_CONFIG
    )
    assert mapped_eval.candidate is not None
    assert mapped_eval.candidate.time_ms == pytest.approx(600.0)
    assert mapped_eval.break_metadata_present is False


def test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route():
    _, trajectory, found = a13_curl()
    _, a09_result, event = a09_main_event()
    _assert_version_series(A09_VERSION, "A09")
    _assert_a09_event_contract_and_capabilities(event)
    assert a09_result.counts.completed_roundtrip == 1
    assert event.start_ms == 0.0 and event.end_ms == 1200.0
    assert event.side == "right" and event.session_id == "sess-a13-synth"

    a10 = actual_a10_curl_output()
    _assert_version_series(A10_VERSION, "A10")
    assert tuple(A10_CLASSES) == tuple(CLASS_NAMES)
    assert a10["predicted_class"] in A10_CLASSES
    assert a10["predicted_class"] == "curl"
    assert a10["source"].endswith("deployment_backup_loso_predictions.csv")
    # Only the A10 class string is an A11 input; no truth label/probability/file
    # path is passed to the pure A11 predictor.
    candidates = turn_candidates(event, zero_axis_signals(), strategy="extended")
    assert candidates.status == "axis_degenerate"
    assert candidates.preferred is None
    resolution = resolve_phases(event, candidates, a10["predicted_class"], trajectory)
    assert resolution.status == "pending"
    assert resolution.turn_candidate == "vision_elbow_minimum"
    assert resolution.turn_time_ms == pytest.approx(600.0)
    assert resolution.method == "a13_elbow_angle_minimum"
    assert resolution.four_stage_complete is False
    assert [phase.phase_type for phase in resolution.phases] == ["concentric", "eccentric"]
    assert [(phase.start_ms, phase.end_ms) for phase in resolution.phases] == [
        (0.0, 600.0),
        (600.0, 1200.0),
    ]
    assert resolution.source_ids == ("arm-ring", "video-cam-1")
    assert resolution.quality == pytest.approx(0.95)
    assert resolution.diagnostics["vision_used"] is True
    assert resolution.diagnostics["vision"]["coverage"] == pytest.approx(1.0)
    assert resolution.diagnostics["vision"]["source_ids"] == ("video-cam-1",)
    assert "vision_replacement_for_axis_degenerate" in resolution.reasons
    records = resolution.to_a01_records(event)
    assert all(validate_record(record).valid for record in records)
    assert all(record["source_ids"] == ["arm-ring", "video-cam-1"] for record in records)
    assert all(record["status"] == "pending" and record["reason"] for record in records)


def test_real_a13_b5_two_cycles_map_one_elbow_minimum_to_each_a09_event():
    _, trajectory, found = a13_curl([(45.0, 165.0), (45.0, 165.0)])
    assert [turn["time_ms"] for turn in found.turns] == [600.0, 1800.0]
    from smartmuscle.repetitions import RepetitionLedger

    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="a11-b5-two-cycles")
    result = ledger.ingest_visual_candidates(list(found.candidates), list(found.evidence))
    assert result.counts.completed_roundtrip == 2
    assert [(event.start_ms, event.end_ms) for event in result.events] == [
        (0.0, 1200.0),
        (1200.0, 2400.0),
    ]
    signals = zero_axis_signals(2400)
    for event, expected in zip(result.events, (600.0, 1800.0), strict=True):
        candidates = turn_candidates(event, signals, strategy="extended")
        resolution = resolve_phases(
            event, candidates, actual_a10_curl_output()["predicted_class"], trajectory
        )
        assert resolution.turn_time_ms == expected
        assert resolution.phases[0].start_ms == float(event.start_ms)
        assert resolution.phases[-1].end_ms == float(event.end_ms)
        assert resolution.four_stage_complete is False
        assert resolution.source_ids == ("video-cam-1",)


def test_real_a13_occlusion_and_missing_vision_do_not_invent_phases_on_degenerate_axis():
    _, _, occluded_found = a13_curl(occluded_cycles=(0,))
    occluded = a13_curl(occluded_cycles=(0,))[1]
    assert occluded_found.status == "unavailable"
    assert occluded_found.reason == "visual_occluded"
    assert occluded_found.candidates == ()
    assert sum(occluded.visible) == 0
    _, _, main_event = a09_main_event()
    candidates = turn_candidates(main_event, zero_axis_signals(), strategy="extended")
    assert candidates.status == "axis_degenerate"

    # Full A13 Trajectory preserves explicit occlusion and quality=0 coverage.
    occluded_resolution = resolve_phases(
        main_event, candidates, "curl", occluded
    )
    assert occluded_resolution.status == "axis_degenerate"
    assert occluded_resolution.phases == ()
    assert occluded_resolution.turn_time_ms is None
    assert "vision_no_usable_elbow_minimum" in occluded_resolution.reasons
    assert occluded_resolution.diagnostics["vision"]["coverage"] == 0.0
    assert occluded_resolution.diagnostics["vision"]["visible_count"] == 0
    assert occluded_resolution.diagnostics["vision"]["source_ids"] == ("video-cam-1",)

    # Accepting the whole VisualCandidateSet must respect A13's unavailable
    # verdict and its visual_occluded reason instead of guessing a turn.
    found_resolution = resolve_phases(main_event, candidates, "curl", occluded_found)
    assert found_resolution.status == "axis_degenerate"
    assert found_resolution.phases == ()
    assert "visual_occluded" in found_resolution.reasons

    # Valid independent IMU direction can still fall back when vision is absent.
    fallback_candidates = turn_candidates(main_event, fallback_signals(), strategy="extended")
    assert fallback_candidates.status == "available"
    assert fallback_candidates.preferred == "adaptive_axis_plus_flex"
    no_vision = resolve_phases(main_event, fallback_candidates, "curl", None)
    assert no_vision.status == "pending"
    assert no_vision.diagnostics["vision_used"] is False
    assert no_vision.turn_candidate == "adaptive_axis_plus_flex"
    assert "vision_unavailable" in no_vision.reasons
    assert no_vision.source_ids == ("arm-ring",)
    assert no_vision.four_stage_complete is False

    # Occluded vision with valid IMU direction silently does not use vision,
    # remains pending, and does not add the unusable video source to the phase.
    with_occluded = resolve_phases(main_event, fallback_candidates, "curl", occluded)
    assert with_occluded.status == "pending"
    assert with_occluded.diagnostics["vision_used"] is False
    assert with_occluded.turn_time_ms == no_vision.turn_time_ms
    assert "vision_no_usable_elbow_minimum" in with_occluded.reasons
    assert with_occluded.source_ids == ("arm-ring",)
    assert with_occluded.four_stage_complete is False


def test_a13_break_before_and_gaps_are_not_bridged_by_elbow_minimum():
    frames = a13_curl()[0]
    broken_frames = copy.deepcopy(frames)
    for frame in broken_frames:
        if frame["t_ms"] >= 600.0:
            frame["binding_id"] = "bind-cam-2"
    trajectory = extract_trajectory(broken_frames, "side", "right")
    assert "position_change" in trajectory.break_before
    rep = {
        "id": "rep-break",
        "session_id": "sess-a13-synth",
        "side": "right",
        "start_ms": 0,
        "end_ms": 1200,
        "source_ids": ["video-cam-1"],
    }
    evaluated = evaluate_elbow_minimum(
        trajectory, rep, predicted_class="curl", cfg=DEFAULT_CONFIG
    )
    assert evaluated.status == "unavailable"
    assert evaluated.reason == "vision_no_usable_elbow_minimum"
    assert evaluated.break_count >= 1
    assert evaluated.break_metadata_present is True
    # The A13 a11_elbow convenience mapping has no break_before field.  The
    # explicit metadata bit warns A11 callers that break gating is not proven.
    mapped = evaluate_elbow_minimum(
        trajectory.to_a11_elbow_trajectory(),
        rep,
        predicted_class="curl",
        cfg=DEFAULT_CONFIG,
    )
    assert mapped.break_metadata_present is False
    # A caller can preserve gating by adding break_before or by passing the
    # full Trajectory (recommended).
    augmented = dict(trajectory.to_a11_elbow_trajectory())
    augmented["break_before"] = list(trajectory.break_before)
    assert evaluate_elbow_minimum(
        augmented, rep, predicted_class="curl", cfg=DEFAULT_CONFIG
    ).status == "unavailable"

    # Long gap from the same A13 extractor also cuts the run and A11 honors it
    # both through explicit break_before and the 250 ms gap guard.
    gap_frames = a13_curl()[0]
    gap_frames = [frame for frame in gap_frames if not (600.0 < frame["t_ms"] < 1000.0)]
    gap_trajectory = extract_trajectory(gap_frames, "side", "right")
    assert "long_gap" in gap_trajectory.break_before
    assert evaluate_elbow_minimum(
        gap_trajectory, rep, predicted_class="curl", cfg=DEFAULT_CONFIG
    ).status == "unavailable"
    stripped_gap = dict(gap_trajectory.to_a11_elbow_trajectory())
    assert stripped_gap.get("break_before") is None
    assert evaluate_elbow_minimum(
        stripped_gap, rep, predicted_class="curl", cfg=DEFAULT_CONFIG
    ).status == "unavailable"  # gap > elbow_max_gap_ms still cuts the run


def test_real_a10_b5_noncurl_payload_does_not_trigger_a13_route_or_change_old_baseline():
    payload = actual_a10_noncurl_payload()
    _assert_version_series(A10_VERSION, "A10")
    _assert_a10_payload_capabilities(payload)
    assert payload["predicted_class"] == "lateral_raise"
    assert payload["review_applied"] is False
    rep = base_rep(end_ms=6000)
    candidates = turn_candidates(rep, asymmetric_signals())
    without = resolve_phases(rep, candidates)
    with_class = resolve_phases(rep, candidates, payload["predicted_class"], None)
    _, trajectory, _ = a13_curl()
    with_ignored_vision = resolve_phases(rep, candidates, payload["predicted_class"], trajectory)
    assert with_class.turn_time_ms == without.turn_time_ms
    assert with_ignored_vision.turn_time_ms == without.turn_time_ms
    assert [phase.to_dict() for phase in with_class.phases] == [
        phase.to_dict() for phase in without.phases
    ]
    # The non-curl ignore note is an extra reason; numerical boundaries and
    # phase intervals are unchanged.
    assert [(phase.phase_type, phase.start_ms, phase.end_ms) for phase in with_ignored_vision.phases] == [
        (phase.phase_type, phase.start_ms, phase.end_ms) for phase in without.phases
    ]
    assert with_ignored_vision.diagnostics["vision_used"] is False
    assert "vision_ignored_predicted_class_not_curl" in with_ignored_vision.reasons
    assert with_ignored_vision.source_ids == without.source_ids == ("sensor-1",)
    assert with_ignored_vision.quality == with_class.quality == without.quality


def test_a13_source_window_mismatch_blocks_vision_and_break_absent_is_recorded():
    _, trajectory, found = a13_curl()
    _, _, main_event = a09_main_event()
    bad_window = {
        **main_event.to_dict(),
        "end_ms": 640.0,
    }
    candidates = turn_candidates(bad_window, zero_axis_signals(640), strategy="extended")
    resolved = resolve_phases(bad_window, candidates, "curl", trajectory)
    assert resolved.diagnostics["vision_used"] is False
    # The trajectory has a minimum only at 600; dropping frames after 1000
    # still leaves a sufficient before-side, but no right-side excursion in
    # the candidate's rep window, so the evaluator refuses rather than guessing.
    assert "vision_no_usable_elbow_minimum" in resolved.reasons
    assert resolved.status == "axis_degenerate"
    assert resolved.phases == ()

    # Input session mismatch is explicit and never silently trusted.
    wrong_session = {
        **main_event.to_dict(),
        "session_id": "other-session",
    }
    wrong_candidates = turn_candidates(wrong_session, zero_axis_signals(), strategy="extended")
    wrong = resolve_phases(wrong_session, wrong_candidates, "curl", trajectory)
    assert wrong.diagnostics["vision_used"] is False
    assert "vision_session_mismatch" in wrong.reasons
    assert wrong.status == "axis_degenerate"
    assert wrong.phases == ()

    # A mapping that does not provide break metadata still returns a turn via
    # the angle-only handoff, but the missing provenance is recorded explicitly.
    _, _, valid_event = a09_main_event(set_id="a11-b5-meta")
    valid_candidates = turn_candidates(valid_event, zero_axis_signals(), strategy="extended")
    angle_only = resolve_phases(valid_event, valid_candidates, "curl", found.a11_elbow)
    assert angle_only.turn_time_ms == pytest.approx(600.0)
    assert "vision_break_metadata_absent" in angle_only.reasons
    assert angle_only.diagnostics["vision"]["break_metadata_present"] is False


def test_current_upstream_contracts_and_public_capabilities_are_compatible():
    """P6: compatibility is capability/contract based, not a stale patch pin."""

    _assert_version_series(A09_VERSION, "A09")
    _assert_version_series(A10_VERSION, "A10")
    _assert_version_series(A13_VERSION, "A13")
    assert CONTRACT_VERSION == A09_SCHEMA_VERSION == A13_SCHEMA_VERSION == "1.0.0"
    assert a10_module.__contract_version__ == CONTRACT_VERSION
    assert {"RepetitionLedger", "RepetitionEvent", "ingest_visual_candidates"} <= set(
        a09_module.__all__
    )
    assert {"extract_trajectory", "visual_candidates", "Trajectory", "VisualCandidateSet"} <= set(
        a13_module.__all__
    )
    assert callable(a10_module.classify_for_a11)
    assert tuple(A10_CLASSES) == tuple(CLASS_NAMES)

    _, _, event = a09_main_event()
    _assert_a09_event_contract_and_capabilities(event)
    _assert_a10_payload_capabilities(actual_a10_noncurl_payload())

    _, trajectory, found = a13_curl()
    assert found.status == "available" and found.a11_elbow is not None
    assert found.a11_elbow["qualified"] is True and len(found.a11_elbow["t_ms"]) == trajectory.n_frames
    assert found.turns[0]["time_ms"] == pytest.approx(600.0)
