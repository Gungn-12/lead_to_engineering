"""A03 数据集清单：按 sessions.csv 原行序读取，并与场次索引.csv 交叉核对。

本模块只做**资料层**工作：定位文件、校验路径、保留原始行号、给出稳定排序。
它不读取标签内容，不向推理器暴露身份/类别；推理侧请使用
``datasets.isolation`` 的去标签入口。

公共入口::

    iter_sessions(root)      -> Iterator[SessionEntry]   # 原 sessions.csv 顺序
    build_manifest(root)     -> DatasetManifest
    loso_splits(index)       -> SplitManifest           # 见 datasets.splits

单位：时间文件为每场独立 0–360 s 的会话时间，CSV 的 ``t_ms`` 单位为 ms；
manifest 不换算时间、不修改原始文件。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterator, Mapping, Sequence

from smartmuscle.acquisition import SessionSource, opaque_session_id

MODULE_VERSION = "A03-B2-R1"
MANIFEST_SCHEMA_VERSION = "a03.dataset_manifest.v1"
CONTRACT_VERSION = "1.0.0"

# 相对 D（05_训练数据与评估/五动作成品数据与评估）的固定位置。
SESSIONS_REL = Path("右大臂五动作训练记录/五动作_时序与标签/sessions.csv")
INDEX_REL = Path("场次索引.csv")
REPS_REL = Path("右大臂五动作训练记录/五动作_分析结果/逐次动作指标.csv")
PHASES_REL = Path("右大臂五动作训练记录/五动作_时序与标签/phases.csv")
ARTIFACTS_REL = Path("右大臂五动作训练记录/五动作_时序与标签/artifacts.csv")

SESSION_REQUIRED_COLUMNS = (
    "subject",
    "exercise",
    "exercise_zh",
    "duration_s",
    "sets",
    "emg_file",
    "imu_file",
    "flex_file",
)
INDEX_REQUIRED_COLUMNS = (
    "subject",
    "exercise",
    "raw_emg",
    "raw_imu",
    "raw_flex",
)
SESSION_COMMON_FIELDS = ("subject", "exercise", "exercise_zh", "duration_s", "sets")


class DatasetError(ValueError):
    """A03 数据集错误；``code`` 为稳定机器可读码。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonical_digest(obj: Any) -> str:
    """稳定 JSON 序列化后取 sha256（用于 manifest / 输入摘要）。"""

    return hashlib.sha256(_canonical_json(obj).encode("utf-8")).hexdigest()


def _looks_like_data_root(p: Path) -> bool:
    return (p / INDEX_REL).is_file() and (p / SESSIONS_REL).is_file()


def resolve_data_root(root: str | Path | None = None) -> Path:
    """把 root 解析成 D。

    接受：D 本身、E（第一轮算法实现）、lead_to_engineering 根目录、
    sessions.csv 路径，或 None（由环境变量 SMARTMUSCLE_DATA_ROOT / 当前
    checkout 位置推导）。只查本地磁盘，不联网。
    """

    if root is None:
        env = os.environ.get("SMARTMUSCLE_DATA_ROOT")
        if env:
            root = env
        else:
            root = Path(__file__).resolve().parents[1]

    p = Path(root).expanduser()
    if p.is_file():
        # 直接给 sessions.csv
        if p.name == "sessions.csv" and "五动作_时序与标签" in p.parts:
            candidate = p.parents[2]
            if _looks_like_data_root(candidate):
                return candidate.resolve()
        raise DatasetError("data_root_not_found", f"not a dataset sessions.csv: {p}")

    p = p.resolve()
    if _looks_like_data_root(p):
        return p

    candidates = (
        p / "05_训练数据与评估" / "五动作成品数据与评估",
        p.parent / "05_训练数据与评估" / "五动作成品数据与评估",
    )
    for cand in candidates:
        if _looks_like_data_root(cand):
            return cand.resolve()
    raise DatasetError(
        "data_root_not_found",
        f"cannot locate 场次索引.csv and sessions.csv below {p}; pass D explicitly",
    )


def layout_paths(root: str | Path | None = None) -> dict[str, Path]:
    """返回 D 下 A03 使用的只读资料路径（存在性由调用方按需检查）。"""

    d = resolve_data_root(root)
    return {
        "data_root": d,
        "sessions_csv": d / SESSIONS_REL,
        "index_csv": d / INDEX_REL,
        "reps_csv": d / REPS_REL,
        "phases_csv": d / PHASES_REL,
        "artifacts_csv": d / ARTIFACTS_REL,
    }


