"""Reserved A13 elbow trajectory: curl-only priority, occlusion and fallbacks."""

from __future__ import annotations

import numpy as np
import pytest

from a11_helpers import asymmetric_signals, base_rep, elbow_trajectory
from smartmuscle.phase import (
    DEFAULT_CONFIG,
    ElbowTrajectory,
    PhaseInputError,
    coerce_elbow_trajectory,
    evaluate_elbow_minimum,
    resolve_phases,
    turn_candidates,
)


def test_confirmed_curl_prefers_qualified_elbow_minimum_over_imu_candidate():
    rep = base_rep(end_ms=6000)
    signals = asymmetric_signals()
    candidates = turn_candidates(rep, signals, strategy="extended")
    imu_time = candidates.preferred and candidates.candidate(candidates.preferred).time_ms
    vision = elbow_trajectory(turn_ms=800.0, end_ms=3000.0)
    resolution = resolve_phases(rep, candidates, "curl", vision)
    assert resolution.turn_candidate == "vision_elbow_minimum"
    assert resolution.turn_time_ms == 800.0
    assert resolution.turn_time_ms != imu_time
    assert resolution.method == "a13_elbow_angle_minimum"
    assert resolution.diagnostics["vision_used"] is True
    assert resolution.diagnostics["vision"]["prominence_deg"] == pytest.approx(80.0)
    assert 0.0 <= resolution.confidence <= 1.0
    # Vision priority does not make the pending phase records silently confirmed.
    assert all(phase.status == "pending" and phase.reason for phase in resolution.phases)
    assert resolution.four_stage_complete is False
    assert "vision_elbow_minimum_uncalibrated" in resolution.reasons


def test_vision_ignored_without_confirmed_curl_class_and_malformed_vision_not_read():
    rep = base_rep(end_ms=6000)
    candidates = turn_candidates(rep, asymmetric_signals())
    malformed = {"unexpected": True}
    for predicted in (None, "bench", "fly", "lateral_raise", "shoulder_press"):
        resolution = resolve_phases(rep, candidates, predicted, malformed)
        assert resolution.turn_candidate != "vision_elbow_minimum"
        assert resolution.diagnostics["vision_used"] is False
        if predicted is None:
            assert "vision_ignored_predicted_class_not_curl" in resolution.reasons
        else:
            assert "vision_ignored_predicted_class_not_curl" in resolution.reasons
    # Only an actual curl claim causes the trajectory contract to be inspected.
    with pytest.raises(PhaseInputError):
        resolve_phases(rep, candidates, "curl", malformed)


def test_occluded_elbow_never_creates_a_turn_and_falls_back_as_pending():
    rep = base_rep(end_ms=3000)
    signals = asymmetric_signals()
    candidates = turn_candidates(rep, signals, strategy="extended")
    occluded = elbow_trajectory(
        turn_ms=1000.0, end_ms=3000.0, occlude_range=(950.0, 1050.0)
    )
    assert not all(occluded.visible)
    evaluation = evaluate_elbow_minimum(occluded, rep, predicted_class="curl", cfg=DEFAULT_CONFIG)
    assert evaluation.status == "unavailable"
    assert evaluation.reason == "vision_no_usable_elbow_minimum"
    resolution = resolve_phases(rep, candidates, "curl", occluded)
    assert resolution.turn_candidate != "vision_elbow_minimum"
    assert resolution.turn_time_ms is not None  # independent IMU direction still available
    assert resolution.status == "pending"
    assert "vision_no_usable_elbow_minimum" in resolution.reasons
    assert resolution.diagnostics["vision_used"] is False


def test_axis_degenerate_curl_uses_qualified_elbow_replacement_as_coarse_pending_only():
    rep = base_rep(end_ms=3000)
    original = asymmetric_signals()
    zero_signals = {"imu": np.zeros_like(original["imu"][:300]), "flex": original["flex"]}
    candidates = turn_candidates(rep, zero_signals, strategy="extended")
    assert candidates.status == "axis_degenerate" and candidates.preferred is None
    vision = elbow_trajectory(turn_ms=1000.0, end_ms=3000.0)
    resolution = resolve_phases(rep, candidates, "curl", vision)
    assert resolution.status == "pending"
    assert resolution.turn_time_ms == 1000.0
    assert resolution.turn_candidate == "vision_elbow_minimum"
    assert "axis_degenerate" in resolution.reasons
    assert "vision_replacement_for_axis_degenerate" in resolution.reasons
    assert [phase.phase_type for phase in resolution.phases] == ["concentric", "eccentric"]
    assert resolution.four_stage_complete is False
    assert "vision_replacement_coarse_only_bottom_unclosed" in resolution.reasons
    assert all(phase.status == "pending" for phase in resolution.phases)


