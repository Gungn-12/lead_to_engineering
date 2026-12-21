"""Feature order, exact index/window rules and denominator guards (A10 必交 1)."""

from __future__ import annotations

from copy import deepcopy

import numpy as np
import pytest

from smartmuscle.classification import (
    BP_NAMES,
    B_NAMES,
    L_NAMES,
    LR_NAMES,
    P_NAMES,
    R_NAMES,
    S_NAMES,
    SP_NAMES,
    FeatureInputError,
    FeatureVector,
    electromechanical_diagnostics,
    extract_features,
    feature_names,
    feature_units,
    get_feature_spec,
)


def test_canonical_orders_lengths_and_units():
    assert len(B_NAMES) == 19
    assert len(S_NAMES) == 13
    assert len(P_NAMES) == 24
    assert len(BP_NAMES) == 43 == len(B_NAMES) + len(P_NAMES)
    assert len(SP_NAMES) == 37 == len(S_NAMES) + len(P_NAMES)
    assert len(L_NAMES) == 6 and len(R_NAMES) == 8 and len(LR_NAMES) == 14
    assert BP_NAMES == B_NAMES + P_NAMES
    assert SP_NAMES == S_NAMES + P_NAMES
    assert LR_NAMES == L_NAMES + R_NAMES
    for profile in ("B", "S", "P", "BP", "SP", "L", "R", "LR", "EMG_FLEX_WS"):
        spec = get_feature_spec(profile)
        assert len(spec.names) == len(spec.units) == len(set(spec.names))
        assert feature_names(profile) == spec.names
        assert feature_units(profile) == spec.units
    # No global correlation X dimension may enter the historical 14-d backup.
    assert len(LR_NAMES) == 14
    assert not any("corr" in name.lower() for name in LR_NAMES)


@pytest.mark.parametrize(
    ("n_rows", "expected_quarters"),
    [
        (4, [1, 1, 1, 1]),
        (5, [2, 1, 1, 1]),
        (6, [2, 2, 1, 1]),
        (7, [2, 2, 2, 1]),
        (10, [3, 3, 2, 2]),
    ],
)
def test_P_array_split_remainder_allocation_and_signed_directions(n_rows, expected_quarters):
    x = np.arange(n_rows * 9, dtype=float).reshape(n_rows, 9)
    # Make the six directional columns include negative signed gyro values.
    x[:, 3:6] *= np.array([1.0, -1.0, 1.0])
    fv = extract_features({"start_ms": 0, "end_ms": n_rows * 10}, {"imu": x}, "P")
    assert fv.diagnostics["imu_quarter_samples"] == expected_quarters
    expected = np.concatenate([part[:, :6].mean(axis=0) for part in np.array_split(x, 4)])
    assert np.allclose(fv.values, expected, rtol=0.0, atol=1e-12)
    assert np.any(fv.as_array() < 0.0)


def test_swapping_outer_quarters_preserves_base_stats_but_changes_direction():
    x = np.zeros((8, 9), dtype=float)
    x[0:2] = [1.0, 0.0, 0.0, 0.0, 0.0, 0.4, 10.0, 0.0, 0.0]
    x[2:4] = [2.0, 0.0, 0.0, 0.0, 0.0, 1.0, 11.0, 0.0, 0.0]
    x[4:6] = [4.0, 0.0, 0.0, 0.0, 0.0, -1.5, 12.0, 0.0, 0.0]
    x[6:8] = [8.0, 0.0, 0.0, 0.0, 0.0, -0.8, 13.0, 0.0, 0.0]
    swapped = np.concatenate([x[6:8], x[2:4], x[4:6], x[0:2]])
    r = {"start_ms": 0, "end_ms": 80}
    b1 = extract_features(r, {"imu": x}, "B")
    b2 = extract_features(r, {"imu": swapped}, "B")
    p1 = extract_features(r, {"imu": x}, "P")
    p2 = extract_features(r, {"imu": swapped}, "P")
    assert np.allclose(b1.values, b2.values, rtol=0.0, atol=1e-12)
    assert np.max(np.abs(p1.as_array() - p2.as_array())) > 0.5
    assert "imu_q1_mean_gz_rad_s" in P_NAMES


@pytest.mark.parametrize("profile", ["P", "BP", "SP"])
def test_fewer_than_four_imu_rows_cannot_produce_full_P(profile):
    x = np.arange(27, dtype=float).reshape(3, 9)
    with pytest.raises(FeatureInputError) as error:
        extract_features({"start_ms": 0, "end_ms": 30}, {"imu": x}, profile)
    assert error.value.code == "too_few_imu_samples_for_quarters"
    # B (19-d descriptive baseline) is defined with three rows; P/BP/SP are not.
    assert len(extract_features({"start_ms": 0, "end_ms": 30}, {"imu": x}, "B").values) == 19