def _read_dict_rows(path: Path) -> tuple[tuple[str, ...], list[tuple[int, dict[str, str]]]]:
    """读 utf-8-sig CSV，保留 1 起的物理行号（表头为第 1 行）。

    数据文件已验证为每条记录一行；仍用 reader.line_num 记录记录末行号。
    """

    try:
        fh = path.open("r", encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        raise DatasetError("csv_missing", f"missing CSV: {path}") from None
    with fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise DatasetError("csv_empty", f"CSV has no header: {path}")
        fieldnames = tuple(h.strip() for h in reader.fieldnames)
        rows: list[tuple[int, dict[str, str]]] = []
        last_line = 1
        for raw in reader:
            clean = {k.strip(): ("" if v is None else v.strip()) for k, v in raw.items() if k is not None}
            # 以记录起始行号作为“原 sessions.csv 行号”。本数据为单行记录，
            # 记录起始行 = 上一记录结束行 + 1；表头占第 1 行。
            start_line = last_line + 1
            while start_line in (None,) or start_line < 1:  # pragma: no cover - defensive
                start_line += 1
            rows.append((start_line, clean))
            last_line = reader.line_num
    return fieldnames, rows


def _parse_float(text: str, *, field: str, line: int) -> float:
    try:
        v = float(text)
    except (TypeError, ValueError) as exc:
        raise DatasetError("invalid_number", f"line {line} field {field!r}: {text!r} is not numeric") from exc
    if v != v or v in (float("inf"), float("-inf")):
        raise DatasetError("invalid_number", f"line {line} field {field!r} is not finite")
    return v


def _parse_int(text: str, *, field: str, line: int) -> int:
    try:
        v = int(text)
    except (TypeError, ValueError) as exc:
        raise DatasetError("invalid_number", f"line {line} field {field!r}: {text!r} is not integer") from exc
    return v


@dataclass(frozen=True)
class SessionEntry:
    """一条 sessions.csv 记录（有标签的资料层视图，不得整体交给推理器）。

    * ``order``：0 起，在 sessions.csv 数据行中的位置；
    * ``sessions_csv_line``：1 起物理行号（表头第 1 行，第一条数据第 2 行）；
    * ``session_id``：A02 ``opaque_session_id(subject, exercise)`` 的匿名 token；
    * ``index_order``：在 场次索引.csv 中的 0 起行序（只用于资料核对）。
    """

    order: int
    sessions_csv_line: int
    session_id: str
    subject: str
    exercise: str
    exercise_zh: str
    duration_s: float
    sets: int
    emg_file: str
    imu_file: str
    flex_file: str
    raw_emg: str
    raw_imu: str
    raw_flex: str
    device_reencoded: str | None
    replay: str | None
    index_order: int
    index_meta: Mapping[str, Any]
    sessions_dir: Path
    data_root: Path

    @property
    def emg_path(self) -> Path:
        return (self.sessions_dir / self.emg_file).resolve()

    @property
    def imu_path(self) -> Path:
        return (self.sessions_dir / self.imu_file).resolve()

    @property
    def flex_path(self) -> Path:
        return (self.sessions_dir / self.flex_file).resolve()

    def session_source(self) -> SessionSource:
        """构造 A02 的 SessionSource（绝对路径，仅资料/加载层使用）。"""

        return SessionSource(
            subject=self.subject,
            exercise=self.exercise,
            raw_emg=self.emg_path,
            raw_imu=self.imu_path,
            raw_flex=self.flex_path,
            device_reencoded=(self.data_root / self.device_reencoded) if self.device_reencoded else None,
            replay=(self.data_root / self.replay) if self.replay else None,
            index_row=self.index_order,
            index_meta=dict(self.index_meta),
        )

    def to_dict(self) -> dict[str, Any]:
        """可 JSON 化的有标签 manifest 条目。"""

        return {
            "order": self.order,
            "sessions_csv_line": self.sessions_csv_line,
            "session_id": self.session_id,
            "subject": self.subject,
            "exercise": self.exercise,
            "exercise_zh": self.exercise_zh,
            "duration_s": self.duration_s,
            "sets": self.sets,
            "emg_file": self.emg_file,
            "imu_file": self.imu_file,
            "flex_file": self.flex_file,
            "raw_emg": self.raw_emg,
            "raw_imu": self.raw_imu,
            "raw_flex": self.raw_flex,
            "device_reencoded": self.device_reencoded,
            "replay": self.replay,
            "index_order": self.index_order,
        }


@dataclass(frozen=True)
class DatasetManifest:
    """会话清单（保留 sessions.csv 原顺序、原行号）。"""

    schema_version: str
    module_version: str
    contract_version: str
    data_root: Path
    sessions_csv: Path
    index_csv: Path
    sessions: tuple[SessionEntry, ...]
    source_sha256: Mapping[str, str]
    summary: Mapping[str, Any]
    manifest_digest: str

    def __iter__(self) -> Iterator[SessionEntry]:
        return iter(self.sessions)

    def __len__(self) -> int:
        return len(self.sessions)

    def __getitem__(self, key: int | str) -> SessionEntry:
        if isinstance(key, str):
            for e in self.sessions:
                if e.session_id == key:
                    return e
            raise KeyError(key)
        return self.sessions[key]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "module_version": self.module_version,
            "contract_version": self.contract_version,
            "data_root": str(self.data_root),
            "sessions_csv": str(self.sessions_csv),
            "index_csv": str(self.index_csv),
            "ordering": "sessions.csv original data-row order; sessions_csv_line is 1-based physical line (header=1)",
            "source_sha256": dict(self.source_sha256),
            "summary": dict(self.summary),
            "manifest_digest": self.manifest_digest,
            "sessions": [e.to_dict() for e in self.sessions],
        }

    def summary_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)


