from __future__ import annotations

import math

import pytest

from evaluation import (
    EvaluationError,
    match_events,
    percentile_linear,
    score_classification,
    score_predictions,
)


def _cls(actual, pred, probs=None, **kw):
    d = {"actual": actual, "predicted": pred}
    if probs is not None:
        d["probabilities"] = probs
    d.update(kw)
    return d


def test_classification_confusion_macro_f1_coverage_ap():
    probs_a = [0.9, 0.8, 0.7, 0.6]
    actuals = ["a", "b", "a", "b"]
    preds = ["a", "a", "a", "b"]
    rows = []
    for a, p, pa in zip(actuals, preds, probs_a):
        rows.append({"actual": a, "predicted": p, "probabilities": {"a": pa, "b": round(1 - pa, 10)}})
    res = score_predictions(rows, classes=["a", "b"])
    c = res["overall"]["classification"]
    assert c["counts"]["n_total"] == 4 and c["counts"]["n_answered"] == 4
    assert c["coverage"]["value"] == 1.0 and c["coverage"]["denominator"] == 4
    assert c["accuracy"] == 0.75
    assert c["confusion_matrix"]["labels"] == ["a", "b"]
    assert c["confusion_matrix"]["matrix"] == [[2, 0], [1, 1]]
    a = c["per_class"]["a"]
    assert (a["tp"], a["fp"], a["fn"]) == (2, 1, 0)
    assert math.isclose(a["precision"], 2 / 3, abs_tol=1e-12)
    assert a["recall"] == 1.0 and math.isclose(a["f1"], 0.8, abs_tol=1e-12)
    b = c["per_class"]["b"]
    assert (b["tp"], b["fp"], b["fn"]) == (1, 0, 1)
    assert b["precision"] == 1.0 and b["recall"] == 0.5
    assert math.isclose(b["f1"], 2 / 3, abs_tol=1e-12)
    assert math.isclose(c["macro_f1"], (0.8 + 2 / 3) / 2, abs_tol=1e-12)
    # AP: y=[1,0,1,0], scores=[.9,.8,.7,.6] -> .5*1 + .5*(2/3)=5/6
    assert math.isclose(c["ap"]["per_class"]["a"]["ap"], 5 / 6, abs_tol=1e-12)
    assert math.isclose(c["ap"]["per_class"]["b"]["ap"], 5 / 6, abs_tol=1e-12)
    assert math.isclose(c["ap"]["macro"], 5 / 6, abs_tol=1e-12)


def test_average_precision_known_values_and_ties():
    from evaluation.scoring import _average_precision

    assert _average_precision([True, False, True, False], [0.9, 0.8, 0.7, 0.6]) == pytest.approx(5 / 6)
    # 一个正例排第一 -> AP=1；排最后 -> AP=1/n
    assert _average_precision([True, False, False], [3, 2, 1]) == 1.0
    assert _average_precision([False, False, True], [3, 2, 1]) == pytest.approx(1 / 3)
    # ties 作为同一阈值组：两个分数相等、1正1负 -> 组 precision 0.5，recall 1 -> AP=0.5
    assert _average_precision([True, False], [0.5, 0.5]) == 0.5
    assert _average_precision([False, False], [0.5, 0.5]) is None


def test_empty_records_all_unavailable_with_explicit_zero_denominators():
    res = score_predictions([])
    assert res["record_count"] == 0
    ev = res["overall"]["event"]
    cl = res["overall"]["classification"]
    assert ev["counts"]["n_ref"] == 0 and ev["counts"]["n_pred"] == 0
    for level in ("start", "double_boundary"):
        assert ev[level]["f1"] is None and ev[level]["f1_denominator"] == 0
        assert ev[level]["unavailable_reasons"]["f1"] == "zero_denominator_n_ref_plus_n_pred"
    assert ev["joint"]["f1"] is None and ev["joint"]["available"] is False
    assert cl["counts"]["n_total"] == 0
    assert cl["coverage"]["value"] is None and cl["coverage"]["denominator"] == 0
    assert cl["macro_f1"] is None and cl["accuracy"] is None
    assert cl["ap"]["macro"] is None


