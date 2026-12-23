"""Deterministic synthetic builders for A14 tests (no measured data exists)."""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

from smartmuscle.coaching import get_reference

ROOT_SNAPSHOT = "experiments/A16/round1/reference_available.snapshot.json"

TEMPO_CONDITIONS: dict[str, Any] = {
    "action_variant": "curl/dumbbell/right_sagittal",
    "load_kg": 10.0,
    "camera_position": "right_sagittal",
    "side": "right",
    "wear_orientation": "band_arrow_proximal_to_distal",
    "strap_tightness": "3",
    "calibration_version": "cal-a04-demo-v1",
    "target_tempo": "concentric=2000ms|eccentric=3000ms|top=0ms|bottom=0ms",
    "rom_band": "80-100%",
    "measurement_method": "encoder_linear",
}

VELOCITY_QUERY = {
    "metric_key": "concentric_mean_velocity_mps",
    "phase": "concentric",
    "unit": "m/s",
    "measurement_definition": "encoder_mean_velocity.v1",
    "domain": "tempo",
}


def velocity_observation(
    rep_id: str,
    number: int,
    value: float,
    *,
    unit: str = "m/s",
    definition: str = "encoder_mean_velocity.v1",
    conditions: Mapping[str, Any] | None = None,
    emg_clean: bool | None = None,
    available_at_ms: float | None = None,
    day_id: str = "2026-12-20",
    status: str = "available",
    valid: bool = True,
) -> dict[str, Any]:
    event = float(number * 1000)
    return {
        "observation_id": f"obs-{rep_id}-vel-r1",
        "rep_id": rep_id,
        "revision": 1,
        "event_version": f"{rep_id}@1",
        "phase": "concentric",
        "metric_key": "concentric_mean_velocity_mps",
        "domain": "tempo",
        "value": value,
        "unit": unit,
        "quality": 0.9,
        "status": status,
        "valid": valid,
        "emg_clean": emg_clean,
        "event_time_ms": event,
        "available_at_ms": event + 100.0 if available_at_ms is None else available_at_ms,
        "measurement_definition": definition,
        "set_id": "set-1",
        "session_id": "sess-1",
        "subject_id": "subject-1",
        "day_id": day_id,
        "conditions": dict(TEMPO_CONDITIONS) if conditions is None else dict(conditions),
    }


def tempo_snapshot(
    values: Iterable[float] = (0.4, 0.5, 0.6),
    *,
    profile: str = "tempo",
    conditions: Mapping[str, Any] | None = None,
    as_of: float = 10000.0,
    definition: str = "encoder_mean_velocity.v1",
):
    """Build a *real* A16 ReferenceSnapshot via get_reference (pure path)."""

    conds = dict(TEMPO_CONDITIONS) if conditions is None else dict(conditions)
    observations = [
        velocity_observation(
            f"rep-{i + 1}",
            i + 1,
            float(value),
            definition=definition,
            conditions=conds,
        )
        for i, value in enumerate(values)
    ]
    query = dict(VELOCITY_QUERY)
    query["measurement_definition"] = definition
    context = {
        "subject_id": "subject-1",
        "conditions": conds,
        "day_id": "2026-12-21",
        "set_id": "set-1",
        "condition_profile": profile,
        "metric_queries": [query],
        "observations": observations,
    }
    return get_reference(context, as_of)


def tempo_snapshot_mapping(values: Iterable[float] = (0.4, 0.5, 0.6), **kwargs: Any) -> dict[str, Any]:
    return tempo_snapshot(values, **kwargs).to_a00_context()


def velocity_trajectory(
    velocity_mps: float,
    *,
    start_ms: float = 1000.0,
    end_ms: float = 2000.0,
    rep_id: str = "rep-current",
    definition: str = "encoder_mean_velocity.v1",
    **overrides: Any,
) -> dict[str, Any]:
    samples = 11
    t_ms = [start_ms + i * (end_ms - start_ms) / (samples - 1) for i in range(samples)]
    position = [velocity_mps * (t - start_ms) / 1000.0 for t in t_ms]
    base: dict[str, Any] = {
        "trajectory_id": f"veltraj-{velocity_mps}",
        "rep_id": rep_id,
        "session_id": "sess-1",
        "set_id": "set-1",
        "revision": 1,
        "t_ms": t_ms,
        "position_m": position,
        "valid": [True] * samples,
        "concentric_sign": 1,
        "measurement_method": "encoder_linear",
        "measurement_definition": definition,
        "coordinate_definition": "vertical linear encoder axis, origin at bottom rest, upward positive",
        "displacement_definition": "signed displacement along the encoder axis from the phase start",
        "concentric": {"start_ms": start_ms, "end_ms": end_ms},
        "source_ids": ["encoder-1"],
    }
    base.update(overrides)
    return base


