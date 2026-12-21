"""MDF profiles: window counting, scaling, integration and fixed vectors."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from smartmuscle.emg_features import (
    EmgFeatureError,
    app_legacy,
    app_legacy_band_upper_hz,
    app_legacy_window_length,
    history_bin256,
    welch_v04,
    welch_window_count,
)
from smartmuscle.emg_features.filtering import CausalSOSChain, chain_for_notch
from a07_helpers import FIXED, sine


VECTORS = json.loads((FIXED / "welch_v04_vectors.v1.json").read_text(encoding="utf-8"))
NODE = json.loads((FIXED / "app_legacy_node_parity.v1.json").read_text(encoding="utf-8"))
JS_INPUT = json.loads((FIXED / "js_parity_input.json").read_text(encoding="utf-8"))


def _cases():
    return {case["name"]: case for case in VECTORS["cases"]}


def test_255_256_384_samples_form_0_1_2_welch_windows():
    assert welch_window_count(255) == 0
    assert welch_window_count(256) == 1
    assert welch_window_count(384) == 2
    x = sine(1.0, 80.0, 384)
    r255 = welch_v04(x[:255])
    r256 = welch_v04(x[:256])
    r384 = welch_v04(x[:384])
    assert (r255.status, r255.reason, r255.n_windows, r255.mdf_hz) == (
        "unavailable", "window_too_short", 0, None,
    )
    assert r256.n_windows == 1 and r256.status == "available"
    assert r384.n_windows == 2 and r384.status == "available"
    assert r256.window_start_samples == (0,)
    assert r384.window_start_samples == (0, 128)
    assert r384.window_start_ms == (0.0, 256.0)
    # Window count grows by one for every complete overlapping window.
    assert welch_window_count(512) == 3
    assert welch_window_count(640) == 4


def test_official_mdf_expected_fixture_window_rules():
    """Read and check A18/A01's frozen expected app_legacy window rules."""

    fixture = json.loads(
        (FIXED.parents[2] / "tests" / "fixtures" / "acceptance" / "expected" / "mdf_expected.v1.json").read_text()
    )
    lengths = fixture["app_legacy_window_samples"]["input_lengths"]
    expected = fixture["app_legacy_window_samples"]["expected"]
    assert [app_legacy_window_length(n) for n in lengths] == expected
    fs = fixture["app_legacy_band_upper_hz"]["fs_hz"]
    assert [app_legacy_band_upper_hz(f) for f in fs] == fixture["app_legacy_band_upper_hz"]["expected"]
    assert fixture["welch_v04_window_samples"] == 256
    assert fixture["welch_v04_overlap_samples"] == 128
    assert fixture["welch_v04_interpolation_endpoints_hz"] == [20, 60, 120, 210]


def test_80hz_sine_welch_mdf_band_ratios_and_declared_tolerance():
    x = sine(1.0, 80.0, 768)
    result = welch_v04(x)
    assert result.status == "available"
    # stated frequency resolution 500/256 Hz; this 80 Hz vector differs by 0.0135 Hz
    assert result.frequency_resolution_hz == pytest.approx(500.0 / 256.0, abs=1e-15)
    assert abs(result.mdf_hz - 80.0) < 0.05  # declared tolerance
    ratios = result.band_ratios
    assert sum(ratios.values()) == pytest.approx(1.0, abs=1e-12)
    assert ratios["60_120"] > 0.999
    assert ratios["20_60"] < 1e-6 and ratios["120_210"] < 1e-6
    assert result.total_band_power_uv2 == pytest.approx(0.5, rel=1e-5)
    assert sum(result.band_powers_uv2.values()) == pytest.approx(result.total_band_power_uv2, rel=1e-12)
    assert result.band_powers_uv2["60_120"] == pytest.approx(
        result.total_band_power_uv2 * ratios["60_120"], rel=1e-12
    )


def test_one_sided_psd_scaling_integrates_to_signal_power():
    x = sine(1.0, 80.0, 768)
    result = welch_v04(x)
    integral = float(np.trapezoid(np.asarray(result.psd_uv2_per_hz), np.asarray(result.freq_hz)))
    # Periodic Hann averaged PSD, one-sided; Parseval check close to var(x)=0.5.
    assert integral == pytest.approx(0.5, rel=1e-3)
    assert all(v >= 0.0 for v in result.psd_uv2_per_hz)
    # demean: a constant signal must have zero band power after per-window demean
    dc = welch_v04(np.full(768, 5.0))
    assert dc.status == "unavailable" and dc.reason == "zero_power"
    assert dc.total_band_power_uv2 == pytest.approx(0.0, abs=0.0)


