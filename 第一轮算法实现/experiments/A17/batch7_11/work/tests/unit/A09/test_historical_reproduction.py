"""A09-03: saved-prediction verification of 3079 -> 3139 and 3106 double-boundary."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from smartmuscle.repetitions.historical import (
    HISTORICAL_EVENT_DETAIL,
    HISTORICAL_SPLIT_CSV,
    check_expected,
    read_event_detail,
    replay_historical_split,
)

E = Path(__file__).resolve().parents[3]
MATERIALS_ROOT = E.parent


def _path(relative: str) -> Path:
    return MATERIALS_ROOT / relative


@pytest.fixture(scope="module")
def historical_result():
    detail = _path(HISTORICAL_EVENT_DETAIL)
    if not detail.exists():
        pytest.skip(f"missing saved prediction detail: {detail}")
    rows = read_event_detail(detail)
    return rows, replay_historical_split(rows)


def test_saved_predictions_reproduce_3079_3139_and_3106(historical_result):
    _, result = historical_result
    assert result["n_sessions"] == 100
    assert result["before"]["n_ref"] == 3173
    assert result["before"]["n_pred"] == 3079
    assert result["after"]["n_pred"] == 3139
    assert result["after"]["double_boundary_tp"] == 3106
    assert result["before"]["double_boundary_tp"] == 2995
    assert result["after"]["start_fn"] == 34 and result["after"]["start_fp"] == 0
    assert result["after"]["double_boundary_fn"] == 67
    assert result["after"]["double_boundary_fp"] == 33
    assert check_expected(result) is True


def test_saved_prediction_f1_values_match_the_historical_split_csv(historical_result):
    _, result = historical_result
    split_csv = _path(HISTORICAL_SPLIT_CSV)
    assert split_csv.exists()
    with split_csv.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    row = next(item for item in rows if item["方案"] == "EMG+IMU+FLEX 用FLEX拆分")
    assert int(row["参照数"]) == result["after"]["n_ref"] == 3173
    assert int(row["预测数"]) == result["after"]["n_pred"] == 3139
    assert int(row["漏检"]) == result["after"]["start_fn"] == 34
    assert int(row["误检"]) == result["after"]["start_fp"] == 0
    assert float(row["事件F1"]) == round(result["after"]["start_f1"], 6)
    assert float(row["双边界F1"]) == round(result["after"]["double_boundary_f1"], 6)
    assert int(row["终点偏差超1秒"]) == result["after"]["end_error_gt_1000"]
    assert float(row["每场计数MAE"]) == round(result["after"]["count_mae"], 2)

    before = next(item for item in rows if item["方案"] == "EMG+IMU+FLEX")
    assert int(before["预测数"]) == result["before"]["n_pred"] == 3079
    assert int(before["漏检"]) == result["before"]["start_fn"] == 94


def test_baseline_before_match_uses_saved_detail_without_retraining():
    # only reads the saved CSV; no model, no training, no test labels
    detail = _path(HISTORICAL_EVENT_DETAIL)
    if not detail.exists():
        pytest.skip("missing saved prediction detail")
    rows = read_event_detail(detail)
    assert len(rows) == 22301
    assert {row["mode"] for row in rows} == {
        "EMG", "IMU", "EMG+IMU", "FLEX", "EMG+FLEX", "IMU+FLEX", "EMG+IMU+FLEX"
    }