def phase(
    phase_type: str,
    start_ms: float,
    end_ms: float,
    *,
    status: str = "available",
    confidence: float = 0.8,
) -> dict[str, Any]:
    return {
        "phase_type": phase_type,
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
        "status": status,
        "confidence": confidence,
    }


def tempo_rep(
    *,
    concentric_ms: float = 2000.0,
    eccentric_ms: float = 3000.0,
    top_hold_ms: float = 0.0,
    bottom_hold_ms: float = 0.0,
    base_ms: float = 1000.0,
    rep_id: str = "rep-current",
    include_top: bool = True,
    include_bottom: bool = True,
    include_concentric: bool = True,
    include_eccentric: bool = True,
    status: str = "available",
    emg_clean: bool | None = None,
) -> dict[str, Any]:
    phases: list[dict[str, Any]] = []
    cursor = base_ms
    if include_concentric:
        phases.append(phase("concentric", cursor, cursor + concentric_ms, status=status))
    cursor += concentric_ms
    if include_top:
        phases.append(phase("top_hold", cursor, cursor + top_hold_ms, status=status))
    cursor += top_hold_ms
    if include_eccentric:
        phases.append(phase("eccentric", cursor, cursor + eccentric_ms, status=status))
    cursor += eccentric_ms
    rep: dict[str, Any] = {
        "rep_id": rep_id,
        "session_id": "sess-1",
        "set_id": "set-1",
        "revision": 1,
        "phases": phases,
        "source_ids": ["imu-1"],
    }
    if include_bottom:
        rep["rest_interval"] = {
            "start_ms": cursor,
            "end_ms": cursor + bottom_hold_ms,
            "status": status,
            "confidence": 0.7,
        }
    if emg_clean is not None:
        rep["emg_clean"] = emg_clean
    return rep


def tempo_goal(
    *,
    concentric_ms: float = 2000.0,
    eccentric_ms: float = 3000.0,
    top_ms: float = 0.0,
    bottom_ms: float = 0.0,
    active_slowdown: bool = False,
) -> dict[str, Any]:
    return {
        "target_tempo": (
            f"concentric={concentric_ms:g}ms|eccentric={eccentric_ms:g}ms|"
            f"top={top_ms:g}ms|bottom={bottom_ms:g}ms"
        ),
        "active_slowdown": active_slowdown,
    }


# ---------------------------------------------------------------- moment helpers

MOMENT_T = [float(i * 100) for i in range(11)]
# Elbow-angle series whose smoothed angular speed peaks near 200-300 ms,
# declines to a nadir at 500 ms and then rises again (deceleration region).
MOMENT_ANGLES = [30.0, 45.0, 60.0, 95.0, 120.0, 121.0, 138.0, 145.0, 180.0, 185.0, 210.0]
# Horizontal lever peaks at 300 ms and stays above 0.8*max only 300-500 ms.
MOMENT_ARM_M = [0.05, 0.10, 0.20, 0.30, 0.30, 0.25, 0.20, 0.15, 0.10, 0.05, 0.02]
MOMENT_EMG_UV = [5.0, 5.0, 5.0, 10.0, 20.0, 30.0, 60.0, 80.0, 20.0, 5.0, 5.0]


def moment_geometry(**overrides: Any) -> dict[str, Any]:
    geometry: dict[str, Any] = {
        "t_ms": list(MOMENT_T),
        "horizontal_arm_m": list(MOMENT_ARM_M),
        "elbow_angle_deg": list(MOMENT_ANGLES),
        "action": "curl",
        "camera_fixed": True,
        "plane": "sagittal",
        "speed_class": "slow",
        "source_ids": ["cal-video-1"],
    }
    geometry.update(overrides)
    return geometry


def moment_phase(**overrides: Any) -> dict[str, Any]:
    result = phase("concentric", 0.0, 1000.0, confidence=0.9)
    result.update(overrides)
    return result


