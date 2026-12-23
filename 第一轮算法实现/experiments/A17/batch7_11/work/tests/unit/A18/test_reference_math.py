"""独立覆盖右界/箱闭合/支撑/MDF 口径的期望值复查。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from tests.integration.a18_acceptance import reference_math as rm

ROOT = Path(__file__).resolve().parents[3]
EXPECTED = ROOT / "tests/fixtures/acceptance/expected"


def _load(name):
    return json.loads((EXPECTED / name).read_text(encoding="utf-8"))


def test_coverage_right_is_N_periods_not_last_sample():
    payload = _load("coverage_cases.v1.json")
    for case in payload["cases"]:
        right = float(
            rm.coverage_right_ms(
                case["stream"],
                case["clock_segment"],
                first_sample_index=case["first_sample_index"],
                sample_count=case["sample_count"],
            )
        )
        last = float(
            rm.last_sample_time_ms(
                case["stream"],
                case["clock_segment"],
                first_sample_index=case["first_sample_index"],
                sample_count=case["sample_count"],
            )
        )
        assert right == pytest.approx(case["expected_right_ms"], abs=1e-9), case["id"]
        assert last == pytest.approx(case["expected_last_sample_ms"], abs=1e-9), case["id"]
        assert right > last
        assert right != last


def test_coverage_bigint_precision_and_rate_scaled_case():
    payload = _load("coverage_cases.v1.json")
    by_id = {case["id"]: case for case in payload["cases"]}
    assert by_id["COV-02-BIGINT-1sample"]["expected_right_ms"] == 2.0
    assert by_id["COV-03-RATE-1p001-OFFSET"]["expected_right_ms"] == pytest.approx(770.52, abs=1e-9)
    assert by_id["COV-03-RATE-1p001-OFFSET"]["expected_last_sample_ms"] == pytest.approx(768.518, abs=1e-9)
    # 用 Float 直接加 big int 会丢精度；我们的 Fraction oracle 必须精确得到 500
    exact = rm.coverage_right_ms(
        {"sample_rate_hz": 500.0, "grid_origin_device_us": "9007199254740993"},
        {"device_time_origin_us": "9007199254740993", "session_time_origin_ms": 0.0, "rate": 1.0},
        first_sample_index=0,
        sample_count=250,
    )
    assert float(exact) == 500.0
    assert str(exact) == "500"


def test_box_closure_cases():
    payload = _load("box_closure_cases.v1.json")
    for case in payload["cases"]:
        got = rm.box_closed(
            case["watermark_ms"],
            case["box_end_ms"],
            components_complete=case["components_complete"],
            available_at_ms=case["available_at_ms"],
            as_of_ms=case["as_of_ms"],
        )
        assert got is case["expected"], case["id"]
    # 缺 components_complete 时即使水位很高也不能闭合
    assert rm.box_closed(1e9, 100, components_complete=False) is False
    # 恰在 available_at_ms 可见；前 0.001ms 不可见
    assert rm.box_closed(500, 500, available_at_ms=510, as_of_ms=510) is True
    assert rm.box_closed(500, 500, available_at_ms=510, as_of_ms=509.999) is False


def test_support_expected_values_from_task_book():
    payload = _load("support_golden.v1.json")
    four = payload["SU-02"]["expected"]
    assert four["total_force_N"] == 600.0
    assert four["cop_x_mm"] == pytest.approx(66.6666666667, abs=1e-9)
    assert four["cop_y_mm"] == 0.0
    assert four["right_foot_ratio"] is None
    # 重算独立 oracle（确认期望可复查，而不是抄结果）
    recomputed = rm.four_corner_cop([100, 200, 100, 200], [-200, 200, -200, 200], [-100, -100, 100, 100])
    assert recomputed["total_n"] == 600.0
    assert recomputed["cop_x_mm"] == pytest.approx(200 / 3, abs=1e-12)

    foot = payload["SU-03"]["expected"]
    assert foot["left_share_pct"] == 55.0
    assert foot["left_minus_right_pct_points"] == 10.0
    assert rm.foot_load_indices(330, 270)["left_share"] == pytest.approx(0.55)

    assert payload["SU-06"]["expected"]["speed_mm_per_s"] == 5.0
    assert rm.cop_path_speed_mm_per_s(
        [{"t_ms": 0, "x_mm": 0, "y_mm": 0}, {"t_ms": 1000, "x_mm": 3, "y_mm": 4},
         {"t_ms": 2000, "x_mm": 6, "y_mm": 8}]
    ) == pytest.approx(5.0)
    with pytest.raises(ValueError):
        rm.cop_path_speed_mm_per_s([{"t_ms": 0, "x_mm": 0, "y_mm": 0}])

    phase = payload["SU-07"]["expected"]
    assert phase == {"window_ms": [150.0, 570.0], "duration_ms": 420.0, "coverage_pct": 84.0}
    empty = payload["SU-07"]["empty_after_error_contraction"]["expected"]
    assert empty["window_ms"] is None and empty["coverage"] == 0.0
    assert empty["status"] == "unavailable" and empty["reason"] == "error_contraction_empty"
    # 四角不足直接拒算，不允许零补齐
    with pytest.raises(ValueError):
        rm.four_corner_cop([100, 200, 100], [-200, 200, -200], [-100, -100, 100])


def test_mdf_static_expectations():
    payload = _load("mdf_expected.v1.json")
    assert payload["app_legacy_window_samples"]["expected"] == [None, None, 64, 64, 64, 128, 256, 512, 512]
    for n, expected in zip(payload["app_legacy_window_samples"]["input_lengths"],
                           payload["app_legacy_window_samples"]["expected"]):
        assert rm.largest_power_of_two_window(n) == expected
    assert payload["app_legacy_band_upper_hz"]["expected"] == [225.0, 45.0, 450.0]
    for fs, expected in zip(payload["app_legacy_band_upper_hz"]["fs_hz"],
                            payload["app_legacy_band_upper_hz"]["expected"]):
        assert rm.app_legacy_band_upper_hz(fs) == expected
    assert payload["history_bin256_band_hz"] == [20, 210]
    assert payload["welch_v04_interpolation_endpoints_hz"] == [20, 60, 120, 210]
    # 225 != 210：app_legacy 的频带上限不能拿来当 history_bin256/welch 的 210
    assert payload["app_legacy_band_upper_hz"]["expected"][0] != payload["history_bin256_band_hz"][1]


def test_support_math_formula_symmetry():
    # 四角前后对称：y 偏移为 0；把载荷左右翻转，x 符号相反
    mirrored = rm.four_corner_cop([200, 100, 200, 100], [-200, 200, -200, 200], [-100, -100, 100, 100])
    assert mirrored["cop_x_mm"] == pytest.approx(-200 / 3, abs=1e-12)
    assert mirrored["total_n"] == 600.0