def test_fixed_vectors_welch_v04_and_histories_match_saved_values():
    for case in VECTORS["cases"]:
        x = np.asarray(case["samples"], dtype=np.float64)
        w = welch_v04(x).to_dict()
        ew = case["welch_v04"]
        for key in (
            "status", "reason", "n_samples", "n_windows", "window_start_samples",
            "window_start_ms", "window_samples", "overlap_samples", "sampling_rate_hz",
            "window_type", "band_hz", "algorithm_version",
        ):
            assert w[key] == ew[key], (case["name"], key)
        for key in ("mdf_hz", "mnf_hz", "total_band_power_uv2"):
            if ew[key] is None:
                assert w[key] is None, (case["name"], key)
            else:
                assert w[key] == pytest.approx(ew[key], rel=1e-12, abs=1e-15), (case["name"], key)
        np.testing.assert_allclose(
            np.asarray(w["psd_uv2_per_hz"], dtype=float),
            np.asarray(ew["psd_uv2_per_hz"], dtype=float),
            rtol=1e-11, atol=1e-15, equal_nan=True,
        )
        for band in ("20_60", "60_120", "120_210"):
            assert (w["band_ratios"][band] is None) == (ew["band_ratios"][band] is None)
            if ew["band_ratios"][band] is not None:
                assert w["band_ratios"][band] == pytest.approx(ew["band_ratios"][band], rel=1e-11)

        h = history_bin256(x).to_dict()
        eh = case["history_bin256"]
        assert h["profile"] == "history_bin256"
        assert h["status"] == eh["status"]
        assert h["n_windows"] == eh["n_windows"]
        assert h["mdf_hz"] == (None if eh["mdf_hz"] is None else pytest.approx(eh["mdf_hz"], abs=1e-12))
        if eh["mdf_hz"] is not None:
            step = 500.0 / 256.0
            assert h["mdf_hz"] / step == pytest.approx(round(h["mdf_hz"] / step), abs=1e-9)

        a = app_legacy(x).to_dict()
        ea = case["app_legacy"]
        assert a["profile"] == "app_legacy"
        assert a["status"] == ea["status"]
        assert a["n_windows"] == ea["n_windows"]
        assert a["window_samples"] == ea["window_samples"]
        assert a["mdf_hz"] == (None if ea["mdf_hz"] is None else pytest.approx(ea["mdf_hz"], abs=1e-12))


def test_three_profiles_are_kept_distinct_and_record_their_own_definitions():
    x = _cases()["chirp_40_to_200_512"]["samples"]
    w = welch_v04(np.asarray(x))
    h = history_bin256(np.asarray(x))
    a = app_legacy(np.asarray(x))
    assert w.profile == "welch_v04" and w.algorithm_version == "welch_v04"
    assert h.profile == "history_bin256" and h.algorithm_version == "history_bin256"
    assert a.profile == "app_legacy" and a.algorithm_version == "app_legacy"
    assert w.window_samples == 256 and w.overlap_samples == 128
    assert h.window_samples == 256 and h.overlap_samples == 128
    assert a.window_samples == 512 and a.overlap_samples == 256
    # They need not agree; the fixed vector confirms they don't on this chirp.
    assert h.mdf_hz != pytest.approx(w.mdf_hz, abs=1e-6)
    assert a.mdf_hz != pytest.approx(h.mdf_hz, abs=1e-6)
    # only welch_v04 defines the three integrated band ratios
    assert all(v is None for v in h.band_ratios.values())
    assert all(v is None for v in a.band_ratios.values())
    assert all(v is not None for v in w.band_ratios.values())


def test_welch_integration_grid_contains_exact_endpoints_and_is_reproducible():
    x = sine(1.0, 80.0, 768)
    r = welch_v04(x)
    grid = np.asarray(r.integration_grid_hz, dtype=float)
    for endpoint in (20.0, 60.0, 120.0, 210.0):
        assert np.any(np.isclose(grid, endpoint, atol=1e-10))
    assert grid[0] == pytest.approx(20.0)
    assert grid[-1] == pytest.approx(210.0)
    # Independent re-integration from the returned averaged one-sided PSD.
    p = np.interp(grid, np.asarray(r.freq_hz), np.asarray(r.psd_uv2_per_hz))
    seg = 0.5 * (p[1:] + p[:-1]) * np.diff(grid)
    cum = np.concatenate(([0.0], np.cumsum(seg)))
    np.testing.assert_allclose(cum, np.asarray(r.cumulative_band_power_uv2), rtol=1e-12, atol=1e-15)
    assert cum[-1] == pytest.approx(r.total_band_power_uv2, rel=1e-12)
    # first cumulative crossing of half total, interpolated linearly
    i = int(np.searchsorted(cum, cum[-1] / 2.0, side="left"))
    frac = (cum[-1] / 2.0 - cum[i - 1]) / (cum[i] - cum[i - 1])
    expected_mdf = grid[i - 1] + frac * (grid[i] - grid[i - 1])
    assert r.mdf_hz == pytest.approx(expected_mdf, rel=1e-12, abs=1e-12)
    for name, (lo, hi) in zip(("20_60", "60_120", "120_210"), ((20, 60), (60, 120), (120, 210))):
        ia, ib = np.argmin(np.abs(grid - lo)), np.argmin(np.abs(grid - hi))
        assert r.band_powers_uv2[name] == pytest.approx(cum[ib] - cum[ia], rel=1e-12, abs=1e-15)


