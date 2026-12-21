from __future__ import annotations

import dataclasses
import json

from smartmuscle.acquisition import InferenceView

from datasets import (
    build_inference_manifest,
    build_manifest,
    find_forbidden_keys,
    inference_payload,
    inference_payload_digest,
    load_inference_view,
    stream_content_digest,
)
from evaluation import match_events, score_predictions

from _fixture import make_mini_dataset


def test_inference_manifest_has_no_identity_or_label_keys(manifest):
    im = build_inference_manifest(manifest)
    assert im["input_count"] == 100 == len(im["inputs"])
    assert im["contains_identity_or_label_fields"] is False
    assert find_forbidden_keys(im) == []
    text = json.dumps(im, ensure_ascii=False)
    for token in ("SIM01", "SIM20", "curl", "bench", "lateral_raise", "sessions_csv_line", "emg_file"):
        assert token not in text
    # 匿名 input_id 排序，不沿用 sessions.csv 的按动作分块行序
    ids = [x["input_id"] for x in im["inputs"]]
    assert ids == sorted(ids)
    assert ids != [e.session_id for e in manifest.sessions]
    assert set(ids) == {e.session_id for e in manifest.sessions}
    # descriptor 重复构造稳定；无状态
    assert build_inference_manifest(manifest) == im


def test_inference_view_from_actual_a02_loader_strips_labels_and_paths(manifest):
    entry = next(e for e in manifest.sessions if e.subject == "SIM01" and e.exercise == "curl")
    view = load_inference_view(entry)
    assert isinstance(view, InferenceView)
    assert view.session_id == entry.session_id
    assert len(view.streams["emg"]) == 180000
    assert len(view.streams["imu"]) == 36000
    assert len(view.streams["flex"]) == 18000
    assert view.streams["imu"].axes == 9
    assert view.clock is None  # CSV path has no device clock, as A02 reports
    fields = {f.name for f in dataclasses.fields(InferenceView)}
    assert not ({"subject", "exercise", "source_paths", "index_meta"} & fields)
    payload = inference_payload(view)
    assert find_forbidden_keys(payload) == []
    text = json.dumps(payload, ensure_ascii=False)
    assert "SIM01" not in text and "curl" not in text
    # 数值/时间没有因去标签而改变：抽一个原始 CSV 值与 view 对齐
    import csv

    with entry.emg_path.open("r", encoding="utf-8-sig", newline="") as fh:
        first = next(csv.DictReader(fh))
    assert float(first["emg_uV"]) == view.streams["emg"].values[0]
    assert float(first["t_ms"]) == view.streams["emg"].t_session_ms[0]
    # 重复加载得到相同摘要（无状态）
    assert inference_payload_digest(view) == inference_payload_digest(load_inference_view(entry))


def test_anonymous_paths_produce_identical_prediction_inputs(tmp_path):
    d1 = make_mini_dataset(tmp_path / "original")
    d2 = make_mini_dataset(tmp_path / "anon", anonymous_paths=True)
    m1 = build_manifest(d1)
    m2 = build_manifest(d2)
    # 路径确实被换成了匿名 id
    assert m1.sessions[0].emg_path != m2.sessions[0].emg_path
    assert m1.sessions[0].emg_file != m2.sessions[0].emg_file
    by_key1 = {(e.subject, e.exercise): e for e in m1.sessions}
    by_key2 = {(e.subject, e.exercise): e for e in m2.sessions}
    for key in by_key1:
        v1 = load_inference_view(by_key1[key])
        v2 = load_inference_view(by_key2[key])
        # 路径匿名化不改变预测输入：数值、时间、单位、匿名 input_id 全部相同
        assert inference_payload(v1) == inference_payload(v2)
        assert inference_payload_digest(v1) == inference_payload_digest(v2)
        assert stream_content_digest(v1) == stream_content_digest(v2)
        assert v1.session_id == v2.session_id
        assert find_forbidden_keys(inference_payload(v1)) == []


def test_shuffling_heldout_labels_changes_only_scoring_not_inputs(tmp_path):
    d = make_mini_dataset(tmp_path)
    manifest = build_manifest(d)
    view = load_inference_view(manifest.sessions[0])
    digest_before = inference_payload_digest(view)

    refs = [
        {"reference_id": "r1", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"},
        {"reference_id": "r2", "start_ms": 5000, "end_ms": 6000, "class_label": "fly"},
    ]
    preds = [
        {"prediction_id": "p1", "start_ms": 1000, "end_ms": 2000, "predicted_class": "curl"},
        {"prediction_id": "p2", "start_ms": 5000, "end_ms": 6000, "predicted_class": "fly"},
    ]
    before = score_predictions(match_events(refs, preds))["overall"]["event"]
    # 只打乱“留出标签”的类别字段；模型预测与输入不变。
    shuffled_refs = [dict(r) for r in refs]
    shuffled_refs[0]["class_label"], shuffled_refs[1]["class_label"] = "fly", "curl"
    after = score_predictions(match_events(shuffled_refs, preds))["overall"]["event"]
    assert before["double_boundary"]["f1"] == after["double_boundary"]["f1"] == 1.0
    assert before["joint"]["tp"] == 2 and after["joint"]["tp"] == 0
    assert before["joint"]["f1"] == 1.0 and after["joint"]["f1"] == 0.0
    # 预测输入与标签表隔离：标签打乱后同一输入摘要不变
    assert inference_payload_digest(view) == digest_before
    assert inference_payload_digest(load_inference_view(manifest.sessions[0])) == digest_before


def test_inference_manifest_contains_no_sessions_order_leak(manifest):
    # 行序本身与动作分块高度相关（sessions.csv 按动作分组），故匿名清单不得携带行号/order。
    im = build_inference_manifest(manifest)
    text = json.dumps(im, ensure_ascii=False)
    assert "sessions_csv_line" not in text
    assert '"order"' not in text
    assert '"subject"' not in text and '"exercise"' not in text
    for item in im["inputs"]:
        assert set(item.keys()) == {"input_id", "streams"}
