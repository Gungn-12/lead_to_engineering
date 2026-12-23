"""A02 必交用例 3：已知仿射映射、单位统一、独立验证、单对不估漂移。"""

from __future__ import annotations

import pytest

from smartmuscle.acquisition import ClockFit, ClockPair, ClockFitError, fit_clock, map_time
from smartmuscle.acquisition.records import clock_segment_record
from smartmuscle.core import validate_record


def _affine_ms(x_ms: float) -> float:
    return 1.0001 * x_ms + 30.0


def test_fit_clock_recovers_10001_slope_and_30ms_offset_same_unit_ms():
    pairs = [(0.0, _affine_ms(0.0)), (1000.0, _affine_ms(1000.0)), (4000.0, _affine_ms(4000.0)), (25000.0, _affine_ms(25000.0))]
    fit = fit_clock(pairs, t_device_unit="ms", t_session_unit="ms")
    assert fit.rate == pytest.approx(1.0001, rel=0, abs=1e-12)
    assert fit.fit_residual_bound_ms == pytest.approx(0.0, abs=1e-9)
    assert fit.pair_count == 4
    assert fit.fit_method == "ols"
    # device_time_origin_us 是 µs（x_ms*1000），origin 的会话 ms 与公式一致
    assert fit.device_time_origin_us == 0
    assert fit.session_time_origin_ms == pytest.approx(30.0, abs=1e-12)

    # 独立点（未进拟合）验差 → 误差界应为 0
    fit_v = fit_clock(
        pairs,
        t_device_unit="ms",
        t_session_unit="ms",
        validation_pairs=[(1234.5, _affine_ms(1234.5)), (7777.0, _affine_ms(7777.0))],
    )
    assert fit_v.validation_pair_count == 2
    assert fit_v.sync_accuracy_known is True
    assert fit_v.validation_error_bound_ms == pytest.approx(0.0, abs=1e-9)
    # map_time 的 t_us 是设备微秒：1234.5 ms → 1_234_500 µs
    got = map_time(fit_v, 1_234_500)
    assert got == pytest.approx(_affine_ms(1234.5), abs=1e-9)
    assert got == pytest.approx(1264.62345, abs=1e-9)
    # 另一独立点
    assert fit_v.map_time(7_777_000) == pytest.approx(_affine_ms(7777.0), abs=1e-9)


def test_fit_clock_unit_normalisation_gives_same_physical_mapping():
    # 同一物理时间对：device 用秒，session 用 ms
    pairs_s_ms = [(0.0, _affine_ms(0.0)), (1.0, _affine_ms(1000.0)), (4.0, _affine_ms(4000.0)), (25.0, _affine_ms(25000.0))]
    fit_s = fit_clock(pairs_s_ms, t_device_unit="s", t_session_unit="ms")

    # 同一物理时间对：device 用 µs，session 用秒
    pairs_us_s = [(0.0, _affine_ms(0.0) / 1000.0), (1_000_000.0, _affine_ms(1000.0) / 1000.0),
                  (4_000_000.0, _affine_ms(4000.0) / 1000.0), (25_000_000.0, _affine_ms(25000.0) / 1000.0)]
    fit_us = fit_clock(pairs_us_s, t_device_unit="us", t_session_unit="s")

    for fit in (fit_s, fit_us):
        assert fit.rate == pytest.approx(1.0001, rel=0, abs=1e-12)
        assert fit.map_time(1_234_500) == pytest.approx(1264.62345, abs=1e-8)
    assert fit_s.rate == pytest.approx(fit_us.rate, abs=1e-13)
    assert fit_s.device_time_origin_us == fit_us.device_time_origin_us == 0
    assert fit_s.session_time_origin_ms == pytest.approx(fit_us.session_time_origin_ms, abs=1e-9)


def test_clock_pair_standard_object_is_already_us_and_ms():
    cp = [ClockPair(0, _affine_ms(0.0)), ClockPair(1_000_000, _affine_ms(1000.0)),
          ClockPair(2_000_000, _affine_ms(2000.0))]
    fit = fit_clock(cp)
    assert fit.rate == pytest.approx(1.0001, abs=1e-12)
    assert fit.map_time(1_500_000) == pytest.approx(_affine_ms(1500.0), abs=1e-9)


def test_single_time_pair_cannot_estimate_drift():
    with pytest.raises(ClockFitError) as e:
        fit_clock([(1000.0, 1030.1)], t_device_unit="ms", t_session_unit="ms")
    assert e.value.code == "insufficient_pairs"
    assert "drift" in str(e.value)
    with pytest.raises(ClockFitError) as e2:
        fit_clock([])
    assert e2.value.code == "no_pairs"


