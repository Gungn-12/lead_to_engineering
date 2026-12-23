"""Synthetic A13 test builders (no real video/keypoint data exists in E).

Geometry, conventions and units are documented in ``docs/modules/A13.md``.
Everything here is a deterministic *synthetic* trajectory, not a measurement.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Sequence

WIDTH = 1280.0
HEIGHT = 720.0
SHOULDER = (600.0, 200.0)
UPPER = 140.0
FOREARM = 130.0
PHI = 0.10
TORSO = 300.0
DURATION_MS = 1200.0
SAMPLES = 36
SOURCE_ID = "video-cam-1"


def point(x: float, y: float, confidence: float = 0.95) -> dict[str, float]:
    return {"x": float(x), "y": float(y), "confidence": float(confidence)}


def curl_geometry(theta_deg: float) -> dict[str, tuple[float, float]]:
    """Return shoulder/elbow/wrist/hip pixels for elbow interior angle theta."""

    sx, sy = SHOULDER
    ex = sx + UPPER * math.sin(PHI)
    ey = sy + UPPER * math.cos(PHI)
    ux = (sx - ex) / UPPER
    uy = (sy - ey) / UPPER
    th = math.radians(theta_deg)
    wx = math.cos(th) * ux - math.sin(th) * uy
    wy = math.sin(th) * ux + math.cos(th) * uy
    return {
        "shoulder": (sx, sy),
        "elbow": (ex, ey),
        "wrist": (ex + FOREARM * wx, ey + FOREARM * wy),
        "hip": (sx, sy + TORSO),
    }


def _to_normalized(
    geom: dict[str, tuple[float, float]],
    *,
    width: float,
    height: float,
) -> dict[str, tuple[float, float]]:
    return {name: (x / width, y / height) for name, (x, y) in geom.items()}


def curl_frame(
    t_ms: float,
    theta_deg: float,
    *,
    width: float = WIDTH,
    height: float = HEIGHT,
    confidence: float = 0.95,
    hip_confidence: float | None = None,
    mirrored: bool = False,
    coord_space: str = "normalized",
    source_id: str = SOURCE_ID,
    binding_id: str = "bind-cam-1",
    calibration_id: str = "cal-cam-1",
    confidence_override: dict[str, float] | None = None,
) -> dict[str, Any]:
    geom = curl_geometry(theta_deg)
    if coord_space == "normalized":
        coords = _to_normalized(geom, width=width, height=height)
    else:
        coords = geom
    if mirrored:
        coords = {
            name: (width - x if coord_space == "pixel" else 1.0 - x, y)
            for name, (x, y) in coords.items()
        }
    confs = {
        "shoulder": confidence,
        "elbow": confidence,
        "wrist": confidence,
        "hip": confidence if hip_confidence is None else hip_confidence,
    }
    if confidence_override:
        confs.update(confidence_override)
    keypoints = {
        f"right_{name}": point(coords[name][0], coords[name][1], confs[name])
        for name in ("shoulder", "elbow", "wrist", "hip")
    }
    return {
        "t_ms": float(t_ms),
        "width": float(width),
        "height": float(height),
        "keypoints": keypoints,
        "mirrored": mirrored,
        "coord_space": coord_space,
        "source_id": source_id,
        "session_id": "sess-a13-synth",
        "binding_id": binding_id,
        "calibration_id": calibration_id,
    }


def curl_series(
    amplitudes: Sequence[tuple[float, float]],
    *,
    duration_ms: float = DURATION_MS,
    samples: int = SAMPLES,
    occluded_cycles: Sequence[int] = (),
    occluded_value: float = 0.10,
    **frame_kwargs: Any,
) -> list[dict[str, Any]]:
    """Build back-to-back cosine elbow cycles.

    ``amplitudes`` is a list of ``(lo_deg, hi_deg)`` per repetition.  Cycle
    ``i`` starts at ``i*duration`` with the extended angle and reaches its
    minimum at the midpoint.  A final frame closes the last cycle.
    ``occluded_cycles`` sets every keypoint confidence below the threshold for
    those cycles (a full visual occlusion).
    """

    frames: list[dict[str, Any]] = []
    for index, (lo, hi) in enumerate(amplitudes):
        mid = (lo + hi) / 2.0
        amp = (hi - lo) / 2.0
        for k in range(samples):
            t = index * duration_ms + k * duration_ms / samples
            theta = mid + amp * math.cos(2.0 * math.pi * k / samples)
            kwargs = dict(frame_kwargs)
            if index in occluded_cycles:
                kwargs["confidence"] = occluded_value
            frames.append(curl_frame(t, theta, **kwargs))
    last_lo, last_hi = amplitudes[-1]
    final_t = len(amplitudes) * duration_ms
    kwargs = dict(frame_kwargs)
    if (len(amplitudes) - 1) in occluded_cycles:
        kwargs["confidence"] = occluded_value
    frames.append(curl_frame(final_t, last_hi, **kwargs))
    return frames


def rep(
    rep_id: str,
    start_ms: float,
    end_ms: float,
    *,
    action: str = "curl",
    variant: str = "full",
    side: str = "right",
    status: str | None = "confirmed",
    **extra: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "rep_id": rep_id,
        "session_id": "sess-a13-synth",
        "set_id": "set-a13-synth",
        "side": side,
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
        "variant": variant,
        "predicted_class": action,
        "status": status,
    }
    record.update(extra)
    return record


def full_target(**overrides: Any) -> dict[str, Any]:
    target: dict[str, Any] = {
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
    target.update(overrides)
    return target


def half_target(**overrides: Any) -> dict[str, Any]:
    target: dict[str, Any] = {
        "target_id": "tgt-curl-half-right-v1",
        "action": "curl",
        "variant": "half",
        "side": "right",
        "metric": "elbow_angle_deg",
        "unit": "deg",
        "comparator": "range",
        "target_low": 50.0,
        "target_high": 70.0,
        "tolerance": 3.0,
        "start": {"low": 155.0, "high": 175.0},
        "end": {"low": 95.0, "high": 115.0},
        "start_tolerance": 3.0,
        "end_tolerance": 3.0,
        "confirmed": True,
        "confirmed_by": "A16",
        "reference_id": "ref-snap-synth-2",
    }
    target.update(overrides)
    return target


def lateral_raise_frame(
    t_ms: float,
    abduction_deg: float,
    *,
    width: float = WIDTH,
    height: float = HEIGHT,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Frontal view: upper arm rotates from down (0) to horizontal (90)."""

    sx, sy = 300.0, 200.0
    a = math.radians(abduction_deg)
    ex = sx + UPPER * math.sin(a)
    ey = sy + UPPER * math.cos(a)
    wx = ex + FOREARM * math.sin(a)
    wy = ey + FOREARM * math.cos(a)
    hip = (sx, sy + TORSO)
    geom = {"shoulder": (sx, sy), "elbow": (ex, ey), "wrist": (wx, wy), "hip": hip}
    coords = _to_normalized(geom, width=width, height=height)
    kp = {
        f"right_{name}": point(coords[name][0], coords[name][1], confidence)
        for name in ("shoulder", "elbow", "wrist", "hip")
    }
    return {
        "t_ms": float(t_ms),
        "width": float(width),
        "height": float(height),
        "keypoints": kp,
        "source_id": SOURCE_ID,
        "session_id": "sess-a13-synth",
    }


