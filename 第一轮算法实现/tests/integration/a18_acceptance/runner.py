"""A18 独立验收入口：按 scope 运行、逐项证据、按严重度排序的缺陷单。

公开 Python 入口（A01 尚未冻结 A18 函数名，以下为本轮假设，见交接单）::

    run_scope(scope, root=None, data_root=None, research_root=None) -> dict
    run_acceptance(root=None, scopes=None, ...) -> dict
    render_summary(result) -> str
    write_outputs(result, out_dir) -> list[Path]

scope 名严格采用 A01 §10 的六个冻结字符串：
``contracts`` / ``baseline`` / ``causal`` / ``integration`` / ``parity`` / ``support``。
状态逐项取 ``pass|fail|blocked|not_run|not_applicable`` 之一（中文展示另给
``status_zh``）。未交付能力一律 ``not_run`` 并给出缺失上游，不能当通过。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import contracts_acceptance, baseline_acceptance
from .common import (
    ACCEPTANCE_VERSION,
    CONTRACT_VERSION,
    RESULT_SCHEMA_VERSION,
    RULE_VERSION,
    SCOPE_ORDER,
    STATUS_VALUES,
    STATUS_ZH,
    AcceptanceInputError,
    check_counts,
    load_rules,
    resolve_roots,
)

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# 未交付 scope 的缺失上游（基于 2026-12-20 盘面：docs/modules 只有 A00–A03）
MISSING_UPSTREAM = {
    "causal": ["A08 多路径活动检测与因果状态机（push_samples/flush）", "A09 连做拆分与统一计次", "A16 个人参考与反馈仲裁"],
    "integration": [
        "A04 佩戴校准与柔性形变", "A05 肌电质量与接触伪迹", "A06 IMU 姿态与重力轨迹",
        "A07 分阶段肌电频谱", "A08 活动检测状态机", "A09 统一计次", "A10 五动作分类与备用",
        "A11 换向点与四阶段分相", "A12 启动时差与对齐", "A13 视觉运动学", "A14 速度损失与力矩",
        "A15 同侧协同与双侧配对", "A16 参考与反馈", "A17 App 独立适配",
    ],
    "parity": ["A17 模型导出与 App 独立适配（models/bundles/、deployment/tests/*.test.mjs）"],
    "support": ["A19 体重秤与平衡支撑分析（A19 入口未交付；须在无秤主线冻结后才接入）"],
}


def _validate_scope(scope: str, rules: dict[str, Any]) -> None:
    if scope not in SCOPE_ORDER:
        raise AcceptanceInputError(
            "unknown_scope", f"unknown scope {scope!r}; valid scopes: {', '.join(SCOPE_ORDER)}"
        )
    if scope not in rules.get("scopes", {}):
        raise AcceptanceInputError("scope_not_in_rules", f"scope {scope!r} not declared in acceptance rules")


def _not_run_outcome(scope: str, spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "not_run",
        "expected": spec.get("expected"),
        "actual": None,
        "detail": spec.get("detail") or spec.get("title", ""),
        "tolerance": spec.get("tolerance"),
        "evidence": [],
        "first_deviation": None,
        "reason": spec.get("not_run_reason")
        or "该能力所需上游尚未交付（本批只有 A00–A03）；按任务书不把未运行记为通过",
        "missing_upstream": spec.get("missing_upstream") or MISSING_UPSTREAM.get(scope, []),
    }


def _scope_status(statuses: list[str]) -> str:
    if "fail" in statuses:
        return "fail"
    if "blocked" in statuses:
        return "blocked"
    if "not_run" in statuses:
        return "not_run"
    if statuses and all(status == "not_applicable" for status in statuses):
        return "not_applicable"
    return "pass"


def _defect_from_check(scope: str, check: dict[str, Any], spec: dict[str, Any], root: Path) -> dict[str, Any]:
    return {
        "id": f"A18-B2R1-{scope}-{check['id']}",
        "severity": spec.get("severity", "medium"),
        "scope": scope,
        "check_id": check["id"],
        "title": check["title"],
        "input": spec.get("input_fixture") or (
            check.get("evidence", [{}])[0].get("path") if check.get("evidence") else None
        ),
        "command": f"cd {root} && PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance --scope {scope}",
        "expected": check.get("expected"),
        "actual": check.get("actual"),
        "first_deviation": check.get("first_deviation"),
        "impact": spec.get("impact", "该检查所属 scope 的验收结论受影响；下游见 requirement"),
        "owner": spec.get("owner", ""),
        "regression": spec.get("regression", "修复后重跑同一 scope，保留原证据，不覆盖历史"),
        "status": "open",
    }


def run_scope(
    scope: str,
    *,
    root: str | Path | None = None,
    data_root: str | Path | None = None,
    research_root: str | Path | None = None,
) -> dict[str, Any]:
    """运行一个 scope，返回逐项证据的 dict（不写盘）。"""

    roots = resolve_roots(root, data_root, research_root)
    root_path = roots["root"]
    rules = load_rules(root_path)
    _validate_scope(scope, rules)
    specs = rules["scopes"][scope].get("checks", [])

    if scope == "contracts":
        outcomes = contracts_acceptance.evaluate(root_path)
    elif scope == "baseline":
        outcomes = baseline_acceptance.evaluate(root_path, roots["data_root"], roots["research_root"])
    else:
        outcomes = {spec["id"]: _not_run_outcome(scope, spec) for spec in specs}

    spec_ids = [spec["id"] for spec in specs]
    missing = [sid for sid in spec_ids if sid not in outcomes]
    extra = [sid for sid in outcomes if sid not in set(spec_ids)]
    if missing or extra:
        raise AcceptanceInputError(
            "check_registry_mismatch",
            f"scope {scope}: rules/outcomes mismatch; missing={missing}, extra={extra}",
        )

    checks: list[dict[str, Any]] = []
    for spec in specs:
        outcome = outcomes[spec["id"]]
        status = outcome.get("status", "fail")
        if status not in STATUS_VALUES:
            raise AcceptanceInputError("bad_status", f"{scope}/{spec['id']}: invalid status {status!r}")
        check = {
            "id": spec["id"],
            "scope": scope,
            "title": spec.get("title", spec["id"]),
            "status": status,
            "status_zh": STATUS_ZH[status],
            "expected": outcome.get("expected"),
            "actual": outcome.get("actual"),
            "tolerance": outcome.get("tolerance") or spec.get("tolerance"),
            "requirement": spec.get("requirement", ""),
            "owner": spec.get("owner", ""),
            "detail": outcome.get("detail") or spec.get("title", ""),
            "evidence": outcome.get("evidence", []),
            "first_deviation": outcome.get("first_deviation"),
            "reason": outcome.get("reason"),
            "missing_upstream": outcome.get("missing_upstream"),
            "severity": spec.get("severity"),
        }
        checks.append(check)

    statuses = [check["status"] for check in checks]
    counters = check_counts(statuses)
    defects = [
        _defect_from_check(scope, check, spec, root_path)
        for check, spec in zip(checks, specs)
        if check["status"] == "fail"
    ]
    defects.sort(key=lambda item: (SEVERITY_ORDER.get(item["severity"], 9), item["check_id"]))
    return {
        "scope": scope,
        "title": rules["scopes"][scope].get("title", scope),
        "owner": rules["scopes"][scope].get("owner", ""),
        "status": _scope_status(statuses),
        "status_zh": STATUS_ZH[_scope_status(statuses)],
        "summary": {"total": len(checks), **counters},
        "checks": checks,
        "defects": defects,
        "missing_upstream": sorted({x for c in checks for x in (c.get("missing_upstream") or [])}),
    }


def run_acceptance(
    root: str | Path | None = None,
    scopes: Iterable[str] | None = None,
    *,
    data_root: str | Path | None = None,
    research_root: str | Path | None = None,
    include_timestamp: bool = True,
) -> dict[str, Any]:
    """按选定 scope 运行验收；默认全部六个 scope。

    ``scopes`` 是 scope 名序列，或 ``["all"]``/None 表示全部。返回
    ``a18.acceptance.result.v1`` dict：``scopes``、``scope_status``、``totals``、
    ``defects``、``exit_code``。无状态、无 reset；每次重新读盘，不改上游。
    """

    roots = resolve_roots(root, data_root, research_root)
    root_path = roots["root"]
    rules = load_rules(root_path)
    if scopes is None:
        selected = list(SCOPE_ORDER)
    else:
        raw = [str(s) for s in scopes]
        if "all" in raw:
            selected = list(SCOPE_ORDER)
        else:
            selected = []
            for scope in raw:
                _validate_scope(scope, rules)
                if scope not in selected:
                    selected.append(scope)
    if not selected:
        raise AcceptanceInputError("no_scope", "no scopes selected")

    scope_results = {
        scope: run_scope(
            scope,
            root=root_path,
            data_root=roots["data_root"],
            research_root=roots["research_root"],
        )
        for scope in selected
    }
    all_defects = [defect for result in scope_results.values() for defect in result["defects"]]
    all_defects.sort(key=lambda item: (SEVERITY_ORDER.get(item["severity"], 9), item["check_id"]))
    all_checks = [check for result in scope_results.values() for check in result["checks"]]
    totals = check_counts([check["status"] for check in all_checks])
    scope_status = {scope: result["status"] for scope, result in scope_results.items()}
    exit_code = 1 if any(status in ("fail", "blocked") for status in scope_status.values()) else 0
    result: dict[str, Any] = {
        "schema_version": RESULT_SCHEMA_VERSION,
        "acceptance_version": ACCEPTANCE_VERSION,
        "rule_version": RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "root": str(root_path),
        "data_root": str(roots["data_root"]),
        "research_root": str(roots["research_root"]),
        "available_scopes": list(SCOPE_ORDER),
        "selected_scopes": selected,
        "scope_status": scope_status,
        "scopes": scope_results,
        "combining": "各 scope 独立核验；本轮只对已交付的 contracts/baseline 给出通过，其余 not_run",
        "totals": {"checks": len(all_checks), **totals},
        "defects": all_defects,
        "defect_count": len(all_defects),
        "exit_code": exit_code,
        "exit_code_semantics": {
            "0": "所有已选 scope 无 fail/blocked（not_run 仍明确列出，不当作通过）",
            "1": "至少一个 scope 有 fail 或 blocked",
            "2": "用法错误或验收输入缺失",
        },
    }
    if include_timestamp:
        result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return result


# ---------------------------------------------------------------------------
# 文本摘要 / 落盘
# ---------------------------------------------------------------------------


def _short(value: Any, limit: int = 180) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True) if not isinstance(value, str) else value
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# A18 独立验收结果 · {result['acceptance_version']}")
    lines.append("")
    lines.append(f"- rule_version: `{result['rule_version']}` · contract: `{result['contract_version']}`")
    if result.get("generated_at_utc"):
        lines.append(f"- generated_at_utc: {result['generated_at_utc']}")
    lines.append(f"- root: `{result['root']}`")
    lines.append("")
    lines.append("## scope 结论")
    lines.append("")
    lines.append("| scope | 状态 | 检查数 | 通过 | 失败 | 阻塞 | 未运行 | 不适用 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for scope in result["selected_scopes"]:
        sr = result["scopes"][scope]
        c = sr["summary"]
        lines.append(
            f"| {scope} | {sr['status_zh']} (`{sr['status']}`) | {c['total']} | {c['pass']} | {c['fail']} | "
            f"{c['blocked']} | {c['not_run']} | {c['not_applicable']} |"
        )
    lines.append("")
    t = result["totals"]
    lines.append(
        f"总计 {t['checks']} 项检查：pass={t['pass']} fail={t['fail']} blocked={t['blocked']} "
        f"not_run={t['not_run']} not_applicable={t['not_applicable']}；exit_code={result['exit_code']}。"
    )
    lines.append("")
    for scope in result["selected_scopes"]:
        sr = result["scopes"][scope]
        lines.append(f"## {scope} · {sr['title']} · {sr['status_zh']}")
        lines.append("")
        lines.append("| 检查 | 状态 | 说明 | actual 摘要 |")
        lines.append("|---|---|---|---|")
        for check in sr["checks"]:
            actual = check.get("actual")
            summary = _short(actual) if actual is not None else (check.get("reason") or "")
            title = check["title"].replace("|", "/")
            lines.append(f"| {check['id']} | {check['status_zh']} | {title} | {summary.replace('|', '/')} |")
        lines.append("")
        if sr.get("missing_upstream"):
            lines.append("缺失上游：" + "；".join(sr["missing_upstream"]))
            lines.append("")
    if result["defects"]:
        lines.append("## 缺陷单（按严重度）")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(result["defects"], ensure_ascii=False, indent=2))
        lines.append("```")
    else:
        lines.append("## 缺陷单")
        lines.append("")
        lines.append("本批已执行的 contracts/baseline 未发现上游缺陷（defects=[]）。")
        lines.append("")
    return "\n".join(lines) + "\n"


def write_outputs(result: dict[str, Any], out_dir: str | Path) -> list[Path]:
    """把结果 JSON、摘要 MD、defects JSON 写到指定目录（通常 reports/acceptance/...）。"""

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "acceptance_result.json"
    md_path = out / "acceptance_summary.md"
    defects_path = out / "defects.json"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_summary(result), encoding="utf-8")
    defects_path.write_text(json.dumps(result["defects"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return [json_path, md_path, defects_path]


__all__ = ["run_scope", "run_acceptance", "render_summary", "write_outputs"]
