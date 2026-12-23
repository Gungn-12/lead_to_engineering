from __future__ import annotations

import math

import pytest

from evaluation import EvaluationError, match_events, score_predictions


def ev(i, s, e, cls=None, **kw):
    d = {"reference_id": f"r{i}", "start_ms": s, "end_ms": e}
    if cls is not None:
        d["class_label"] = cls
    d.update(kw)
    return d


def pv(j, s, e, cls=None, **kw):
    d = {"prediction_id": f"p{j}", "start_ms": s, "end_ms": e}
    if cls is not None:
        d["predicted_class"] = cls
    d.update(kw)
    return d


def test_exact_500ms_both_boundaries_is_tp():
    m = match_events([ev(0, 1000, 2000, "curl")], [pv(0, 1500, 2500, "curl")])
    assert m.counts["start_matched"] == 1
    assert m.counts["double_boundary_tp"] == 1
    assert m.counts["tail"] == 0
    assert m.counts["joint_tp"] == 1
    r = m.rows[0]
    assert r["status"] == "tp"
    assert r["start_error_ms"] == 500.0 and r["end_error_ms"] == 500.0
    assert r["start_ok"] is True and r["end_ok"] is True and r["boundary_ok"] is True
    assert r["match_id"] == "r0->p0"
    sc = score_predictions(m)["overall"]["event"]
    assert sc["double_boundary"]["f1"] == 1.0
    assert sc["start"]["f1"] == 1.0
    assert sc["joint"]["f1"] == 1.0


def test_end_2501_only_start_hit_is_tail_and_f1_math():
    m = match_events([ev(0, 1000, 2000, "curl")], [pv(0, 1500, 2501, "curl")])
    assert m.counts["start_matched"] == 1
    assert m.counts["double_boundary_tp"] == 0
    assert m.counts["tail"] == 1
    assert m.counts["double_boundary_fn"] == 1 and m.counts["double_boundary_fp"] == 1
    r = m.rows[0]
    assert r["status"] == "tail"
    assert r["start_error_ms"] == 500.0 and r["end_error_ms"] == 501.0
    assert r["start_ok"] is True and r["end_ok"] is False
    assert r["boundary_ok"] is False and r["tail_out_of_tolerance"] is True
    assert r["joint_success"] is False
    sc = score_predictions(m)["overall"]["event"]
    assert sc["start"]["tp"] == 1 and sc["start"]["f1"] == 1.0
    b = sc["double_boundary"]
    assert b["tp"] == 0 and b["fn"] == 1 and b["fp"] == 1
    assert b["f1"] == 0.0 and b["f1_numerator"] == 0 and b["f1_denominator"] == 2
    j = sc["joint"]
    assert j["tp"] == 0 and j["f1"] == 0.0


def test_wrong_class_boundary_ok_but_joint_fails():
    m = match_events([ev(0, 1000, 2000, "curl")], [pv(0, 1000, 2000, "shoulder_press")])
    r = m.rows[0]
    assert r["status"] == "tp" and r["boundary_ok"] is True
    assert r["class_correct"] is False and r["joint_success"] is False
    assert r["reason"] == "wrong_class"
    assert m.counts["double_boundary_tp"] == 1 and m.counts["joint_tp"] == 0
    sc = score_predictions(m)["overall"]["event"]
    assert sc["double_boundary"]["f1"] == 1.0
    assert sc["joint"]["f1"] == 0.0
    assert sc["joint"]["tp"] == 0 and sc["joint"]["fn"] == 1 and sc["joint"]["fp"] == 1


def test_one_reference_two_predictions_no_double_match():
    m = match_events([ev(0, 1000, 2000, "curl")], [pv(0, 1200, 2300, "curl"), pv(1, 1300, 2400, "curl")])
    assert m.counts["start_matched"] == 1 and m.counts["start_fp"] == 1
    assert m.counts["double_boundary_tp"] == 1
    assert m.counts["n_ref"] == 1 and m.counts["n_pred"] == 2
    # 最近起点（1200, err=200）获胜，另一个为 FP；没有双配
    rows = list(m)
    matched = [r for r in rows if r["prediction_id"] is not None and r["reference_id"] is not None]
    assert len(matched) == 1 and matched[0]["prediction_id"] == "p0"
    assert matched[0]["start_error_ms"] == 200.0
    fps = [r for r in rows if r["status"] == "fp"]
    assert len(fps) == 1 and fps[0]["prediction_id"] == "p1"
    assert fps[0]["start_error_ms"] is None and fps[0]["end_error_ms"] is None


