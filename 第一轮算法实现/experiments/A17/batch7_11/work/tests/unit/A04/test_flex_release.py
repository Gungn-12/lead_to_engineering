"""A04 · 算法 05：FLEX 释放/高位停顿/待确认（无状态 analyze_flex）。"""

from __future__ import annotations

import pytest

from builders import (
    bottom_cycle_deltas,
    make_calibration,
    make_flex_samples,
    make_rest,
    make_trial,
    top_hold_deltas,
)
from smartmuscle.calibration import FlexInputError, analyze_flex, calibrate


def _bottom_samples(polarity: int = 1, scale: float = 1.0):
    deltas, interval = bottom_cycle_deltas()
    scaled = [d * scale for d in deltas]
    return make_flex_samples(scaled, polarity=polarity), interval


# --------------------------------------------------------------------------
# 必交判定 1：两种极性增量同为 40；极性未知不输出方向特征
# --------------------------------------------------------------------------


def test_flex_positive_polarity_delta_is_40():
    cal = make_calibration(1)
    assert cal.flex_polarity == 1
    samples, interval = _bottom_samples(polarity=1, scale=0.4)
    ev = analyze_flex(samples, cal, interval)
    assert ev.directional_features_available is True
    assert ev.features["delta_peak_adc"] == pytest.approx(40.0, abs=1e-9)
    assert ev.features["delta_base_adc"] == 0.0
    assert ev.decision == "bottom_release"
    assert ev.split_allowed is True
    assert ev.handoff == "A09"


def test_flex_negative_polarity_delta_is_again_40():
    cal = make_calibration(-1)
    assert cal.flex_polarity == -1
    # adc = 60 during loading for rest 100: raw change -40, polarity -1 → delta +40
    samples, interval = _bottom_samples(polarity=-1, scale=0.4)
    assert max(samples["adc"]) - min(samples["adc"]) > 0
    ev = analyze_flex(samples, cal, interval)
    assert ev.directional_features_available is True
    assert ev.features["delta_peak_adc"] == pytest.approx(40.0, abs=1e-9)
    assert ev.features["relative_drop"] == pytest.approx(0.8, abs=1e-9)
    assert ev.decision == "bottom_release"


def test_unknown_polarity_emits_no_directional_features():
    trials = [make_trial(1, 40), make_trial(2, 40), make_trial(3, -40)]
    cal = calibrate(make_rest(), trials, __import__("builders").make_binding())
    assert cal.flex_valid is False
    samples, interval = _bottom_samples()
    ev = analyze_flex(samples, cal, interval)
    assert ev.decision == "unavailable"
    assert ev.status == "unavailable"
    assert ev.reason == "flex_polarity_conflict"
    assert ev.directional_features_available is False
    assert ev.split_allowed is False
    assert ev.handoff is None
    assert all(v is None for v in ev.features.values())
    assert ev.quality == 0.0


def test_calibration_not_valid_gives_unavailable_and_null_features():
    rest = make_rest()
    del rest["flex"]["t_ms"][20:30]
    del rest["flex"]["adc"][20:30]
    cal = calibrate(rest, [make_trial(1, 40), make_trial(2, 40), make_trial(3, 40)], __import__("builders").make_binding())
    samples, interval = _bottom_samples()
    ev = analyze_flex(samples, cal, interval)
    assert ev.decision == "unavailable"
    assert ev.reason == "calibration_not_valid"
    assert all(v is None for v in ev.features.values())


# --------------------------------------------------------------------------
# 必交判定 2：基准 0、峰 100、谷 20 → 0.8；近噪声 flex_low_snr 不除零
# --------------------------------------------------------------------------


def test_relative_drop_is_0_8_for_base0_peak100_valley20():
    cal = make_calibration(1)
    samples, interval = _bottom_samples()
    ev = analyze_flex(samples, cal, interval)
    assert ev.features["delta_base_adc"] == 0.0
    assert ev.features["delta_peak_adc"] == pytest.approx(100.0)
    assert ev.features["delta_valley_adc"] == pytest.approx(20.0)
    assert ev.features["relative_drop"] == pytest.approx(0.8, abs=1e-12)


