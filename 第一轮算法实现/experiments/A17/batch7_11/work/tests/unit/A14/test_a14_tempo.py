"""A14 target tempo deviation and fatigue-candidate gating (A14-03)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from a14_helpers import (
    A13_FULL_TARGET,
    a13_rep,
    a13_trajectory,
    tempo_goal,
    tempo_rep,
    tempo_snapshot,
    velocity_trajectory,
)
from smartmuscle.performance import assess_tempo, estimate_velocity_loss, parse_tempo_goal
from smartmuscle.performance.candidate import REQUIRED_CONFOUNDERS

E = Path(__file__).resolve().parents[3]
A16 = E / "experiments" / "A16" / "round1"


def _confounders(**changes):
    out = {key: "controlled" for key in REQUIRED_CONFOUNDERS}
    out.update(changes)
    return out


def _mdf_down(**overrides):
    out = {
        "metric_key": "mdf_hz",
        "phase": "concentric",
        "unit": "Hz",
        "direction": "down",
        "delta": -8.0,
        "comparable": True,
        "emg_clean": True,
        "status": "available",
        "quality": 0.8,
        "source_ids": ["emg-1"],
    }
    out.update(overrides)
    return out


def test_tempo_zero_deviation_from_labeled_a16_target_tempo_string():
    rep = tempo_rep(concentric_ms=2000, eccentric_ms=3000, top_hold_ms=0, bottom_hold_ms=0)
    goal = tempo_goal(concentric_ms=2000, eccentric_ms=3000, top_ms=0, bottom_ms=0)
    result = assess_tempo(rep, goal, tempo_snapshot())
    assert result.status == "available"
    assert result.reason is None
    assert [d.phase for d in result.phase_deviations] == [
        "concentric",
        "eccentric",
        "top_hold",
        "bottom_hold",
    ]
    for dev in result.phase_deviations:
        assert dev.status == "available"
        assert dev.deviation_ms == pytest.approx(0.0)
    assert result.phase_deviations[0].deviation_pct == pytest.approx(0.0)
    assert result.phase_deviations[2].deviation_pct is None
    assert result.phase_deviations[2].deviation_pct_reason == "zero_target_duration"
    assert result.phase_deviations[3].deviation_pct_reason == "zero_target_duration"
    assert result.total_target_ms == pytest.approx(5000.0)
    assert result.total_observed_ms == pytest.approx(5000.0)
    assert result.total_deviation_ms == pytest.approx(0.0)
    assert result.total_deviation_pct == pytest.approx(0.0)
    assert result.target_tempo_ms == {
        "concentric": 2000.0,
        "eccentric": 3000.0,
        "top_hold": 0.0,
        "bottom_hold": 0.0,
    }


def test_tempo_deviation_signs_percentages_and_zero_target_guard():
    rep = tempo_rep(concentric_ms=2400, eccentric_ms=2500, top_hold_ms=100, bottom_hold_ms=200)
    goal = tempo_goal(concentric_ms=2000, eccentric_ms=3000, top_ms=0, bottom_ms=0)
    result = assess_tempo(rep, goal, tempo_snapshot())
    assert result.status == "available"
    by_phase = {d.phase: d for d in result.phase_deviations}
    assert by_phase["concentric"].deviation_ms == pytest.approx(400.0)
    assert by_phase["concentric"].deviation_pct == pytest.approx(20.0)
    assert by_phase["eccentric"].deviation_ms == pytest.approx(-500.0)
    assert by_phase["eccentric"].deviation_pct == pytest.approx(-500.0 / 3000.0 * 100.0)
    assert by_phase["top_hold"].deviation_ms == pytest.approx(100.0)
    assert by_phase["top_hold"].deviation_pct is None
    assert by_phase["top_hold"].deviation_pct_reason == "zero_target_duration"
    assert by_phase["bottom_hold"].deviation_ms == pytest.approx(200.0)
    assert by_phase["bottom_hold"].deviation_pct is None
    assert result.total_target_ms == pytest.approx(5000.0)
    assert result.total_observed_ms == pytest.approx(5200.0)
    assert result.total_deviation_ms == pytest.approx(200.0)
    assert result.total_deviation_pct == pytest.approx(4.0)


def test_tempo_bare_four_tuple_requires_explicit_order_and_unit_never_guesses():
    rep = tempo_rep(concentric_ms=3000, eccentric_ms=2000, top_hold_ms=0, bottom_hold_ms=1000)

    missing_order = assess_tempo(rep, {"target_tempo": "2-1-3-0"}, tempo_snapshot())
    assert missing_order.status == "unavailable"
    assert missing_order.reason == "tempo_order_missing"

    order = ["eccentric", "bottom", "concentric", "top"]
    missing_unit = assess_tempo(
        rep, {"target_tempo": "2-1-3-0", "tempo_order": order}, tempo_snapshot()
    )
    assert missing_unit.status == "unavailable"
    assert missing_unit.reason == "tempo_unit_missing"

    parsed = assess_tempo(
        rep,
        {"target_tempo": "2-1-3-0", "tempo_order": order, "unit": "s"},
        tempo_snapshot(),
    )
    assert parsed.status == "available"
    assert dict(parsed.target_tempo_ms) == {
        "concentric": 3000.0,
        "eccentric": 2000.0,
        "top_hold": 0.0,
        "bottom_hold": 1000.0,
    }
    assert all(d.deviation_ms == pytest.approx(0.0) for d in parsed.phase_deviations)

    # The first number is eccentric (explicit order), not concentric.
    goal_only, reason = parse_tempo_goal(
        {"target_tempo": "2-1-3-0", "tempo_order": order, "unit": "s"}
    )
    assert reason is None and goal_only is not None
    assert goal_only.durations_ms["eccentric"] == 2000.0
    assert goal_only.durations_ms["concentric"] == 3000.0


def test_tempo_ordered_values_mapping_and_phase_suffix_mapping_agree():
    rep = tempo_rep(concentric_ms=2000, eccentric_ms=3000, top_hold_ms=0, bottom_hold_ms=0)
    a = tempo_goal(concentric_ms=2000, eccentric_ms=3000, top_ms=0, bottom_ms=0)
    b = {
        "tempo": {
            "order": ["eccentric", "bottom_hold", "concentric", "top_hold"],
            "values": [3, 0, 2, 0],
            "unit": "s",
        }
    }
    c = {"target_tempo": {"concentric_ms": 2000, "eccentric_ms": 3000, "top_hold_ms": 0, "bottom_hold_s": 0}}
    r_a = assess_tempo(rep, a, tempo_snapshot())
    r_b = assess_tempo(rep, b, tempo_snapshot())
    r_c = assess_tempo(rep, c, tempo_snapshot())
    assert r_a.status == r_b.status == r_c.status == "available"
    assert dict(r_a.target_tempo_ms) == dict(r_b.target_tempo_ms) == dict(r_c.target_tempo_ms)


def test_tempo_incomplete_or_duplicate_goal_is_unavailable_not_guessed():
    rep = tempo_rep()
    incomplete = assess_tempo(
        rep,
        {"target_tempo": "concentric=2000ms|eccentric=3000ms|top=0ms"},
        tempo_snapshot(),
    )
    assert incomplete.status == "unavailable"
    assert incomplete.reason == "tempo_tuple_incomplete"

    unknown = assess_tempo(
        rep, {"target_tempo": "concentric=2s|eccentric=3s|top=0s|hold=0s"}, tempo_snapshot()
    )
    assert unknown.reason == "invalid_tempo_phase"

    duplicate = assess_tempo(
        rep, {"target_tempo": "concentric=2s|concentric=2s|top=0s|bottom=0s"}, tempo_snapshot()
    )
    assert duplicate.reason == "tempo_order_duplicate"

    missing_goal = assess_tempo(rep, None, tempo_snapshot())
    assert missing_goal.status == "unavailable"
    assert missing_goal.reason == "goal_missing"


def test_tempo_missing_phase_is_unknown_not_zero():
    rep = tempo_rep(concentric_ms=2000, eccentric_ms=3000, include_top=False, include_bottom=False)
    result = assess_tempo(rep, tempo_goal(concentric_ms=2000, eccentric_ms=3000), tempo_snapshot())
    assert result.status == "partial"
    by_phase = {d.phase: d for d in result.phase_deviations}
    assert by_phase["top_hold"].status == "unavailable"
    assert by_phase["top_hold"].reason == "phase_missing"
    assert by_phase["top_hold"].deviation_ms is None
    assert by_phase["bottom_hold"].reason == "phase_missing"
    assert result.total_observed_ms is None
    assert result.total_deviation_ms is None


def test_tempo_explicit_zero_duration_phase_is_a_real_zero():
    rep = tempo_rep(concentric_ms=2000, eccentric_ms=3000, top_hold_ms=0, bottom_hold_ms=0)
    result = assess_tempo(rep, tempo_goal(), tempo_snapshot())
    by_phase = {d.phase: d for d in result.phase_deviations}
    assert by_phase["top_hold"].status == "available"
    assert by_phase["top_hold"].observed_ms == 0.0
    assert by_phase["top_hold"].deviation_ms == 0.0
    assert by_phase["bottom_hold"].observed_ms == 0.0


def test_tempo_no_phases_is_unavailable_phases_missing():
    result = assess_tempo({"rep_id": "rep-x"}, tempo_goal(), tempo_snapshot())
    assert result.status == "unavailable"
    assert result.reason == "phases_missing"


def test_tempo_active_slowdown_long_cycle_stable_concentric_is_not_fatigue_candidate():
    goal = tempo_goal(concentric_ms=1500, eccentric_ms=4000, active_slowdown=True)
    # The user deliberately lowers slowly: the whole cycle gets much longer,
    # but the concentric duration is on target and concentric velocity is stable.
    rep = tempo_rep(concentric_ms=1500, eccentric_ms=8000, top_hold_ms=0, bottom_hold_ms=0)
    ref = tempo_snapshot((0.4, 0.5, 0.6))
    velocity = estimate_velocity_loss(velocity_trajectory(0.5), ref)
    assert velocity.velocity_loss_pct == pytest.approx(0.0)

    with_mdf_down = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(),
        emg_clean=True,
        confounders=_confounders(),
    )
    assert with_mdf_down.active_slowdown is True
    assert with_mdf_down.total_deviation_ms == pytest.approx(4000.0)  # cycle longer
    assert with_mdf_down.total_deviation_pct > 0
    assert with_mdf_down.fatigue_candidate.status != "candidate"
    assert with_mdf_down.fatigue_candidate.status == "evidence_conflict"
    assert with_mdf_down.velocity_loss_pct == pytest.approx(0.0)
    assert "cycle_duration_alone_is_not_fatigue_evidence" in with_mdf_down.warnings

    with_mdf_stable = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(direction="stable", delta=0.0),
        emg_clean=True,
        confounders=_confounders(),
    )
    assert with_mdf_stable.fatigue_candidate.status == "not_supported"
    assert with_mdf_stable.fatigue_candidate.reason == "active_slowdown_velocity_stable"


def test_tempo_active_slowdown_with_real_velocity_loss_and_mdf_decline_can_still_be_candidate():
    goal = tempo_goal(concentric_ms=1500, eccentric_ms=4000, active_slowdown=True)
    rep = tempo_rep(concentric_ms=1500, eccentric_ms=4000, top_hold_ms=0, bottom_hold_ms=0)
    ref = tempo_snapshot((0.4, 0.5, 0.6))
    velocity = estimate_velocity_loss(velocity_trajectory(0.4), ref)
    assert velocity.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)

    result = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(),
        emg_clean=True,
        confounders=_confounders(),
    )
    assert result.status == "available"
    assert result.active_slowdown is True
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert result.fatigue_candidate.status == "candidate"
    assert result.fatigue_candidate.reason == "multi_evidence_consistent_fatigue_candidate"
    assert result.fatigue_candidate.mdf_direction == "down"
    out = result.to_dict()
    text = json.dumps(out, ensure_ascii=False)
    assert "fatigue_percent" not in text and "疲劳百分比" not in text
    assert out["fatigue_candidate"]["status"] == "candidate"


def test_tempo_candidate_requires_all_five_confounders():
    goal = tempo_goal(active_slowdown=True)
    rep = tempo_rep(concentric_ms=2000, eccentric_ms=3000)
    ref = tempo_snapshot((0.4, 0.5, 0.6))
    velocity = estimate_velocity_loss(velocity_trajectory(0.4), ref)

    no_confounders = assess_tempo(
        rep, goal, ref, velocity=velocity, mdf_trend=_mdf_down(), emg_clean=True
    )
    assert no_confounders.fatigue_candidate.status == "inconclusive"
    assert no_confounders.fatigue_candidate.reason == "confounders_not_reported"
    assert set(no_confounders.fatigue_candidate.confounders_missing) == set(REQUIRED_CONFOUNDERS)

    changed = _confounders(load="changed")
    one_changed = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(),
        emg_clean=True,
        confounders=changed,
    )
    assert one_changed.fatigue_candidate.status == "inconclusive"
    assert one_changed.fatigue_candidate.reason == "confounders_not_controlled"
    assert one_changed.fatigue_candidate.confounders_not_controlled == ("load",)

    good = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(),
        emg_clean=True,
        confounders=_confounders(),
    )
    assert good.fatigue_candidate.status == "candidate"


def test_tempo_emg_contamination_pauses_joint_candidate_but_keeps_velocity_and_tempo():
    goal = tempo_goal()
    rep = tempo_rep()
    ref = tempo_snapshot((0.4, 0.5, 0.6))
    velocity = estimate_velocity_loss(velocity_trajectory(0.4), ref)

    result = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(emg_clean=False),
        emg_clean=False,
        confounders=_confounders(),
    )
    assert result.status == "available"
    assert result.emg_clean is False
    assert result.emg_joint == "paused_emg_contaminated"
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert [d.status for d in result.phase_deviations] == ["available"] * 4
    assert result.fatigue_candidate.status == "emg_joint_paused"
    assert result.fatigue_candidate.reason == "emg_contaminated_joint_paused"
    # the independent velocity-loss value is untouched by contamination
    assert velocity.status == "available" and velocity.velocity_loss_pct == pytest.approx(20.0)


def test_tempo_evidence_conflict_and_not_assessed_paths():
    goal = tempo_goal()
    rep = tempo_rep()
    ref = tempo_snapshot((0.4, 0.5, 0.6))
    velocity = estimate_velocity_loss(velocity_trajectory(0.4), ref)

    no_velocity = assess_tempo(rep, goal, ref)
    assert no_velocity.fatigue_candidate.status == "not_assessed"
    assert no_velocity.fatigue_candidate.reason == "velocity_loss_missing"

    conflict = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(direction="up", delta=8.0),
        emg_clean=True,
        confounders=_confounders(),
    )
    assert conflict.fatigue_candidate.status == "evidence_conflict"
    assert conflict.fatigue_candidate.reason == "velocity_loss_without_mdf_decline"

    no_mdf = assess_tempo(rep, goal, ref, velocity=velocity, emg_clean=True, confounders=_confounders())
    assert no_mdf.fatigue_candidate.status == "not_assessed"
    assert no_mdf.fatigue_candidate.reason == "mdf_trend_missing"

    unknown_clean = assess_tempo(
        rep,
        goal,
        ref,
        velocity=velocity,
        mdf_trend=_mdf_down(emg_clean=None),
        confounders=_confounders(),
    )
    assert unknown_clean.fatigue_candidate.status == "inconclusive"
    assert unknown_clean.fatigue_candidate.reason == "emg_cleanliness_unknown"


def test_tempo_incomparable_snapshot_blocks_candidate_but_tempo_still_computed():
    gate = json.loads((A16 / "condition_gate.snapshots.json").read_text(encoding="utf-8"))
    bad_ref = gate["condition_mismatch"]["snapshot"]

    goal = tempo_goal()
    rep = tempo_rep()
    ref = tempo_snapshot((0.4, 0.5, 0.6))
    velocity = estimate_velocity_loss(velocity_trajectory(0.4), ref)

    result = assess_tempo(
        rep,
        goal,
        bad_ref,
        velocity=velocity,
        mdf_trend=_mdf_down(),
        emg_clean=True,
        confounders=_confounders(),
    )
    assert result.comparable is False
    assert result.comparability_status == "condition_mismatch"
    assert result.fatigue_candidate.status == "inconclusive"
    # absolute target-tempo deviation is a within-rep plan comparison: still there
    assert result.status == "available"
    assert result.phase_deviations[0].deviation_ms == pytest.approx(0.0)


def test_tempo_reference_snapshot_is_echoed_read_only():
    snapshot = json.loads((A16 / "reference_available.snapshot.json").read_text(encoding="utf-8"))
    before = copy.deepcopy(snapshot)
    result = assess_tempo(tempo_rep(), tempo_goal(), snapshot)
    assert snapshot == before
    out = result.to_dict()
    assert out["reference_snapshot_id"] == snapshot["snapshot_id"]
    assert out["reference_revision"] == snapshot["revision"]
    assert out["as_of_ms"] == snapshot["as_of_ms"]
    assert out["reference"]["condition_profile"] == "standard"
    assert "tempo_condition_profile_not_checked" in out["warnings"]


def test_tempo_output_never_reports_velocity_units_and_metrics_are_minimal_shape():
    result = assess_tempo(tempo_rep(), tempo_goal(), tempo_snapshot())
    out = result.to_dict()
    text = json.dumps(out, ensure_ascii=False)
    assert "m/s" not in text
    assert all("velocity" not in key for key in out if key != "velocity_loss_pct")
    for metric in out["metrics"]:
        assert {"value", "unit", "quality", "status", "reason", "source_ids", "version"} <= set(metric)
        assert 0.0 <= metric["quality"] <= 1.0
    assert {m["unit"] for m in out["metrics"]} <= {"ms", "%"}


def test_tempo_reads_a13_rom_result_as_context_only():
    from smartmuscle.vision import assess_rom

    traj = a13_trajectory()
    rom = assess_rom(a13_rep(), A13_FULL_TARGET, traj)
    assert rom.status == "achieved"

    rep = tempo_rep(rep_id="rep-a13-0")
    result = assess_tempo(rep, tempo_goal(), tempo_snapshot(), rom=rom)
    assert result.rom_context is not None
    assert result.rom_context["status"] == "achieved"
    assert result.rom_context["rom"] == pytest.approx(120.0, abs=1e-6)
    assert result.rom_context["unit"] == "deg"
    # A13 ROM is context only: it must not change the tempo arithmetic
    assert result.phase_deviations[0].deviation_ms == pytest.approx(0.0)


def test_tempo_accepts_real_a11_phase_interval_and_rest_interval_objects():
    from smartmuscle.phase import PhaseInterval, RestIntervalView

    def _pi(name, start, end, boundary_start, boundary_end):
        return PhaseInterval(
            phase_type=name,
            start_ms=float(start),
            end_ms=float(end),
            start_error_ms=0.0,
            end_error_ms=0.0,
            status="available",
            reason=None,
            start_boundary=boundary_start,
            end_boundary=boundary_end,
            confidence=0.8,
            method="a11-test",
        )

    rep = {
        "rep_id": "rep-current",
        "session_id": "sess-1",
        "set_id": "set-1",
        "revision": 1,
        "phases": (
            _pi("concentric", 1000, 3000, "rep_start", "turn"),
            _pi("top_hold", 3000, 3000, "up_end", "top_leave"),
            _pi("eccentric", 3000, 6000, "top_leave", "rep_end"),
        ),
        "rest_interval": RestIntervalView(
            start_ms=6000.0,
            end_ms=6000.0,
            start_error_ms=0.0,
            end_error_ms=0.0,
            status="available",
            reason=None,
            after_rep_id="rep-current",
            before_rep_id=None,
            confidence=0.5,
            method="a11-test",
        ),
    }
    result = assess_tempo(rep, tempo_goal(), tempo_snapshot())
    assert result.status == "available"
    assert all(d.deviation_ms == pytest.approx(0.0) for d in result.phase_deviations)
    assert result.phase_deviations[2].phase_start_ms == pytest.approx(3000.0)
