"""Theil–Sen same-phase trends and the optional independent db4 branch."""

from __future__ import annotations

from statistics import median

import numpy as np
import pytest

from smartmuscle.emg_features import (
    FEATURE_VERSION,
    combine_wavelet_runs,
    phase_features,
    theil_sen,
    trend_by_phase,
    wavelet_band_energies,
)
from a07_helpers import clean_quality, make_signal, phase, sine


def _point(i, *, phase_type="concentric", mdf=100.0, ratio=0.20, condition=None, **kw):
    p = {
        "session_id": "sess-1", "set_id": "set-1", "rep_id": f"rep-{i}",
        "phase_type": phase_type, "rep_order": i, "condition": condition,
        "mdf_hz": mdf, "band_20_60_ratio": ratio, "status": "available",
        "quality": 1.0, "comparable": True,
        "mdf_profile": "welch_v04", "feature_scope": "phase",
        "feature_version": FEATURE_VERSION, "branch": "filtered",
        "sampling_rate_hz": 500.0, "window_type": "hann_periodic",
        "window_samples": 256, "overlap_samples": 128,
        "band_hz": [20.0, 210.0], "algorithm_version": "welch_v04",
    }
    p.update(kw)
    return p


def test_theil_sen_is_median_pairwise_slope_and_resists_one_large_outlier():
    x = [0, 1, 2, 3, 4]
    y = [0.0, 1.0, 2.0, 3.0, -100.0]
    manual = sorted(
        (y[j] - y[i]) / (x[j] - x[i])
        for i in range(5) for j in range(i + 1, 5)
    )
    result = theil_sen(x, y)
    assert result["slope"] == pytest.approx(median(manual))
    assert result["slope"] == pytest.approx(1.0)
    assert result["intercept"] == pytest.approx(0.0)
    assert result["n_pairs"] == 10 and result["n"] == 5
    # ordinary least squares would be pulled strongly negative by -100
    assert float(np.polyfit(np.asarray(x, float), np.asarray(y, float), 1)[0]) < 0.0
    assert theil_sen([0, 0], [1, 2])["slope"] is None
    assert theil_sen([0, 1], [1, 2])["slope"] == pytest.approx(1.0)


def test_trend_by_phase_keeps_phases_separate_and_returns_claimed_slopes():
    points = []
    for i in range(5):
        points.append(_point(i, phase_type="concentric", mdf=100 - 2 * i, ratio=0.20 + 0.03 * i))
        points.append(_point(i, phase_type="eccentric", mdf=90 - i, ratio=0.30 - 0.01 * i))
    trends = trend_by_phase(points)
    by_phase = {t.phase_type: t for t in trends}
    assert set(by_phase) == {"concentric", "eccentric"}
    c = by_phase["concentric"]
    assert c.status == "available" and c.n_used == 5 and c.n_excluded == 0
    assert c.mdf.slope == pytest.approx(-2.0)
    assert c.mdf.unit == "Hz/rep"
    assert c.low_band_ratio.slope == pytest.approx(0.03)
    assert c.low_band_ratio.unit == "1/rep"
    e = by_phase["eccentric"]
    assert e.mdf.slope == pytest.approx(-1.0)
    assert e.low_band_ratio.slope == pytest.approx(-0.01)
    # no cross-phase pooling: each group sees its own five points only
    assert c.n_total == 5 and e.n_total == 5
    assert set(c.used_rep_ids) == {f"rep-{i}" for i in range(5)}
    assert len(c.used_rep_ids) == 5 and len(e.used_rep_ids) == 5


def test_trend_condition_groups_are_never_mixed():
    points = []
    for i in range(4):
        points.append(_point(i, condition="slow", mdf=100 - 4 * i, ratio=0.10 + 0.02 * i))
        points.append(_point(i, condition="fast", mdf=100 - i, ratio=0.20 + 0.01 * i))
    trends = trend_by_phase(points)
    assert len(trends) == 2
    by_cond = {t.condition: t for t in trends}
    assert by_cond["slow"].mdf.slope == pytest.approx(-4.0)
    assert by_cond["fast"].mdf.slope == pytest.approx(-1.0)
    assert by_cond["slow"].low_band_ratio.slope == pytest.approx(0.02)
    assert by_cond["fast"].low_band_ratio.slope == pytest.approx(0.01)


def test_trend_excludes_missing_and_low_quality_points_with_reasons():
    points = [_point(i, mdf=100 - i, ratio=0.2 + 0.01 * i) for i in range(3)]
    points.append(_point(3, mdf=None, ratio=None, mdf_reason="window_too_short", status="available"))
    points.append(_point(4, mdf=10.0, ratio=0.5, quality=0.2))
    out = trend_by_phase(points, min_quality=0.5)
    assert len(out) == 1
    t = out[0]
    assert t.n_total == 5 and t.n_used == 3 and t.n_excluded == 2
    assert sum(t.excluded.values()) == 2
    assert any("missing" in k for k in t.excluded)
    assert t.excluded["below_min_quality"] == 1
    assert t.mdf.n == 3  # slope uses only the three usable points

    fewer = trend_by_phase(points[:2] + points[3:], min_quality=0.5)
    assert fewer[0].n_used == 2
    assert fewer[0].status == "unavailable"
    assert fewer[0].reason == "insufficient_valid_reps"
    assert fewer[0].mdf.slope is None


