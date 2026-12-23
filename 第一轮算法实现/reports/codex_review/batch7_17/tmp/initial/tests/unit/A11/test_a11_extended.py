"""A11-01/A11-02 four-stage extension and explicit fallback gates."""

from __future__ import annotations

import numpy as np
import pytest

from a11_helpers import (
    asymmetric_signals,
    base_rep,
    hold_next_rep,
    hold_signals,
    top_hold_evidence,
)
from smartmuscle.phase import PhaseInputError, resolve_phases, turn_candidates


def test_1s_up_5s_down_baseline_is_biased_but_extended_target_route_selects_16_7pct():
    rep = base_rep(end_ms=6000)
    signals = asymmetric_signals()
    target = {"concentric_ms": 1000, "eccentric_ms": 5000}
    baseline = turn_candidates(rep, signals)
    extended = turn_candidates(rep, signals, strategy="extended", target_rhythm_ms=target)
    assert baseline.strategy == "historical"
    assert baseline.search_low_phase == 0.2 and baseline.search_high_phase == 0.8
    assert baseline.preferred == "axis_plus_flex"
    assert baseline.candidate("axis_plus_flex").time_ms >= 1200.0
    assert baseline.candidate("axis_plus_flex").time_ms - 1000.0 >= 200.0
    assert extended.strategy == "extended"
    assert extended.extended["target_turn_phase"] == pytest.approx(1000.0 / 6000.0, abs=1e-15)
    assert extended.search_low_phase < 1.0 / 6.0 < extended.search_high_phase
    adaptive = extended.candidate("adaptive_axis_plus_flex")
    assert adaptive is not None and adaptive.available
    assert adaptive.time_ms == pytest.approx(1000.0, abs=40.0)
    assert adaptive.phase == pytest.approx(1.0 / 6.0, abs=0.007)
    # The original candidate remains present for explicit comparison.
    assert extended.candidate("axis_plus_flex").time_ms == baseline.candidate("axis_plus_flex").time_ms
    resolution = resolve_phases(rep, extended)
    assert resolution.turn_time_ms == adaptive.time_ms
    assert resolution.turn_candidate == "adaptive_axis_plus_flex"
    assert resolution.four_stage_complete is False  # 5 s down ends at the A09 boundary: no closed bottom
    assert "bottom_not_closed" in resolution.reasons
    assert resolution.rest_interval is None


def test_extended_without_target_uses_wide_default_window_and_does_not_change_baseline():
    rep = base_rep(end_ms=6000)
    signals = asymmetric_signals()
    baseline = turn_candidates(rep, signals)
    extended = turn_candidates(rep, signals, strategy="extended")
    assert extended.search_low_phase == 0.05
    assert extended.search_high_phase == 0.95
    assert extended.extended["target_turn_phase"] is None
    assert baseline.to_dict() == turn_candidates(rep, signals).to_dict()
    assert [c.name for c in extended.candidates[:5]] == [c.name for c in baseline.candidates]
    assert extended.candidate("axis_plus_flex").time_ms == baseline.candidate("axis_plus_flex").time_ms


def test_synthetic_top_hold_yields_exactly_one_hold_phase_and_no_extra_rep_or_overlap():
    rep = base_rep(end_ms=4200)
    signals = hold_signals()
    next_rep = hold_next_rep()
    candidates = turn_candidates(rep, signals, strategy="extended")
    resolution = resolve_phases(rep, candidates, next_rep=next_rep)
    top_holds = [phase for phase in resolution.phases if phase.phase_type == "top_hold"]
    assert len(top_holds) == 1  # adjacent low-speed samples are merged, not counted as two reps
    hold = top_holds[0]
    assert hold.start_ms == 1030.0
    assert hold.end_ms == 1570.0
    assert hold.end_ms - hold.start_ms == 540.0
    assert [phase.phase_type for phase in resolution.phases] == [
        "concentric",
        "top_hold",
        "eccentric",
    ]
    # Half-open chain: no overlap, every edge equals the next phase start.
    assert resolution.phases[0].start_ms == rep["start_ms"]
    assert resolution.phases[0].end_ms == resolution.phases[1].start_ms
    assert resolution.phases[1].end_ms == resolution.phases[2].start_ms
    assert resolution.phases[2].end_ms < rep["end_ms"]
    for phase in resolution.phases:
        assert phase.start_ms < phase.end_ms
        assert phase.end_ms <= rep["end_ms"]
    rest = resolution.rest_interval
    assert rest is not None
    assert rest.start_ms == resolution.phases[-1].end_ms == 3630.0
    assert rest.end_ms == next_rep["start_ms"] == 4200.0
    assert rest.start_ms < rest.end_ms
    assert not any(phase.start_ms < rest.end_ms and rest.start_ms < phase.end_ms for phase in resolution.phases)
    assert all(phase.phase_type != "rest_interval" for phase in resolution.phases)
    assert resolution.four_stage_complete is True
    # Complete order, but no A04 cross-check yet: still pending, never confirmed.
    assert resolution.status == "pending"
    assert "a04_crosscheck_not_available" in resolution.reasons
    assert all(phase.status == "pending" and phase.reason for phase in resolution.phases)
    boundaries = {item.name: item for item in resolution.boundaries}
    assert boundaries["up_end"].time_ms == hold.start_ms
    assert boundaries["top_leave"].time_ms == hold.end_ms
    assert boundaries["down_end"].time_ms == rest.start_ms
    assert boundaries["next_onset"].time_ms == rest.end_ms
    assert boundaries["next_onset"].method == "a09_next_rep_start"


