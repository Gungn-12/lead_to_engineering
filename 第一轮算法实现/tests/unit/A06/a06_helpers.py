"""A06 测试替身构造器（仅 tests/unit/A06 内使用，全部为合成数据）。

* ``IntegratingTestBackend`` 是**测试替身**：用陀螺角增量做四元数积分，不是 VQF，
  不进入正式包/模型目录，只用于驱动状态机（warm-up / 缺口 / 偏置协调 / 磁门控）。
* ``make_calibration_record`` 产生 A01 schema 可验证的 A04-style calibration 记录
  （只填 A06 消费的 `channels.gyro` 与 `channels.mount.rotation`）。
* 所有数值都是构造值，不是实测或历史结果。
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from smartmuscle.orientation import (
    OrientationState,
    quaternion_from_axis_angle,
    quaternion_multiply,
)
from smartmuscle.orientation.vqf_adapter import BackendSelection

G0 = 9.80665
DEVICE = "dev-a06-test"
CLOCK = "clk-a06-test"
SESSION = "sess-a06-test"


class IntegratingTestBackend:
    """TEST DOUBLE ONLY — dead-reckoning quaternion integration (not VQF)."""

    backend_name = "test_double_not_vqf"

    def __init__(self, config: Mapping[str, Any] | None = None, *, bias_estimation_enabled: bool = True) -> None:
        self.config = config or {}
        self.bias_estimation_enabled = bias_estimation_enabled
        self.q: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0)
        self.gyro_seen: list[tuple[tuple[float, float, float], float]] = []
        self.acc_seen: list[tuple[tuple[float, float, float], float]] = []
        self.mag_seen: list[tuple[tuple[float, float, float], float]] = []
        self.bias_estimate_seen: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def update_gyro(self, gyro_rad_s, dt_s: float) -> None:
        g = tuple(float(x) for x in gyro_rad_s)
        self.gyro_seen.append((g, float(dt_s)))
        n = math.sqrt(g[0] ** 2 + g[1] ** 2 + g[2] ** 2)
        if n > 1e-15:
            dq = quaternion_from_axis_angle(g, n * float(dt_s))
            q = quaternion_multiply(self.q, dq)
            nn = math.sqrt(sum(c * c for c in q))
            self.q = tuple(c / nn for c in q)  # type: ignore[assignment]

    def update_acc(self, acc_m_s2, dt_s: float) -> None:
        self.acc_seen.append((tuple(float(x) for x in acc_m_s2), float(dt_s)))

    def update_mag(self, mag_uT, dt_s: float) -> None:
        self.mag_seen.append((tuple(float(x) for x in mag_uT), float(dt_s)))

    def get_quaternion(self):
        return self.q

    def get_bias_estimate(self):
        return self.bias_estimate_seen


def make_factory(
    *,
    controllable: bool = True,
    available: bool = True,
    reason: str | None = None,
    created: list | None = None,
):
    """Return a ``backend_factory(config, *, bias_estimation_enabled)``."""

    def factory(config, *, bias_estimation_enabled: bool = True):
        if created is not None:
            created.append({"config": config, "bias_estimation_enabled": bias_estimation_enabled})
        if not available:
            return BackendSelection(
                backend=None,
                available=False,
                backend_name="test_double_not_vqf",
                backend_version="test-only",
                reason=reason or "vqf_backend_unavailable",
                bias_estimation_controllable=False,
            )
        backend = IntegratingTestBackend(config, bias_estimation_enabled=bias_estimation_enabled)
        return BackendSelection(
            backend=backend,
            available=True,
            backend_name="test_double_not_vqf",
            backend_version="test-only",
            reason=None,
            bias_estimation_controllable=controllable,
        )

    return factory


def make_state(config: Mapping[str, Any] | None = None, **factory_kwargs) -> OrientationState:
    return OrientationState(config, backend_factory=make_factory(**factory_kwargs))


def make_sample(
    t_ms: float,
    *,
    gyro=(0.0, 0.0, 0.0),
    acc=(0.0, 0.0, G0),
    mag=None,
    mag_valid: bool | None = None,
    index: int | None = None,
    device_id: str = DEVICE,
    clock_segment_id: str = CLOCK,
    session_id: str | None = None,
    source_ids: tuple[str, ...] = ("imu-a06-test",),
) -> dict[str, Any]:
    sample: dict[str, Any] = {
        "device_id": device_id,
        "clock_segment_id": clock_segment_id,
        "t_ms": float(t_ms),
        "gyro_rad_s": list(gyro),
        "acc_m_s2": list(acc),
        "source_ids": list(source_ids),
    }
    if index is not None:
        sample["sample_index"] = int(index)
    if mag is not None:
        sample["mag_uT"] = list(mag)
    if mag_valid is not None:
        sample["mag_valid"] = bool(mag_valid)
    if session_id is not None:
        sample["session_id"] = session_id
    return sample


def feed_rest(
    state: OrientationState,
    n: int = 40,
    *,
    start_ms: float = 0.0,
    dt_ms: float = 10.0,
    calibration: Any = None,
    acc=(0.0, 0.0, G0),
    gyro=(0.0, 0.0, 0.0),
    mag=None,
    index_start: int | None = 0,
    session_id: str | None = None,
):
    out = []
    for i in range(n):
        out.append(
            state.update(
                make_sample(
                    start_ms + i * dt_ms,
                    gyro=gyro,
                    acc=acc,
                    mag=mag,
                    index=None if index_start is None else index_start + i,
                    session_id=session_id,
                ),
                calibration,
            )
        )
    return out


def make_calibration_record(
    *,
    bias=(0.01, -0.02, 0.005),
    matrix=None,
    device_id: str = DEVICE,
    valid_from_ms: float = 0.0,
    valid_to_ms: float | None = None,
    status: str = "valid",
    calibration_id: str = "cal-a06-test",
    session_id: str = SESSION,
) -> dict[str, Any]:
    gyro_channel: dict[str, Any] = {"calibrated": bias is not None, "reason": None}
    if bias is not None:
        gyro_channel["bias_rad_s"] = list(bias)
        gyro_channel["sigma_rad_s"] = [0.001, 0.001, 0.001]
    rotation: dict[str, Any] = {
        "calibrated": matrix is not None,
        "matrix": None if matrix is None else [list(r) for r in matrix],
        "direction": "device_to_body" if matrix is not None else None,
        "status": "valid" if matrix is not None else "unavailable",
        "reason": None if matrix is not None else "insufficient_posture_constraints",
    }
    mount = {
        "calibrated": matrix is not None,
        "rotation": rotation,
        "axis_valid": True,
        "main_axis_device": [1.0, 0.0, 0.0],
    }
    return {
        "schema_version": "1.0.0",
        "record_type": "calibration",
        "id": calibration_id,
        "revision": 1,
        "source_ids": [device_id],
        "event_time_ms": valid_from_ms,
        "available_at_ms": valid_from_ms,
        "revision_time_ms": valid_from_ms,
        "device_id": device_id,
        "binding_segment_id": "bind-a06-test",
        "session_id": session_id,
        "calibration_version": "A04-B3-R1",
        "method": "a06_test_fixture",
        "parameters": {
            "algorithm_version": "A04-B3-R1",
            "config_version": "A04-CFG-B3-R1",
            "reasons": [],
            "channels": {"gyro": gyro_channel, "mount": mount},
        },
        "valid_from_ms": valid_from_ms,
        "valid_to_ms": valid_to_ms,
        "status": status,
    }


IDENTITY_MOUNT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def rotation_about_axis(axis, angle_rad):
    return quaternion_from_axis_angle(axis, angle_rad)


def quaternion_trajectory(
    t_ms,
    quaternions,
    *,
    quality=None,
    gravity_up_sensor=None,
    gravity_quality=None,
    valid=None,
    mag_used=None,
):
    data: dict[str, Any] = {"t_ms": list(t_ms), "quaternion_wxyz": [list(q) for q in quaternions]}
    if quality is not None:
        data["quality"] = list(quality)
    if gravity_up_sensor is not None:
        data["gravity_up_sensor"] = [list(u) for u in gravity_up_sensor]
    if gravity_quality is not None:
        data["gravity_quality"] = list(gravity_quality)
    if valid is not None:
        data["valid"] = list(valid)
    if mag_used is not None:
        data["mag_used"] = list(mag_used)
    return data


def gravity_trajectory(t_ms, up_vectors, *, quality=None, gravity_quality=None, valid=None):
    data: dict[str, Any] = {"t_ms": list(t_ms), "gravity_up_sensor": [list(u) for u in up_vectors]}
    if quality is not None:
        data["quality"] = list(quality)
    if gravity_quality is not None:
        data["gravity_quality"] = list(gravity_quality)
    if valid is not None:
        data["valid"] = list(valid)
    return data


def review_features(**overrides: Any) -> dict[str, Any]:
    base = {
        "status": "available",
        "reason": None,
        "mode": "quaternion",
        "rep_id": "rep-a06-review",
        "start_ms": 0.0,
        "end_ms": 1000.0,
        "n_samples": 90,
        "expected_samples": 100,
        "coverage": 0.9,
        "quality": 1.0,
        "motion_level": "adequate",
        "mount_used": True,
        "heading_reliable": False,
        "rotation_angle_deg": 60.0,
        "start_tilt_deg": 20.0,
        "end_tilt_deg": 80.0,
        "tilt_change_deg": 60.0,
        "axis_gravity_angle_deg": 70.0,
        "peak_tilt_deg": 60.0,
        "gravity_change_deg": 60.0,
        "axis_reason": None,
        "tilt_reason": None,
        "source_ids": ["imu-a06-test"],
    }
    base.update(overrides)
    return base


def make_policy(
    *,
    threshold: float = 70.0,
    frozen: bool = True,
    net_gain: int = 12,
    corrected: int = 20,
    new_wrong: int = 8,
    coverage: float = 0.25,
    n_reviewable: int = 200,
    same_fold: bool = True,
    same_segments: bool = True,
    truth_used: bool = False,
):
    return {
        "policy_version": "A06-REVIEW-TEST-POLICY",
        "frozen": frozen,
        "rule": {
            "kind": "tilt_threshold",
            "feature": "peak_tilt_deg",
            "threshold_deg": threshold,
            "above_class": "shoulder_press",
            "below_class": "bench",
            "min_quality": 0.5,
            "min_coverage": 0.5,
        },
        "gain_report": {
            "same_fold": same_fold,
            "same_segments": same_segments,
            "truth_fields_used_for_routing": truth_used,
            "n_reviewable": n_reviewable,
            "corrected": corrected,
            "new_wrong": new_wrong,
            "net_gain": net_gain,
            "coverage": coverage,
            "evidence_level": "synthetic_test_fixture",
        },
    }
