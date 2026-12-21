"""A03 按人留一（LOSO）折清单。

``loso_splits(index)`` 接受 ``DatasetManifest``、``SessionEntry`` 序列、
带 sessions.csv 行号的 mapping 序列，或数据根/sessions.csv 路径。

设计要点
--------
* 折只由 ``subject`` 决定（不是按场次/按路径排序分组）；同一人的所有场、
  所有动作、所有检测器/分类器变体必须在同一折；
* 每折保留 sessions.csv 的原数据行号 ``sessions_csv_line``（表头为第 1 行）；
* 输出的 train/test 行号列表按 sessions.csv 原顺序（按行号升序）排列；
* 折的顺序为 ``sorted(subjects)``，与输入顺序无关，可重复；
* 不随机打乱，不读取标签；
* 验证：train_subjects ∩ test_subjects = ∅；全部行恰好测试一次；行号不重复。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .manifest import DatasetManifest, DatasetError, build_manifest

SCHEMA_VERSION = "a03.loso_splits.v1"
MODULE_VERSION = "A03-B2-R1"


class SplitError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _get(entry: Any, name: str) -> Any:
    if isinstance(entry, Mapping):
        return entry.get(name)
    return getattr(entry, name, None)


def _coerce_entries(index: Any) -> list[Any]:
    if isinstance(index, DatasetManifest):
        return list(index.sessions)
    if isinstance(index, (str, Path)):
        return list(build_manifest(index).sessions)
    if isinstance(index, Mapping):
        # 允许 {"sessions": [...]}（manifest.to_dict() 的轻量形式）
        if "sessions" in index:
            return list(index["sessions"])
        raise SplitError("invalid_index", "mapping index must have a 'sessions' list")
    try:
        return list(index)
    except TypeError as exc:
        raise SplitError("invalid_index", f"cannot iterate sessions from {type(index).__name__}") from exc


@dataclass(frozen=True)
class SplitManifest:
    schema_version: str
    module_version: str
    source_manifest_digest: str | None
    fold_count: int
    session_count: int
    subject_count: int
    folds: tuple[dict[str, Any], ...]
    subject_to_fold: Mapping[str, str]

    def __iter__(self):
        return iter(self.folds)

    def __len__(self) -> int:
        return len(self.folds)

    def __getitem__(self, key: int):
        return self.folds[key]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "module_version": self.module_version,
            "source_manifest_digest": self.source_manifest_digest,
            "fold_count": self.fold_count,
            "session_count": self.session_count,
            "subject_count": self.subject_count,
            "ordering": "folds sorted by held_out_subject; train/test rows sorted by sessions_csv_line",
            "subject_to_fold": dict(self.subject_to_fold),
            "folds": [dict(f) for f in self.folds],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)

    def fold_for_subject(self, subject: str) -> dict[str, Any]:
        for f in self.folds:
            if f["held_out_subject"] == subject:
                return dict(f)
        raise KeyError(subject)

    def fold_for_line(self, sessions_csv_line: int) -> str:
        """返回该 sessions.csv 行号所在的 held-out 折 id（每个人恰好一个）。"""

        for f in self.folds:
            if sessions_csv_line in f["test_rows"]:
                return f["fold_id"]
        raise KeyError(sessions_csv_line)

    def fold_for_session_id(self, session_id: str) -> str:
        for f in self.folds:
            if session_id in f["test_session_ids"]:
                return f["fold_id"]
        raise KeyError(session_id)


def _validate(folds: list[dict[str, Any]], all_lines: list[int], all_subjects: list[str]) -> None:
    if len(folds) < 2:
        raise SplitError("too_few_subjects", "LOSO needs at least two subjects")
    seen_test: list[int] = []
    seen_folds_by_subject: dict[str, str] = {}
    for f in folds:
        train_rows = f["train_rows"]
        test_rows = f["test_rows"]
        if len(set(train_rows)) != len(train_rows) or len(set(test_rows)) != len(test_rows):
            raise SplitError("duplicate_rows", f"fold {f['fold_id']} has duplicate row numbers")
        overlap = set(train_rows) & set(test_rows)
        if overlap:
            raise SplitError("train_test_overlap", f"fold {f['fold_id']} train/test rows overlap: {sorted(overlap)[:5]}")
        if set(train_rows) | set(test_rows) != set(all_lines):
            raise SplitError("fold_not_partition", f"fold {f['fold_id']} train∪test != all sessions")
        train_subjects = set(f["train_subjects"])
        test_subjects = set(f["test_subjects"])
        if train_subjects & test_subjects:
            raise SplitError("subject_leak", f"fold {f['fold_id']} train/test subject intersection: {sorted(train_subjects & test_subjects)}")
        if test_subjects != {f["held_out_subject"]}:
            raise SplitError("held_out_mismatch", f"fold {f['fold_id']} test_subjects must be held_out_subject only")
        if f["held_out_subject"] in train_subjects:
            raise SplitError("held_out_in_train", f"fold {f['fold_id']} held-out subject in train")
        if train_subjects | test_subjects != set(all_subjects):
            raise SplitError("subject_coverage", f"fold {f['fold_id']} does not cover all subjects")
        if f["held_out_subject"] in seen_folds_by_subject:
            raise SplitError("subject_tested_twice", f"subject {f['held_out_subject']} tested twice")
        seen_folds_by_subject[f["held_out_subject"]] = f["fold_id"]
        seen_test.extend(test_rows)
    if len(set(seen_test)) != len(seen_test) or set(seen_test) != set(all_lines):
        raise SplitError("test_not_once", "each sessions.csv row must be in exactly one test fold")


def loso_splits(index: Any) -> SplitManifest:
    """按人留一，返回带 sessions.csv 原行号的折清单。

    参数
    ----
    index
        DatasetManifest / list[SessionEntry] / 含 sessions 的 dict /
        D 根路径 / sessions.csv 路径。
        entry 至少要有 ``subject``, ``exercise``, ``session_id``,
        ``sessions_csv_line``。

    返回
    ----
    SplitManifest: 20 折（若有 20 位受试者）的 JSON 友好结构，含
    ``fold_id``、``held_out_subject``、``train_rows``、``test_rows``、
    ``train_sessions``、``test_sessions``、``train_subjects``、``test_subjects``。

    状态：纯函数、无全局状态、每次调用重新计算。错误：缺字段/重复行号 ->
    SplitError；不可重复的受试者划分 -> SplitError。
    """

    manifest_digest: str | None = None
    if isinstance(index, DatasetManifest):
        manifest_digest = index.manifest_digest
        raw_entries = list(index.sessions)
    else:
        raw_entries = _coerce_entries(index)

    entries: list[dict[str, Any]] = []
    seen_lines: set[int] = set()
    seen_ids: set[str] = set()
    for i, e in enumerate(raw_entries):
        subj = _get(e, "subject")
        ex = _get(e, "exercise")
        sid = _get(e, "session_id")
        line = _get(e, "sessions_csv_line")
        if subj is None or ex is None or sid is None or line is None:
            raise SplitError("missing_entry_field", f"entry {i} lacks subject/exercise/session_id/sessions_csv_line")
        line_i = int(line)
        if line_i in seen_lines:
            raise SplitError("duplicate_sessions_csv_line", f"duplicate sessions_csv_line {line_i}")
        seen_lines.add(line_i)
        if sid in seen_ids:
            raise SplitError("duplicate_session_id", f"duplicate session_id {sid}")
        seen_ids.add(sid)
        entries.append({"subject": str(subj), "exercise": str(ex), "session_id": str(sid), "sessions_csv_line": line_i})

    # 强制用 sessions.csv 原行号排序：即使调用方传入乱序，train/test 列表仍是原顺序。
    entries.sort(key=lambda x: x["sessions_csv_line"])
    all_lines = [e["sessions_csv_line"] for e in entries]
    subjects = sorted({e["subject"] for e in entries})
    all_subject_list = list(subjects)

    folds: list[dict[str, Any]] = []
    subject_to_fold: dict[str, str] = {}
    for fi, held in enumerate(subjects):
        fold_id = f"LOSO-{held}"
        test_entries = [e for e in entries if e["subject"] == held]
        train_entries = [e for e in entries if e["subject"] != held]
        if not test_entries or not train_entries:
            raise SplitError("empty_side", f"fold {fold_id} has empty train or test side")
        train_subjects = sorted({e["subject"] for e in train_entries})
        fold = {
            "fold_index": fi,
            "fold_id": fold_id,
            "held_out_subject": held,
            "train_subjects": train_subjects,
            "test_subjects": [held],
            "train_count": len(train_entries),
            "test_count": len(test_entries),
            "train_rows": [e["sessions_csv_line"] for e in train_entries],
            "test_rows": [e["sessions_csv_line"] for e in test_entries],
            "train_session_ids": [e["session_id"] for e in train_entries],
            "test_session_ids": [e["session_id"] for e in test_entries],
            "train_sessions": [
                {
                    "sessions_csv_line": e["sessions_csv_line"],
                    "session_id": e["session_id"],
                    "subject": e["subject"],
                    "exercise": e["exercise"],
                }
                for e in train_entries
            ],
            "test_sessions": [
                {
                    "sessions_csv_line": e["sessions_csv_line"],
                    "session_id": e["session_id"],
                    "subject": e["subject"],
                    "exercise": e["exercise"],
                }
                for e in test_entries
            ],
            "group_rule": "subject",
        }
        folds.append(fold)
        subject_to_fold[held] = fold_id

    _validate(folds, all_lines, all_subject_list)
    return SplitManifest(
        schema_version=SCHEMA_VERSION,
        module_version=MODULE_VERSION,
        source_manifest_digest=manifest_digest,
        fold_count=len(folds),
        session_count=len(entries),
        subject_count=len(subjects),
        folds=tuple(folds),
        subject_to_fold=subject_to_fold,
    )


def assert_variants_share_fold(splits: SplitManifest, variant_rows: Iterable[Any], *, session_key: str = "session_id") -> dict[str, Any]:
    """检查“同一场/同一人的各变体都在同一折”。

    variant_rows 是任意带 session_id（或 sessions_csv_line）字段的行；可以
    重复（例如每个 detector 每个 session 一行）。返回每个 session 的折 id
    与违规列表。只读、无状态。
    """

    per_session: dict[str, set[str]] = {}
    violations: list[dict[str, Any]] = []
    for i, row in enumerate(variant_rows):
        sid = _get(row, session_key) if isinstance(row, Mapping) else getattr(row, session_key, None)
        if sid is None and isinstance(row, Mapping):
            line = row.get("sessions_csv_line")
            if line is not None:
                try:
                    sid = next(f for f in splits.folds for t in f["test_sessions"] if t["sessions_csv_line"] == line)["session_id"]
                except StopIteration:
                    violations.append({"row": i, "reason": "unknown_sessions_csv_line", "line": line})
                    continue
        if sid is None:
            violations.append({"row": i, "reason": "missing_session_key"})
            continue
        try:
            fold = splits.fold_for_session_id(str(sid))
        except KeyError:
            violations.append({"row": i, "reason": "unknown_session_id", "session_id": sid})
            continue
        per_session.setdefault(str(sid), set()).add(fold)
        if len(per_session[str(sid)]) > 1:
            violations.append({"row": i, "reason": "session_in_multiple_folds", "session_id": sid, "folds": sorted(per_session[str(sid)])})
    return {"fold_by_session": {k: sorted(v)[0] for k, v in per_session.items()}, "violations": violations, "ok": not violations}


def write_splits(splits: SplitManifest, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(splits.to_json() + "\n", encoding="utf-8")
    return out


__all__ = [
    "SCHEMA_VERSION",
    "MODULE_VERSION",
    "SplitError",
    "SplitManifest",
    "assert_variants_share_fold",
    "loso_splits",
    "write_splits",
]
