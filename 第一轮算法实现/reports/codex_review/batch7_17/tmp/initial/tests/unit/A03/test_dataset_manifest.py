from __future__ import annotations

import csv
from pathlib import Path

from datasets import build_manifest, iter_sessions, reference_events, load_rep_labels
from datasets.manifest import DatasetError, layout_paths, REPS_REL
from smartmuscle.acquisition import opaque_session_id

from _fixture import make_mini_dataset


def test_manifest_preserves_sessions_csv_order_and_line_numbers(data_root, manifest):
    with (data_root / "右大臂五动作训练记录" / "五动作_时序与标签" / "sessions.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as fh:
        rows = list(csv.DictReader(fh))
    entries = list(iter_sessions(data_root))
    assert len(entries) == 100 == len(manifest)
    assert len(rows) == 100
    for i, (e, row) in enumerate(zip(entries, rows)):
        assert e.order == i
        assert e.sessions_csv_line == i + 2  # header=line 1
        assert (e.subject, e.exercise) == (row["subject"], row["exercise"])
        assert e.session_id == opaque_session_id(e.subject, e.exercise)
        assert e.emg_path.is_file() and e.imu_path.is_file() and e.flex_path.is_file()
    assert entries[0].sessions_csv_line == 2 and entries[-1].sessions_csv_line == 101
    assert [e.subject for e in entries[:5]] == ["SIM01", "SIM02", "SIM03", "SIM04", "SIM05"]
    assert manifest.summary["session_count"] == 100
    assert manifest.summary["subject_count"] == 20
    assert manifest.summary["total_sets"] == 300
    assert manifest.summary["exercise_counts"] == {
        "bench": 20,
        "curl": 20,
        "fly": 20,
        "lateral_raise": 20,
        "shoulder_press": 20,
    }


def test_manifest_is_deterministic_and_index_join_verified(manifest, data_root):
    again = build_manifest(data_root)
    assert again.manifest_digest == manifest.manifest_digest
    assert again.source_sha256 == manifest.source_sha256
    assert again.sessions == manifest.sessions
    # 与 场次索引.csv 的 subject/exercise 集合一致（且两边行序目前一致，但不依赖它）
    with (data_root / "场次索引.csv").open("r", encoding="utf-8-sig", newline="") as fh:
        idx = list(csv.DictReader(fh))
    assert {(r["subject"], r["exercise"]) for r in idx} == {(e.subject, e.exercise) for e in manifest.sessions}
    assert all(e.index_meta["raw_emg"] == e.raw_emg for e in manifest.sessions)


def test_manifest_detects_index_inconsistency(tmp_path):
    d = make_mini_dataset(tmp_path)
    # 改坏一个 index 字段：按 subject+exercise 核对应报错，不能静默通过。
    p = d / "场次索引.csv"
    text = p.read_text(encoding="utf-8-sig").splitlines()
    text[1] = text[1].replace('"360"', '"361"') if '"360"' in text[1] else text[1].replace(",360,", ",361,")
    p.write_text("\n".join(text) + "\n", encoding="utf-8-sig")
    try:
        build_manifest(d)
        raise AssertionError("expected DatasetError")
    except DatasetError as exc:
        assert exc.code == "index_field_mismatch"


def test_reference_end_is_pause_start_not_raw_end(data_root, manifest):
    reps_raw = data_root / REPS_REL
    with reps_raw.open("r", encoding="utf-8-sig", newline="") as fh:
        raw = list(csv.DictReader(fh))
    labels = load_rep_labels(manifest)
    refs = reference_events(manifest)
    assert len(labels) == len(refs) == 3173
    assert sum(1 for r in labels if r["flag"]) == 57
    assert len({r["session_id"] for r in labels}) == 100
    # 抽查：同一 (subject, exercise, set, rep) 的 end_ms = pause_start_ms，而不是 raw end_ms
    key_to_raw = {(r["subject"], r["exercise"], int(r["set"]), int(r["rep"])): r for r in raw}
    for ref in refs[:5] + refs[-5:]:
        rr = key_to_raw[(ref["subject"], ref["exercise"], ref["set"], ref["rep"])]
        assert ref["end_ms"] == float(rr["pause_start_ms"]) != float(rr["end_ms"])
        assert ref["turn_ms"] == float(rr["ecc_start_ms"])
        assert ref["raw_end_ms"] == float(rr["end_ms"])
    assert all(r["end_ms"] < r["raw_end_ms"] for r in refs)


def test_manifest_errors_do_not_return_partial(tmp_path):
    d = make_mini_dataset(tmp_path)
    # 删除一个 EMG 文件 -> DatasetError（默认 validate_paths）
    victim = build_manifest(d).sessions[0].emg_path
    victim.unlink()
    try:
        build_manifest(d)
        raise AssertionError("expected DatasetError")
    except DatasetError as exc:
        assert exc.code == "input_file_missing"
    # 结构字段校验：未知 root 显式报错
    try:
        build_manifest(tmp_path / "definitely-missing-root")
        raise AssertionError("expected DatasetError")
    except DatasetError as exc:
        assert exc.code == "data_root_not_found"


def test_iter_sessions_is_stateless_repeatable(data_root):
    a = [(e.session_id, e.sessions_csv_line) for e in iter_sessions(data_root)]
    b = [(e.session_id, e.sessions_csv_line) for e in iter_sessions(data_root)]
    assert a == b and len(a) == 100
    # 非有状态入口：重复迭代结果一致，没有隐式游标
    it = iter_sessions(data_root)
    first = next(it)
    assert first == list(iter_sessions(data_root))[0]