def test_peak_valley_near_noise_gives_flex_low_snr_without_division():
    cal = make_calibration(1)
    samples = make_flex_samples([0.0, 0.0, 0.3, 0.6, 0.3, 0.1, 0.0])
    ev = analyze_flex(samples, cal, (60.0, 120.0))
    assert ev.decision == "unavailable"
    assert ev.status == "unavailable"
    assert ev.reason == "flex_low_snr"
    assert ev.split_allowed is False
    assert ev.features["relative_drop"] is None
    assert ev.features["delta_peak_adc"] == pytest.approx(0.6)
    assert ev.features["noise_epsilon_adc"] == pytest.approx(3.0 * cal.flex_sigma_adc)
    assert ev.quality == 0.0


def test_zero_peak_gives_low_snr_not_zero_division():
    cal = make_calibration(1)
    samples = make_flex_samples([0.0] * 10)
    ev = analyze_flex(samples, cal, (60.0, 120.0))
    assert ev.decision == "unavailable"
    assert ev.reason == "flex_low_snr"
    assert ev.features["relative_drop"] is None


# --------------------------------------------------------------------------
# 必交判定 3：低位释放 vs 高位停顿 vs 待确认；互不混用
# --------------------------------------------------------------------------


def test_bottom_release_requires_reload_and_authorizes_A09():
    cal = make_calibration(1)
    samples, interval = _bottom_samples()
    ev = analyze_flex(samples, cal, interval)
    assert ev.decision == "bottom_release"
    assert ev.status == "available"
    assert ev.reason == "bottom_release_confirmed"
    assert ev.split_allowed is True
    assert ev.handoff == "A09"
    assert ev.features["relative_drop"] >= 0.5
    assert ev.features["reload_rise_adc"] == pytest.approx(80.0, abs=1e-9)
    assert ev.features["reload_slope_adc_per_s"] > 0.15 * 100.0
    assert ev.features["reload_slope_adc_per_s"] == pytest.approx(183.0769, abs=0.5)


def test_bottom_drop_without_reload_stays_pending():
    cal = make_calibration(1)
    deltas, interval = bottom_cycle_deltas()
    # stop right at the end of the valley: no reload samples after the interval
    samples = make_flex_samples(deltas[:51])
    ev = analyze_flex(samples, cal, interval)
    assert ev.decision == "pending_release"
    assert ev.status == "pending"
    assert ev.reason == "reload_not_observed"
    assert ev.split_allowed is False
    assert ev.handoff is None
    assert ev.features["relative_drop"] == pytest.approx(0.8, abs=1e-12)
    assert ev.features["reload_rise_adc"] == pytest.approx(0.0)
    # later evidence turns the same candidate into a confirmed release (T3)
    full = analyze_flex(make_flex_samples(deltas), cal, interval)
    assert full.decision == "bottom_release"
    assert full.split_allowed is True


def test_high_plateau_is_top_hold_and_never_split():
    cal = make_calibration(1)
    deltas, interval = top_hold_deltas()
    ev = analyze_flex(make_flex_samples(deltas), cal, interval)
    assert ev.decision == "top_hold"
    assert ev.status == "available"
    assert ev.reason == "high_plateau_low_drop"
    assert ev.split_allowed is False
    assert ev.handoff == "A11"
    assert ev.features["relative_drop"] <= 0.3
    assert ev.features["plateau_dwell_ms"] >= 150.0


def test_noninformative_shape_is_indeterminate_not_split():
    cal = make_calibration(1)
    # peak 100, valley 60 (drop 0.4 — between top-depth 0.3 and release 0.5)
    deltas = [0, 100, 100, 100, 60, 60, 60, 60, 60, 100]
    ev = analyze_flex(make_flex_samples(deltas), cal, (60.0, 140.0))
    assert ev.decision == "indeterminate"
    assert ev.status == "pending"
    assert ev.split_allowed is False
    assert ev.handoff is None