def test_zero_positive_class_ap_unavailable_but_other_metrics_valid():
    rows = [
        {"actual": "a", "predicted": "a", "probabilities": {"a": 0.8, "b": 0.2}},
        {"actual": "a", "predicted": "a", "probabilities": {"a": 0.9, "b": 0.1}},
    ]
    c = score_predictions(rows, classes=["a", "b"])["overall"]["classification"]
    assert c["accuracy"] == 1.0 and c["macro_f1"] == 1.0
    assert c["per_class"]["b"]["support"] == 0
    assert c["per_class"]["b"]["precision"] is None and c["per_class"]["b"]["f1"] is None
    assert c["ap"]["per_class"]["b"]["ap"] is None
    assert c["ap"]["per_class"]["b"]["reason"] == "no_positive_reference"
    assert c["ap"]["per_class"]["a"]["ap"] == 1.0
    assert c["ap"]["macro"] == 1.0


def test_all_refused_coverage_zero_f1_unavailable_not_fake_zero():
    rows = [
        {"actual": "a", "predicted": None, "rejected": True, "reject_reason": "low_confidence"},
        {"actual": "b", "predicted": None, "rejected": True, "reject_reason": "low_confidence"},
    ]
    c = score_predictions(rows, classes=["a", "b"])["overall"]["classification"]
    assert c["counts"]["n_total"] == 2 and c["counts"]["n_answered"] == 0
    assert c["counts"]["n_rejected"] == 2
    assert c["coverage"]["value"] == 0.0
    assert c["coverage"]["numerator"] == 0 and c["coverage"]["denominator"] == 2
    assert c["accuracy"] is None and c["accuracy_reason"] == "no_evaluated_predictions"
    assert c["macro_f1"] is None
    assert c["macro_f1_denominator"]["n_classes_with_f1"] == 0
    assert c["confusion_matrix"]["matrix"] == [[0, 0], [0, 0]]
    assert c["ap"]["macro"] is None and c["ap"]["macro_reason"] == "no_evaluated_predictions"
    assert c["rejected_predictions"]["count"] == 2
    assert c["rejected_predictions"]["by_reason"] == {"low_confidence": 2}
    # 拒判记作漏判的敏感性指标可计算；它不替代主口径。
    assert c["macro_f1_refusal_as_miss"] == 0.0


def test_event_zero_positive_but_one_prediction_explicit_f1_zero_and_recall_unavailable():
    m = match_events([], [{"prediction_id": "p0", "start_ms": 1000, "end_ms": 2000, "predicted_class": "curl"}])
    ev = score_predictions(m)["overall"]["event"]
    assert ev["counts"]["n_ref"] == 0 and ev["counts"]["n_pred"] == 1
    assert ev["start"]["tp"] == 0 and ev["start"]["fp"] == 1
    assert ev["start"]["recall"] is None
    assert ev["start"]["unavailable_reasons"]["recall"] == "zero_denominator_tp_plus_fn"
    assert ev["start"]["f1"] == 0.0
    assert ev["start"]["f1_denominator"] == 1