def test_identical_device_times_are_degenerate_and_decreasing_rate_rejected():
    with pytest.raises(ClockFitError) as e:
        fit_clock([(5, 1), (5, 2), (5, 3)])
    assert e.value.code == "degenerate_device_times"
    with pytest.raises(ClockFitError) as e2:
        fit_clock([(0, 100), (1000, 50), (2000, 0)])
    assert e2.value.code == "non_positive_rate"


def test_without_validation_ordering_is_always_indeterminate():
    fit = fit_clock([(0, 30.0), (1_000_000, 1030.1), (2_000_000, 2030.2)])
    assert fit.sync_accuracy_known is False
    assert fit.error_bound_ms is None
    assert fit.validation_error_bound_ms is None
    # 即使相隔 100 秒也不能生成确定先后
    assert fit.can_order(0, 100_000_000) == "indeterminate"
    assert fit.can_order(100_000_000, 0) == "indeterminate"


def test_validation_error_bound_gates_can_order():
    pairs = [(0, _affine_ms(0.0)), (1_000_000, _affine_ms(1000.0)),
             (2_000_000, _affine_ms(2000.0)), (3_000_000, _affine_ms(3000.0))]
    # 独立验证点故意偏 +0.05 ms → validation_error_bound = 0.05 ms
    vp = [(1_500_000, _affine_ms(1500.0) + 0.05)]
    fit = fit_clock(pairs, validation_pairs=vp)
    assert fit.validation_error_bound_ms == pytest.approx(0.05, abs=1e-9)
    assert fit.sync_accuracy_known is True
    # 差 >> 2E → 确定
    assert fit.can_order(0, 1_500_000) == "after"
    assert fit.can_order(1_500_000, 0) == "before"
    # 差 ~0.01 ms <= 2E=0.1 → uncertain
    assert fit.can_order(1_000_000, 1_000_010) == "indeterminate"
    assert fit.can_order(1_000_010, 1_000_000) == "indeterminate"


def test_robust_theil_sen_handles_one_outlier():
    pairs = [(i * 1_000_000, i * 1000.0) for i in range(5)]
    pairs[4] = (4_000_000, 4000.0 + 500.0)  # 离群（不能用 x=均值处，否则 OLS 斜率不受影响）
    ols = fit_clock(pairs)
    robust = fit_clock(pairs, robust=True)
    assert robust.fit_method == "theil_sen"
    assert robust.rate == pytest.approx(1.0, abs=1e-12)
    assert abs(robust.rate - 1.0) < abs(ols.rate - 1.0)
    assert robust.map_time(2_000_000) == pytest.approx(2000.0, abs=1e-9)
    assert robust.fit_residual_bound_ms >= 500.0  # 残差界仍如实包含离群点


def test_map_time_alignment_with_validated_clock_segment_record():
    fit = fit_clock([(0.0, 30.0), (1000.0, 1030.1), (4000.0, 4030.4)], t_device_unit="ms", t_session_unit="ms")
    rec = clock_segment_record(
        fit,
        record_id="clock-demo-1",
        session_id="sess-demo",
        device_id="dev-demo",
        sequence=0,
        source_ids=["raw-demo"],
        valid_from_ms=30.0,
        valid_to_ms=4100.0,
        available_at_ms=30.0,
    )
    assert validate_record(rec).valid, validate_record(rec).to_dict()
    assert rec["rate"] == pytest.approx(1.0001, abs=1e-12)
    assert rec["device_time_origin_us"] == "0"
    assert map_time(rec, 1_234_500) == pytest.approx(1264.62345, abs=1e-9)
    assert map_time(rec, 1_234_500) == pytest.approx(map_time(fit, 1_234_500), abs=1e-9)
    # 半开有效区间右端被拒绝
    with pytest.raises(ValueError):
        map_time(rec, 5_000_000)
    # 0 us → 30.0 ms 恰在 valid_from 上，半开区间左端允许。
    assert map_time(rec, 0) == pytest.approx(30.0, abs=1e-12)


def test_map_time_validity_is_half_open_and_negative_rejected():
    fit = ClockFit.identity().with_validity(0.0, 100.0)
    assert fit.map_time(0) == 0.0
    assert fit.map_time(99_000) == 99.0
    with pytest.raises(ValueError):
        fit.map_time(100_000)
    with pytest.raises(ValueError):
        fit.map_time(-1)
    with pytest.raises(ValueError):
        map_time(fit, 100_000)
