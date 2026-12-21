from __future__ import annotations

import inspect
import json

import datasets
import evaluation
from evaluation import match_events, score_predictions


def test_public_entry_names_and_signatures_match_taskbook():
    from datasets import iter_sessions, loso_splits

    assert list(inspect.signature(iter_sessions).parameters)[0] == "root"
    assert list(inspect.signature(loso_splits).parameters)[0] == "index"
    assert list(inspect.signature(match_events).parameters)[:2] == ["ref", "pred"]
    assert list(inspect.signature(score_predictions).parameters)[0] == "records"
    assert datasets.__version__ == "A03-B2-R1"
    assert evaluation.__version__ == "A03-B2-R1"
    assert datasets.__contract_version__ == evaluation.__contract_version__ == "1.0.0"


def test_minimal_call_example_matches_expected_values():
    ref = [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"}]
    pred = [{"prediction_id": "p", "start_ms": 1000, "end_ms": 2000, "predicted_class": "curl"}]
    m = match_events(ref, pred)
    assert m.counts["double_boundary_tp"] == 1 and m.counts["joint_tp"] == 1
    out = score_predictions(m)["overall"]["event"]
    assert out["double_boundary"]["f1"] == 1.0 and out["joint"]["f1"] == 1.0
    assert json.loads(json.dumps(m.to_dict(), ensure_ascii=False))["counts"]["n_ref"] == 1


def test_entries_do_not_mutate_inputs_and_repeat_identical():
    ref = [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"}]
    pred = [{"prediction_id": "p", "start_ms": 1000, "end_ms": 2000, "predicted_class": "curl"}]
    ref_copy = [dict(x) for x in ref]
    pred_copy = [dict(x) for x in pred]
    m1 = match_events(ref, pred)
    m2 = match_events(ref, pred)
    assert ref == ref_copy and pred == pred_copy
    assert m1.to_dict() == m2.to_dict()
    # 无状态入口没有游标/缓存/随机；重复调用结果一致
    assert score_predictions(m1) == score_predictions(m2)


def test_match_rows_keep_context_for_group_scoring():
    ref = [{"reference_id": "r1", "start_ms": 1000, "end_ms": 2000, "class_label": "curl", "set": 1, "rep": 1}]
    pred = [{"prediction_id": "p1", "start_ms": 1000, "end_ms": 2000, "predicted_class": "curl"}]
    m = match_events(ref, pred, context={"subject": "S1", "exercise": "curl", "detector": "三路"})
    row = m.rows[0]
    assert row["subject"] == "S1" and row["exercise"] == "curl" and row["detector"] == "三路"
    assert row["set"] == 1 and row["rep"] == 1
    sc = score_predictions(m, group_by=["detector", "subject"])
    assert sc["groups"][0]["key"] == {"detector": "三路", "subject": "S1"}
