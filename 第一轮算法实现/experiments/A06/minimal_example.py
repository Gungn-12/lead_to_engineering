#!/usr/bin/env python3
"""A06 minimal fixed-input example (synthetic). Run from E:

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A06/minimal_example.py

It demonstrates the three public entries:

* ``update_imu`` with the default (official VQF) backend: the optional ``vqf``
  package is not installed in this environment, so the honest result is
  ``status='unavailable', reason='vqf_backend_unavailable'`` while the
  accelerometer gravity reference is still produced;
* ``describe_orientation`` on (a) a synthetic known 90-degree quaternion
  trajectory (geometry path) and (b) the gravity-reference trajectory;
* ``review_class``: default keeps the initial A10 class; a frozen rule with a
  negative historical gain report still cannot enable an override.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.orientation import (  # noqa: E402
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    OrientationState,
    describe_orientation,
    quaternion_from_axis_angle,
    review_class,
    update_imu,
    vqf_availability,
)

OUT = Path(__file__).resolve().parent
G0 = 9.80665
MOUNT = {"mount_matrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]}


def main() -> int:
    out: dict = {
        "algorithm_version": ALGORITHM_VERSION,
        "config_version": CONFIG_VERSION,
        "contract_version": "1.0.0",
        "vqf_availability": vqf_availability(),
    }

    # 1. default backend (official vqf) is unavailable -> honest report
    state = OrientationState()
    orientation = None
    for i in range(40):
        orientation = update_imu(
            {
                "device_id": "dev-a06-example",
                "clock_segment_id": "clk-a06-example",
                "t_ms": i * 10.0,
                "gyro_rad_s": [0.0, 0.0, 0.0],
                "acc_m_s2": [0.0, 0.0, G0],
                "sample_index": i,
            },
            state,
            None,
        )
    assert orientation is not None
    out["step1_update_imu_default_backend"] = {
        "status": orientation.status,
        "reason": orientation.reason,
        "quaternion_wxyz": orientation.quaternion_wxyz,
        "quality": orientation.quality,
        "gravity_reference": None
        if orientation.gravity_reference is None
        else orientation.gravity_reference.to_dict(),
    }

    # 2. gravity-reference features from the same (vqf-less) trajectory
    g = describe_orientation({"start_ms": 0.0, "end_ms": 400.0, "rep_id": "rep-rest"}, state.trajectory())
    out["step2_gravity_reference_features"] = {
        "status": g.status,
        "mode": g.mode,
        "peak_tilt_deg": g.peak_tilt_deg,
        "gravity_change_deg": g.gravity_change_deg,
        "start_up_sensor": g.start_up_sensor,
        "rotation_axis_world": g.rotation_axis_world,
        "axis_reason": g.axis_reason,
        "motion_level": g.motion_level,
        "reasons": list(g.reasons),
    }

    # 3. synthetic KNOWN rotation trajectory (geometry path, NOT a VQF output)
    n = 100
    t = [i * 10.0 for i in range(n)]
    q90 = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    qs = [(1.0, 0.0, 0.0, 0.0)] * 50 + [q90] * 50
    traj = {
        "t_ms": t,
        "quaternion_wxyz": [list(q) for q in qs],
        "quality": [1.0] * n,
    }
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0, "rep_id": "rep-known-90deg"},
        traj,
        calibration=MOUNT,
    )
    out["step3_known_90deg_quaternion_features"] = {
        "status": f.status,
        "mode": f.mode,
        "rotation_angle_deg": f.rotation_angle_deg,
        "rotation_axis_world": f.rotation_axis_world,
        "axis_gravity_angle_deg": f.axis_gravity_angle_deg,
        "start_tilt_deg": f.start_tilt_deg,
        "end_tilt_deg": f.end_tilt_deg,
        "long_axis_world_end": f.trajectory["long_axis_world"][-1],
        "mount_used": f.mount_used,
        "motion_level": f.motion_level,
    }
    assert f.status == "available" and f.mode == "quaternion"
    assert f.end_tilt_deg is not None and abs(f.end_tilt_deg - 90.0) < 1e-9
    assert f.start_tilt_deg is not None and abs(f.start_tilt_deg) < 1e-9
    assert abs(f.trajectory["long_axis_world"][-1][0] - 1.0) < 1e-9

    # 4. default review: keep the initial A10 class, advisory only
    initial = {"predicted_class": "bench", "status": "available"}
    rv = review_class(f, initial)
    out["step4_review_default"] = {
        k: rv.to_dict()[k]
        for k in (
            "status",
            "reason",
            "initial_class",
            "recommended_class",
            "pose_class",
            "eligible",
            "class_conflict",
            "applied",
            "override_enabled",
        )
    }
    assert rv.recommended_class == "bench" and rv.applied is False and rv.override_enabled is False

    # 5. a frozen threshold rule with the real NEGATIVE historical gain report
    #    still cannot enable an override (fail closed).
    rep_path = OUT / "historical_gain_report.json"
    policy = {
        "policy_version": "A06-HISTORICAL-THRESHOLD-CANDIDATE-B5",
        "frozen": True,
        "rule": {
            "kind": "tilt_threshold",
            "feature": "peak_tilt_deg",
            "threshold_deg": 56.7,
            "above_class": "shoulder_press",
            "below_class": "bench",
            "min_quality": 0.5,
            "min_coverage": 0.5,
        },
    }
    if rep_path.exists():
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        cand = rep["ungated_candidate_rule_counterfactual"]
        policy["gain_report"] = {
            "same_fold": True,
            "same_segments": True,
            "truth_fields_used_for_routing": False,
            "n_reviewable": cand["n_reviewable"],
            "corrected": cand["corrected"],
            "new_wrong": cand["new_wrong"],
            "net_gain": cand["net_gain"],
            "coverage": cand["coverage"],
            "evidence_level": "historical_saved_prediction_loso_gravity_reference_only",
        }
    # synthetic pose-feature mapping with a high peak tilt (interface demo only)
    hi_dict = dict(f.to_dict(), peak_tilt_deg=80.0)
    rv2 = review_class(hi_dict, initial, policy=policy)
    out["step5_review_frozen_rule_negative_gain"] = {
        k: rv2.to_dict()[k]
        for k in (
            "status",
            "reason",
            "initial_class",
            "recommended_class",
            "pose_class",
            "class_conflict",
            "eligible",
            "applied",
            "override_enabled",
        )
    }

    (OUT / "minimal_example_output.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
