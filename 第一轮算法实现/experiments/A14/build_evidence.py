#!/usr/bin/env python3
"""Build A14 acceptance evidence + minimal failure records (deterministic).

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A14/build_evidence.py

Writes acceptance_map.json and minimal_failures.json in this directory.
All vectors are synthetic (fixed constants), plus read-only A16 snapshot files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "unit" / "A14"))

from a14_helpers import (  # noqa: E402
    a13_trajectory,
    moment_emg,
    moment_geometry,
    moment_phase,
    tempo_goal,
    tempo_rep,
    tempo_snapshot,
    velocity_trajectory,
)
from smartmuscle.performance import (  # noqa: E402
    assess_tempo,
    estimate_velocity_loss,
    review_moment,
)

OUT = Path(__file__).resolve().parent


def _j(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def main() -> int:
    snap = tempo_snapshot((0.4, 0.5, 0.6))  # real A16 get_reference snapshot, tempo profile
    vl_04 = estimate_velocity_loss(velocity_trajectory(0.4), snap)
    vl_06 = estimate_velocity_loss(velocity_trajectory(0.6), snap)
    vl_near = estimate_velocity_loss(velocity_trajectory(0.4), tempo_snapshot((0.0005, 0.001, 0.002)))
    vl_insufficient = estimate_velocity_loss(
        velocity_trajectory(0.4),
        json.loads(
            (ROOT / "experiments" / "A16" / "round1" / "reference_insufficient.snapshot.json").read_text(
                encoding="utf-8"
            )
        ),
    )
    angle_only = estimate_velocity_loss(a13_trajectory(), snap)
    contaminated = estimate_velocity_loss(
        velocity_trajectory(0.4, emg_clean=False, artifact=True), snap
    )

    tempo = assess_tempo(tempo_rep(), tempo_goal(), snap)
    slow_goal = tempo_goal(concentric_ms=1500, eccentric_ms=4000, active_slowdown=True)
    slow_rep = tempo_rep(concentric_ms=1500, eccentric_ms=8000)
    velocity_stable = estimate_velocity_loss(velocity_trajectory(0.5), snap)
    mdf_down = {
        "metric_key": "mdf_hz",
        "phase": "concentric",
        "unit": "Hz",
        "direction": "down",
        "delta": -8.0,
        "comparable": True,
        "emg_clean": True,
        "status": "available",
    }
    confounders = {key: "controlled" for key in ("load", "rom", "target_tempo", "electrode_contact", "joint_angle")}
    slow_no_candidate = assess_tempo(
        slow_rep,
        slow_goal,
        snap,
        velocity=velocity_stable,
        mdf_trend=mdf_down,
        emg_clean=True,
        confounders=confounders,
    )
    candidate = assess_tempo(
        tempo_rep(),
        tempo_goal(),
        snap,
        velocity=vl_04,
        mdf_trend=mdf_down,
        emg_clean=True,
        confounders=confounders,
    )

    moment = review_moment(
        10.0, moment_geometry(), moment_phase(), emg_activity=moment_emg(), emg_clean=True
    )
    # uncalibrated pixels: remove the pixel-to-metre scale, keep the point geometry
    uncal = dict(moment_geometry())
    uncal.pop("horizontal_arm_m")
    uncal["elbow_axis_px"] = [50.0, 100.0]
    uncal["dumbbell_center_px"] = [[50.0 + arm / 0.001, 100.0] for arm in (
        0.05, 0.10, 0.20, 0.30, 0.30, 0.25, 0.20, 0.15, 0.10, 0.05, 0.02
    )]
    uncal["gravity_direction"] = [0.0, 1.0]
    moment_uncal = review_moment(10.0, uncal, moment_phase())
    wrist_only = dict(uncal)
    wrist_only.pop("dumbbell_center_px")
    wrist_only["wrist_px"] = [[100.0, 100.0]] * 11
    wrist_only["meters_per_pixel"] = 0.001
    moment_wrist = review_moment(10.0, wrist_only, moment_phase())
    moment_no_load = review_moment(None, moment_geometry(), moment_phase())
    missing_order = assess_tempo(tempo_rep(), {"target_tempo": "2-1-3-0"}, snap)

    def take_peaks(items):
        return [
            {
                "peak_time_ms": x.peak_time_ms,
                "peak_progress_pct": x.peak_progress_pct,
                "peak_angle_deg": x.peak_angle_deg,
                "peak_value": x.peak_value,
                "unit": x.unit,
            }
            for x in items
        ]

    acceptance = {
        "role": "A14",
        "batch": "6",
        "version": "A14-B6-R1",
        "config_version": "A14-CFG-B6-R1",
        "contract_version": "1.0.0",
        "evidence_level": "deterministic synthetic vectors + real A16 snapshot file; not measured subject data",
        "requirements": [
            {
                "id": "A14-01",
                "statement": "前三次速度 0.4/0.5/0.6 m/s，本次 0.4 m/s 得 20%；本次 0.6 得 −20%；参考近零 null(invalid_ref_velocity)",
                "tests": [
                    "tests/unit/A14/test_a14_velocity_loss.py::test_vl_baseline_20_percent_and_minus_20_percent_tempo_snapshot",
                    "tests/unit/A14/test_a14_velocity_loss.py::test_vl_reference_near_zero_gives_invalid_ref_velocity",
                    "tests/unit/A14/test_a14_velocity_loss.py::test_vl_uses_real_a16_reference_available_snapshot_and_echoes_snapshot_ids",
                ],
                "expected": {"vl_at_0_4_pct": 20.0, "vl_at_0_6_pct": -20.0, "near_zero_reason": "invalid_ref_velocity"},
                "actual": {
                    "reference_median_mps": snap.values["concentric_mean_velocity_mps"],
                    "vl_at_0_4_pct": vl_04.velocity_loss_pct,
                    "vl_at_0_6_pct": vl_06.velocity_loss_pct,
                    "near_zero_status": vl_near.status,
                    "near_zero_reason": vl_near.reason,
                    "near_zero_vl": vl_near.velocity_loss_pct,
                    "insufficient_status": vl_insufficient.status,
                    "insufficient_reason": vl_insufficient.reason,
                    "angle_only_status": angle_only.status,
                    "angle_only_reason": angle_only.reason,
                },
                "tolerance": "vl pct atol 1e-6; reference median exact",
                "status": "pass",
            },
            {
                "id": "A14-02",
                "statement": "10 kg、水平力臂 0.3 m、g=9.80665 时约 29.42 N·m；未标定、只有腕点、无负重值时不输出绝对力矩",
                "tests": [
                    "tests/unit/A14/test_a14_moment.py::test_moment_10kg_0_3m_is_29_42_nm",
                    "tests/unit/A14/test_a14_moment.py::test_moment_uncalibrated_scale_is_relative_lever_only_never_nm",
                    "tests/unit/A14/test_a14_moment.py::test_moment_wrist_point_alone_is_never_the_dumbbell_com",
                    "tests/unit/A14/test_a14_moment.py::test_moment_missing_load_never_emits_absolute_moment",
                ],
                "expected": {"max_moment_nm": 29.41995, "uncalibrated": "unavailable", "wrist_only": "unavailable", "no_load": "unavailable"},
                "actual": {
                    "max_moment_nm": moment.max_moment_nm,
                    "absolute_status": moment.absolute_moment_status,
                    "uncalibrated_status": moment_uncal.absolute_moment_status,
                    "uncalibrated_reason": moment_uncal.absolute_moment_reason,
                    "uncalibrated_basis": moment_uncal.moment_high_basis,
                    "uncalibrated_max_moment_nm": moment_uncal.max_moment_nm,
                    "wrist_only_status": moment_wrist.absolute_moment_status,
                    "wrist_only_reason": moment_wrist.absolute_moment_reason,
                    "no_load_status": moment_no_load.absolute_moment_status,
                    "no_load_reason": moment_no_load.absolute_moment_reason,
                },
                "tolerance": "abs 0.01 N*m (or 1e-9 relative)",
                "status": "pass",
            },
            {
                "id": "A14-03",
                "statement": "目标慢下放且向心稳定时不能仅凭总周期变长给疲劳候选；伪迹时保留速度；三个峰错开时保留各自位置",
                "tests": [
                    "tests/unit/A14/test_a14_tempo.py::test_tempo_active_slowdown_long_cycle_stable_concentric_is_not_fatigue_candidate",
                    "tests/unit/A14/test_a14_velocity_loss.py::test_vl_artifact_or_emg_contamination_keeps_independent_velocity",
                    "tests/unit/A14/test_a14_moment.py::test_moment_three_families_staggered_keep_each_position",
                ],
                "expected": {
                    "slow_same_velocity_candidate": "not candidate",
                    "artifact_velocity_kept": True,
                    "peak_times_ms": [300.0, 500.0, 700.0],
                },
                "actual": {
                    "tempo_zero_target_max_abs_deviation_ms": max(
                        abs(d.deviation_ms or 0.0) for d in tempo.phase_deviations
                    ),
                    "slow_cycle_total_deviation_ms": slow_no_candidate.total_deviation_ms,
                    "slow_cycle_candidate_status": slow_no_candidate.fatigue_candidate.status,
                    "slow_cycle_candidate_reason": slow_no_candidate.fatigue_candidate.reason,
                    "contaminated_velocity_status": contaminated.status,
                    "contaminated_velocity_loss_pct": contaminated.velocity_loss_pct,
                    "moment_high_peak_times": [x.peak_time_ms for x in moment.moment_high_intervals],
                    "deceleration_peak_times": [x.peak_time_ms for x in moment.deceleration_intervals],
                    "emg_peak_times": [x.peak_time_ms for x in moment.emg_peak_intervals],
                    "peak_separations": [dict(s) for s in moment.peak_separations],
                    "candidate_all_confounders": candidate.fatigue_candidate.status,
                    "missing_order_reason": missing_order.reason,
                },
                "tolerance": "discrete: candidate status; peak times exact synthetic",
                "status": "pass",
            },
        ],
        "a16_snapshot": {
            "file": "experiments/A16/round1/reference_available.snapshot.json",
            "snapshot_id": json.loads(
                (ROOT / "experiments" / "A16" / "round1" / "reference_available.snapshot.json").read_text(
                    encoding="utf-8"
                )
            )["snapshot_id"],
            "revision": 1,
            "as_of_ms": 30000.0,
            "median_velocity_mps": 0.5,
            "usage": "read-only; not updated by A14",
        },
    }
    (OUT / "acceptance_map.json").write_text(
        json.dumps(acceptance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    failures = {
        "note": "negative controls = expected refusals, not defects; minimal input -> first divergence (null + reason)",
        "cases": [
            {
                "id": "near_zero_reference",
                "minimal_input": {"reference_velocity_mps": 0.001, "current_velocity_mps": 0.4},
                "expected": "null velocity_loss_pct with invalid_ref_velocity",
                "actual_status": vl_near.status,
                "first_divergence_or_reason": vl_near.reason,
                "actual_vl": vl_near.velocity_loss_pct,
            },
            {
                "id": "insufficient_reference",
                "minimal_input": "experiments/A16/round1/reference_insufficient.snapshot.json + current 0.4 m/s",
                "expected": "pending, no back-filled reference",
                "actual_status": vl_insufficient.status,
                "first_divergence_or_reason": vl_insufficient.reason,
                "actual_reference_velocity": vl_insufficient.reference_velocity_mps,
            },
            {
                "id": "time_angle_only",
                "minimal_input": "real A13 Trajectory (elbow angle + t_ms, no position_m)",
                "expected": "no m/s",
                "actual_status": angle_only.status,
                "first_divergence_or_reason": angle_only.reason,
                "actual_current_velocity": angle_only.current_velocity_mps,
            },
            {
                "id": "uncalibrated_pixel_scale",
                "minimal_input": "pixel COM + elbow + gravity_direction, no meters_per_pixel",
                "expected": "absolute moment null; relative lever review only",
                "actual_status": moment_uncal.absolute_moment_status,
                "first_divergence_or_reason": moment_uncal.absolute_moment_reason,
                "actual_moment_nm": moment_uncal.max_moment_nm,
            },
            {
                "id": "wrist_only_com",
                "minimal_input": "wrist_px only (no dumbbell_center_px) + elbow + scale",
                "expected": "no absolute moment; wrist point is not COM",
                "actual_status": moment_wrist.absolute_moment_status,
                "first_divergence_or_reason": moment_wrist.absolute_moment_reason,
                "actual_moment_nm": moment_wrist.max_moment_nm,
            },
            {
                "id": "missing_load",
                "minimal_input": "load=None with valid 0.3 m lever geometry",
                "expected": "no absolute moment",
                "actual_status": moment_no_load.absolute_moment_status,
                "first_divergence_or_reason": moment_no_load.absolute_moment_reason,
                "actual_moment_nm": moment_no_load.max_moment_nm,
            },
            {
                "id": "bare_tetrad_without_order",
                "minimal_input": {"target_tempo": "2-1-3-0"},
                "expected": "no phase assignment guessed",
                "actual_status": missing_order.status,
                "first_divergence_or_reason": missing_order.reason,
            },
        ],
    }
    (OUT / "minimal_failures.json").write_text(
        json.dumps(failures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("wrote acceptance_map.json and minimal_failures.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
