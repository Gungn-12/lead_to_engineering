"""Deterministic A11 synthetic acceptance checks and minimal failure cases.

These are constructed inputs, not device data and not independent validation.
The script writes only under experiments/A11/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.phase import (  # noqa: E402
    ElbowTrajectory,
    build_grid,
    resolve_phases,
    turn_candidates,
)

OUT = Path(__file__).resolve().parent


def _rep(end: int, *, rep_id: str = "rep-1", session_id: str = "synthetic-session") -> dict[str, Any]:
    return {
        "id": rep_id,
        "session_id": session_id,
        "set_id": "synthetic-set",
        "revision": 1,
        "side": "right",
        "source_ids": ["synthetic-sensor-1"],
        "start_ms": 0,
        "end_ms": end,
    }


def _asymmetric_signals() -> dict[str, Any]:
    t = np.arange(0, 6000, 10)
    gyro = np.zeros((len(t), 3))
    gyro[:, 0] = np.where(t < 1000, 1.0, -0.2)
    ft = np.arange(0, 6020, 20)
    flex = np.interp(ft, [0, 1000, 1800, 6000], [50.0, 100.0, 80.0, 55.0])
    return {"imu": np.column_stack([np.zeros((len(t), 3)), gyro]), "flex": flex}


def _hold_signals(*, rep_end: int = 4200, with_flex: bool = True) -> dict[str, Any]:
    t = np.arange(0, rep_end, 10)
    gyro = np.zeros((len(t), 3))
    gyro[:, 0] = np.where(
        t < 1000, 1.0, np.where(t < 1600, 0.0, np.where(t < 3600, -0.5, 0.0))
    )
    signals: dict[str, Any] = {"imu": np.column_stack([np.zeros((len(t), 3)), gyro])}
    if with_flex:
        ft = np.arange(0, rep_end + 20, 20)
        signals["flex"] = np.interp(
            ft, [0, 800, 1550, 3000, rep_end], [50.0, 100.0, 100.0, 60.0, 60.0]
        )
    return signals


def _phase_summary(resolution: Any) -> dict[str, Any]:
    return {
        "status": resolution.status,
        "reasons": list(resolution.reasons),
        "turn_time_ms": resolution.turn_time_ms,
        "turn_candidate": resolution.turn_candidate,
        "four_stage_complete": resolution.four_stage_complete,
        "phases": [
            {
                "phase_type": item.phase_type,
                "start_ms": item.start_ms,
                "end_ms": item.end_ms,
                "status": item.status,
                "reason": item.reason,
                "method": item.method,
            }
            for item in resolution.phases
        ],
        "boundaries": [
            {
                "name": item.name,
                "time_ms": item.time_ms,
                "status": item.status,
                "reason": item.reason,
                "method": item.method,
            }
            for item in resolution.boundaries
        ],
        "rest_interval": None
        if resolution.rest_interval is None
        else resolution.rest_interval.to_dict(),
    }


def main() -> int:
    rep = _rep(6000)
    signals = _asymmetric_signals()
    baseline = turn_candidates(rep, signals)
    extended = turn_candidates(
        rep,
        signals,
        strategy="extended",
        target_rhythm_ms={"concentric_ms": 1000, "eccentric_ms": 5000},
    )
    asymmetric_ok = (
        baseline.candidate("axis_plus_flex").time_ms >= 1200.0
        and abs(extended.candidate("adaptive_axis_plus_flex").time_ms - 1000.0) <= 40.0
    )
    asymmetric = {
        "evidence": "deterministic_synthetic",
        "baseline_status": baseline.status,
        "baseline_turn_ms": baseline.candidate("axis_plus_flex").time_ms,
        "extended_status": extended.status,
        "extended_search_phase": [extended.search_low_phase, extended.search_high_phase],
        "extended_turn_ms": extended.candidate("adaptive_axis_plus_flex").time_ms,
        "extended_phase": extended.candidate("adaptive_axis_plus_flex").phase,
        "expected_about_ms": 1000.0,
        "baseline_fixed_window_bias_ms": baseline.candidate("axis_plus_flex").time_ms - 1000.0,
        "pass": bool(asymmetric_ok),
    }

    hold_rep = _rep(4200)
    hold_signals = _hold_signals()
    next_rep = _rep(7200, rep_id="rep-2")
    next_rep["start_ms"] = 4200
    no_a04 = turn_candidates(hold_rep, hold_signals, strategy="extended")
    no_a04_resolution = resolve_phases(hold_rep, no_a04, next_rep=next_rep)
    a04 = {
        "decision": "top_hold",
        "status": "available",
        "split_allowed": False,
        "handoff": "A11",
        "start_ms": 1000.0,
        "end_ms": 1600.0,
    }
    with_a04 = turn_candidates(
        hold_rep, hold_signals, strategy="extended", flex_evidence=a04
    )
    with_a04_resolution = resolve_phases(hold_rep, with_a04, next_rep=next_rep)
    top_holds = [
        phase for phase in with_a04_resolution.phases if phase.phase_type == "top_hold"
    ]
    hold_ok = (
        len(top_holds) == 1
        and with_a04_resolution.four_stage_complete
        and with_a04_resolution.status == "available"
        and with_a04_resolution.phases[0].end_ms == with_a04_resolution.phases[1].start_ms
        and with_a04_resolution.phases[1].end_ms == with_a04_resolution.phases[2].start_ms
        and with_a04_resolution.rest_interval is not None
        and with_a04_resolution.rest_interval.start_ms
        == with_a04_resolution.phases[2].end_ms
    )
    hold = {
        "evidence": "deterministic_synthetic",
        "without_a04": _phase_summary(no_a04_resolution),
        "with_a04_top_hold": _phase_summary(with_a04_resolution),
        "top_hold_phase_count": len(top_holds),
        "pass": bool(hold_ok),
    }

    missing_flex_resolution = resolve_phases(
        hold_rep,
        turn_candidates(hold_rep, _hold_signals(with_flex=False), strategy="extended"),
        next_rep=next_rep,
    )
    zero_rep = _rep(3000)
    original = _asymmetric_signals()
    zero_signals = {
        "imu": np.zeros_like(original["imu"][:300]),
        "flex": original["flex"],
    }
    zero_candidates = turn_candidates(zero_rep, zero_signals, strategy="extended")
    zero_resolution = resolve_phases(zero_rep, zero_candidates)
    occluded = ElbowTrajectory(
        t_ms=tuple(float(v) for v in range(0, 3001, 25)),
        elbow_angle_deg=tuple(None for _ in range(0, 3001, 25)),
        visible=tuple(False for _ in range(0, 3001, 25)),
        view="side",
        side="right",
        qualified=True,
        source_ids=("synthetic-video-1",),
    )
    zero_occluded_resolution = resolve_phases(zero_rep, zero_candidates, "curl", occluded)
    unclosed_rep = _rep(3500)
    unclosed_resolution = resolve_phases(
        unclosed_rep,
        turn_candidates(
            unclosed_rep, _hold_signals(rep_end=3500), strategy="extended"
        ),
    )

    failures = {
        "schema_version": "a11.minimal_failures_and_negative_controls.v1",
        "evidence_level": "deterministic_synthetic_negative_controls_not_device_failures",
        "known_algorithm_bias": {
            "name": "historical_fixed_20pct_to_80pct_window_late_on_asymmetric_rhythm",
            "minimal_input": {
                "rep": rep,
                "gyro_rad_s": "x=+1 for [0,1000) ms, x=-0.2 for [1000,6000) ms; other axes 0",
                "flex_adc": "linear knots (0,50),(1000,100),(1800,80),(6000,55)",
            },
            "expected_turn_ms_about": 1000.0,
            "historical_result_ms": baseline.candidate("axis_plus_flex").time_ms,
            "first_deviation_ms": baseline.candidate("axis_plus_flex").time_ms - 1000.0,
            "cause": "historical fixed candidate lower phase bound is 0.2 -> 1200 ms",
            "extended_result_ms": extended.candidate("adaptive_axis_plus_flex").time_ms,
        },
        "negative_controls": {
            "missing_flex": _phase_summary(missing_flex_resolution),
            "zero_motion_axis": {
                "candidate_status": zero_candidates.status,
                "axis_status": zero_candidates.axis.status,
                **_phase_summary(zero_resolution),
            },
            "occluded_vision_plus_zero_axis": _phase_summary(zero_occluded_resolution),
            "bottom_not_closed": _phase_summary(unclosed_resolution),
        },
        "pass": bool(
            missing_flex_resolution.four_stage_complete is False
            and missing_flex_resolution.phase("top_hold") is None
            and zero_resolution.status == "axis_degenerate"
            and zero_resolution.phases == ()
            and zero_occluded_resolution.status == "axis_degenerate"
            and zero_occluded_resolution.phases == ()
            and unclosed_resolution.four_stage_complete is False
            and unclosed_resolution.boundary("next_onset").time_ms is None
            and unclosed_resolution.rest_interval is None
        ),
    }

    # Explicit denominator / right edge / FLEX terminal-anchor check.
    edge_rep = _rep(37452)
    edge_rep["start_ms"] = 37000
    rng = np.random.default_rng(41)
    base_flex = np.arange(1900, dtype=float) + rng.uniform(0, 10, 1900)
    changed_flex = base_flex.copy()
    changed_flex[37460 // 20] = -99999.0
    imu = np.zeros((3800, 9))
    grid = build_grid(edge_rep, {"imu": imu, "flex": base_flex})
    changed_grid = build_grid(edge_rep, {"imu": imu, "flex": changed_flex})
    edge = {
        "rep_start_ms": 37000,
        "rep_end_ms": 37452,
        "denominator_ms": grid.diagnostics.denominator_ms,
        "last_t_ms": grid.diagnostics.last_t_ms,
        "last_phase": grid.diagnostics.last_phase,
        "expected_last_phase": 450.0 / 452.0,
        "flex_last_source_index": grid.diagnostics.flex_last_source_index,
        "flex_last_anchor_ms": grid.diagnostics.flex_anchor_last_ms,
        "flex_right_clamped_count": grid.diagnostics.flex_right_clamped_count,
        "flex_interpolated_unchanged_when_index_1873_changes": bool(
            np.array_equal(grid.flex_interpolated, changed_grid.flex_interpolated)
        ),
        "pass": bool(
            grid.diagnostics.last_t_ms == 37450.0
            and abs(grid.diagnostics.last_phase - 450.0 / 452.0) < 1e-15
            and grid.diagnostics.flex_anchor_last_ms == 37440.0
            and grid.diagnostics.flex_right_clamped_count == 1
            and np.array_equal(grid.flex_interpolated, changed_grid.flex_interpolated)
        ),
    }

    payload = {
        "schema_version": "a11.synthetic_checks.v1",
        "module_version": "A11-B4-R1",
        "evidence_level": "deterministic_synthetic_not_independent_measurement",
        "asymmetric_1s_up_5s_down": asymmetric,
        "top_hold_and_next_onset": hold,
        "phase_denominator_and_flex_terminal_anchor": edge,
        "pass": bool(asymmetric_ok and hold_ok and edge["pass"] and failures["pass"]),
    }
    (OUT / "synthetic_checks.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (OUT / "minimal_failures.json").write_text(
        json.dumps(failures, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
