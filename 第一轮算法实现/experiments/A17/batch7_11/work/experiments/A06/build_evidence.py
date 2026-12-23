#!/usr/bin/env python3
"""Build ``minimal_failures.json`` (negative / edge-input evidence) for A06.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A06/build_evidence.py

Every case is computed by calling the real A06 functions with a small synthetic
input.  The state-machine cases use a labelled **test double** quaternion
backend (constant identity) because the optional official ``vqf`` package is
not installed; the test double is never part of the package or a model.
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
    OrientationState,
    describe_orientation,
    quaternion_from_axis_angle,
    review_class,
    update_imu,
    vqf_availability,
)
from smartmuscle.orientation.vqf_adapter import BackendSelection  # noqa: E402

OUT = Path(__file__).resolve().parent
G0 = 9.80665


class _ConstBackend:
    """TEST DOUBLE ONLY: returns identity quaternion, records inputs."""

    def __init__(self):
        self.q = (1.0, 0.0, 0.0, 0.0)
        self.gyro_seen = []
        self.mag_seen = []

    def update_gyro(self, g, dt):
        self.gyro_seen.append((list(g), dt))

    def update_acc(self, a, dt):
        pass

    def update_mag(self, m, dt):
        self.mag_seen.append(list(m))

    def get_quaternion(self):
        return self.q

    def get_bias_estimate(self):
        return (0.0, 0.0, 0.0)


_SELECTIONS = []


def _factory(config, *, bias_estimation_enabled=True):
    b = _ConstBackend()
    sel = BackendSelection(
        backend=b,
        available=True,
        backend_name="test_double_not_vqf",
        backend_version="test-only",
        reason=None,
        bias_estimation_controllable=True,
    )
    _SELECTIONS.append({"bias_estimation_enabled": bias_estimation_enabled, "backend": b})
    return sel


def _state():
    return OrientationState(backend_factory=_factory)


def _sample(t, *, gyro=(0.0, 0.0, 0.0), acc=(0.0, 0.0, G0), mag=None, index=None, mag_valid=None):
    s = {
        "device_id": "dev-a06-evidence",
        "clock_segment_id": "clk-a06-evidence",
        "t_ms": float(t),
        "gyro_rad_s": list(gyro),
        "acc_m_s2": list(acc),
    }
    if index is not None:
        s["sample_index"] = int(index)
    if mag is not None:
        s["mag_uT"] = list(mag)
    if mag_valid is not None:
        s["mag_valid"] = bool(mag_valid)
    return s


def _o(o):
    return {
        "t_ms": o.t_ms,
        "status": o.status,
        "reason": o.reason,
        "reasons": list(o.reasons),
        "quality": o.quality,
        "warmup": o.warmup,
        "warmup_progress": o.warmup_progress,
        "duplicate": o.duplicate,
        "out_of_order": o.out_of_order,
        "quaternion_wxyz": o.quaternion_wxyz,
        "mag_state": o.mag_state,
        "mag_used": o.mag_used,
        "six_axis": o.six_axis,
        "bias_source": o.bias_source,
        "dropped_samples": o.dropped_samples,
        "rejected_mag_samples": o.rejected_mag_samples,
    }


def main() -> int:
    cases = []

    # 1. default (official) VQF backend missing -> honest unavailable + gravity ref
    st = OrientationState()
    for i in range(30):
        o = update_imu(_sample(i * 10.0, index=i), st, None)
    cases.append(
        {
            "case": "vqf_backend_unavailable",
            "input": "30 x 10 ms rest samples (gyro=0, acc=(0,0,9.80665)), default (official vqf) backend",
            "expected": "status=unavailable reason=vqf_backend_unavailable quaternion=null quality=0; gravity_reference.valid=true",
            "actual": {**_o(o), "gravity_valid": o.gravity_reference.valid if o.gravity_reference else None},
            "vqf_availability": vqf_availability(),
        }
    )

    # 2. gap -> warm-up reset, no confidence continuation
    st = _state()
    for i in range(25):
        o = update_imu(_sample(i * 10.0, index=i), st, None)
    before = o.status
    o = update_imu(_sample(400.0, index=25), st, None)
    cases.append(
        {
            "case": "gap_reset_no_confidence_continuation",
            "input": "25 warm samples (t=0..240, available) then a sample at t=400 ms (dt=160 > max_gap 50)",
            "expected": "before=available; after: status=pending, warmup=true, quality=0, reasons include gap_reset+warmup, dropped_samples=15",
            "actual": {"before_status": before, **_o(o)},
        }
    )

    # 3. duplicate ignored
    st = _state()
    for i in range(30):
        o = update_imu(_sample(i * 10.0, index=i), st, None)
    n_before = st.status()[0]["total_samples"]
    o = update_imu(_sample(290.0, index=29), st, None)
    cases.append(
        {
            "case": "duplicate_sample_ignored",
            "input": "after 30 accepted samples, re-deliver the last message (t=290 ms, sample_index=29)",
            "expected": "duplicate=true, reason=duplicate_sample_ignored, total_samples stays 30, quaternion equals previous",
            "actual": {**_o(o), "total_samples_after": st.status()[0]["total_samples"], "total_samples_before": n_before},
        }
    )

    # 4. out-of-order ignored
    st = _state()
    for i in range(30):
        o = update_imu(_sample(i * 10.0, index=i), st, None)
    prev_t = st.status()[0]["last_t_ms"]
    o = update_imu(_sample(280.0, index=28), st, None)
    cases.append(
        {
            "case": "out_of_order_sample_ignored",
            "input": "after t=290 ms, an older message t=280 ms sample_index=28",
            "expected": "out_of_order=true, status=unavailable, reason=out_of_order_sample_ignored, state last_t stays 290",
            "actual": {**_o(o), "state_last_t_after": st.status()[0]["last_t_ms"], "state_last_t_before": prev_t},
        }
    )

    # 5. magnetic disturbance -> reject -> reacquire
    st = _state()
    mag = (20.0, -10.0, 30.0)
    for i in range(30):
        o = update_imu(_sample(i * 10.0, mag=mag, index=i), st, None)
    used_before = len(_SELECTIONS[-1]["backend"].mag_seen)
    o = update_imu(_sample(300.0, mag=(200.0, -100.0, 300.0), index=30), st, None)
    rejected = o
    streak = []
    for k in range(1, 6):
        streak.append(update_imu(_sample(300.0 + k * 10.0, mag=mag, index=30 + k), st, None).mag_state)
    cases.append(
        {
            "case": "magnetic_disturbance_rejected_then_reacquired",
            "input": "30 samples mag=(20,-10,30) uT (~37.4 uT) then a sudden jump to (200,-100,300) uT (~374 uT), then 5 good samples",
            "expected": "jump -> mag_state=rejected_disturbance, six_axis=true, not fed to backend; 4x reacquiring then used",
            "actual": {
                "used_before_mag_calls": used_before,
                "after_jump": _o(rejected),
                "streak_states": streak,
                "mag_calls_after_reacquire_cycle": len(_SELECTIONS[-1]["backend"].mag_seen),
            },
        }
    )

    # 6. magnetic removal -> six axis
    st = _state()
    for i in range(30):
        o = update_imu(_sample(i * 10.0, mag=mag, index=i), st, None)
    o = update_imu(_sample(300.0, mag_valid=False, index=30), st, None)
    cases.append(
        {
            "case": "magnetic_removed_falls_back_to_six_axis",
            "input": "warm 9-axis stream then mag_valid=false",
            "expected": "mag_state=missing, mag_used=false, six_axis=true, attitude still available (6-axis)",
            "actual": _o(o),
        }
    )

    # 7. zero rotation axis -> null
    n = 60
    t = [i * 10.0 for i in range(n)]
    qs = [(1.0, 0.0, 0.0, 0.0)] * n
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 600.0},
        {"t_ms": t, "quaternion_wxyz": [list(q) for q in qs], "quality": [1.0] * n},
        calibration={"mount_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]},
    )
    cases.append(
        {
            "case": "zero_rotation_axis_null",
            "input": "constant identity quaternion trajectory over 600 ms (zero rotation)",
            "expected": "rotation_angle_deg=0; rotation_axis_world=null; axis_gravity_angle_deg=null; axis_reason=null_rotation_axis_low_motion; motion_level=low",
            "actual": {
                "status": f.status,
                "mode": f.mode,
                "rotation_angle_deg": f.rotation_angle_deg,
                "rotation_axis_world": f.rotation_axis_world,
                "axis_gravity_angle_deg": f.axis_gravity_angle_deg,
                "axis_reason": f.axis_reason,
                "motion_level": f.motion_level,
                "reasons": list(f.reasons),
            },
        }
    )

    # 8. low motion amplitude
    q_small = quaternion_from_axis_angle((0.0, 0.0, 1.0), math.radians(2.0))
    qs = [(1.0, 0.0, 0.0, 0.0)] * (n // 2) + [q_small] * (n // 2)
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 600.0},
        {"t_ms": t, "quaternion_wxyz": [list(q) for q in qs], "quality": [1.0] * n},
        calibration={"mount_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]},
    )
    cases.append(
        {
            "case": "low_motion_amplitude_axis_null",
            "input": "known 2 deg rotation (< min_rotation_angle_deg 5)",
            "expected": "rotation_angle_deg=2; motion_level=low; axis=null; axis_reason=null_rotation_axis_low_motion",
            "actual": {
                "status": f.status,
                "rotation_angle_deg": f.rotation_angle_deg,
                "motion_level": f.motion_level,
                "rotation_axis_world": f.rotation_axis_world,
                "axis_gravity_angle_deg": f.axis_gravity_angle_deg,
                "axis_reason": f.axis_reason,
                "reasons": list(f.reasons),
            },
        }
    )

    # 9. missing mount reference -> sensor-only quantities
    q90 = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    qs = [(1.0, 0.0, 0.0, 0.0)] * (n // 2) + [q90] * (n // 2)
    f = describe_orientation(
        {"start_ms": 0.0, "end_ms": 600.0},
        {"t_ms": t, "quaternion_wxyz": [list(q) for q in qs], "quality": [1.0] * n},
        calibration=None,
    )
    cases.append(
        {
            "case": "missing_mount_reference_sensor_only",
            "input": "known 90 deg trajectory, calibration=None",
            "expected": "mount_used=false; start/end tilt=null, tilt_reason=mount_reference_unavailable; rotation axis/angle still reported",
            "actual": {
                "status": f.status,
                "mount_used": f.mount_used,
                "start_tilt_deg": f.start_tilt_deg,
                "end_tilt_deg": f.end_tilt_deg,
                "tilt_reason": f.tilt_reason,
                "rotation_axis_world": f.rotation_axis_world,
                "rotation_angle_deg": f.rotation_angle_deg,
                "reasons": list(f.reasons),
            },
        }
    )

    # 10. review default keep; negative-gain policy cannot override
    feats = dict(f.to_dict(), mount_used=True, start_tilt_deg=0.0, end_tilt_deg=90.0,
                 tilt_reason=None, peak_tilt_deg=80.0, quality=1.0, coverage=1.0,
                 motion_level="adequate")
    rv = review_class(feats, {"predicted_class": "bench", "status": "available"})
    cases.append(
        {
            "case": "review_default_keeps_initial",
            "input": "available pose features + initial predicted_class=bench; no policy",
            "expected": "status=advisory, reason=review_rule_not_frozen, recommended_class=bench, applied=false, override_enabled=false",
            "actual": rv.to_dict(),
        }
    )
    policy = {
        "policy_version": "A06-EVIDENCE-NEGATIVE-GAIN",
        "frozen": True,
        "rule": {
            "kind": "tilt_threshold",
            "feature": "peak_tilt_deg",
            "threshold_deg": 56.7,
            "above_class": "shoulder_press",
            "below_class": "bench",
        },
        "gain_report": {
            "same_fold": True,
            "same_segments": True,
            "truth_fields_used_for_routing": False,
            "n_reviewable": 1239,
            "corrected": 28,
            "new_wrong": 400,
            "net_gain": -372,
            "coverage": 0.3454398708635997,
            "evidence_level": "historical_saved_prediction_loso_gravity_reference_only",
        },
    }
    rv2 = review_class(feats, {"predicted_class": "bench", "status": "available"}, policy=policy)
    cases.append(
        {
            "case": "review_negative_gain_no_override",
            "input": "same features; frozen threshold rule with historical gain corrected=28 new_wrong=400 net_gain=-372",
            "expected": "class_conflict=true (pose says shoulder_press); recommended_class=bench (initial kept); override_enabled=false; applied=false; reason=no_positive_net_gain",
            "actual": rv2.to_dict(),
        }
    )

    # 11. truth-like fields ignored
    polluted = review_class(
        dict(feats, true_class="shoulder_press", label="shoulder_press", subject="SIM01", fold="fold-SIM01"),
        {"predicted_class": "bench", "status": "available", "true_class": "shoulder_press", "label": "shoulder_press"},
    )
    cases.append(
        {
            "case": "truth_fields_ignored",
            "input": "features/initial polluted with true_class/label/subject/fold",
            "expected": "recommended_class=bench, identical to the unpolluted default result",
            "actual": {
                "same_as_unpolluted": polluted.to_dict() == rv.to_dict(),
                "recommended_class": polluted.recommended_class,
                "applied": polluted.applied,
            },
        }
    )

    OUT.joinpath("minimal_failures.json").write_text(
        json.dumps({"schema": "a06.minimal_failures.v1", "cases": cases}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(cases)} cases to minimal_failures.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
