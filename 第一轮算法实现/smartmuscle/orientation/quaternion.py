"""Pure quaternion / vector geometry used by A06.

Conventions (frozen for A06; documented in docs/modules/A06.md)
---------------------------------------------------------------
* Quaternion order is ``(w, x, y, z)`` and the product is the Hamilton
  product: ``(a * b)`` applies ``b`` first and then ``a``.
* ``q`` describes the **device/sensor frame expressed in the world frame**:
  a vector expressed in the sensor frame is rotated into the world frame by
  the **active** rotation ``R(q)``::

      v_world = rotate_vector(q, v_sensor)

  This is the convention of the VQF Python/C++ reference implementation
  (``getQuat6D/getQuat9D`` return the quaternion that rotates sensor-frame
  vectors into the earth frame).
* The world frame is right handed with **z up**: gravity acceleration is
  ``g_world = (0, 0, -9.80665) m/s^2`` and the "up" unit vector is
  ``(0, 0, 1)``.  An accelerometer at rest measures the specific force
  ``a_sensor = R(q)^T (0, 0, +g0)`` (up direction in the sensor frame).
* All angles returned in degrees are in ``[0, 180]``.

Nothing in this module estimates an orientation by itself: these are helpers
for the VQF adapter output, for the gravity-reference trajectory and for the
tests that build a *known* synthetic rotation.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]

GRAVITY_M_S2_DEFAULT = 9.80665
WORLD_UP: Vec3 = (0.0, 0.0, 1.0)
WORLD_GRAVITY: Vec3 = (0.0, 0.0, -GRAVITY_M_S2_DEFAULT)


# --------------------------------------------------------------------------- #
# basic vector / matrix helpers
# --------------------------------------------------------------------------- #
def is_finite_vec3(v: Sequence[float]) -> bool:
    return len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def cross(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (
        float(a[1] * b[2] - a[2] * b[1]),
        float(a[2] * b[0] - a[0] * b[2]),
        float(a[0] * b[1] - a[1] * b[0]),
    )


def norm(v: Sequence[float]) -> float:
    return math.sqrt(float(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]))


def normalize(v: Sequence[float], *, eps: float = 1e-12) -> Vec3 | None:
    """Return ``v / ||v||`` or ``None`` when the norm is below ``eps``."""

    if len(v) != 3:
        return None
    try:
        n = norm(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(n) or n <= eps:
        return None
    return (float(v[0]) / n, float(v[1]) / n, float(v[2]) / n)


def angle_between_deg(a: Sequence[float], b: Sequence[float], *, eps: float = 1e-12) -> float | None:
    """Angle in degrees between two vectors of *any* magnitude.

    Both vectors are normalised first and the dot product is clipped to
    ``[-1, 1]`` before ``acos`` so floating point round-off can never raise
    ``ValueError: math domain error``.  Returns ``None`` for a zero vector.
    """

    na = normalize(a, eps=eps)
    nb = normalize(b, eps=eps)
    if na is None or nb is None:
        return None
    c = dot(na, nb)
    c = max(-1.0, min(1.0, c))
    return math.degrees(math.acos(c))


def mat3_vec(m: Sequence[Sequence[float]], v: Sequence[float]) -> Vec3:
    return (
        float(m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2]),
        float(m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2]),
        float(m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2]),
    )


def mat3_t_vec(m: Sequence[Sequence[float]], v: Sequence[float]) -> Vec3:
    """Return ``M^T v`` for a row-major 3x3 matrix."""

    return (
        float(m[0][0] * v[0] + m[1][0] * v[1] + m[2][0] * v[2]),
        float(m[0][1] * v[0] + m[1][1] * v[1] + m[2][1] * v[2]),
        float(m[0][2] * v[0] + m[1][2] * v[1] + m[2][2] * v[2]),
    )


def is_rotation_matrix(m: Sequence[Sequence[float]], *, tol: float = 1e-4) -> tuple[bool, str | None]:
    """Validate that a row-major 3x3 matrix is a proper rotation (SO(3))."""

    try:
        if len(m) != 3 or any(len(row) != 3 for row in m):
            return False, "rotation_matrix_shape"
        vals = [[float(m[i][j]) for j in range(3)] for i in range(3)]
    except (TypeError, ValueError):
        return False, "rotation_matrix_not_numeric"
    if not all(math.isfinite(x) for row in vals for x in row):
        return False, "rotation_matrix_not_finite"
    for i in range(3):
        for j in range(3):
            s = sum(vals[k][i] * vals[k][j] for k in range(3))
            if abs(s - (1.0 if i == j else 0.0)) > tol:
                return False, "rotation_matrix_not_orthonormal"
    det = (
        vals[0][0] * (vals[1][1] * vals[2][2] - vals[1][2] * vals[2][1])
        - vals[0][1] * (vals[1][0] * vals[2][2] - vals[1][2] * vals[2][0])
        + vals[0][2] * (vals[1][0] * vals[2][1] - vals[1][1] * vals[2][0])
    )
    if abs(det - 1.0) > tol:
        return False, "rotation_matrix_reflection"
    return True, None


# --------------------------------------------------------------------------- #
# quaternion algebra: (w, x, y, z)
# --------------------------------------------------------------------------- #
def quaternion_norm(q: Sequence[float]) -> float:
    return math.sqrt(sum(float(c) * float(c) for c in q))


def quaternion_normalize(q: Sequence[float], *, eps: float = 1e-12) -> Quat | None:
    """Return a unit quaternion or ``None`` when the norm is below ``eps``."""

    if len(q) != 4:
        return None
    try:
        vals = [float(c) for c in q]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(c) for c in vals):
        return None
    n = math.sqrt(sum(c * c for c in vals))
    if not math.isfinite(n) or n <= eps:
        return None
    return (vals[0] / n, vals[1] / n, vals[2] / n, vals[3] / n)


def quaternion_conjugate(q: Sequence[float]) -> Quat:
    return (float(q[0]), -float(q[1]), -float(q[2]), -float(q[3]))


def quaternion_multiply(a: Sequence[float], b: Sequence[float]) -> Quat:
    """Hamilton product ``a * b`` (apply ``b`` first, then ``a``)."""

    aw, ax, ay, az = (float(c) for c in a)
    bw, bx, by, bz = (float(c) for c in b)
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quaternion_dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(sum(float(x) * float(y) for x, y in zip(a, b)))


def quaternion_from_axis_angle(axis: Sequence[float], angle_rad: float) -> Quat:
    """Unit quaternion for an active rotation of ``angle_rad`` about ``axis``."""

    u = normalize(axis)
    if u is None:
        raise ValueError("axis must be a non-zero 3-vector")
    half = 0.5 * float(angle_rad)
    s = math.sin(half)
    return (math.cos(half), u[0] * s, u[1] * s, u[2] * s)


def rotate_vector(q: Sequence[float], v: Sequence[float]) -> Vec3:
    """Active rotation: ``R(q) v`` using a (not necessarily unit) quaternion.

    Both ``q`` and ``-q`` give the same result.
    """

    qn = quaternion_normalize(q)
    if qn is None:
        raise ValueError("quaternion must be a non-zero finite 4-vector")
    w, x, y, z = qn
    vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
    # t = 2 * cross(q_vec, v); v' = v + w t + cross(q_vec, t)
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def rotate_vector_inverse(q: Sequence[float], v: Sequence[float]) -> Vec3:
    """Active rotation by ``conj(q)``: world vector -> sensor vector."""

    return rotate_vector(quaternion_conjugate(q), v)


def canonical_quaternion_sign(q: Sequence[float]) -> Quat:
    """Return a unit quaternion with ``w >= 0`` (first non-zero component > 0).

    This is the hemisphere convention used for the *first* sample of a
    trajectory so that ``q`` and ``-q`` describe identical features.
    """

    qn = quaternion_normalize(q)
    if qn is None:
        raise ValueError("quaternion must be a non-zero finite 4-vector")
    for c in qn:
        if abs(c) > 1e-12:
            return qn if c > 0 else tuple(-x for x in qn)  # type: ignore[return-value]
    return qn


def enforce_sign_continuity(quaternions: Iterable[Sequence[float] | None]) -> list[Quat | None]:
    """Normalise and make adjacent quaternions sign-continuous.

    The first valid sample is canonicalised (``w >= 0`` hemisphere); every
    later sample is negated when ``dot(previous, current) < 0``.  ``None``
    entries are preserved (they do not break the chain).
    """

    out: list[Quat | None] = []
    prev: Quat | None = None
    for q in quaternions:
        if q is None:
            out.append(None)
            continue
        qn = quaternion_normalize(q)
        if qn is None:
            out.append(None)
            continue
        if prev is None:
            cur = canonical_quaternion_sign(qn)
        else:
            cur = qn if quaternion_dot(prev, qn) >= 0.0 else tuple(-c for c in qn)  # type: ignore[assignment]
        out.append(cur)
        prev = cur
    return out


def quaternion_to_axis_angle(q: Sequence[float], *, eps: float = 1e-9) -> tuple[Vec3 | None, float]:
    """Return ``(axis, angle_rad)`` for a rotation quaternion.

    The angle is in ``[0, pi]``.  When the angle is below ``eps`` the axis is
    undefined and ``None`` is returned (``0`` rotation has no principal
    axis).  The axis sign is canonical: the first non-zero component is > 0.
    """

    qn = quaternion_normalize(q)
    if qn is None:
        raise ValueError("quaternion must be a non-zero finite 4-vector")
    w = max(-1.0, min(1.0, qn[0]))
    # Use atan2 of the vector part so small angles stay accurate.
    vnorm = math.sqrt(qn[1] ** 2 + qn[2] ** 2 + qn[3] ** 2)
    angle = 2.0 * math.atan2(vnorm, abs(w))
    if angle < eps or vnorm < eps:
        return None, 0.0
    axis = (qn[1] / vnorm, qn[2] / vnorm, qn[3] / vnorm)
    if w < 0:
        axis = (-axis[0], -axis[1], -axis[2])
    for c in axis:
        if abs(c) > 1e-12:
            if c < 0:
                axis = (-axis[0], -axis[1], -axis[2])
            break
    return axis, angle


def quaternion_angle_deg(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Angle of the relative rotation between two orientations (degrees)."""

    an = quaternion_normalize(a)
    bn = quaternion_normalize(b)
    if an is None or bn is None:
        return None
    d = abs(max(-1.0, min(1.0, quaternion_dot(an, bn))))
    return math.degrees(2.0 * math.acos(d))


__all__ = [
    "GRAVITY_M_S2_DEFAULT",
    "WORLD_UP",
    "WORLD_GRAVITY",
    "angle_between_deg",
    "canonical_quaternion_sign",
    "cross",
    "dot",
    "enforce_sign_continuity",
    "is_finite_vec3",
    "is_rotation_matrix",
    "mat3_t_vec",
    "mat3_vec",
    "norm",
    "normalize",
    "quaternion_angle_deg",
    "quaternion_conjugate",
    "quaternion_dot",
    "quaternion_from_axis_angle",
    "quaternion_multiply",
    "quaternion_norm",
    "quaternion_normalize",
    "quaternion_to_axis_angle",
    "rotate_vector",
    "rotate_vector_inverse",
]