def build_manifest(root: str | Path | DatasetManifest | None = None, *, validate_paths: bool = True) -> DatasetManifest:
    """读 sessions.csv 建 manifest，同时与 场次索引.csv 按 subject+exercise 核对。

    * 不重新排序：``sessions`` 严格等于 sessions.csv 数据行顺序；
    * 不读逐次标签/阶段/伪迹文件（它们由 ``datasets.labels`` 单独读取）；
    * 缺列/重复键/两表不一致/路径不一致/缺文件 -> ``DatasetError``。
    """

    if isinstance(root, DatasetManifest):
        return root
    layout = layout_paths(root)
    d = layout["data_root"]
    sessions_csv = layout["sessions_csv"]
    index_csv = layout["index_csv"]

    s_fields, s_rows = _read_dict_rows(sessions_csv)
    missing_s = [c for c in SESSION_REQUIRED_COLUMNS if c not in s_fields]
    if missing_s:
        raise DatasetError("sessions_missing_columns", f"sessions.csv missing required columns: {missing_s}")
    i_fields, i_rows = _read_dict_rows(index_csv)
    missing_i = [c for c in INDEX_REQUIRED_COLUMNS if c not in i_fields]
    if missing_i:
        raise DatasetError("index_missing_columns", f"场次索引.csv missing required columns: {missing_i}")

    index_by_key: dict[tuple[str, str], tuple[int, int, dict[str, str]]] = {}
    for pos, (line, row) in enumerate(i_rows):
        key = (row["subject"], row["exercise"])
        if key in index_by_key:
            raise DatasetError("index_duplicate_key", f"duplicate 场次索引.csv key {key} at lines {index_by_key[key][0]},{line}")
        index_by_key[key] = (line, pos, row)

    sessions_dir = sessions_csv.parent
    seen: set[tuple[str, str]] = set()
    entries: list[SessionEntry] = []
    for order, (line, row) in enumerate(s_rows):
        key = (row["subject"], row["exercise"])
        if key in seen:
            raise DatasetError("sessions_duplicate_key", f"duplicate sessions.csv key {key} at line {line}")
        seen.add(key)
        if key not in index_by_key:
            raise DatasetError("index_key_missing", f"场次索引.csv lacks sessions.csv key {key} (line {line})")
        index_line, index_pos, irow = index_by_key[key]
        for field in SESSION_COMMON_FIELDS:
            if row[field] != irow.get(field, ""):
                raise DatasetError(
                    "index_field_mismatch",
                    f"key {key} field {field!r} differs: sessions.csv={row[field]!r}, 场次索引.csv={irow.get(field)!r}",
                )
        # 两表路径必须指向同一个（规范化后的）文件。
        pairs = (
            ("emg", sessions_dir / row["emg_file"], d / irow["raw_emg"]),
            ("imu", sessions_dir / row["imu_file"], d / irow["raw_imu"]),
            ("flex", sessions_dir / row["flex_file"], d / irow["raw_flex"]),
        )
        for ch, p1, p2 in pairs:
            if os.path.normpath(str(p1.resolve())) != os.path.normpath(str(p2.resolve())):
                raise DatasetError(
                    "index_path_mismatch",
                    f"key {key} {ch} path differs: sessions.csv={p1} vs 场次索引.csv={p2}",
                )
            if validate_paths and not p1.is_file():
                raise DatasetError("input_file_missing", f"key {key} {ch} missing: {p1}")
        entries.append(
            SessionEntry(
                order=order,
                sessions_csv_line=line,
                session_id=opaque_session_id(row["subject"], row["exercise"]),
                subject=row["subject"],
                exercise=row["exercise"],
                exercise_zh=row["exercise_zh"],
                duration_s=_parse_float(row["duration_s"], field="duration_s", line=line),
                sets=_parse_int(row["sets"], field="sets", line=line),
                emg_file=row["emg_file"],
                imu_file=row["imu_file"],
                flex_file=row["flex_file"],
                raw_emg=irow["raw_emg"],
                raw_imu=irow["raw_imu"],
                raw_flex=irow["raw_flex"],
                device_reencoded=irow.get("device_reencoded") or None,
                replay=irow.get("replay") or None,
                index_order=index_pos,
                index_meta=MappingProxyType(dict(irow)),
                sessions_dir=sessions_dir,
                data_root=d,
            )
        )

    extra = set(index_by_key) - seen
    if extra:
        raise DatasetError("sessions_key_missing", f"sessions.csv lacks 场次索引.csv keys: {sorted(extra)}")

    exercise_counts: dict[str, int] = {}
    subject_counts: dict[str, int] = {}
    for e in entries:
        exercise_counts[e.exercise] = exercise_counts.get(e.exercise, 0) + 1
        subject_counts[e.subject] = subject_counts.get(e.subject, 0) + 1
    summary = {
        "session_count": len(entries),
        "subject_count": len(subject_counts),
        "subject_ids": sorted(subject_counts),
        "exercise_counts": dict(sorted(exercise_counts.items())),
        "exercise_order_of_first_appearance": list(dict.fromkeys(e.exercise for e in entries)),
        "total_duration_s": sum(e.duration_s for e in entries),
        "total_sets": sum(e.sets for e in entries),
        "sessions_csv_first_line": entries[0].sessions_csv_line if entries else None,
        "sessions_csv_last_line": entries[-1].sessions_csv_line if entries else None,
        "row_order_matches_sessions_csv": True,
        "input_sizes_bytes": {
            "emg": sum(e.emg_path.stat().st_size for e in entries),
            "imu": sum(e.imu_path.stat().st_size for e in entries),
            "flex": sum(e.flex_path.stat().st_size for e in entries),
        }
        if entries
        else {"emg": 0, "imu": 0, "flex": 0},
    }
    source_sha256 = {
        "sessions.csv": _sha256_file(sessions_csv),
        "场次索引.csv": _sha256_file(index_csv),
    }
    digest_payload = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "module_version": MODULE_VERSION,
        "source_sha256": source_sha256,
        "sessions": [e.to_dict() for e in entries],
    }
    return DatasetManifest(
        schema_version=MANIFEST_SCHEMA_VERSION,
        module_version=MODULE_VERSION,
        contract_version=CONTRACT_VERSION,
        data_root=d,
        sessions_csv=sessions_csv,
        index_csv=index_csv,
        sessions=tuple(entries),
        source_sha256=MappingProxyType(source_sha256),
        summary=MappingProxyType(summary),
        manifest_digest=canonical_digest(digest_payload),
    )


