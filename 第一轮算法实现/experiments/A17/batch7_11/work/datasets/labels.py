"""A03 标签表（只供训练或打分访问，绝不进入推理视图）。

* ``逐次动作指标.csv`` -> ``load_rep_labels`` / ``reference_events``
* ``phases.csv``        -> ``load_phase_labels``
* ``artifacts.csv``     -> ``load_artifact_labels``

关键口径：
* 运动终点取 ``pause_start_ms``，**不是**含组间/底部间歇的 ``end_ms``；
* ``ecc_start_ms`` 只作换向（turn）评分；
* ``flag`` 是伪迹标签（57/3173），保留为 bool；
* 每条 reference 事件有稳定 ``reference_id`` 与 sessions.csv 行号，
  按 (sessions_csv_line, set, rep) 排序，保证可复现。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Mapping

from .manifest import (
    ARTIFACTS_REL,
    DatasetError,
    DatasetManifest,
    PHASES_REL,
    REPS_REL,
    build_manifest,
)

REP_REQUIRED_COLUMNS = (
    "exercise",
    "subject",
    "set",
    "rep",
    "start_ms",
    "ecc_start_ms",
    "pause_start_ms",
    "end_ms",
    "flag",
)
PHASE_REQUIRED_COLUMNS = ("exercise", "subject", "set", "rep", "phase", "start_ms", "end_ms")
ARTIFACT_REQUIRED_COLUMNS = ("exercise", "subject", "set", "rep", "type", "start_ms", "end_ms")


def _read_rows(path: Path) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    try:
        fh = path.open("r", encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        raise DatasetError("label_csv_missing", f"missing label table: {path}") from None
    with fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise DatasetError("label_csv_empty", f"label table has no header: {path}")
        fields = tuple(h.strip() for h in reader.fieldnames)
        rows = []
        for raw in reader:
            rows.append({k.strip(): ("" if v is None else v.strip()) for k, v in raw.items() if k is not None})
    return fields, rows


def _f(value: str, field: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise DatasetError("label_invalid_number", f"{field}: {value!r}") from exc


def _i(value: str, field: str) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError) as exc:
        raise DatasetError("label_invalid_integer", f"{field}: {value!r}") from exc


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "y", "t"}


def _session_lookup(manifest: DatasetManifest) -> dict[tuple[str, str], Any]:
    return {(e.subject, e.exercise): e for e in manifest.sessions}


def load_rep_labels(manifest: DatasetManifest) -> list[dict[str, Any]]:
    """读逐次动作指标（3173 行）并映射到匿名 session_id / sessions.csv 行号。

    返回按 label CSV 原行序排列的 dict 列表；每行含：reference_id、session_id、
    sessions_csv_line、subject、exercise、set、rep、start_ms、ecc_start_ms、
    pause_start_ms、raw_end_ms、flag、metrics（其余数值列）。
    ``raw_end_ms`` 仅原样留存，**不得**用作运动终点。
    """

    path = manifest.data_root / REPS_REL
    fields, rows = _read_rows(path)
    missing = [c for c in REP_REQUIRED_COLUMNS if c not in fields]
    if missing:
        raise DatasetError("reps_missing_columns", f"{path} missing columns: {missing}")
    lookup = _session_lookup(manifest)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, int, int]] = set()
    metric_fields = [c for c in fields if c not in REP_REQUIRED_COLUMNS and c not in {"exercise_zh"}]
    for i, r in enumerate(rows):
        key = (r["subject"], r["exercise"])
        if key not in lookup:
            raise DatasetError("label_session_not_found", f"rep label references unknown session {key}")
        e = lookup[key]
        try:
            set_i = _i(r["set"], "set")
            rep_i = _i(r["rep"], "rep")
        except DatasetError as exc:
            raise DatasetError(exc.code, f"rep label row {i + 2}: {exc}") from exc
        rid = (e.session_id, set_i, rep_i)
        if rid in seen:
            raise DatasetError("rep_label_duplicate", f"duplicate rep label {rid}")
        seen.add(rid)
        start = _f(r["start_ms"], "start_ms")
        ecc = _f(r["ecc_start_ms"], "ecc_start_ms")
        pause = _f(r["pause_start_ms"], "pause_start_ms")
        raw_end = _f(r["end_ms"], "end_ms")
        if not (start <= ecc <= pause <= raw_end):
            raise DatasetError(
                "rep_label_interval",
                f"row {i + 2} requires start<=ecc_start<=pause_start<=end; got {start},{ecc},{pause},{raw_end}",
            )
        metrics: dict[str, float] = {}
        for c in metric_fields:
            if r.get(c, "") != "":
                try:
                    metrics[c] = float(r[c])
                except ValueError:
                    pass
        out.append(
            {
                "label_row": i + 2,
                "reference_id": f"{e.session_id}:set{set_i}:rep{rep_i}",
                "session_id": e.session_id,
                "sessions_csv_line": e.sessions_csv_line,
                "subject": e.subject,
                "exercise": e.exercise,
                "set": set_i,
                "rep": rep_i,
                "start_ms": start,
                "ecc_start_ms": ecc,
                "pause_start_ms": pause,
                "raw_end_ms": raw_end,
                "flag": _as_bool(r["flag"]),
                "metrics": metrics,
            }
        )
    return out


def reference_events(manifest: DatasetManifest) -> list[dict[str, Any]]:
    """打分/训练用的参照事件：end_ms=pause_start_ms，turn_ms=ecc_start_ms。

    稳定排序 (sessions_csv_line, set, rep)；每条含 ``class_label``（真实动作，
    只在打分/训练侧使用）。
    """

    labels = sorted(load_rep_labels(manifest), key=lambda r: (r["sessions_csv_line"], r["set"], r["rep"]))
    events: list[dict[str, Any]] = []
    for r in labels:
        events.append(
            {
                "reference_id": r["reference_id"],
                "session_id": r["session_id"],
                "sessions_csv_line": r["sessions_csv_line"],
                "subject": r["subject"],
                "exercise": r["exercise"],
                "set": r["set"],
                "rep": r["rep"],
                "start_ms": r["start_ms"],
                "end_ms": r["pause_start_ms"],  # 终点口径：pause_start_ms
                "ecc_start_ms": r["ecc_start_ms"],
                "turn_ms": r["ecc_start_ms"],
                "raw_end_ms": r["raw_end_ms"],
                "class_label": r["exercise"],
                "artifact_flag": r["flag"],
            }
        )
    return events


def load_phase_labels(manifest: DatasetManifest) -> list[dict[str, Any]]:
    """读 phases.csv（向心/离心/底部间歇），保留原 phases.csv 行序。"""

    path = manifest.data_root / PHASES_REL
    fields, rows = _read_rows(path)
    missing = [c for c in PHASE_REQUIRED_COLUMNS if c not in fields]
    if missing:
        raise DatasetError("phases_missing_columns", f"{path} missing columns: {missing}")
    lookup = _session_lookup(manifest)
    out: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        key = (r["subject"], r["exercise"])
        if key not in lookup:
            raise DatasetError("phase_session_not_found", f"phase label references unknown session {key}")
        e = lookup[key]
        out.append(
            {
                "phase_row": i + 2,
                "session_id": e.session_id,
                "sessions_csv_line": e.sessions_csv_line,
                "subject": e.subject,
                "exercise": e.exercise,
                "set": _i(r["set"], "set"),
                "rep": _i(r["rep"], "rep"),
                "phase": r["phase"],
                "start_ms": _f(r["start_ms"], "start_ms"),
                "end_ms": _f(r["end_ms"], "end_ms"),
            }
        )
    return out


def load_artifact_labels(manifest: DatasetManifest) -> list[dict[str, Any]]:
    """读 artifacts.csv（肌电接触伪迹时段），保留原文件行序。"""

    path = manifest.data_root / ARTIFACTS_REL
    fields, rows = _read_rows(path)
    missing = [c for c in ARTIFACT_REQUIRED_COLUMNS if c not in fields]
    if missing:
        raise DatasetError("artifacts_missing_columns", f"{path} missing columns: {missing}")
    lookup = _session_lookup(manifest)
    out: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        key = (r["subject"], r["exercise"])
        if key not in lookup:
            raise DatasetError("artifact_session_not_found", f"artifact label references unknown session {key}")
        e = lookup[key]
        out.append(
            {
                "artifact_row": i + 2,
                "session_id": e.session_id,
                "sessions_csv_line": e.sessions_csv_line,
                "subject": e.subject,
                "exercise": e.exercise,
                "set": _i(r["set"], "set"),
                "rep": _i(r["rep"], "rep"),
                "type": r.get("type", ""),
                "start_ms": _f(r["start_ms"], "start_ms"),
                "end_ms": _f(r["end_ms"], "end_ms"),
            }
        )
    return out


def build_label_tables(manifest: DatasetManifest) -> dict[str, list[dict[str, Any]]]:
    """一次返回三张独立标签表（不改动推理输入）。"""

    return {
        "reps": load_rep_labels(manifest),
        "phases": load_phase_labels(manifest),
        "artifacts": load_artifact_labels(manifest),
    }


def label_summary(manifest: DatasetManifest) -> dict[str, Any]:
    reps = load_rep_labels(manifest)
    phases = load_phase_labels(manifest)
    artifacts = load_artifact_labels(manifest)
    per_ex = {}
    for r in reps:
        per_ex.setdefault(r["exercise"], 0)
        per_ex[r["exercise"]] += 1
    return {
        "rep_rows": len(reps),
        "phase_rows": len(phases),
        "artifact_rows": len(artifacts),
        "artifact_flagged_reps": sum(1 for r in reps if r["flag"]),
        "exercises": per_ex,
        "subjects": len({r["subject"] for r in reps}),
        "reference_end_rule": "end_ms = pause_start_ms (NOT raw end_ms)",
        "turn_rule": "turn_ms = ecc_start_ms (turn scoring only)",
    }


__all__ = [
    "ARTIFACT_REQUIRED_COLUMNS",
    "PHASE_REQUIRED_COLUMNS",
    "REP_REQUIRED_COLUMNS",
    "build_label_tables",
    "label_summary",
    "load_artifact_labels",
    "load_phase_labels",
    "load_rep_labels",
    "reference_events",
]