def test_low_power_zero_power_and_short_window_reasons():
    short = welch_v04(sine(1.0, 80.0, 255))
    assert short.status == "unavailable" and short.reason == "window_too_short"
    assert short.n_windows == 0 and short.mdf_hz is None
    assert all(v is None for v in short.band_ratios.values())

    zero = welch_v04(np.zeros(256))
    assert zero.status == "unavailable" and zero.reason == "zero_power"
    assert zero.mdf_hz is None and zero.total_band_power_uv2 == 0.0

    tiny = welch_v04(1e-8 * sine(1.0, 80.0, 256))
    assert tiny.status == "unavailable" and tiny.reason == "low_power"
    assert tiny.mdf_hz is None and tiny.total_band_power_uv2 is not None
    assert tiny.total_band_power_uv2 < 1e-12

    with pytest.raises(EmgFeatureError) as excinfo:
        welch_v04(sine(1.0, 80.0, 256), sampling_rate_hz=1000.0)
    assert excinfo.value.code == "unsupported_sampling_rate"


def test_app_legacy_port_matches_original_node_execution():
    raw = np.asarray(JS_INPUT["joined_samples_uv"], dtype=np.float64)
    chain = CausalSOSChain(chain_for_notch("50"))
    filtered = np.array([chain.next(v) for v in raw])
    np.testing.assert_allclose(filtered, np.asarray(NODE["filter"]["filtered_js"]), rtol=0.0, atol=1e-12)
    assert NODE["filter"]["chunked_equals_joined"] is True

    r = app_legacy(filtered, sampling_rate_hz=500.0)
    js = NODE["app_legacy"]
    assert r.status == "available"
    assert r.mdf_hz == pytest.approx(js["mdf"], abs=1e-12)
    assert r.mnf_hz == pytest.approx(js["mnf"], abs=1e-10)
    assert r.frequency_resolution_hz == pytest.approx(js["df"], abs=1e-15)
    assert r.window_samples == js["window_samples"] == 512
    assert r.n_windows == js["n_windows"] == 1
    lo = int(math.ceil(20.0 * 512 / 500.0))
    hi = int(math.floor(225.0 * 512 / 500.0))
    np.testing.assert_allclose(
        np.asarray(r.psd_uv2_per_hz)[lo : hi + 1], np.asarray(js["power"]), rtol=1e-10, atol=1e-14
    )
    np.testing.assert_allclose(
        np.asarray(r.freq_hz)[lo : hi + 1], np.asarray(js["freq"]), rtol=1e-12, atol=1e-14
    )
    # engine.js loop k=1..n/2-1 does not accumulate DC or Nyquist
    assert r.psd_uv2_per_hz[0] == 0.0
    assert r.psd_uv2_per_hz[-1] == 0.0


def test_app_legacy_input_length_ge_64_window_rule_and_short_reason():
    for n, expected in ((63, None), (64, 64), (100, 64), (127, 64), (128, 128), (300, 256), (512, 512), (5000, 512)):
        assert app_legacy_window_length(n) == expected
    r = app_legacy(sine(1.0, 80.0, 63))
    assert r.status == "unavailable" and r.reason == "input_shorter_than_64"
    assert r.mdf_hz is None and r.n_windows == 0
    r256 = app_legacy(sine(1.0, 80.0, 256))
    assert r256.window_samples == 256
    assert r256.n_windows == 1  # 256-sample input, n=256, offset 0 only
    r384 = app_legacy(sine(1.0, 80.0, 384))
    assert r384.window_samples == 256 and r384.n_windows == 2  # offsets 0 and 128
    assert app_legacy_band_upper_hz(500.0) == 225.0
    assert app_legacy_band_upper_hz(1000.0) == 450.0
    assert app_legacy_band_upper_hz(100.0) == 45.0


def test_history_bin256_uses_discrete_first_bin_and_not_interpolated_mdf():
    x = sine(1.0, 80.0, 768)
    h = history_bin256(x)
    step = 500.0 / 256.0
    assert h.mdf_hz / step == pytest.approx(round(h.mdf_hz / step), abs=1e-12)
    assert h.interpolation_endpoints_hz is None
    assert h.integration_grid_hz is None
    w = welch_v04(x)
    assert w.interpolation_endpoints_hz == (20.0, 60.0, 120.0, 210.0)
    # discrete 80.078125 Hz vs interpolated 79.9865 Hz: not interchangeable
    assert h.mdf_hz == pytest.approx(80.078125, abs=1e-12)
    assert w.mdf_hz != pytest.approx(h.mdf_hz, abs=1e-4)
    with pytest.raises(EmgFeatureError):
        history_bin256(x, sampling_rate_hz=1000.0)