def moment_emg(**overrides: Any) -> dict[str, Any]:
    emg: dict[str, Any] = {
        "t_ms": list(MOMENT_T),
        "value_uv": list(MOMENT_EMG_UV),
        "unit": "uV",
        "emg_clean": True,
        "source_ids": ["emg-1"],
    }
    emg.update(overrides)
    return emg


# ----------------------------------------------------------- A13 real trajectory

_A13_WIDTH = 1280.0
_A13_HEIGHT = 720.0


def _a13_curl_geometry(theta_deg: float) -> dict[str, tuple[float, float]]:
    sx, sy = 600.0, 200.0
    upper = 140.0
    forearm = 130.0
    phi = 0.10
    ex = sx + upper * math.sin(phi)
    ey = sy + upper * math.cos(phi)
    ux = (sx - ex) / upper
    uy = (sy - ey) / upper
    th = math.radians(theta_deg)
    wx = math.cos(th) * ux - math.sin(th) * uy
    wy = math.sin(th) * ux + math.cos(th) * uy
    return {
        "shoulder": (sx, sy),
        "elbow": (ex, ey),
        "wrist": (ex + forearm * wx, ey + forearm * wy),
        "hip": (sx, sy + 300.0),
    }


def a13_curl_frames(
    *,
    lo_deg: float = 45.0,
    hi_deg: float = 165.0,
    duration_ms: float = 1200.0,
    samples: int = 36,
) -> list[dict[str, Any]]:
    mid = (lo_deg + hi_deg) / 2.0
    amp = (hi_deg - lo_deg) / 2.0
    frames: list[dict[str, Any]] = []
    for k in range(samples):
        t = k * duration_ms / samples
        theta = mid + amp * math.cos(2.0 * math.pi * k / samples)
        geometry = _a13_curl_geometry(theta)
        keypoints = {
            f"right_{name}": {
                "x": geometry[name][0] / _A13_WIDTH,
                "y": geometry[name][1] / _A13_HEIGHT,
                "confidence": 0.95,
            }
            for name in ("shoulder", "elbow", "wrist", "hip")
        }
        frames.append(
            {
                "t_ms": float(t),
                "width": _A13_WIDTH,
                "height": _A13_HEIGHT,
                "keypoints": keypoints,
                "coord_space": "normalized",
                "source_id": "video-cam-1",
                "session_id": "sess-a13-synth",
            }
        )
    # close the cycle
    geometry = _a13_curl_geometry(hi_deg)
    frames.append(
        {
            "t_ms": float(duration_ms),
            "width": _A13_WIDTH,
            "height": _A13_HEIGHT,
            "keypoints": {
                f"right_{name}": {
                    "x": geometry[name][0] / _A13_WIDTH,
                    "y": geometry[name][1] / _A13_HEIGHT,
                    "confidence": 0.95,
                }
                for name in ("shoulder", "elbow", "wrist", "hip")
            },
            "coord_space": "normalized",
            "source_id": "video-cam-1",
            "session_id": "sess-a13-synth",
        }
    )
    return frames


A13_FULL_TARGET = {
    "target_id": "tgt-curl-full-right-v1",
    "action": "curl",
    "variant": "full",
    "side": "right",
    "metric": "elbow_angle_deg",
    "unit": "deg",
    "comparator": "range",
    "target_low": 105.0,
    "target_high": 135.0,
    "tolerance": 3.0,
    "start": {"low": 155.0, "high": 175.0},
    "end": {"low": 40.0, "high": 55.0},
    "start_tolerance": 3.0,
    "end_tolerance": 3.0,
    "confirmed": True,
    "confirmed_by": "A16",
    "reference_id": "ref-snap-synth-1",
}


def a13_rep() -> dict[str, Any]:
    return {
        "rep_id": "rep-a13-0",
        "session_id": "sess-a13-synth",
        "set_id": "set-a13-synth",
        "revision": 1,
        "start_ms": 0.0,
        "end_ms": 1200.0,
        "side": "right",
        "variant": "full",
        "action": "curl",
        "predicted_class": "curl",
        "status": "confirmed",
        "confirmed": True,
    }


def a13_trajectory():
    from smartmuscle.vision import extract_trajectory

    return extract_trajectory(a13_curl_frames(), "side", "right", session_id="sess-a13-synth")