def test_row_index_formula_uses_ceil_start_and_ceil_end():
    x = np.arange(30 * 9, dtype=float).reshape(30, 9)
    # ceil(11/10)=2, ceil(21/10)=3 -> exactly row index 2 (end-exclusive).
    fv = extract_features({"start_ms": 11, "end_ms": 21}, {"imu": x}, "B")
    assert fv.diagnostics["imu_row_range"] == [2, 3]
    assert np.allclose(fv.values[:9], x[2])
    # ceil(11/10)=2, ceil(19/10)=2 -> an empty slice is explicitly refused.
    with pytest.raises(FeatureInputError) as error:
        extract_features({"start_ms": 11, "end_ms": 19}, {"imu": x}, "B")
    assert error.value.code == "empty_imu_window"
    # Non-multiple of 10: ceil(1/10)=1 to ceil(11/10)=2 takes row 1 only.
    fv2 = extract_features({"start_ms": 1, "end_ms": 11}, {"imu": x}, "B")
    assert fv2.diagnostics["imu_row_range"] == [1, 2]
    assert np.allclose(fv2.values[:9], x[1])


def test_descriptive_pooled_std_gyro_p95_and_composition():
    rng = np.random.default_rng(7)
    x = rng.normal(size=(16, 9))
    r = {"start_ms": 0, "end_ms": 160}
    b = extract_features(r, {"imu": x}, "B").values
    s = extract_features(r, {"imu": x}, "S").values
    p = extract_features(r, {"imu": x}, "P").values
    bp = extract_features(r, {"imu": x}, "BP").values
    sp = extract_features(r, {"imu": x}, "SP").values
    gyro = float(np.percentile(np.linalg.norm(x[:, 3:6], axis=1) * 180.0 / np.pi, 95))
    expected_b = np.r_[x.mean(0), x.std(0), gyro]
    expected_s = np.r_[x[:, :6].mean(0), x[:, :6].std(0), gyro]
    assert np.allclose(b, expected_b, rtol=0.0, atol=1e-12)
    assert np.allclose(s, expected_s, rtol=0.0, atol=1e-12)
    assert np.allclose(bp, np.r_[expected_b, p], rtol=0.0, atol=1e-12)
    assert np.allclose(sp, np.r_[expected_s, p], rtol=0.0, atol=1e-12)
    # Population std (ddof=0), not sample std.
    assert np.allclose(b[9:18], np.std(x, axis=0, ddof=0), rtol=0.0, atol=1e-12)


def test_six_axis_signals_route_to_s_sp_and_nine_axis_requirement_is_explicit():
    rng = np.random.default_rng(8)
    six = rng.normal(size=(12, 6))
    r = {"start_ms": 0, "end_ms": 120}
    s6 = extract_features(r, {"imu": six}, "S")
    sp6 = extract_features(r, {"imu": six}, "SP")
    assert len(s6.values) == 13 and len(sp6.values) == 37
    # SP's first 13 dims are S, last 24 are quarter means from the six axes.
    assert np.allclose(sp6.values[:13], s6.values)
    for profile in ("B", "BP"):
        with pytest.raises(FeatureInputError) as error:
            extract_features(r, {"imu": six}, profile)
        assert error.value.code == "magnetic_axes_missing"


def test_given_features_exact_14_dim_order_and_formula(signals, rep):
    lv = extract_features(rep, signals, "L")
    rv = extract_features(rep, signals, "R")
    lr = extract_features(rep, signals, "LR")
    assert lr.names == LR_NAMES
    assert len(lr.values) == 14
    assert np.allclose(lr.values[:6], lv.values, rtol=0.0, atol=1e-12)
    assert np.allclose(lr.values[6:], rv.values, rtol=0.0, atol=1e-12)

    lo, hi = 250, 270  # [5000,5400) ms: ceil(5000/20)=250, floor(5400/20)=270
    e = np.asarray(signals["emg"], dtype=float)
    f = np.asarray(signals["flex"], dtype=float)
    u = np.sqrt(np.mean(e.reshape(-1, 10) ** 2, axis=1))[lo:hi]
    w = f[lo:hi] - np.median(f[:250])
    expected_l = np.r_[42.0, 112.5, np.percentile(w, [10, 50, 90, 100])]
    def relative(z):
        return np.array([part.mean() for part in np.array_split(z, 4)]) / (np.abs(z).mean() + 1e-8)

    expected_r = np.r_[relative(u), relative(w)]
    assert np.allclose(lv.values, expected_l, rtol=0.0, atol=1e-12)
    assert np.allclose(rv.values, expected_r, rtol=0.0, atol=1e-12)
    assert lr.diagnostics["given_window"]["emg_bin_range"] == [lo, hi]
    assert lr.diagnostics["global_correlation_features_used"] is False


def test_given_remainder_quarters_are_two_one_one_one(signals):
    # Five complete 20 ms bins -> array_split [2,1,1,1].
    rep = {"start_ms": 5000, "end_ms": 5100}
    fv = extract_features(rep, signals, "R")
    assert fv.diagnostics["given_window"]["emg_quarter_samples"] == [2, 1, 1, 1]
    assert fv.diagnostics["given_window"]["flex_quarter_samples"] == [2, 1, 1, 1]