def test_invisible_frame_breaks_trough_so_visible_runs_are_not_bridged():
    rep = base_rep(end_ms=3000)
    signals = asymmetric_signals()
    candidates = turn_candidates(rep, signals)
    # All times around the true minimum are hidden; the two visible runs are
    # monotonic toward/away from the gap, so neither is a valid local minimum.
    vision = elbow_trajectory(turn_ms=1000.0, end_ms=3000.0, occlude_range=(900.0, 1100.0))
    resolution = resolve_phases(rep, candidates, "curl", vision)
    assert resolution.turn_candidate != "vision_elbow_minimum"
    assert "vision_no_usable_elbow_minimum" in resolution.reasons
    # Also test an occlusion that leaves a candidate only on one visible side:
    # no interpolation across the gap is performed by the production evaluator.
    times = [0.0, 25.0, 50.0, 75.0, 100.0, 125.0, 150.0, 175.0, 200.0]
    angles = [140.0, 130.0, 120.0, 110.0, None, 70.0, 90.0, 120.0, 140.0]
    visible = [True, True, True, True, False, True, True, True, True]
    traj = ElbowTrajectory(
        tuple(times), tuple(angles), tuple(visible), view="side", qualified=True
    )
    # Hidden None is legal (encoded as visible false), but it splits the run;
    # the evaluator must not bridge the gap to form a minimum.
    evaluation = evaluate_elbow_minimum(traj, rep, predicted_class="curl", cfg=DEFAULT_CONFIG)
    assert evaluation.status == "unavailable"
    assert evaluation.reason == "vision_no_usable_elbow_minimum"
    coerced = coerce_elbow_trajectory(
        {"t_ms": times, "elbow_angle_deg": angles, "visible": visible, "view": "side", "qualified": True}
    )
    assert coerced.elbow_angle_deg[4] is None


def test_unqualified_view_or_wrong_side_is_rejected_but_does_not_invent_a_vision_turn():
    rep = base_rep(end_ms=3000, side="right")
    candidates = turn_candidates(rep, asymmetric_signals())
    for vision, expected_reason in [
        (elbow_trajectory(qualified=False), "vision_not_qualified_side_view"),
        (elbow_trajectory(qualified=None, view="front"), "vision_not_qualified_side_view"),
        (elbow_trajectory(side="left"), "vision_side_mismatch"),
    ]:
        resolution = resolve_phases(rep, candidates, "curl", vision)
        assert resolution.turn_candidate != "vision_elbow_minimum"
        assert expected_reason in resolution.reasons
        assert resolution.status == "pending"
        assert resolution.diagnostics["vision"]["status"] == "unavailable"


def test_elbow_minimum_prominence_gate_and_mapping_samples_shape():
    rep = base_rep(end_ms=2000)
    times = list(range(0, 2001, 50))
    tiny = [100.0 - 1.0 * (1.0 - abs(t - 1000.0) / 1000.0) for t in times]
    flat_vision = ElbowTrajectory(
        tuple(float(v) for v in times),
        tuple(float(v) for v in tiny),
        tuple(True for _ in times),
        view="side",
        qualified=True,
    )
    ev = evaluate_elbow_minimum(flat_vision, rep, predicted_class="curl", cfg=DEFAULT_CONFIG)
    assert ev.status == "unavailable"
    assert ev.reason == "vision_no_usable_elbow_minimum"
    # A13 may hand over row-based samples; coerce without changing numbers.
    mapping = {
        "view": "side",
        "qualified": True,
        "samples": [
            {
                "t_ms": float(t),
                "elbow_angle_deg": float(a),
                "visible": True,
                "confidence": 0.9,
            }
            for t, a in zip(times, [140.0 - 80.0 * (1.0 - abs(t - 1000.0) / 1000.0) for t in times])
        ],
    }
    coerced = coerce_elbow_trajectory(mapping)
    assert len(coerced.t_ms) == len(times)
    assert coerced.confidence is not None and coerced.confidence[-1] == pytest.approx(0.9)
    ev2 = evaluate_elbow_minimum(mapping, rep, predicted_class="curl", cfg=DEFAULT_CONFIG)
    assert ev2.status == "available"
    assert ev2.candidate.time_ms == 1000.0
    # The right A09 event boundary at 2000 ms is half-open and excluded, so
    # the right-hand visible maximum is at 1950 ms (136 deg), not 2000 ms.
    assert ev2.prominence_deg == pytest.approx(76.0)


def test_elbow_trajectory_validation_codes():
    cases = [
        ({"t_ms": [0, 0], "elbow_angle_deg": [100, 110], "visible": [True, True]}, "vision_time_not_strictly_increasing"),
        ({"t_ms": [0, 25], "elbow_angle_deg": [100], "visible": [True, True]}, "elbow_trajectory_length_mismatch"),
        ({"t_ms": [0, 25], "elbow_angle_deg": [100, 200], "visible": [True, True]}, "elbow_angle_out_of_range"),
        ({"t_ms": [0, 25], "elbow_angle_deg": [100, None], "visible": [True, True]}, "invalid_elbow_angle"),
        ({"t_ms": [0, 25], "elbow_angle_deg": [100, 110], "visible": [True, True], "confidence": [2.0, 1.0]}, "invalid_elbow_confidence"),
    ]
    for mapping, code in cases:
        with pytest.raises(PhaseInputError) as caught:
            coerce_elbow_trajectory(mapping)
        assert caught.value.code == code


def test_vision_module_is_not_a_count_owner_or_automatic_confirmation():
    # The vision result only supplies a candidate; repetition count/class
    # ownership is absent from this public result surface.
    rep = base_rep(end_ms=3000)
    candidates = turn_candidates(rep, asymmetric_signals())
    resolution = resolve_phases(rep, candidates, "curl", elbow_trajectory(end_ms=3000))
    assert not hasattr(resolution, "count")
    assert not hasattr(resolution, "countable")
    assert all(phase.status == "pending" for phase in resolution.phases)
