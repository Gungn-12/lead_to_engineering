#!/usr/bin/env python3
"""A14 minimal example (deterministic synthetic inputs; run from E).

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A14/minimal_example.py

Reads the real A16 batch-6 round-1 `reference_available.snapshot.json` as a
read-only history snapshot (as_of=30000, revision=1, median velocity 0.5 m/s)
and writes `minimal_example_output.json` next to this script.  Nothing here
is measured subject data.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.performance import (  # noqa: E402
    assess_tempo,
    estimate_velocity_loss,
    review_moment,
)

OUT = Path(__file__).resolve().parent
SNAPSHOT_PATH = ROOT / "experiments" / "A16" / "round1" / "reference_available.snapshot.json"


def velocity_trajectory(velocity_mps: float) -> dict:
    t_ms = [1000.0 + i * 100.0 for i in range(11)]
    position_m = [velocity_mps * (t - 1000.0) / 1000.0 for t in t_ms]
    return {
        "trajectory_id": f"veltraj-{velocity_mps}",
        "rep_id": "rep-current",
        "session_id": "session-demo-a16",
        "set_id": "set-1",
        "revision": 1,
        "t_ms": t_ms,
        "position_m": position_m,
        "valid": [True] * 11,
        "concentric_sign": 1,
        "measurement_method": "encoder_linear",
        "measurement_definition": "encoder_mean_velocity.v1",
        "coordinate_definition": "vertical linear encoder axis, origin at bottom rest, upward positive",
        "displacement_definition": "signed displacement along the encoder axis from the phase start",
        "concentric": {"start_ms": 1000.0, "end_ms": 2000.0},
        "source_ids": ["encoder-1"],
    }


def tempo_rep() -> dict:
    return {
        "rep_id": "rep-current",
        "session_id": "session-demo-a16",
        "set_id": "set-1",
        "revision": 1,
        "phases": [
            {"phase_type": "concentric", "start_ms": 1000.0, "end_ms": 3000.0,
             "status": "available", "confidence": 0.8},
            {"phase_type": "top_hold", "start_ms": 3000.0, "end_ms": 3000.0,
             "status": "available", "confidence": 0.5},
            {"phase_type": "eccentric", "start_ms": 3000.0, "end_ms": 6000.0,
             "status": "available", "confidence": 0.8},
        ],
        "rest_interval": {"start_ms": 6000.0, "end_ms": 6000.0, "status": "available",
                          "confidence": 0.4},
        "source_ids": ["imu-1"],
    }


def tempo_goal() -> dict:
    return {
        "target_tempo": "concentric=2000ms|eccentric=3000ms|top=0ms|bottom=0ms",
        "active_slowdown": False,
    }


MOMENT_T = [i * 100.0 for i in range(11)]
MOMENT_ARM_M = [0.05, 0.10, 0.20, 0.30, 0.30, 0.25, 0.20, 0.15, 0.10, 0.05, 0.02]
MOMENT_ANGLES = [30.0, 45.0, 60.0, 95.0, 120.0, 121.0, 138.0, 145.0, 180.0, 185.0, 210.0]
MOMENT_EMG_UV = [5.0, 5.0, 5.0, 10.0, 20.0, 30.0, 60.0, 80.0, 20.0, 5.0, 5.0]


def moment_geometry() -> dict:
    return {
        "t_ms": list(MOMENT_T),
        "horizontal_arm_m": list(MOMENT_ARM_M),
        "elbow_angle_deg": list(MOMENT_ANGLES),
        "action": "curl",
        "camera_fixed": True,
        "plane": "sagittal",
        "speed_class": "slow",
        "source_ids": ["cal-video-1"],
    }


def moment_phase() -> list:
    return [{"phase_type": "concentric", "start_ms": 0.0, "end_ms": 1000.0,
             "status": "available", "confidence": 0.9}]


def moment_emg() -> dict:
    return {"t_ms": list(MOMENT_T), "value_uv": list(MOMENT_EMG_UV),
            "unit": "uV", "emg_clean": True, "source_ids": ["emg-1"]}


def pixel_geometry_uncalibrated() -> dict:
    elbow = [50.0, 100.0]
    com = [[50.0 + m / 0.001, 100.0] for m in MOMENT_ARM_M]
    return {
        "t_ms": list(MOMENT_T),
        "dumbbell_center_px": com,
        "elbow_axis_px": elbow,
        "gravity_direction": [0.0, 1.0],
        "elbow_angle_deg": list(MOMENT_ANGLES),
        "action": "curl",
        "camera_fixed": True,
        "plane": "sagittal",
        "speed_class": "slow",
    }


def main() -> int:
    snapshot = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    before = copy.deepcopy(snapshot)

    vl_04 = estimate_velocity_loss(velocity_trajectory(0.4), snapshot)
    vl_06 = estimate_velocity_loss(velocity_trajectory(0.6), snapshot)

    tempo = assess_tempo(tempo_rep(), tempo_goal(), snapshot)

    moment = review_moment(
        10.0, moment_geometry(), moment_phase(), emg_activity=moment_emg(), emg_clean=True
    )
    moment_uncal = review_moment(10.0, pixel_geometry_uncalibrated(), moment_phase())

    near_zero_snapshot = copy.deepcopy(snapshot)
    near_zero_snapshot["values"]["concentric_mean_velocity_mps"] = 0.001
    invalid_ref = estimate_velocity_loss(velocity_trajectory(0.4), near_zero_snapshot)

    assert snapshot == before, "A14 must not mutate the A16 read-only snapshot"

    out = {
        "evidence": "synthetic fixed vectors + real A16 snapshot file; not measured data",
        "snapshot_input": {
            "path": "experiments/A16/round1/reference_available.snapshot.json",
            "snapshot_id": snapshot["snapshot_id"],
            "revision": snapshot["revision"],
            "as_of_ms": snapshot["as_of_ms"],
            "value_median_mps": snapshot["values"]["concentric_mean_velocity_mps"],
        },
        "velocity_loss_0_4": {
            "status": vl_04.status,
            "current_velocity_mps": vl_04.current_velocity_mps,
            "reference_velocity_mps": vl_04.reference_velocity_mps,
            "velocity_loss_pct": vl_04.velocity_loss_pct,
            "signed_delta_mps": vl_04.signed_delta_mps,
            "reference_snapshot_id": vl_04.reference.snapshot_id,
            "reference_revision": vl_04.reference.revision,
            "as_of_ms": vl_04.reference.as_of_ms,
            "warnings": list(vl_04.warnings),
        },
        "velocity_loss_0_6": {
            "status": vl_06.status,
            "velocity_loss_pct": vl_06.velocity_loss_pct,
            "signed_delta_mps": vl_06.signed_delta_mps,
        },
        "velocity_loss_near_zero_ref": {
            "status": invalid_ref.status,
            "reason": invalid_ref.reason,
            "velocity_loss_pct": invalid_ref.velocity_loss_pct,
            "reference_velocity_mps": invalid_ref.reference_velocity_mps,
        },
        "tempo": {
            "status": tempo.status,
            "target_tempo": tempo.target_tempo,
            "phase_deviations": [
                {
                    "phase": d.phase,
                    "target_ms": d.target_ms,
                    "observed_ms": d.observed_ms,
                    "deviation_ms": d.deviation_ms,
                    "deviation_pct": d.deviation_pct,
                    "deviation_pct_reason": d.deviation_pct_reason,
                }
                for d in tempo.phase_deviations
            ],
            "total_deviation_ms": tempo.total_deviation_ms,
            "total_deviation_pct": tempo.total_deviation_pct,
            "active_slowdown": tempo.active_slowdown,
            "fatigue_candidate": tempo.fatigue_candidate.to_dict(),
            "warnings": list(tempo.warnings),
        },
        "moment": {
            "status": moment.status,
            "absolute_moment_status": moment.absolute_moment_status,
            "max_moment_nm": moment.max_moment_nm,
            "moment_high": [
                {"peak_time_ms": x.peak_time_ms, "peak_progress_pct": x.peak_progress_pct,
                 "peak_angle_deg": x.peak_angle_deg, "peak_value": x.peak_value, "unit": x.unit}
                for x in moment.moment_high_intervals
            ],
            "deceleration": [
                {"start_ms": x.start_ms, "end_ms": x.end_ms, "peak_time_ms": x.peak_time_ms,
                 "peak_progress_pct": x.peak_progress_pct, "peak_angle_deg": x.peak_angle_deg,
                 "peak_value": x.peak_value, "unit": x.unit}
                for x in moment.deceleration_intervals
            ],
            "emg": [
                {"start_ms": x.start_ms, "end_ms": x.end_ms, "peak_time_ms": x.peak_time_ms,
                 "peak_progress_pct": x.peak_progress_pct, "peak_value": x.peak_value,
                 "unit": x.unit}
                for x in moment.emg_peak_intervals
            ],
            "peak_separations": [dict(s) for s in moment.peak_separations],
            "disclaimer": moment.disclaimer,
        },
        "moment_uncalibrated_relative_only": {
            "status": moment_uncal.status,
            "absolute_moment_status": moment_uncal.absolute_moment_status,
            "absolute_moment_reason": moment_uncal.absolute_moment_reason,
            "max_moment_nm": moment_uncal.max_moment_nm,
            "moment_high_basis": moment_uncal.moment_high_basis,
            "moment_high_peak_time_ms": [
                x.peak_time_ms for x in moment_uncal.moment_high_intervals
            ],
            "moment_high_peak_relative_lever": [
                x.peak_relative_lever for x in moment_uncal.moment_high_intervals
            ],
        },
    }

    text = json.dumps(out, ensure_ascii=False, indent=2)
    (OUT / "minimal_example_output.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