def test_two_refs_one_prediction_tie_breaks_by_reference_index():
    # 两个参照与同一预测起点距离都为 200ms；三元组 (200, i, j) 先占用 i=0。
    m = match_events(
        [ev(0, 1000, 2000, "curl"), ev(1, 1400, 2400, "fly")],
        [pv(0, 1200, 2100, "curl")],
    )
    assert m.rows[0]["status"] == "tp" and m.rows[0]["prediction_id"] == "p0"
    assert m.rows[1]["status"] == "fn"
    assert m.rows[1]["prediction_id"] is None and m.rows[1]["start_error_ms"] is None
    assert m.counts["start_fn"] == 1 and m.counts["start_fp"] == 0


def test_tie_on_same_ref_prediction_index_breaks_by_prediction_index():
    m = match_events(
        [ev(0, 1000, 2000, "curl")],
        [pv(0, 1200, 2200, "curl"), pv(1, 1200, 2200, "curl")],
    )
    assert m.rows[0]["prediction_id"] == "p0"
    assert [r["status"] for r in m.rows] == ["tp", "fp"]


def test_greedy_does_not_reselect_end_after_start_match():
    # p0 起点误差 1ms（更近）但终点超差；p1 起点误差 100ms 但终点完美。
    # 必须按起点贪心选 p0 -> tail；不得按终点改选 p1。
    m = match_events(
        [ev(0, 1000, 2000, "curl")],
        [pv(0, 1001, 3000, "curl"), pv(1, 1100, 2000, "curl")],
    )
    assert m.counts["start_matched"] == 1
    assert m.counts["double_boundary_tp"] == 0
    assert m.counts["tail"] == 1
    assert m.rows[0]["prediction_id"] == "p0" and m.rows[0]["status"] == "tail"
    assert m.rows[0]["start_error_ms"] == 1.0 and m.rows[0]["end_error_ms"] == 1000.0
    fps = [r for r in m.rows if r["status"] == "fp"]
    assert len(fps) == 1 and fps[0]["prediction_id"] == "p1"


def test_unmatched_rows_have_no_zero_filled_errors_or_ids():
    m = match_events(
        [ev(0, 1000, 2000, "curl"), ev(1, 9000, 10000, "fly")],
        [pv(0, 1000, 2000, "curl"), pv(1, 20000, 21000, "curl")],
    )
    fn = [r for r in m.rows if r["status"] == "fn"][0]
    fp = [r for r in m.rows if r["status"] == "fp"][0]
    assert fn["reference_id"] == "r1" and fn["prediction_id"] is None
    assert fn["start_error_ms"] is None and fn["end_error_ms"] is None and fn["match_id"] is None
    assert fp["prediction_id"] == "p1" and fp["reference_id"] is None
    assert fp["start_error_ms"] is None and fp["end_error_ms"] is None
    assert fp["reason"] == "no_matching_reference_start_within_tolerance"
    assert fn["reason"] == "no_matching_prediction_start_within_tolerance"


def test_turn_error_reported_but_not_part_of_boundary_or_joint():
    refs = [ev(0, 1000, 2000, "curl", ecc_start_ms=1500)]
    preds = [pv(0, 1000, 2000, "curl", turn_ms=1700)]
    m = match_events(refs, preds)
    r = m.rows[0]
    assert r["turn_error_ms"] == 200.0
    assert r["boundary_ok"] is True and r["joint_success"] is True
    sc = score_predictions(m)["overall"]["event"]
    assert sc["timing_ms"]["turn"]["n"] == 1
    assert sc["timing_ms"]["turn"]["bias_ms"] == 200.0
    assert sc["timing_ms"]["turn"]["mae_ms"] == 200.0