def iter_sessions(root: str | Path | DatasetManifest | None = None) -> Iterator[SessionEntry]:
    """按 sessions.csv 原数据行序迭代 100 场（或任何同构数据根）。

    最小调用::

        from datasets import iter_sessions
        entries = list(iter_sessions(D))
        assert entries[0].sessions_csv_line == 2
        assert entries[0].session_id == "sess-..."

    每次调用都重新读取本地 CSV；没有全局可变状态。缺文件/不一致会抛
    ``DatasetError``（不返回半份清单）。
    """

    manifest = build_manifest(root)
    yield from manifest.sessions


def manifest_from_entries(entries: Sequence[SessionEntry], *, data_root: Path | None = None) -> list[dict[str, Any]]:
    """小工具：给测试/下游的轻量 JSON 视图。"""

    return [e.to_dict() for e in entries]


def write_manifest(manifest: DatasetManifest, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(manifest.summary_json() + "\n", encoding="utf-8")
    return out


__all__ = [
    "ARTIFACTS_REL",
    "CONTRACT_VERSION",
    "DatasetError",
    "DatasetManifest",
    "INDEX_REL",
    "MANIFEST_SCHEMA_VERSION",
    "MODULE_VERSION",
    "PHASES_REL",
    "REPS_REL",
    "SESSIONS_REL",
    "SessionEntry",
    "build_manifest",
    "canonical_digest",
    "iter_sessions",
    "layout_paths",
    "manifest_from_entries",
    "resolve_data_root",
    "write_manifest",
]
