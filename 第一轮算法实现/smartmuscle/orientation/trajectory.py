"""``describe_orientation(rep, trajectory) -> OrientationFeatures``.

Given an ``OrientationTrajectory`` (from ``OrientationState.trajectory()`` or
collected ``Orientation`` snapshots) for one repetition ``[start_ms,
end_ms)`` this computes the gravity-referenced pose features:

* start / end quaternion and tilt of the upper-arm long axis (tilt needs the
  A04 mount rotation; without it only sensor-measurable quantities are
  reported), the relative rotation axis and angle, the angle between the
  primary rotation axis and gravity, and the 3-D gravity-reference trajectory;
* when no quaternion is available (VQF backend absent) but the accelerometer
  gravity reference is, it falls back to the 2-DOF gravity-direction
  trajectory (``mode='gravity_reference'``) and never claims a heading.

All vectors are normalised before an angle is computed and the dot product is
clipped to ``[-1, 1]``; a zero / low-motion rotation axis returns ``None``
(``axis_reason='null_rotation_axis_low_motion'``).
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .config import CONFIG_VERSION, resolve_config
from .errors import OrientationInputError
from .quaternion import (
    angle_between_deg,
    cross,
    enforce_sign_continuity,
    mat3_t_vec,
    mat3_vec,
    normalize,
    quaternion_conjugate,
    quaternion_multiply,
    quaternion_to_axis_angle,
    rotate_vector,
    rotate_vector_inverse,
)
from .state import calibration_context
from .types import OrientationFeatures, coerce_trajectory

WORLD_UP = (0.0, 0.0, 1.0)


def _rep_interval(rep: Any) -> tuple[float, float, str | None]:
    if isinstance(rep, Mapping):
        start_raw = rep.get("start_ms")
        end_raw = rep.get("end_ms")
        rep_id = rep.get("rep_id", rep.get("id"))
    elif isinstance(rep, (list, tuple)) and len(rep) == 2:
        start_raw, end_raw = rep
        rep_id = None
    else:
        start_raw = getattr(rep, "start_ms", None)
        end_raw = getattr(rep, "end_ms", None)
        rep_id = getattr(rep, "rep_id", getattr(rep, "id", None))
    try:
        start = float(start_raw)
        end = float(end_raw)
    except (TypeError, ValueError) as exc:
        raise OrientationInputError(
            "rep must expose numeric start_ms/end_ms (session ms, half-open [start,end))",
            code="malformed_rep",
        ) from exc
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        raise OrientationInputError(
            "rep interval must satisfy end_ms > start_ms and be finite", code="malformed_rep"
        )
    return start, end, (None if rep_id is None else str(rep_id))


def _mean(values: Sequence[float]) -> float:
    return float(sum(values) / len(values)) if values else 0.0


def _empty_features(
    *,
    rep_id: str | None,
    start: float,
    end: float,
    expected: int,
    reason: str,
    status: str = "unavailable",
    config_version: str = CONFIG_VERSION,
    extra_reasons: Sequence[str] = (),
) -> OrientationFeatures:
    return OrientationFeatures(
        status=status,
        reason=reason,
        reasons=tuple(dict.fromkeys((reason, *extra_reasons))),
        mode="none",
        rep_id=rep_id,
        start_ms=start,
        end_ms=end,
        n_samples=0,
        expected_samples=expected,
        coverage=0.0,
        quality=0.0,
        first_t_ms=None,
        last_t_ms=None,
        start_quaternion_wxyz=None,
        end_quaternion_wxyz=None,
        relative_quaternion_wxyz=None,
        rotation_angle_deg=None,
        rotation_axis_world=None,
        rotation_axis_device=None,
        rotation_axis_body=None,
        axis_gravity_angle_deg=None,
        axis_reason=reason,
        start_tilt_deg=None,
        end_tilt_deg=None,
        tilt_change_deg=None,
        tilt_reason=reason,
        start_up_sensor=None,
        end_up_sensor=None,
        gravity_change_deg=None,
        peak_tilt_deg=None,
        peak_tilt_t_ms=None,
        minimal_rotation_axis_sensor=None,
        motion_level="unknown",
        mount_used=False,
        heading_reliable=False,
        mag_used_fraction=None,
        trajectory={},
        config_version=config_version,
        source_ids=(),
    )


def describe_orientation(
    rep: Any,
    trajectory: Any,
    *,
    calibration: Any = None,
    config: Mapping[str, Any] | None = None,
) -> OrientationFeatures:
    """Compute gravity-referenced pose features for one repetition.

    Parameters
    ----------
    rep
        Mapping/object with ``start_ms``, ``end_ms`` (session ms, half-open
        ``[start_ms, end_ms)``) and optional ``rep_id``.
    trajectory
        ``OrientationTrajectory``, a mapping of arrays, or a sequence of
        ``Orientation`` snapshots produced by :func:`update_imu`.
    calibration
        Optional A04 calibration (record or ``Calibration``) used only for the
        device→body mount matrix (``channels.mount.rotation.matrix``).
        Without it the world-frame upper-arm long axis and tilt are ``None``
        (``tilt_reason='mount_reference_unavailable'``); sensor-measurable
        quantities (quaternion relative rotation, gravity direction) remain.
    config
        Optional config override (see :mod:`smartmuscle.orientation.config`).

    Returns
    -------
    OrientationFeatures
        ``status='available'`` with ``mode='quaternion'`` when warm, valid
        quaternions cover the interval, else ``mode='gravity_reference'``
        when the accelerometer gravity reference covers it, else
        ``status='unavailable'`` with a concrete reason.
    """

    cfg = resolve_config(config)
    geo = cfg["geometry"]
    period = float(cfg["timing"]["sample_period_ms"])
    min_n = int(geo["min_samples_per_rep"])
    min_cov = float(geo["min_coverage"])
    start, end, rep_id = _rep_interval(rep)
    expected = max(1, int(round((end - start) / period)))
    traj = coerce_trajectory(trajectory)
    idx = [i for i, t in enumerate(traj.t_ms) if start <= t < end]
    if not idx:
        return _empty_features(
            rep_id=rep_id, start=start, end=end, expected=expected, reason="no_samples_in_interval"
        )

    # ------------------------------------------------------------------ #
    # optional A04 mount matrix (device -> body)
    # ------------------------------------------------------------------ #
    ctx = calibration_context(calibration, t_ms=start, device_id=traj.device_id)
    mount = ctx.mount_matrix if ctx.usable else None
    body_axis = normalize(
        (float(geo["body_upper_arm_axis"][0]), float(geo["body_upper_arm_axis"][1]), float(geo["body_upper_arm_axis"][2]))
    )
    assert body_axis is not None  # validated by resolve_config
    long_axis_device = mat3_t_vec(mount, body_axis) if mount is not None else None
    extra_reasons: list[str] = []
    if mount is None:
        extra_reasons.append("mount_reference_unavailable")

    # ------------------------------------------------------------------ #
    # quaternion mode
    # ------------------------------------------------------------------ #
    q_reason: str | None = None
    q_ok = False
    q_valid: list[tuple[int, tuple[float, float, float, float]]] = []
    if traj.quaternion_wxyz is None:
        q_reason = "quaternion_unavailable"
    else:
        for i in idx:
            q = traj.quaternion_wxyz[i]
            if q is None:
                continue
            if traj.valid is not None and not traj.valid[i]:
                continue
            n = math.sqrt(sum(float(c) * float(c) for c in q))
            if not math.isfinite(n) or n <= 1e-12:
                continue
            q_valid.append((i, q))
        if not q_valid:
            q_reason = "quaternion_unavailable"
        elif len(q_valid) < min_n:
            q_reason = "insufficient_orientation_samples"
        elif len(q_valid) / expected < min_cov:
            q_reason = "insufficient_orientation_coverage"
        else:
            q_ok = True

    if q_ok:
        return _describe_from_quaternions(
            traj,
            q_valid,
            rep_id=rep_id,
            start=start,
            end=end,
            expected=expected,
            cfg=cfg,
            mount=mount,
            long_axis_device=long_axis_device,
            extra_reasons=extra_reasons,
        )

    # ------------------------------------------------------------------ #
    # gravity-reference (tilt only) mode
    # ------------------------------------------------------------------ #
    g_reason: str | None = None
    g_valid: list[tuple[int, tuple[float, float, float]]] = []
    if traj.gravity_up_sensor is None:
        g_reason = "gravity_reference_unavailable"
    else:
        for i in idx:
            up = traj.gravity_up_sensor[i]
            if up is None:
                continue
            n = normalize(up)
            if n is None:
                continue
            g_valid.append((i, n))
        if not g_valid:
            g_reason = "gravity_reference_unavailable"
        elif len(g_valid) < min_n:
            g_reason = "insufficient_gravity_samples"
        elif len(g_valid) / expected < min_cov:
            g_reason = "insufficient_gravity_coverage"
        else:
            g_reason = None

    if g_reason is None:
        return _describe_from_gravity(
            traj,
            g_valid,
            rep_id=rep_id,
            start=start,
            end=end,
            expected=expected,
            cfg=cfg,
            mount=mount,
            long_axis_device=long_axis_device,
            extra_reasons=extra_reasons,
            quaternion_reason=q_reason,
        )

    reason = q_reason if q_reason not in (None, "quaternion_unavailable") else (g_reason or q_reason or "no_samples")
    return _empty_features(
        rep_id=rep_id,
        start=start,
        end=end,
        expected=expected,
        reason=reason or "no_samples",
        config_version=str(cfg["config_version"]),
        extra_reasons=extra_reasons,
    )


def _describe_from_quaternions(
    traj: Any,
    q_valid: list[tuple[int, tuple[float, float, float, float]]],
    *,
    rep_id: str | None,
    start: float,
    end: float,
    expected: int,
    cfg: Mapping[str, Any],
    mount: Any,
    long_axis_device: tuple[float, float, float] | None,
    extra_reasons: Sequence[str],
) -> OrientationFeatures:
    geo = cfg["geometry"]
    min_rot = float(geo["min_rotation_angle_deg"])
    axis_eps = float(geo["axis_epsilon"])
    idxs = [i for i, _ in q_valid]
    qs = enforce_sign_continuity([q for _, q in q_valid])
    qs = [q for q in qs if q is not None]
    ts = [traj.t_ms[i] for i in idxs]
    q_start = qs[0]
    q_end = qs[-1]
    q_rel = quaternion_multiply(q_end, quaternion_conjugate(q_start))

    axis, angle_rad = quaternion_to_axis_angle(q_rel, eps=axis_eps)
    angle_deg = math.degrees(angle_rad)
    axis_reason: str | None = None
    if angle_deg < min_rot:
        axis = None
        axis_reason = "null_rotation_axis_low_motion"
    if axis is not None:
        # rotation axis of the relative world-frame rotation; express in the
        # device frame at the start and (with A04 mount) in the body frame.
        axis_world = axis
        axis_device = rotate_vector_inverse(q_start, axis_world)
        axis_body = mat3_vec(mount, axis_device) if mount is not None else None
        gravity_world = (0.0, 0.0, -float(geo["gravity_m_s2"]))
        axis_gravity_angle = angle_between_deg(axis_world, gravity_world)
    else:
        axis_world = axis_device = axis_body = None
        axis_gravity_angle = None
        if axis_reason is None:
            axis_reason = "null_rotation_axis"

    # gravity direction in the sensor frame over the valid samples
    ups = [rotate_vector_inverse(q, WORLD_UP) for q in qs]
    tilt_from_start = [angle_between_deg(u, ups[0]) for u in ups]
    tilt_from_start = [float(x) if x is not None else 0.0 for x in tilt_from_start]
    peak_idx = max(range(len(tilt_from_start)), key=lambda k: tilt_from_start[k])
    peak_tilt = tilt_from_start[peak_idx]

    # upper-arm tilt needs the A04 mount reference
    tilt_reason: str | None = None
    start_tilt = end_tilt = tilt_change = None
    upper_arm_tilt_deg: list[float] | None = None
    long_axis_world: list[list[float]] | None = None
    if mount is not None and long_axis_device is not None:
        lws = [rotate_vector(q, long_axis_device) for q in qs]
        tilts = [angle_between_deg(v, WORLD_UP) for v in lws]
        if all(t is not None for t in tilts):
            upper_arm_tilt_deg = [float(t) for t in tilts]  # type: ignore[arg-type]
            start_tilt = upper_arm_tilt_deg[0]
            end_tilt = upper_arm_tilt_deg[-1]
            tilt_change = end_tilt - start_tilt
            long_axis_world = [list(v) for v in lws]
    else:
        tilt_reason = "mount_reference_unavailable"

    gravity_change = angle_between_deg(ups[0], ups[-1])
    cross_up = cross(ups[0], ups[-1])
    minimal_axis = normalize(cross_up, eps=1e-12) if gravity_change is not None and gravity_change > 1e-6 else None

    quality_values = []
    mag_values = []
    for i in idxs:
        if traj.quality is not None and i < len(traj.quality):
            quality_values.append(max(0.0, min(1.0, float(traj.quality[i]))))
        if traj.mag_used is not None and i < len(traj.mag_used):
            mag_values.append(bool(traj.mag_used[i]))
    quality = _mean(quality_values) if quality_values else 1.0
    mag_used_fraction = _mean([1.0 if x else 0.0 for x in mag_values]) if mag_values else None
    heading_reliable = bool(mag_used_fraction is not None and mag_used_fraction >= 0.9)
    motion_level = "adequate" if angle_deg >= min_rot else "low"

    trajectory = {
        "t_ms": ts,
        "quaternion_wxyz": [list(q) for q in qs],
        "up_sensor": [list(u) for u in ups],
        "tilt_from_start_deg": tilt_from_start,
    }
    if upper_arm_tilt_deg is not None:
        trajectory["upper_arm_tilt_deg"] = upper_arm_tilt_deg
    if long_axis_world is not None:
        trajectory["long_axis_world"] = long_axis_world

    reasons = [*extra_reasons]
    if axis_reason and axis_reason != "null_rotation_axis_low_motion":
        reasons.append(axis_reason)
    if tilt_reason:
        reasons.append(tilt_reason)
    if motion_level == "low":
        reasons.append("low_motion_amplitude")
    if not heading_reliable:
        reasons.append("heading_not_reliable")

    return OrientationFeatures(
        status="available",
        reason=None,
        reasons=tuple(dict.fromkeys(reasons)),
        mode="quaternion",
        rep_id=rep_id,
        start_ms=start,
        end_ms=end,
        n_samples=len(qs),
        expected_samples=expected,
        coverage=min(1.0, len(qs) / expected),
        quality=quality,
        first_t_ms=ts[0],
        last_t_ms=ts[-1],
        start_quaternion_wxyz=q_start,
        end_quaternion_wxyz=q_end,
        relative_quaternion_wxyz=q_rel,
        rotation_angle_deg=angle_deg,
        rotation_axis_world=axis_world,
        rotation_axis_device=axis_device,
        rotation_axis_body=axis_body,
        axis_gravity_angle_deg=axis_gravity_angle,
        axis_reason=axis_reason,
        start_tilt_deg=start_tilt,
        end_tilt_deg=end_tilt,
        tilt_change_deg=tilt_change,
        tilt_reason=tilt_reason,
        start_up_sensor=ups[0],
        end_up_sensor=ups[-1],
        gravity_change_deg=gravity_change,
        peak_tilt_deg=peak_tilt,
        peak_tilt_t_ms=ts[peak_idx],
        minimal_rotation_axis_sensor=minimal_axis,
        motion_level=motion_level,
        mount_used=mount is not None,
        heading_reliable=heading_reliable,
        mag_used_fraction=mag_used_fraction,
        trajectory=trajectory,
        config_version=str(cfg["config_version"]),
        source_ids=tuple(traj.source_ids),
    )


def _describe_from_gravity(
    traj: Any,
    g_valid: list[tuple[int, tuple[float, float, float]]],
    *,
    rep_id: str | None,
    start: float,
    end: float,
    expected: int,
    cfg: Mapping[str, Any],
    mount: Any,
    long_axis_device: tuple[float, float, float] | None,
    extra_reasons: Sequence[str],
    quaternion_reason: str | None,
) -> OrientationFeatures:
    geo = cfg["geometry"]
    min_rot = float(geo["min_rotation_angle_deg"])
    idxs = [i for i, _ in g_valid]
    ups = [u for _, u in g_valid]
    ts = [traj.t_ms[i] for i in idxs]
    start_up = ups[0]
    end_up = ups[-1]
    tilt_from_start = [float(angle_between_deg(u, start_up) or 0.0) for u in ups]
    peak_idx = max(range(len(tilt_from_start)), key=lambda k: tilt_from_start[k])
    peak_tilt = tilt_from_start[peak_idx]
    gravity_change = angle_between_deg(start_up, end_up)
    minimal_axis = (
        normalize(cross(start_up, end_up), eps=1e-12)
        if gravity_change is not None and gravity_change > 1e-6
        else None
    )

    tilt_reason: str | None = None
    start_tilt = end_tilt = tilt_change = None
    upper_arm_tilt_deg: list[float] | None = None
    if mount is not None and long_axis_device is not None:
        tilts = [angle_between_deg(long_axis_device, u) for u in ups]
        if all(t is not None for t in tilts):
            upper_arm_tilt_deg = [float(t) for t in tilts]  # type: ignore[arg-type]
            start_tilt = upper_arm_tilt_deg[0]
            end_tilt = upper_arm_tilt_deg[-1]
            tilt_change = end_tilt - start_tilt
    else:
        tilt_reason = "mount_reference_unavailable"

    gq = None
    if traj.gravity_quality is not None:
        vals = []
        for i in idxs:
            if i < len(traj.gravity_quality) and math.isfinite(float(traj.gravity_quality[i])):
                vals.append(max(0.0, min(1.0, float(traj.gravity_quality[i]))))
        if vals:
            gq = _mean(vals)
    quality = gq if gq is not None else 1.0
    motion_level = "adequate" if peak_tilt >= min_rot else "low"

    trajectory: dict[str, Any] = {
        "t_ms": ts,
        "up_sensor": [list(u) for u in ups],
        "tilt_from_start_deg": tilt_from_start,
    }
    if upper_arm_tilt_deg is not None:
        trajectory["upper_arm_tilt_deg"] = upper_arm_tilt_deg

    reasons = [*extra_reasons]
    if tilt_reason:
        reasons.append(tilt_reason)
    if motion_level == "low":
        reasons.append("low_motion_amplitude")
    reasons.append("quaternion_unavailable")
    if quaternion_reason and quaternion_reason != "quaternion_unavailable":
        reasons.append(quaternion_reason)

    return OrientationFeatures(
        status="available",
        reason=None,
        reasons=tuple(dict.fromkeys(reasons)),
        mode="gravity_reference",
        rep_id=rep_id,
        start_ms=start,
        end_ms=end,
        n_samples=len(ups),
        expected_samples=expected,
        coverage=min(1.0, len(ups) / expected),
        quality=quality,
        first_t_ms=ts[0],
        last_t_ms=ts[-1],
        start_quaternion_wxyz=None,
        end_quaternion_wxyz=None,
        relative_quaternion_wxyz=None,
        rotation_angle_deg=None,
        rotation_axis_world=None,
        rotation_axis_device=None,
        rotation_axis_body=None,
        axis_gravity_angle_deg=None,
        axis_reason="requires_quaternion_orientation",
        start_tilt_deg=start_tilt,
        end_tilt_deg=end_tilt,
        tilt_change_deg=tilt_change,
        tilt_reason=tilt_reason,
        start_up_sensor=start_up,
        end_up_sensor=end_up,
        gravity_change_deg=gravity_change,
        peak_tilt_deg=peak_tilt,
        peak_tilt_t_ms=ts[peak_idx],
        minimal_rotation_axis_sensor=minimal_axis,
        motion_level=motion_level,
        mount_used=mount is not None,
        heading_reliable=False,
        mag_used_fraction=None,
        trajectory=trajectory,
        config_version=str(cfg["config_version"]),
        source_ids=tuple(traj.source_ids),
    )


__all__ = ["describe_orientation"]
