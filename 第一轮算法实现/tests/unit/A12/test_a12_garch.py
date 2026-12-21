"""A12 experimental GARCH(1,1) recursion and explicitly labelled likelihood proxy."""

from __future__ import annotations

import math

import numpy as np
import pytest

from smartmuscle.alignment import (
    AlignmentInputError,
    detect_emg_onset_garch,
    garch_variance_series,
    validate_garch_params,
)
from smartmuscle.alignment.garch import LIKELIHOOD_DEFINITION


def test_recursion_matches_hand_computed_three_samples():
    x = [2.0, -3.0, 1.0]
    result = garch_variance_series(
        x, 0.5, 0.1, 0.8, initial_variance=1.0, variance_floor=1e-6
    )
    v0 = 1.0
    v1 = 0.5 + 0.1 * 2.0**2 + 0.8 * v0
    v2 = 0.5 + 0.1 * (-3.0) ** 2 + 0.8 * v1
    assert result.variance_uv2 == pytest.approx((v0, v1, v2))
    assert result.stability_margin == pytest.approx(1.0 - 0.1 - 0.8)
    assert result.floor_clip_count == 0
    assert result.n_samples == 3


def test_recursion_uses_x_t_minus_one_not_x_t():
    # Changing x at index t must change variance only from index t+1 onward.
    base = garch_variance_series(
        [1.0, 2.0, 3.0, 4.0], 1.0, 0.2, 0.5, initial_variance=2.0
    ).variance_uv2
    changed = garch_variance_series(
        [1.0, 2.0, 30.0, 4.0], 1.0, 0.2, 0.5, initial_variance=2.0
    ).variance_uv2
    assert changed[0] == pytest.approx(base[0])
    assert changed[1] == pytest.approx(base[1])
    assert changed[2] == pytest.approx(base[2])
    assert changed[3] > base[3]


def test_likelihood_proxy_formula_is_explicit_and_paper_reproduction_is_false():
    x = [1.0, 2.0]
    result = garch_variance_series(
        x, 0.5, 0.1, 0.8, initial_variance=1.0, with_likelihood_proxy=True
    )
    v = result.variance_uv2
    expected = 0.5 * (math.log(v[0]) + x[0] ** 2 / v[0])
    assert result.likelihood_proxy[0] == pytest.approx(expected)
    assert "Gaussian conditional negative log-likelihood proxy" in LIKELIHOOD_DEFINITION
    assert "0.5*(log(sigma_t^2) + x_t^2/sigma_t^2)" in LIKELIHOOD_DEFINITION
    assert result.paper_reproduction is False
    assert result.likelihood_definition == LIKELIHOOD_DEFINITION


def test_variance_floor_clamps_and_counts_clips():
    x = [0.0] * 5
    result = garch_variance_series(
        x, 1e-9, 0.0, 0.0, initial_variance=0.001, variance_floor=0.01
    )
    assert min(result.variance_uv2) >= 0.01
    assert result.variance_uv2[0] == pytest.approx(0.01)
    assert result.floor_clip_count == 5


def test_parameter_validation_codes():
    for args, code in (
        ((1.0, -0.1, 0.5), "garch_parameter_negative"),
        ((1.0, 0.1, -0.5), "garch_parameter_negative"),
        ((0.0, 0.1, 0.5), "garch_omega_nonpositive"),
        ((1.0, 0.6, 0.4), "garch_not_stationary"),
        ((1.0, 0.7, 0.4), "garch_not_stationary"),
        ((float("nan"), 0.1, 0.5), "garch_parameter_invalid"),
        ((1.0, "a", 0.5), "garch_parameter_invalid"),
    ):
        with pytest.raises(AlignmentInputError) as exc:
            validate_garch_params(*args)
        assert exc.value.code == code


def test_initial_variance_and_floor_validation_codes():
    with pytest.raises(AlignmentInputError) as exc:
        garch_variance_series([1.0, 2.0], 1.0, 0.1, 0.5, initial_variance=None)
    assert exc.value.code == "garch_initial_variance_missing"
    with pytest.raises(AlignmentInputError) as exc:
        garch_variance_series([1.0, 2.0], 1.0, 0.1, 0.5, initial_variance=0.0)
    assert exc.value.code == "garch_initial_variance_invalid"
    with pytest.raises(AlignmentInputError) as exc:
        garch_variance_series(
            [1.0, 2.0], 1.0, 0.1, 0.5, initial_variance=1.0, variance_floor=0.0
        )
    assert exc.value.code == "garch_variance_floor_invalid"


def test_experimental_path_requires_native_500hz_and_clean_shape():
    with pytest.raises(AlignmentInputError) as exc:
        garch_variance_series(
            [1.0, 2.0], 1.0, 0.1, 0.5, initial_variance=1.0, sampling_rate_hz=100.0
        )
    assert exc.value.code == "garch_requires_native_500hz"
    with pytest.raises(AlignmentInputError) as exc:
        garch_variance_series([1.0, float("nan")], 1.0, 0.1, 0.5, initial_variance=1.0)
    assert exc.value.code == "non_finite_sample"


def test_garch_onset_detected_on_a_sustained_amplitude_step():
    rng = np.random.default_rng(0)
    x = np.concatenate([rng.normal(0, 5, 500), np.full(500, 100.0)])
    result = detect_emg_onset_garch(
        x,
        500.0,
        omega=1.0,
        alpha=0.02,
        beta=0.9,
        initial_variance=float(np.var(x[:100])),
        warmup_samples=100,
        threshold=3.0,
        sustain_samples=15,
        start_ms=0.0,
    )
    assert result.status == "available"
    assert result.onset_ms == pytest.approx(1000.0)
    assert result.crossing_index == 500
    assert result.warmup_samples == 100
    assert result.warmup_end_ms == pytest.approx(198.0)
    assert result.sustain_samples == 15
    assert result.paper_reproduction is False
    assert result.paper_consistency.startswith("pending")
    assert result.floor_clip_count == 0


def test_garch_warmup_and_no_exceedance_reasons():
    x = [0.1] * 200
    warm = detect_emg_onset_garch(
        x,
        500.0,
        omega=1.0,
        alpha=0.02,
        beta=0.9,
        initial_variance=1.0,
        warmup_samples=300,
    )
    assert warm.status == "unavailable"
    assert warm.reason == "search_window_too_short_or_inside_warmup"
    none = detect_emg_onset_garch(
        x,
        500.0,
        omega=1.0,
        alpha=0.02,
        beta=0.9,
        initial_variance=1.0,
        warmup_samples=10,
        threshold=1000.0,
    )
    assert none.status == "unavailable"
    assert none.reason == "no_sustained_exceedance_in_search_window"
