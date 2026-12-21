"""A18 验收公共工具：路径定位、只读 CSV/JSON、sha256、规则与 golden 加载。"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

ACCEPTANCE_VERSION = "A18-B2-R1"
RULE_VERSION = "A18-RULES-B2-R1"
CONTRACT_VERSION = "1.0.0"
RESULT_SCHEMA_VERSION = "a18.acceptance.result.v1"
RULE_SCHEMA_VERSION = "a18.acceptance.rules.v1"
GOLDEN_SCHEMA_VERSION = "a18.acceptance.golden.v1"

SCOPE_ORDER = ("contracts", "baseline", "causal", "integration", "parity", "support")
STATUS_VALUES = ("pass", "fail", "blocked", "not_run", "not_applicable")
STATUS_ZH = {
    "pass": "通过",
    "fail": "失败",
    "blocked": "阻塞",
    "not_run": "未运行",
    "not_applicable": "不适用",
}

RULES_RELATIVE = Path("configs/A18/acceptance_rules.v1.json")
GOLDEN_DIR_RELATIVE = Path("tests/fixtures/acceptance/expected")
GREY_DIR_RELATIVE = Path("reports/acceptance")


class AcceptanceInputError(RuntimeError):
    """验收所需输入缺失或不合法（不是被测模块的缺陷）。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def default_root() -> Path:
    """E = 本文件 (E/tests/integration/a18_acceptance/common.py) 的上三级。"""

    return Path(__file__).resolve().parents[3]


def resolve_roots(
    root: str | Path | None = None,
    data_root: str | Path | None = None,
    research_root: str | Path | None = None,
) -> dict[str, Path]:
    root_path = Path(root).resolve() if root is not None else default_root()
    parent = root_path.parent
    data_path = (
        Path(data_root).resolve()
        if data_root is not None
        else parent / "05_训练数据与评估" / "五动作成品数据与评估"
    )
    research_path = Path(research_root).resolve() if research_root is not None else parent / "06_算法研究与复算"
    return {"root": root_path, "data_root": data_path, "research_root": research_path}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def display_path(path: Path, root: Path) -> str:
    """E 内用 E 相对路径；E 外（只读资料）用 E 上级相对路径；否则绝对路径。"""

    resolved = Path(path).resolve()
    for base in (Path(root).resolve(), Path(root).resolve().parent):
        try:
            return str(resolved.relative_to(base))
        except ValueError:
            continue
    return str(resolved)


def evidence(path: Path, root: Path) -> dict[str, Any]:
    return {"path": display_path(path, root), "sha256": sha256_file(path)}


def load_json(path: Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_json_strict(path: Path) -> Any:
    """拒绝 JSON 标准之外的 NaN/Infinity token。"""

    def _reject(token: str) -> None:
        raise ValueError(f"non-finite JSON token: {token}")

    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle, parse_constant=_reject)


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """以 utf-8-sig 读取 CSV，保留原始行序；重复列名报错。"""

    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise AcceptanceInputError("empty_csv", f"CSV has no header: {path}") from exc
        if len(set(header)) != len(header):
            raise AcceptanceInputError("duplicate_csv_header", f"CSV has duplicate columns: {path}")
        rows: list[dict[str, str]] = []
        for values in reader:
            if not values:
                continue
            if len(values) != len(header):
                raise AcceptanceInputError(
                    "csv_row_width", f"CSV row width {len(values)} != header width {len(header)} in {path}"
                )
            rows.append(dict(zip(header, values)))
    return header, rows


def load_rules(root: Path) -> dict[str, Any]:
    path = Path(root) / RULES_RELATIVE
    if not path.is_file():
        raise AcceptanceInputError("rules_missing", f"acceptance rule file missing: {path}")
    return load_json(path)


def golden_path(root: Path, name: str) -> Path:
    return Path(root) / GOLDEN_DIR_RELATIVE / name


def load_golden(root: Path, name: str) -> dict[str, Any]:
    path = golden_path(root, name)
    if not path.is_file():
        raise AcceptanceInputError("golden_missing", f"acceptance golden fixture missing: {path}")
    return load_json(path)


def false_bool(value: Any) -> bool:
    """CSV 布尔：'True'/'true'/'1' 为 True，其余 False（只用于读取保存列）。"""

    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1"}


def check_counts(statuses: list[str]) -> dict[str, int]:
    return {key: statuses.count(key) for key in STATUS_VALUES}


__all__ = [
    "ACCEPTANCE_VERSION",
    "CONTRACT_VERSION",
    "STATUS_VALUES",
    "STATUS_ZH",
    "RESULT_SCHEMA_VERSION",
    "RULE_VERSION",
    "RULE_SCHEMA_VERSION",
    "SCOPE_ORDER",
    "AcceptanceInputError",
    "check_counts",
    "default_root",
    "display_path",
    "evidence",
    "false_bool",
    "golden_path",
    "load_golden",
    "load_json",
    "load_json_strict",
    "load_rules",
    "read_csv",
    "resolve_roots",
    "sha256_file",
]
