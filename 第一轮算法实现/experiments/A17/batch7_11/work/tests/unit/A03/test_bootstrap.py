from __future__ import annotations

import math

import pytest

from evaluation import (
    BootstrapError,
    FIXED_MODEL_SCOPE,
    bootstrap_f1,
    counts_from_score_groups,
    paired_bootstrap_f1_difference,
)


def _counts():
    # 4 个受试者，n_ref+n_pred 都不同
    return {
        "S1": {"tp": 8, "n_ref": 10, "n_pred": 10},
        "S2": {"tp": 5, "n_ref": 10, "n_pred": 12},
        "S3": {"tp": 9, "n_ref": 10, "n_pred": 9},
        "S4": {"tp": 4, "n_ref": 10, "n_pred": 8},
    }


def test_bootstrap_is_by_subject_fixed_model_and_deterministic():
    c = _counts()
    r1 = bootstrap_f1(c, seed=7, draws=200, engine="stdlib")
    r2 = bootstrap_f1(c, seed=7, draws=200, engine="stdlib")
    assert r1 == r2
    assert r1["unit"] == "subject"
    assert r1["scope"] == FIXED_MODEL_SCOPE == "fixed_model_saved_predictions"
    assert r1["retraining_performed"] is False
    assert r1["n_subjects"] == 4 and r1["draws"] == 200
    assert r1["point"] == pytest.approx(2 * (8 + 5 + 9 + 4) / (10 + 10 + 10 + 12 + 10 + 9 + 10 + 8))
    assert r1["ci_low"] <= r1["point"] <= r1["ci_high"]
    # 不同 seed 一般产生不同区间（不是固定返回值）
    r3 = bootstrap_f1(c, seed=8, draws=200, engine="stdlib")
    assert (r3["ci_low"], r3["ci_high"]) != (r1["ci_low"], r1["ci_high"])


def test_bootstrap_paired_difference_same_draws_and_symmetry():
    a = _counts()
    b = {
        "S1": {"tp": 7, "n_ref": 10, "n_pred": 10},
        "S2": {"tp": 5, "n_ref": 10, "n_pred": 12},
        "S3": {"tp": 8, "n_ref": 10, "n_pred": 9},
        "S4": {"tp": 6, "n_ref": 10, "n_pred": 8},
    }
    r = paired_bootstrap_f1_difference(a, b, seed=11, draws=300, engine="stdlib")
    assert r["paired"] is True and r["unit"] == "subject"
    assert r["retraining_performed"] is False
    assert r["scope"] == FIXED_MODEL_SCOPE
    assert r["point"] == pytest.approx(r["point_a"] - r["point_b"])
    r_swap = paired_bootstrap_f1_difference(b, a, seed=11, draws=300, engine="stdlib")
    assert r_swap["point"] == pytest.approx(-r["point"])
    assert r_swap["ci_low"] == pytest.approx(-r["ci_high"])
    assert r_swap["ci_high"] == pytest.approx(-r["ci_low"])
    # 同一组下标同时用于 A/B；完全相同系统区间应为 0。
    same = paired_bootstrap_f1_difference(a, a, seed=11, draws=100, engine="stdlib")
    assert same["point"] == 0.0 and same["ci_low"] == 0.0 and same["ci_high"] == 0.0


def test_bootstrap_numpy_engine_optional_if_installed():
    pytest.importorskip("numpy")
    c = _counts()
    r = bootstrap_f1(c, seed=5, draws=50, engine="numpy_pcg64")
    assert r["engine"] == "numpy_pcg64" and r["n_subjects"] == 4
    assert r["ci_low"] <= r["point"] <= r["ci_high"]


def test_bootstrap_errors_and_undefined_draws():
    with pytest.raises(BootstrapError) as e:
        bootstrap_f1({})
    assert e.value.code == "empty_subjects"
    with pytest.raises(BootstrapError) as e:
        paired_bootstrap_f1_difference(_counts(), {"S1": {"tp": 1, "n_ref": 1, "n_pred": 1}})
    assert e.value.code == "subject_mismatch"
    with pytest.raises(BootstrapError) as e:
        bootstrap_f1({"S1": {"tp": 5, "n_ref": 1, "n_pred": 1}})
    assert e.value.code == "bad_counts"
    with pytest.raises(BootstrapError) as e:
        bootstrap_f1(_counts(), draws=0)
    assert e.value.code == "invalid_draws"
    # 全零分母：point None，全部 draws undefined，不伪造 0。
    z = bootstrap_f1({"S1": {"tp": 0, "n_ref": 0, "n_pred": 0}}, draws=5, seed=1)
    assert z["point"] is None and z["ci_low"] is None and z["undefined_draws"] == 5


def test_counts_from_score_groups_roundtrip():
    from evaluation import match_events, score_predictions

    m = match_events(
        [
            {"reference_id": "r1", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"},
            {"reference_id": "r2", "start_ms": 5000, "end_ms": 6000, "class_label": "curl"},
        ],
        [
            {"prediction_id": "p1", "start_ms": 1000, "end_ms": 2000, "predicted_class": "curl"},
            {"prediction_id": "p2", "start_ms": 5000, "end_ms": 6000, "predicted_class": "fly"},
        ],
        context={"subject": "S1"},
    )
    res = score_predictions(m, group_by=["subject"])
    c = counts_from_score_groups(res["groups"])
    assert c == {"S1": {"tp": 1, "n_ref": 2, "n_pred": 2}}
    b = bootstrap_f1(c, seed=1, draws=10)
    assert b["point"] == pytest.approx(2 * 1 / 4)