def test_a04_top_hold_support_is_consumed_and_complete_unvalidated_order_becomes_available():
    rep = base_rep(end_ms=4200)
    signals = hold_signals()
    candidates = turn_candidates(
        rep,
        signals,
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    plateau = candidates.extended["plateau"]
    assert plateau["status"] == "supported_by_a04"
    assert plateau["method"] == "a04_top_hold"
    assert plateau["start_ms"] == 1000.0 and plateau["end_ms"] == 1600.0
    assert candidates.extended["a04_crosscheck"]["crosscheck"] == "a04_top_hold_support"
    resolution = resolve_phases(rep, candidates, next_rep=hold_next_rep())
    assert resolution.four_stage_complete is True
    assert resolution.status == "available"
    assert resolution.reason == "extended_four_stage_candidate_unvalidated"
    assert resolution.phase("top_hold").start_ms == 1000.0
    assert resolution.phase("top_hold").end_ms == 1600.0


def test_a04_bottom_release_conflict_prevents_hold_and_complete_claim():
    rep = base_rep(end_ms=4200)
    signals = hold_signals()
    conflict = {
        "decision": "bottom_release",
        "status": "available",
        "start_ms": 3600.0,
        "end_ms": 4200.0,
    }
    candidates = turn_candidates(rep, signals, strategy="extended", flex_evidence=conflict)
    assert "a04_bottom_release_conflict" in candidates.reasons
    assert candidates.extended["plateau"]["status"] == "absent"
    resolution = resolve_phases(rep, candidates, next_rep=hold_next_rep())
    assert resolution.phase("top_hold") is None
    assert resolution.four_stage_complete is False
    assert resolution.status == "pending"
    assert "a04_bottom_release_conflict" in resolution.reasons


def test_missing_flex_keeps_directional_estimate_but_no_complete_four_stage_or_hold():
    rep = base_rep(end_ms=4200)
    signals = hold_signals(with_flex=False)
    candidates = turn_candidates(rep, signals, strategy="extended")
    assert candidates.grid.flex_status == "unavailable"
    assert candidates.preferred == "adaptive_axis"
    assert "flex_unavailable" in candidates.reasons
    assert candidates.extended["plateau"]["status"] == "absent"
    resolution = resolve_phases(rep, candidates, next_rep=hold_next_rep())
    assert resolution.status == "pending"
    assert resolution.four_stage_complete is False
    assert resolution.phase("top_hold") is None
    assert resolution.turn_time_ms is not None
    assert all(phase.status == "pending" and phase.reason for phase in resolution.phases)


def test_eccentric_bottom_not_closed_keeps_only_observed_phases_and_pending_rest_absent():
    rep = base_rep(end_ms=3500)  # right edge cuts the descent before it settles
    signals = hold_signals(rep_end=3500)
    candidates = turn_candidates(rep, signals, strategy="extended")
    boundaries = {item.name: item for item in candidates.extended["boundaries"]}
    assert boundaries["up_end"].time_ms is not None
    assert boundaries["down_end"].status == "unavailable"
    assert boundaries["down_end"].reason == "bottom_not_closed"
    assert boundaries["next_onset"].time_ms is None
    resolution = resolve_phases(rep, candidates)
    assert resolution.phase("concentric") is not None
    assert resolution.phase("eccentric") is None  # no fabricated end
    assert resolution.rest_interval is None
    assert resolution.four_stage_complete is False
    assert resolution.status == "pending"
    assert resolution.boundary("next_onset").time_ms is None


def test_extended_axis_degenerate_with_occluded_vision_has_no_phases():
    rep = base_rep(end_ms=3000)
    base = asymmetric_signals()
    signals = {"imu": np.zeros_like(base["imu"][:300]), "flex": base["flex"]}
    candidates = turn_candidates(rep, signals, strategy="extended")
    assert candidates.status == "axis_degenerate"
    assert candidates.preferred is None
    occluded = {
        "t_ms": [0.0, 25.0, 50.0, 75.0, 100.0],
        "elbow_angle_deg": [None, None, None, None, None],
        "visible": [False, False, False, False, False],
        "view": "side",
        "qualified": True,
    }
    resolution = resolve_phases(rep, candidates, "curl", occluded)
    assert resolution.status == "axis_degenerate"
    assert resolution.phases == ()
    assert resolution.turn_time_ms is None
    assert "vision_no_usable_elbow_minimum" in resolution.reasons


def test_next_onset_from_signal_inside_rep_and_missing_next_is_pending():
    # Rep includes the next positive run (1.6 s up, 0.6 s down, 0.3 s rest, up).
    rep = base_rep(end_ms=3000)
    t = np.arange(0, 3000, 10)
    gyro = np.column_stack(
        [
            np.where(t < 1000, 1.0, np.where(t < 1600, -0.6, np.where(t < 1900, 0.0, 0.4))),
            np.zeros(len(t)),
            np.zeros(len(t)),
        ]
    )
    ft = np.arange(0, 3020, 20)
    flex = np.interp(ft, [0, 900, 1600, 1900, 3000], [50, 100, 80, 60, 90])
    signals = {"imu": np.column_stack([np.zeros((len(t), 3)), gyro]), "flex": flex}
    candidates = turn_candidates(rep, signals, strategy="extended")
    resolution = resolve_phases(rep, candidates)
    assert resolution.boundary("next_onset").time_ms is not None
    assert resolution.rest_interval is not None
    assert resolution.rest_interval.start_ms < resolution.rest_interval.end_ms
    # Without FLEX the directional boundary may still be observed, but the
    # four-stage result is not complete and no hold is fabricated.
    noflex = turn_candidates(rep, {"imu": signals["imu"]}, strategy="extended")
    noflex_resolution = resolve_phases(rep, noflex)
    assert noflex_resolution.boundary("next_onset").time_ms is not None
    assert noflex_resolution.phase("top_hold") is None
    assert noflex_resolution.four_stage_complete is False
    assert noflex_resolution.status == "pending"


@pytest.mark.parametrize("target", [None, {"concentric_ms": 0, "eccentric_ms": 5000}, (1, -2), "bad"])
def test_invalid_target_rhythm_or_search_inputs_raise_stable_codes(target):
    rep = base_rep(end_ms=6000)
    signals = asymmetric_signals()
    if target is None:
        # Invalid timeout-free case: historical rejects any supplied target above;
        # extended accepts None.  Use a one-value sequence to exercise bad shape.
        target = (1,)
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, signals, strategy="extended", target_rhythm_ms=target)
    assert caught.value.code == "invalid_target_rhythm"


def test_resolve_rejects_wrong_rep_candidates_predicted_class_and_next_rep_identity():
    rep = base_rep(end_ms=6000)
    signals = asymmetric_signals()
    candidates = turn_candidates(rep, signals)
    other = base_rep(end_ms=6000, session_id="other-session")
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(other, candidates)
    assert caught.value.code == "candidate_rep_identity_mismatch"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases({**rep, "end_ms": 5990}, candidates)
    assert caught.value.code == "candidate_rep_interval_mismatch"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, candidates, "not-a-class")
    assert caught.value.code == "invalid_predicted_class"
    extended = turn_candidates(rep, signals, strategy="extended")
    wrong_next = base_rep(rep_id="rep-next", session_id="other-session", start_ms=6000, end_ms=9000)
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, extended, next_rep=wrong_next)
    assert caught.value.code == "next_rep_session_mismatch"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, extended, next_onset_ms=-1)
    assert caught.value.code == "invalid_next_onset"