def test_20ms_complete_bins_reject_empty_or_underfilled_and_do_not_silently_shorten(signals):
    for start, end, reason in (
        (5001.0, 5039.0, "empty_20ms_window"),
        (5001.0, 5040.0, "too_few_20ms_bins_for_quarters"),
        (5000.0, 5060.0, "too_few_20ms_bins_for_quarters"),
        (5000.0, 8021.0, "emg_window_out_of_bounds"),
    ):
        with pytest.raises(FeatureInputError) as error:
            extract_features({"start_ms": start, "end_ms": end}, signals, "LR")
        assert error.value.code == reason


def test_peak_timing_and_matched_level_loading_release_are_diagnostics_only(signals, rep):
    u = np.array([1.0, 2.0, 3.0, 4.0, 2.0, 3.0, 2.0, 1.0])
    w = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 3.0, 2.0, 1.0])
    diag = electromechanical_diagnostics(u, w, window_start_20ms_ms=0.0, n_level_bins=4)
    assert diag["peak_order"] == "emg_after_flex"
    assert diag["emg_peak_bin"] == 3 and diag["flex_peak_bin"] == 4
    assert diag["emg_peak_minus_flex_peak_ms"] == -20.0
    assert diag["loading_release"]["available"] is True
    assert diag["loading_release"]["n_matched_levels"] >= 1
    deltas = [row["loading_minus_release_uV"] for row in diag["loading_release"]["per_level"]]
    assert diag["loading_release"]["mean_loading_minus_release_uV"] == pytest.approx(np.mean(deltas))
    assert diag["loading_release"]["median_loading_minus_release_uV"] == pytest.approx(np.median(deltas))
    # The same diagnostic is present on LR but never adds any dimensions.
    lr = extract_features(rep, signals, "LR")
    assert len(lr.values) == 14
    assert "electromechanical" in lr.diagnostics
    long_lr = extract_features({"start_ms": 5000, "end_ms": 7900}, signals, "LR")
    long_diag = long_lr.diagnostics["electromechanical"]
    assert long_diag["loading_release"]["available"] is True
    assert len(long_diag["loading_release"]["per_level"]) <= 10
    assert len(long_lr.values) == 14


def test_low_amplitude_and_missing_or_incompatible_mdf_are_rejected(signals, rep):
    zero_emg = deepcopy(signals)
    zero_emg["emg"] = np.zeros_like(np.asarray(zero_emg["emg"]))
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, zero_emg, "LR")
    assert error.value.code == "low_signal_amplitude"

    zero_flex = deepcopy(signals)
    zero_flex["flex"][250:] = np.median(zero_flex["flex"][:250])
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, zero_flex, "LR")
    assert error.value.code == "low_signal_amplitude"

    no_mdf = deepcopy(signals)
    del no_mdf["historical_given_stats"]["mdf_hz"]
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, no_mdf, "LR")
    assert error.value.code == "mdf_unavailable"
    # R does not use MDF: it must remain computable when only MDF is missing.
    assert len(extract_features(rep, no_mdf, "R").values) == 8

    new_mdf = deepcopy(signals)
    new_mdf["historical_given_stats"]["mdf_profile"] = "welch_v04"
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, new_mdf, "LR")
    assert error.value.code == "mdf_profile_mismatch"


def test_signal_grid_shape_finite_and_flex_baseline_guards(signals, rep):
    nonnative = deepcopy(signals)
    nonnative["imu"] = {"values": np.asarray(signals["imu"]), "t_ms": np.arange(len(signals["imu"])) * 11.0}
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, nonnative, "B")
    assert error.value.code == "non_native_time_grid"

    bad_shape = deepcopy(signals)
    bad_shape["imu"] = np.zeros((10, 7))
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, bad_shape, "B")
    assert error.value.code == "invalid_imu_shape"

    nonfinite = deepcopy(signals)
    nonfinite["imu"][3, 3] = np.nan
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, nonfinite, "SP")
    assert error.value.code == "signal_not_finite"

    short_flex = deepcopy(signals)
    short_flex["flex"] = np.asarray(short_flex["flex"])[:249]
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, short_flex, "LR")
    assert error.value.code == "flex_baseline_too_short"

    with pytest.raises(FeatureInputError) as error:
        extract_features({"start_ms": 10, "end_ms": 5}, signals, "B")
    assert error.value.code == "invalid_rep_interval"


def test_a07_whole_session_profile_is_not_fabricated_by_feature_function(signals, rep):
    with pytest.raises(FeatureInputError) as error:
        extract_features(rep, signals, "EMG_FLEX_WS")
    assert error.value.code == "a07_whole_session_features_unavailable"


def test_feature_vector_rejects_wrong_length_and_nonfinite_values(signals, rep):
    fv = extract_features(rep, signals, "LR")
    with pytest.raises(FeatureInputError) as error:
        FeatureVector(spec=fv.spec, values=fv.values[:-1])
    assert error.value.code == "feature_length_mismatch"
    with pytest.raises(FeatureInputError) as error:
        FeatureVector(spec=fv.spec, values=(*fv.values[:-1], float("nan")))
    assert error.value.code == "feature_not_finite"
