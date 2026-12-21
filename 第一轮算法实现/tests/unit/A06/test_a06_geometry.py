"""A06 geometry: quaternion conventions, normalisation, dot clipping, sign continuity."""

from __future__ import annotations

import math

import pytest

from smartmuscle.orientation import (
    angle_between_deg,
    enforce_sign_continuity,
    is_rotation_matrix,
    quaternion_from_axis_angle,
    quaternion_multiply,
    quaternion_to_axis_angle,
    rotate_vector,
    rotate_vector_inverse,
)


def test_known_90_degree_rotation_about_y_moves_up_to_x():
    q = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    v = rotate_vector(q, (0.0, 0.0, 1.0))
    assert v == pytest.approx((1.0, 0.0, 0.0), abs=1e-12)
    # z is the world up: the body-frame up direction is R(q)^T up_world
    up_sensor = rotate_vector_inverse(q, (0.0, 0.0, 1.0))
    assert up_sensor == pytest.approx((-1.0, 0.0, 0.0), abs=1e-12)


def test_quaternion_and_its_negative_give_the_same_rotation():
    q = quaternion_from_axis_angle((0.3, -0.5, 0.8), 1.234)
    for v in ((1.0, 2.0, 3.0), (0.0, 0.0, 1.0), (-4.0, 0.2, 0.9)):
        assert rotate_vector(q, v) == pytest.approx(
            rotate_vector(tuple(-c for c in q), v), abs=1e-12
        )


def test_unormalised_quaternion_is_normalised_before_rotation():
    q = quaternion_from_axis_angle((0.0, 0.0, 1.0), 0.7)
    scaled = tuple(c * 7.5 for c in q)
    assert rotate_vector(scaled, (1.0, 0.0, 0.0)) == pytest.approx(
        rotate_vector(q, (1.0, 0.0, 0.0)), abs=1e-12
    )


def test_quaternion_multiply_applies_second_argument_first():
    qz = quaternion_from_axis_angle((0.0, 0.0, 1.0), math.pi / 2.0)
    qy = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    composed = quaternion_multiply(qz, qy)
    v0 = (1.0, 0.0, 0.0)
    stepwise = rotate_vector(qz, rotate_vector(qy, v0))
    assert rotate_vector(composed, v0) == pytest.approx(stepwise, abs=1e-12)


def test_angle_between_normalises_inputs_and_clips_the_dot_product():
    assert angle_between_deg((3.0, 0.0, 0.0), (7.0, 0.0, 0.0)) == pytest.approx(0.0, abs=1e-12)
    assert angle_between_deg((1.0, 0.0, 0.0), (-1.0, 1e-15, 0.0)) == pytest.approx(180.0, abs=1e-9)
    # unnormalised antiparallel vectors must still not raise a math domain error
    assert angle_between_deg((2.0, 0.0, 0.0), (-5.0, 0.0, 0.0)) == pytest.approx(180.0)
    assert angle_between_deg((1.0, 0.0, 0.0), (1.0, 1e-16, 0.0)) < 1e-12
    assert angle_between_deg((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)) is None
    assert angle_between_deg((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)) is None


def test_zero_rotation_has_no_principal_axis_none():
    axis, angle = quaternion_to_axis_angle((1.0, 0.0, 0.0, 0.0))
    assert angle == 0.0
    assert axis is None
    axis, angle = quaternion_to_axis_angle((2.0, 0.0, 0.0, 0.0))  # unnormalised identity
    assert axis is None and angle == 0.0


def test_180_degree_axis_is_canonical_and_non_negative_first_component():
    q = quaternion_from_axis_angle((0.0, 0.0, 1.0), math.pi)
    axis, angle = quaternion_to_axis_angle(q)
    assert angle == pytest.approx(math.pi, abs=1e-9)
    assert axis == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)
    # exact sign flip must not flip the canonical axis
    axis2, _ = quaternion_to_axis_angle(tuple(-c for c in q))
    assert axis2 == pytest.approx(axis, abs=1e-9)


def test_sign_continuity_is_hemisphere_canonical_and_q_minus_q_identical():
    a = quaternion_from_axis_angle((0.1, 0.2, 0.3), 0.4)
    b = quaternion_from_axis_angle((0.1, 0.2, 0.3), 0.9)
    seq = [a, tuple(-c for c in b), tuple(-c for c in a), b]
    out = enforce_sign_continuity(seq)
    assert all(q is not None for q in out)
    for prev, cur in zip(out, out[1:]):
        assert sum(x * y for x, y in zip(prev, cur)) >= 0.0
    # the first sample lands in the w>=0 hemisphere
    assert out[0][0] >= 0.0
    # negating every input gives exactly the same normalised sequence
    negated = [tuple(-c for c in q) for q in seq]
    assert enforce_sign_continuity(negated) == out
    # None entries are preserved and do not break the chain
    with_none = enforce_sign_continuity([a, None, tuple(-c for c in b)])
    assert with_none[1] is None and with_none[0] == out[0]


def test_is_rotation_matrix_accepts_proper_rotation_and_rejects_reflection():
    ok, why = is_rotation_matrix([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    assert ok and why is None
    ok, why = is_rotation_matrix([[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    assert not ok and why == "rotation_matrix_reflection"
    ok, why = is_rotation_matrix([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 0.9]])
    assert not ok and why == "rotation_matrix_not_orthonormal"
    ok, why = is_rotation_matrix([[1.0, 0.0], [0.0, 1.0]])
    assert not ok
