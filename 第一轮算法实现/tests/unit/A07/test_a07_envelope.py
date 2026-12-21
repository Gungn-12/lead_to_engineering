"""25-point RMS envelope and algorithm-06 shape metrics."""

from __future__ import annotations

import math

import numpy as np
import pytest

from smartmuscle.emg_features import (
    envelope_metrics,
    extract_envelope,
    select_phase_envelope,
    top10_count,
)


def test_top10_count_rounding_is_ceil_and_at_least_one():
    assert top10_count(10) == 1
    assert top10_count(11) == 2
    assert top10_count(20) == 2
    assert top10_count(1) == 1
    assert top10_count(0) == 0
    assert top10_count(100) == 10
    assert top10_count(101) == 11
    assert top10_count(99) == 10
    assert top10_count(7) == 1


def test_same_total_energy_early_burst_vs_uniform_activity():
    times = np.arange(20, dtype=np.float64) * 10.0
    uniform = np.ones(20, dtype=np.float64)
    burst = np.zeros(20, dtype=np.float64)
    burst[0] = math.sqrt(20.0)  # same sum(E^2) == 20 as uniform
    mu = envelope_metrics(uniform, times, phase_start_ms=0.0, phase_end_ms=200.0, hop_ms=10.0)
    mb = envelope_metrics(burst, times, phase_start_ms=0.0, phase_end_ms=200.0, hop_ms=10.0)
    assert mu["energy_sum_uv2"] == pytest.approx(mb["energy_sum_uv2"])
    assert mu["top10_energy_ratio"] == pytest.approx(0.10)
    assert mb["top10_energy_ratio"] == pytest.approx(1.0)
    assert mu["top10_count"] == 2 and mb["top10_count"] == 2
    assert mu["cog_pct"] == pytest.approx(47.5)
    assert mb["cog_pct"] == pytest.approx(0.0)
    assert mu["cog_ms"] == pytest.approx(95.0)
    assert mb["cog_ms"] == pytest.approx(0.0)
    # Shape differs dramatically while the total energy is identical.
    assert mu["top10_energy_ratio"] < mb["top10_energy_ratio"]
    assert mu["cog_pct"] > mb["cog_pct"]
    # Active duration counts hop, not the 50 ms window length.
    assert mu["active_duration_ms"] == pytest.approx(200.0)
    assert mb["active_duration_ms"] == pytest.approx(10.0)


def test_active_duration_accumulates_hop_not_overlapping_window_length():
    times = np.arange(10, dtype=np.float64) * 10.0
    values = np.ones(10)
    m = envelope_metrics(values, times, phase_start_ms=0.0, phase_end_ms=100.0, hop_ms=10.0)
    assert m["active_window_count"] == 10
    assert m["active_duration_ms"] == pytest.approx(100.0)  # 10 windows * hop 10 ms
    assert m["active_duration_ms"] != pytest.approx(500.0)  # not 10 * 50 ms window
    assert m["active_ratio"] == pytest.approx(1.0)

    # A real 25-point/hop-5 envelope on 1 s has fewer active-ms than the sum
    # of its overlapping 50 ms windows would claim.
    x = np.ones(500, dtype=np.float64)
    env = extract_envelope(x, start_ms=0.0)
    vals, ts = select_phase_envelope(env, 0.0, 1000.0)
    m2 = envelope_metrics(vals, ts, phase_start_ms=0.0, phase_end_ms=1000.0, hop_ms=10.0)
    assert m2["n_windows"] == 96
    assert m2["active_duration_ms"] == pytest.approx(960.0)
    assert m2["active_duration_ms"] <= 1000.0
    assert m2["active_duration_ms"] != pytest.approx(96 * 50.0)


def test_decay50_and_not_reached_reason():
    times = np.arange(5, dtype=np.float64) * 10.0
    m = envelope_metrics(
        np.array([0.8, 1.2, 1.0, 0.4, 0.2]), times,
        phase_start_ms=0.0, phase_end_ms=50.0, hop_ms=10.0,
    )
    assert m["peak_time_ms"] == pytest.approx(10.0)
    assert m["decay50_time_ms"] == pytest.approx(30.0)
    assert m["decay50_ms"] == pytest.approx(20.0)

    # First of equal maxima (np.argmax) is the documented peak selection.
    tie = envelope_metrics(
        np.array([1.0, 1.0, 0.4, 0.2]), np.arange(4) * 10.0,
        phase_start_ms=0.0, phase_end_ms=40.0, hop_ms=10.0,
    )
    assert tie["peak_time_ms"] == pytest.approx(0.0)
    assert tie["decay50_ms"] == pytest.approx(20.0)  # 0.4 at t=20 is <= 0.5*1.0

    n = envelope_metrics(
        np.array([1.0, 1.0, 0.9, 0.8]), np.arange(4) * 10.0,
        phase_start_ms=0.0, phase_end_ms=40.0, hop_ms=10.0,
    )
    assert n["decay50_ms"] is None
    assert n["reasons"]["decay50_ms"] == "decay50_not_reached"

    last_peak = envelope_metrics(
        np.array([0.1, 1.0]), np.array([0.0, 10.0]),
        phase_start_ms=0.0, phase_end_ms=20.0, hop_ms=10.0,
    )
    assert last_peak["decay50_ms"] is None
    assert last_peak["reasons"]["decay50_ms"] == "decay50_not_reached"