# --------------------------------------------------------------------------
# 缺口、样本不足、半开边界、证据字段
# --------------------------------------------------------------------------


def test_gap_in_window_returns_unavailable_flex_gap():
    cal = make_calibration(1)
    samples, interval = _bottom_samples()
    del samples["t_ms"][20:23]
    del samples["adc"][20:23]
    ev = analyze_flex(samples, cal, interval)
    assert ev.decision == "unavailable"
    assert ev.reason == "flex_gap"
    assert ev.split_allowed is False


def test_declared_gap_metadata_returns_unavailable():
    cal = make_calibration(1)
    samples, interval = _bottom_samples()
    samples["gap"] = True
    ev = analyze_flex(samples, cal, interval)
    assert ev.decision == "unavailable"
    assert ev.reason == "flex_gap"


def test_interval_with_few_samples_is_unavailable():
    cal = make_calibration(1)
    samples, _ = _bottom_samples()
    ev = analyze_flex(samples, cal, (700.0, 710.0))
    assert ev.decision == "unavailable"
    assert ev.reason == "interval_too_short"


def test_interval_is_half_open_at_end():
    cal = make_calibration(1)
    # t=0..120, interval [40,120): the t=120 sample (delta 0) must be excluded
    deltas = [0.0, 100.0, 100.0, 100.0, 50.0, 50.0, 0.0]
    ev = analyze_flex(make_flex_samples(deltas), cal, (40.0, 120.0))
    assert ev.features["delta_valley_adc"] == pytest.approx(50.0)
    assert ev.features["valley_t_ms"] == pytest.approx(80.0)
    assert ev.features["n_interval_samples"] == 4  # t = 40,60,80,100


def test_evidence_carries_calibration_version_reason_and_source_ids():
    cal = make_calibration(1)
    samples, interval = _bottom_samples()
    samples["source_ids"] = ["flex-stream-demo"]
    ev = analyze_flex(samples, cal, interval)
    assert ev.calibration_id == cal.calibration_id
    assert ev.calibration_version == cal.calibration_version == "A04-B3-R1"
    assert ev.binding_segment_id == cal.binding_segment_id
    assert ev.session_id == cal.session_id
    assert ev.source_ids == ("flex-stream-demo",)
    assert ev.reason == "bottom_release_confirmed"
    assert ev.config_version == "A04-CFG-B3-R1"
    assert 0.0 <= ev.quality <= 1.0
    d = ev.to_dict()
    assert d["decision"] == "bottom_release"
    assert d["split_allowed"] is True
    assert d["interval"] == {"start_ms": 700.0, "end_ms": 1000.0}
    assert d["calibration"]["id"] == cal.calibration_id
    import json

    json.dumps(d, allow_nan=False)


def test_analyze_flex_accepts_calibration_record_mapping_and_mixed_sample_shape():
    cal = make_calibration(1)
    samples, interval = _bottom_samples()
    record = cal.to_dict()
    ev1 = analyze_flex(samples, record, interval)
    ev2 = analyze_flex(samples, {"record": record}, interval)
    pair_samples = [(t, a) for t, a in zip(samples["t_ms"], samples["adc"])]
    ev3 = analyze_flex(pair_samples, cal, interval)
    assert ev1.decision == ev2.decision == ev3.decision == "bottom_release"
    assert ev1.to_dict()["features"] == ev3.to_dict()["features"]


def test_analyze_flex_raises_only_on_malformed_shape():
    cal = make_calibration(1)
    with pytest.raises(FlexInputError):
        analyze_flex({"t_ms": [0, 20, 40], "adc": [100, 100]}, cal, (0.0, 40.0))
    with pytest.raises(FlexInputError):
        analyze_flex({"t_ms": [0, 20], "adc": [100, 100]}, cal, (100.0, 50.0))