def test_rejected_prediction_excluded_and_kept_with_reason():
    refs = [ev(0, 1000, 2000, "curl")]
    preds = [pv(0, 1000, 2000, None, rejected=True, reject_reason="low_confidence")]
    m = match_events(refs, preds, require_class=True)
    assert m.counts["n_pred"] == 0 and m.counts["n_pred_raw"] == 1 and m.counts["n_pred_rejected"] == 1
    assert m.counts["start_matched"] == 0
    statuses = [r["status"] for r in m.rows]
    assert statuses == ["fn", "rejected"]
    rej = [r for r in m.rows if r["status"] == "rejected"][0]
    assert rej["reject_reason"] == "low_confidence" and rej["reason"] == "low_confidence"
    assert rej["start_error_ms"] is None and rej["boundary_ok"] is None
    sc = score_predictions(m)["overall"]["event"]
    assert sc["counts"]["start_fp"] == 0 and sc["double_boundary"]["fp"] == 0
    assert sc["counts"]["n_pred_raw"] == 1 and sc["counts"]["n_pred_rejected"] == 1
    assert sc["coverage"]["valid_prediction_coverage"]["value"] == 0.0
    assert sc["rejected_predictions"]["count"] == 1
    assert sc["rejected_predictions"]["by_reason"] == {"low_confidence": 1}


def test_class_not_scored_makes_joint_explicitly_unavailable():
    m = match_events([ev(0, 1000, 2000)], [pv(0, 1000, 2000)])
    assert m.class_scored is False
    assert m.counts["joint_tp"] is None
    assert all(r["class_correct"] is None for r in m.rows)
    sc = score_predictions(m)["overall"]["event"]
    assert sc["double_boundary"]["f1"] == 1.0
    assert sc["joint"]["available"] is False
    assert sc["joint"]["f1"] is None
    assert sc["joint"]["unavailable_reasons"]["joint"] == "class_not_scored"


def test_missing_class_when_class_scored_is_failure_not_crash():
    refs = [ev(0, 1000, 2000, "curl")]
    preds = [{"prediction_id": "p0", "start_ms": 1000, "end_ms": 2000}]
    m = match_events(refs, preds, require_class=True)
    r = m.rows[0]
    assert r["boundary_ok"] is True and r["class_correct"] is None and r["joint_success"] is False
    assert r["reason"] == "missing_predicted_class"
    assert m.counts["joint_tp"] == 0


def test_invalid_inputs_raise_stable_errors():
    with pytest.raises(EvaluationError) as e:
        match_events([ev(0, 1000, 1000)], [pv(0, 1000, 2000)])
    assert e.value.code == "invalid_event_interval"
    with pytest.raises(EvaluationError) as e:
        match_events([{"start_ms": 1.0}], [])
    assert e.value.code == "missing_event_end"
    with pytest.raises(EvaluationError) as e:
        match_events([ev(0, 1000, 2000)], [pv(0, 1000, 2000)], start_tolerance_ms=-1)
    assert e.value.code == "invalid_tolerance"
    with pytest.raises(EvaluationError) as e:
        match_events([ev(0, float("nan"), 2000)], [pv(0, 1000, 2000)])
    assert e.value.code == "invalid_event_time"
    with pytest.raises(EvaluationError) as e:
        match_events([ev(0, 1000, 2000), ev(0, 5000, 6000)], [pv(0, 1000, 2000)])
    assert e.value.code == "duplicate_event_id"


def test_output_order_reference_then_fp_then_rejected_and_identity_preserved():
    refs = [ev(0, 1000, 2000, "curl"), ev(1, 9000, 10000, "fly"), ev(2, 20000, 21000, "curl")]
    preds = [
        pv(0, 1000, 2000, "curl"),
        pv(1, 20000, 21000, "curl"),
        pv(2, 30000, 31000, "fly"),
        pv(3, 31000, 32000, None, rejected=True, reject_reason="abstain"),
    ]
    m = match_events(refs, preds)
    assert [r["status"] for r in m.rows] == ["tp", "fn", "tp", "fp", "rejected"]
    assert [r["reference_index"] for r in m.rows[:3]] == [0, 1, 2]
    assert [r["prediction_index"] for r in m.rows[3:]] == [2, 3]
    # 每个 reference/prediction 恰好至多出现一次配对
    matched_rids = [r["reference_id"] for r in m.rows if r["reference_id"] is not None]
    matched_pids = [r["prediction_id"] for r in m.rows if r["prediction_id"] is not None]
    assert len(matched_rids) == len(set(matched_rids))
    assert len(matched_pids) == len(set(matched_pids))