def test_near_zero_energy_gives_null_ratios_and_cog_with_reason():
    m = envelope_metrics(
        np.zeros(10), np.arange(10) * 10.0,
        phase_start_ms=0.0, phase_end_ms=100.0, hop_ms=10.0,
    )
    assert m["top10_energy_ratio"] is None
    assert m["cog_ms"] is None and m["cog_pct"] is None
    assert m["reasons"]["top10_energy_ratio"] == "emg_near_zero"
    assert m["reasons"]["cog_ms"] == "emg_near_zero"
    assert m["reasons"]["decay50_ms"] == "emg_near_zero"
    assert m["active_duration_ms"] == 0.0  # a genuine zero, not null
    assert m["peak_uv"] == 0.0


def test_active_threshold_uses_rest_plus_3sigma_or_20pct_peak():
    values = np.array([5.0, 2.0, 1.5, 0.1])
    times = np.arange(4, dtype=np.float64) * 10.0
    with_rest = envelope_metrics(
        values, times, phase_start_ms=0.0, phase_end_ms=40.0, hop_ms=10.0,
        rest_baseline_mean=1.0, rest_baseline_sigma=0.2,
    )
    assert with_rest["threshold_uv"] == pytest.approx(max(1.0 + 3 * 0.2, 0.2 * 5.0))
    assert "rest_baseline" in with_rest["threshold_source"]
    assert with_rest["active_window_count"] == 2  # 1.5 is below 1.6

    without = envelope_metrics(values, times, phase_start_ms=0.0, phase_end_ms=40.0, hop_ms=10.0)
    assert without["threshold_uv"] == pytest.approx(1.0)
    assert "no_rest_baseline" in without["threshold_source"]
    assert without["active_window_count"] == 3  # 1.5 > 1.0

    # peak term dominates when the rest threshold is lower than 20 % of peak
    peak_dom = envelope_metrics(
        values, times, phase_start_ms=0.0, phase_end_ms=40.0, hop_ms=10.0,
        rest_baseline_mean=0.1, rest_baseline_sigma=0.01,
    )
    assert peak_dom["threshold_uv"] == pytest.approx(1.0)


def test_empty_phase_envelope_is_null_with_no_complete_window_reason():
    m = envelope_metrics([], [], phase_start_ms=0.0, phase_end_ms=100.0, hop_ms=10.0)
    assert m["n_windows"] == 0
    assert m["peak_uv"] is None
    assert m["reasons"]["top10_energy_ratio"] == "no_complete_envelope_window"
    assert m["reasons"]["cog_ms"] == "no_complete_envelope_window"


def test_extract_envelope_times_are_midpoints_and_values_are_25_point_rms():
    x = np.arange(500, dtype=np.float64)
    env = extract_envelope(x, start_ms=1000.0)
    assert env.window_samples == 25 and env.hop_samples == 5
    assert env.window_ms == 50.0 and env.hop_ms == 10.0
    assert len(env.value_uv) == (500 - 25) // 5 + 1 == 96
    assert env.window_start_ms[0] == pytest.approx(1000.0)
    assert env.window_end_ms[0] == pytest.approx(1050.0)
    assert env.time_ms[0] == pytest.approx(1025.0)
    expected0 = np.sqrt(np.mean(x[:25] ** 2))
    expected17 = np.sqrt(np.mean(x[85:110] ** 2))
    assert env.value_uv[0] == pytest.approx(expected0)
    assert env.value_uv[17] == pytest.approx(expected17)
    # window 17 starts at 1000 + 85*2 = 1170, midpoint 1195
    assert env.window_start_ms[17] == pytest.approx(1170.0)
    assert env.time_ms[17] == pytest.approx(1195.0)


def test_extract_envelope_valid_mask_and_gap_never_crossed():
    x = np.ones(500, dtype=np.float64)
    mask = np.ones(500, dtype=bool)
    mask[:125] = False
    env = extract_envelope(x, start_ms=0.0, valid_mask=mask)
    first = int(np.flatnonzero(env.valid)[0])
    assert first == 25  # offset 125 samples == 25*hop, first fully post-warm window
    assert env.window_start_ms[first] == pytest.approx(250.0)
    assert np.all(np.asarray(env.valid[:25]) == False)  # noqa: E712

    env2 = extract_envelope(x, start_ms=0.0, gaps=((400.0, 520.0),))
    starts = np.asarray(env2.window_start_ms)
    ends = np.asarray(env2.window_end_ms)
    overlap = (starts < 520.0) & (ends > 400.0)
    assert overlap.any()
    assert np.array_equal(np.asarray(env2.valid), ~overlap)
    assert np.all(np.asarray(env2.valid)[starts >= 520.0])


def test_select_phase_envelope_requires_whole_window_inside():
    x = np.ones(1000, dtype=np.float64)
    env = extract_envelope(x, start_ms=0.0)
    vals, times = select_phase_envelope(env, 1100.0, 1400.0)
    starts = np.asarray(env.window_start_ms)
    ends = np.asarray(env.window_end_ms)
    inside = (starts >= 1100.0) & (ends <= 1400.0)
    assert len(vals) == int(inside.sum())
    assert np.all(starts[inside] >= 1100.0) and np.all(ends[inside] <= 1400.0)
    assert times[0] == pytest.approx(1125.0)
    assert len(vals) < len(env.value_uv)