def test_trend_refuses_mixed_provenance_and_incomparable_points():
    points = [_point(i) for i in range(4)]
    mixed = [dict(p) for p in points]
    mixed[2]["mdf_profile"] = "history_bin256"
    out = trend_by_phase(mixed)
    assert len(out) == 1
    assert out[0].status == "unavailable" and out[0].reason == "incompatible_feature_provenance"
    assert out[0].mdf.slope is None and out[0].low_band_ratio.slope is None
    assert out[0].n_used == 0

    incomparable = [dict(p) for p in points]
    incomparable[1]["comparable"] = False
    o2 = trend_by_phase(incomparable)
    assert o2[0].n_used == 3 and o2[0].excluded.get("not_comparable") == 1

    status_bad = [dict(p) for p in points]
    status_bad[0]["status"] = "unavailable"
    o3 = trend_by_phase(status_bad)
    assert o3[0].n_used == 3 and o3[0].excluded.get("status_unavailable") == 1


def test_trend_accepts_real_phase_features_results():
    results = []
    freqs = [100.0, 95.0, 90.0, 85.0]
    for i, f in enumerate(freqs):
        sig = make_signal(900, freq=f, rep_id=f"rep-{i}")
        r = phase_features(sig, phase(100.0, 612.0, "concentric"), clean_quality())
        assert r.status == "available" and r.metrics["mdf_hz"].value is not None
        results.append(r)
    trends = trend_by_phase(results)
    assert len(trends) == 1
    t = trends[0]
    assert t.phase_type == "concentric" and t.n_used == 4
    assert t.status == "available" and t.mdf.slope < 0.0
    assert t.mdf.unit == "Hz/rep"
    assert list(t.used_rep_ids) == [f"rep-{i}" for i in range(4)]
    expected = theil_sen(
        [0, 1, 2, 3], [r.metrics["mdf_hz"].value for r in results]
    )["slope"]
    assert t.mdf.slope == pytest.approx(expected)


def test_wavelet_nominal_dyadic_bands_put_sine_energy_in_expected_detail_level():
    expected = {200.0: "D1", 90.0: "D2", 50.0: "D3", 20.0: "D4"}
    for freq, level in expected.items():
        result = wavelet_band_energies(sine(1.0, freq, 1024))
        assert result["status"] == "available"
        assert result["levels_used"] == 4
        assert result["wavelet"] == "db4" and result["boundary_extension"] == "periodic"
        ratios = result["detail_energy_ratios"]
        assert max(ratios, key=ratios.get) == level, (freq, ratios)
        assert ratios[level] > 0.5
        assert result["nominal_bands_hz"][level] == [
            500.0 / (2 ** (int(level[1]) + 1)), 500.0 / (2 ** int(level[1]))
        ]


def test_wavelet_denominator_trim_and_energy_accounting_are_explicit():
    x = sine(1.0, 80.0, 256)
    r = wavelet_band_energies(x)
    assert r["trim_coefficients_per_level"] == 7
    assert r["valid_coefficients"] == {"D1": 121, "D2": 57, "D3": 25, "D4": 9}
    assert r["effective_input_samples"] == {"D1": 242, "D2": 228, "D3": 200, "D4": 144}
    ratio_sum = sum(r["detail_energy_ratios"].values()) + r["approximation_energy_ratio"]
    assert ratio_sum == pytest.approx(1.0, abs=1e-12)
    assert r["retained_total_energy_uv2"] == pytest.approx(
        sum(r["detail_energy_uv2"].values()) + r["approximation_energy_uv2"]
    )
    assert 0.0 < r["energy_retention_fraction"] <= 1.0
    assert "retained_total_decomposition_energy" in r["energy_denominator"]
    assert r["not_equal_to_welch_bands"] is True
    assert wavelet_band_energies(sine(1.0, 80.0, 8))["status"] == "unavailable"


def test_wavelet_runs_are_never_concatenated_across_a_gap():
    runs = [sine(1.0, 200.0, 512), sine(1.0, 50.0, 512)]
    combined = combine_wavelet_runs(runs)
    assert combined["status"] == "available"
    assert combined["n_runs_used"] == 2
    assert ratio_sum(combined) == pytest.approx(1.0, abs=1e-12)
    # With two disjoint runs, D1 and D3 both have substantial energy; a single
    # concatenated sine would not produce this mixture.
    assert combined["detail_energy_ratios"]["D1"] > 0.2
    assert combined["detail_energy_ratios"]["D3"] > 0.2
    assert combined["valid_coefficients"]["D1"] == 2 * wavelet_band_energies(runs[0])["valid_coefficients"]["D1"]
    assert combine_wavelet_runs([sine(1.0, 80.0, 8)])["status"] == "unavailable"


def ratio_sum(result):
    return sum(result["detail_energy_ratios"].values()) + result["approximation_energy_ratio"]


def test_trend_can_include_wavelet_ratio_slopes_opt_in():
    points = []
    for i in range(4):
        p = _point(i, mdf=100 - i, ratio=0.2 + 0.01 * i)
        p["wavelet_d1_ratio"] = 0.4 - 0.02 * i
        p["wavelet_d2_ratio"] = 0.3 + 0.01 * i
        points.append(p)
    trends = trend_by_phase(points, include_wavelet=True)
    t = trends[0]
    assert set(t.wavelet) == {f"wavelet_d{level}_ratio" for level in range(1, 5)}
    assert t.wavelet["wavelet_d1_ratio"].slope == pytest.approx(-0.02)
    assert t.wavelet["wavelet_d2_ratio"].slope == pytest.approx(0.01)
    assert t.wavelet["wavelet_d3_ratio"].slope is None