def lateral_raise_series(
    *,
    low_deg: float = 5.0,
    high_deg: float = 95.0,
    cycles: int = 2,
    duration_ms: float = 1200.0,
    samples: int = 36,
) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    mid = (low_deg + high_deg) / 2.0
    amp = (high_deg - low_deg) / 2.0
    for index in range(cycles):
        for k in range(samples):
            t = index * duration_ms + k * duration_ms / samples
            abduction = mid - amp * math.cos(2.0 * math.pi * k / samples)
            frames.append(lateral_raise_frame(t, abduction))
    frames.append(lateral_raise_frame(cycles * duration_ms, low_deg))
    return frames


def press_frame(
    t_ms: float,
    wrist_ratio: float,
    *,
    width: float = WIDTH,
    height: float = HEIGHT,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Shoulder press proxy: wrist height above shoulder in body-scale units."""

    sx, sy = 300.0, 400.0
    scale = TORSO
    hip = (sx, sy + scale)
    wy = sy - wrist_ratio * scale
    elbow = (sx + 60.0, (sy + wy) / 2.0)
    wrist = (sx, wy)
    geom = {"shoulder": (sx, sy), "elbow": elbow, "wrist": wrist, "hip": hip}
    coords = _to_normalized(geom, width=width, height=height)
    kp = {
        f"right_{name}": point(coords[name][0], coords[name][1], confidence)
        for name in ("shoulder", "elbow", "wrist", "hip")
    }
    return {
        "t_ms": float(t_ms),
        "width": float(width),
        "height": float(height),
        "keypoints": kp,
        "source_id": SOURCE_ID,
        "session_id": "sess-a13-synth",
    }


def press_series(
    *,
    low_ratio: float = -1.0 / 3.0,
    high_ratio: float = 0.5,
    cycles: int = 2,
    duration_ms: float = 1200.0,
    samples: int = 36,
) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    mid = (low_ratio + high_ratio) / 2.0
    amp = (high_ratio - low_ratio) / 2.0
    for index in range(cycles):
        for k in range(samples):
            t = index * duration_ms + k * duration_ms / samples
            ratio = mid - amp * math.cos(2.0 * math.pi * k / samples)
            frames.append(press_frame(t, ratio))
    frames.append(press_frame(cycles * duration_ms, low_ratio))
    return frames


def mirror_frames(frames: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for frame in frames:
        cloned = copy.deepcopy(frame)
        width = float(cloned["width"])
        for keypoint in cloned["keypoints"].values():
            if cloned.get("coord_space", "normalized") == "pixel":
                keypoint["x"] = width - keypoint["x"]
            else:
                keypoint["x"] = 1.0 - keypoint["x"]
        cloned["mirrored"] = True
        out.append(cloned)
    return out


def scale_resolution_frames(frames: Sequence[dict[str, Any]], factor: float) -> list[dict[str, Any]]:
    """Same normalized skeleton rendered at a different resolution."""

    out: list[dict[str, Any]] = []
    for frame in frames:
        cloned = copy.deepcopy(frame)
        cloned["width"] = float(cloned["width"]) * factor
        cloned["height"] = float(cloned["height"]) * factor
        out.append(cloned)
    return out


def to_pixel_frames(frames: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for frame in frames:
        cloned = copy.deepcopy(frame)
        width = float(cloned["width"])
        height = float(cloned["height"])
        for keypoint in cloned["keypoints"].values():
            keypoint["x"] = float(keypoint["x"]) * width
            keypoint["y"] = float(keypoint["y"]) * height
        cloned["coord_space"] = "pixel"
        out.append(cloned)
    return out