def test_count_mae_and_phase_timing_mae_p95_bias():
    context1 = {"session_id": "sess-1"}
    context2 = {"session_id": "sess-2"}
    m1 = match_events(
        [
            {"reference_id": "r1", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"},
            {"reference_id": "r2", "start_ms": 5000, "end_ms": 6000, "class_label": "curl"},
        ],
        [
            {"prediction_id": "p1", "start_ms": 1100, "end_ms": 2000, "predicted_class": "curl"},
            {"prediction_id": "p2", "start_ms": 4800, "end_ms": 5900, "predicted_class": "curl"},
        ],
        context=context1,
    )
    # sess-2: 1 ref; 1 matched + 1 false positive
    m2 = match_events(
        [{"reference_id": "r3", "start_ms": 1000, "end_ms": 2000, "class_label": "fly"}],
        [
            {"prediction_id": "p3", "start_ms": 1000, "end_ms": 2000, "predicted_class": "fly"},
            {"prediction_id": "p4", "start_ms": 3000, "end_ms": 4000, "predicted_class": "fly"},
        ],
        context=context2,
    )
    rows = list(m1.rows) + list(m2.rows)
    ev = score_predictions(rows)["overall"]["event"]
    assert ev["counts"]["n_ref"] == 3 and ev["counts"]["n_pred"] == 4
    cm = ev["count_mae_per_session"]
    assert cm["n_sessions"] == 2 and cm["denominator"] == 2
    assert cm["value"] == 0.5  # |(|2-2|) + |(2-1)|? s1: pred=2 ref=2=>0; s2: pred=2 ref=1=>1
    assert cm["numerator"] == 1
    assert [x["count_error"] for x in cm["sessions"]] == [0, 1]
    on = ev["timing_ms"]["onset"]
    # onset errors: +100, -200, 0 -> MAE=100, bias=-100/3, abs p95 (linear): 190
    assert on["n"] == 3 and on["mae_ms"] == pytest.approx(100.0)
    assert on["bias_ms"] == pytest.approx(-100 / 3)
    assert on["p95_abs_ms"] == pytest.approx(190.0)
    off = ev["timing_ms"]["offset"]
    # offset errors: 0, -100, 0 -> MAE=100/3, p95=x: pos=1.9 -> 0 + .9*100=90
    assert off["mae_ms"] == pytest.approx(100 / 3)
    assert off["p95_abs_ms"] == pytest.approx(90.0)
    assert ev["timing_ms"]["turn"]["n"] == 0
    assert ev["timing_ms"]["turn"]["reason"] == "turn_timestamp_not_provided"


def test_percentile_linear_matches_numpy_default():
    vals = [0, 100, 200]
    assert percentile_linear(vals, 0.95) == pytest.approx(190.0)
    assert percentile_linear(vals, 0.5) == 100.0
    assert percentile_linear([], 0.95) is None
    assert percentile_linear([5], 0.95) == 5.0


def test_grouping_is_deterministic_and_has_overall():
    rows = [
        {"actual": "a", "predicted": "a", "detector": "z"},
        {"actual": "a", "predicted": "a", "detector": "a"},
        {"actual": "a", "predicted": "b", "detector": "a"},
    ]
    res = score_predictions(rows, group_by=["detector"], classes=["a", "b"])
    assert [g["key"]["detector"] for g in res["groups"]] == ["a", "z"]
    assert res["overall"]["classification"]["counts"]["n_total"] == 3
    a = res["groups"][0]["metrics"]["classification"]
    z = res["groups"][1]["metrics"]["classification"]
    assert a["counts"]["n_total"] == 2 and a["accuracy"] == 0.5
    assert z["counts"]["n_total"] == 1 and z["accuracy"] == 1.0
    # 组和 = 总体
    assert sum(g["metrics"]["classification"]["counts"]["n_total"] for g in res["groups"]) == 3
    # 无状态可重复
    assert score_predictions(rows, group_by=["detector"], classes=["a", "b"]) == res


def test_old_uppercase_event_detail_tail_inferred_from_errors():
    # 历史 事件匹配明细.csv 的 status=TP 表示起点匹配；终点 501ms 仍是 TP 行，必须
    # 由误差重新判为 tail，不能直接当成双边界 TP。
    old = [
        {"status": "TP", "subject": "S1", "exercise": "curl", "on_error_ms": "500", "off_error_ms": "501",
         "ref_on_ms": "1000", "pred_on_ms": "1500", "ref_off_ms": "2000", "pred_off_ms": "2501"},
        {"status": "FN", "subject": "S1", "exercise": "curl", "ref_on_ms": "5000", "ref_off_ms": "6000"},
        {"status": "FP", "subject": "S1", "exercise": "curl", "pred_on_ms": "9000", "pred_off_ms": "10000"},
    ]
    ev = score_predictions(old)["overall"]["event"]
    assert ev["counts"]["n_ref"] == 2 and ev["counts"]["n_pred"] == 2
    assert ev["counts"]["start_matched"] == 1
    assert ev["counts"]["double_boundary_tp"] == 0 and ev["counts"]["tail"] == 1
    assert ev["start"]["f1"] == 0.5
    assert ev["double_boundary"]["f1"] == 0.0
    assert ev["joint"]["available"] is False


def test_score_classification_sets_classes_and_flags_probability_unavailable():
    rows = [
        {"exercise": "curl", "prediction": "curl", "mode": "EMG"},
        {"exercise": "curl", "prediction": "bench", "mode": "EMG"},
    ]
    res = score_classification(rows, classes=["bench", "curl"], group_by=["mode"])
    c = res["overall"]["classification"]
    assert c["accuracy"] == 0.5
    assert c["ap"]["macro"] is None and c["ap"]["macro_reason"] == "no_probability_scores"
    assert res["groups"][0]["key"]["mode"] == "EMG"


def test_unrecognised_record_raises_stable_error():
    with pytest.raises(EvaluationError) as e:
        score_predictions([{"foo": 1}])
    assert e.value.code == "unrecognized_record"
