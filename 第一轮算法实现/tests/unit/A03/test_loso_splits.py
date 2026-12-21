from __future__ import annotations

import itertools

from datasets import build_manifest, loso_splits, assert_variants_share_fold
from datasets.splits import SplitError

from _fixture import make_mini_dataset


def _csv_lines(data_root):
    p = data_root / "右大臂五动作训练记录" / "五动作_时序与标签" / "sessions.csv"
    return p.read_text(encoding="utf-8-sig").splitlines()


def test_loso_folds_real_data_exact_isolation(manifest):
    sp = loso_splits(manifest)
    assert sp.fold_count == 20
    assert sp.session_count == 100 and sp.subject_count == 20
    all_subjects = {e.subject for e in manifest.sessions}
    test_subjects = []
    all_test_rows = []
    for i, fold in enumerate(sp.folds):
        assert fold["fold_index"] == i
        assert fold["train_count"] == 95 and fold["test_count"] == 5
        assert fold["held_out_subject"] == sorted(all_subjects)[i]
        assert len(fold["train_rows"]) == 95 and len(fold["test_rows"]) == 5
        assert len(set(fold["train_rows"])) == 95 and len(set(fold["test_rows"])) == 5
        train_subjects, test_subjects_f = set(fold["train_subjects"]), set(fold["test_subjects"])
        assert train_subjects & test_subjects_f == set()
        assert test_subjects_f == {fold["held_out_subject"]}
        assert all_subjects == train_subjects | test_subjects_f
        assert set(fold["train_rows"]) | set(fold["test_rows"]) == set(range(2, 102))
        assert set(fold["train_rows"]) & set(fold["test_rows"]) == set()
        # 同一个人的 5 场全部且只在测试侧
        held_sessions = [e for e in manifest.sessions if e.subject == fold["held_out_subject"]]
        assert sorted(fold["test_rows"]) == sorted(e.sessions_csv_line for e in held_sessions)
        assert len(held_sessions) == 5
        assert all(e.subject not in train_subjects for e in held_sessions)
        test_subjects.append(fold["held_out_subject"])
        all_test_rows.extend(fold["test_rows"])
        # 原 sessions.csv 顺序（行号升序）
        assert fold["train_rows"] == sorted(fold["train_rows"])
        assert fold["test_rows"] == sorted(fold["test_rows"])
        assert fold["test_rows"] == [e.sessions_csv_line for e in held_sessions]
    assert sorted(test_subjects) == sorted(all_subjects)
    assert sorted(all_test_rows) == list(range(2, 102))
    assert len(set(all_test_rows)) == 100
    # 每位受试者的任何一场的所有变体都带同一 session_id / sessions_csv_line：
    variants = []
    for sid in sp.folds[0]["test_session_ids"]:
        for v in range(5):
            variants.append({"session_id": sid, "variant": f"v{v}"})
    chk = assert_variants_share_fold(sp, variants)
    assert chk["ok"] and not chk["violations"]


def test_loso_splits_deterministic_and_input_order_independent(manifest):
    sp1 = loso_splits(manifest)
    sp2 = loso_splits(manifest)
    assert sp1.to_dict() == sp2.to_dict()
    shuffled = list(manifest.sessions)
    shuffled = shuffled[::-1]
    sp3 = loso_splits(shuffled)
    d1, d3 = sp1.to_dict(), sp3.to_dict()
    # source_manifest_digest is only known when a DatasetManifest is passed
    assert d1.pop("source_manifest_digest") is not None
    d3.pop("source_manifest_digest")
    assert d3 == d1
    # 折顺序固定为 held_out_subject 字典序
    assert [f["held_out_subject"] for f in sp1.folds] == sorted(
        [f["held_out_subject"] for f in sp1.folds]
    )
    assert sp1.fold_for_line(2) == "LOSO-SIM01"
    assert sp1.fold_for_line(101) == "LOSO-SIM20"
    assert sp1.fold_for_session_id(manifest.sessions[0].session_id) == "LOSO-SIM01"
    assert sp1.subject_to_fold["SIM01"] == "LOSO-SIM01"


def test_loso_splits_on_mini_fixture_preserves_rows(tmp_path):
    d = make_mini_dataset(tmp_path)
    m = build_manifest(d)
    sp = loso_splits(m)
    assert sp.fold_count == 2 and sp.session_count == 4
    assert sp.folds[0]["held_out_subject"] == "S1"
    assert sp.folds[0]["test_rows"] == [2, 4]  # S1 curl (row2), S1 fly (row4)
    assert sp.folds[0]["train_rows"] == [3, 5]
    assert sp.folds[1]["held_out_subject"] == "S2"
    assert sp.folds[1]["test_rows"] == [3, 5]


def test_loso_rejects_leaky_or_malformed_entries(manifest):
    rows = [
        {"subject": "A", "exercise": "x", "session_id": "s1", "sessions_csv_line": 2},
        {"subject": "A", "exercise": "y", "session_id": "s2", "sessions_csv_line": 3},
    ]
    try:
        loso_splits(rows)
        raise AssertionError("one subject cannot yield a LOSO train side")
    except SplitError as exc:
        assert exc.code in {"too_few_subjects", "empty_side"}
    # duplicate line
    try:
        loso_splits(
            [
                {"subject": "A", "exercise": "x", "session_id": "s1", "sessions_csv_line": 2},
                {"subject": "B", "exercise": "x", "session_id": "s2", "sessions_csv_line": 2},
            ]
        )
        raise AssertionError("expected duplicate row error")
    except SplitError as exc:
        assert exc.code == "duplicate_sessions_csv_line"
    # identical person in all folds cannot happen for real data; verify error on too-few cols
    try:
        loso_splits([{"subject": "A"}])
        raise AssertionError("expected missing field error")
    except SplitError as exc:
        assert exc.code == "missing_entry_field"


def test_all_saved_auto_segment_variants_share_person_fold(manifest, research_root):
    import csv

    sp = loso_splits(manifest)
    sid = {(e.subject, e.exercise): e.session_id for e in manifest.sessions}
    with (research_root / "自动分段逐次预测.csv").open("r", encoding="utf-8-sig", newline="") as fh:
        rows = [
            {"session_id": sid[(r["subject"], r["exercise"])], "detector": r["detector"]}
            for r in csv.DictReader(fh)
        ]
    assert len(rows) == 9310
    chk = assert_variants_share_fold(sp, rows)
    assert chk["ok"] and not chk["violations"]
    assert len(chk["fold_by_session"]) == 100
