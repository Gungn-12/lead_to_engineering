from __future__ import annotations

import json
import math

import numpy as np

from smartmuscle.emg_quality import (
    FEATURE_NAMES_9,
    RawRecording,
    RepWindow,
    TimeWindow,
    extract_given_segment_features,
)


def _raw(emg, **kwargs):
    return RawRecording(emg_uv=np.asarray(emg, dtype=float), **kwargs)


def test_low_frequency_10hz_and_high_frequency_100hz_have_different_low_ratio():
    # Same amplitude/full-cycle RMS: only the frequency differs.  A 100-sample
    # window at 500 Hz is exactly 200 ms, containing two full cycles at 10 Hz
    # and twenty full cycles at 100 Hz.
    t_ms = np.arange(100, dtype=float) * 2.0
    emg10 = 100.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0)
    emg100 = 100.0 * np.sin(2.0 * np.pi * 100.0 * t_ms / 1000.0)
    rep = RepWindow(0.0, 200.0, rep_id="freq-demo")
    fv10 = extract_given_segment_features(_raw(emg10), rep)
    fv100 = extract_given_segment_features(_raw(emg100), rep)
    low10 = fv10.values[3]
    low100 = fv100.values[3]
    assert low10 is not None and low100 is not None
    assert low10 > 0.5
    assert low100 < 0.01
    assert low10 > low100 + 0.5
    assert fv10.n_windows == 1 and fv100.n_windows == 1
    # Same input amplitude and full-cycle RMS; therefore the separation is
    # spectral, not a magnitude threshold.
    assert math.isclose(fv10.values[1], fv100.values[1], rel_tol=1e-9, abs_tol=1e-9)


def test_99_points_zero_rms_saturation_and_nonfinite_have_explicit_nan_free_refusals():
    rep = RepWindow(0.0, 200.0, rep_id="bad-input")
    short_rep = RepWindow(0.0, 198.0, rep_id="short-input")
    short = extract_given_segment_features(_raw(np.full(99, 7.0)), short_rep)
    assert short.status == "unavailable" and short.reason == "window_too_short"
    assert short.n_samples == 99 and short.n_windows == 0
    bad_inputs = [
        (_raw(np.zeros(100)), "zero_rms"),
        (_raw(np.linspace(-100, 100, 120), emg_saturated=True), "emg_saturated"),
        (_raw(np.where(np.arange(120) == 4, np.nan, 1.0)), "non_finite_emg"),
    ]
    for raw, expected in bad_inputs:
        fv = extract_given_segment_features(raw, rep)
        assert fv.status == "unavailable"
        assert fv.reason == expected
        assert all(value is None for value in fv.values)
        assert fv.selected(2) is None
        assert fv.selected(9) is None
        assert all(value is None or math.isfinite(value) for value in fv.values)
        json.dumps(fv.to_dict(), allow_nan=False)


def test_gap_and_negative_index_are_refused_instead_of_wrapping_or_bridging():
    emg = np.linspace(1.0, 120.0, 120)
    rep = RepWindow(0.0, 240.0, rep_id="gap-demo")
    gap_raw = _raw(emg, gaps=(TimeWindow(50.0, 60.0),))
    gap_fv = extract_given_segment_features(gap_raw, rep)
    assert gap_fv.status == "unavailable" and gap_fv.reason == "emg_gap_in_rep"
    assert all(v is None for v in gap_fv.values)

    offset_raw = RawRecording(emg_uv=np.ones(200), emg_start_ms=100.0)
    offset_fv = extract_given_segment_features(offset_raw, RepWindow(0.0, 200.0, rep_id="negative"))
    assert offset_fv.status == "unavailable"
    assert offset_fv.reason == "negative_index_refused"
    assert all(v is None for v in offset_fv.values)


def test_negative_peak_and_exact_cross_modal_windows_exclude_the_eleventh_flex_point():
    emg = np.zeros(100, dtype=float)
    emg[25] = -30.0
    emg[75] = 10.0
    demeaned = emg - emg.mean()
    assert abs(float(demeaned.min())) > abs(float(demeaned.max()))
    assert float(np.abs(demeaned).max()) == float(abs(demeaned.min()))

    # Accel times 0..200 ms (21 rows): the interval [0,200) must use 20 rows
    # (0..190 ms).  FLEX times 0..200 ms (11 values): the interval must use 10
    # values (0..180 ms).  Put a huge value in each right-end excluded slot.
    accel = np.zeros((21, 3), dtype=float)
    accel[:, 0] = np.arange(21, dtype=float) * 0.25
    flex = 100.0 + 2.0 * np.arange(11, dtype=float)
    rep = RepWindow(0.0, 200.0, rep_id="peak-demo")
    raw = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    fv = extract_given_segment_features(raw, rep)
    accel_before = accel.copy()
    flex_before = flex.copy()
    emg_before = emg.copy()

    assert fv.status == "available"
    assert fv.peak_window_index == 0  # only one 100-sample window
    assert fv.peak_center_ms == 100.0
    assert fv.peak_window_start_ms == 0.0 and fv.peak_window_end_ms == 200.0
    assert fv.accel_rows == 20 and fv.flex_rows == 10
    assert fv.accel_window == TimeWindow(0.0, 200.0)
    assert fv.flex_window == TimeWindow(0.0, 200.0)
    assert fv.accel_window.contains(TimeWindow(0.0, 190.0))
    assert not fv.accel_window.contains(TimeWindow(200.0, 210.0))
    assert math.isclose(float(fv.values[6]), 0.25, rel_tol=1e-12, abs_tol=1e-12)
    assert math.isclose(float(fv.values[7]), 2.0, rel_tol=1e-12, abs_tol=1e-12)
    assert math.isclose(float(fv.values[8]), 18.0, rel_tol=1e-12, abs_tol=1e-12)

    accel_after = accel.copy()
    flex_after = flex.copy()
    accel_after[20, 0] = 999999.0  # t+100 ms (right endpoint), must not enter
    flex_after[10] = 999999.0      # the eleventh FLEX point, must not enter
    fv_after = extract_given_segment_features(
        RawRecording(emg_uv=emg, accel_m_s2=accel_after, flex_adc=flex_after), rep
    )
    assert fv_after.values == fv.values
    assert fv_after.accel_rows == 20 and fv_after.flex_rows == 10

    # Inputs remain untouched (arrays compare equal after extraction).
    assert np.array_equal(accel, accel_before)
    assert np.array_equal(flex, flex_before)
    assert np.array_equal(emg, emg_before)
    assert len(fv.values) == len(FEATURE_NAMES_9) == 9
