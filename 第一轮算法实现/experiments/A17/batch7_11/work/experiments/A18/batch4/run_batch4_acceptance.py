#!/usr/bin/env python3
"""运行 A18 第 4 批独立验收并写 reports/acceptance/A18_batch4_round1。

从 E 执行::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch4/run_batch4_acceptance.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance.batch4 import (  # noqa: E402
    BATCH4_VERSION,
    CHECKLIST_ORDER,
    H_ORDER,
    run_batch4_acceptance,
)

OUT_DIR = ROOT / "reports/acceptance/A18_batch4_round1"
EVIDENCE_DIR = ROOT / "experiments/A18/batch4"
STATUS_ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def _short(value: Any, limit: int = 220) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# A18 第 4 批独立验收结果 · {result['acceptance_version']}")
    lines.append("")
    lines.append(f"- rule_version: `{result['rule_version']}` · contract: `{result['contract_version']}`")
    lines.append("- upstream: A09 `A09-B4-R1` · A10 `A10-B4-R1` · A11 `A11-B4-R1` · A05 `A05-B4-R1` · A00 `A00-B4-I1`")
    lines.append(f"- root: `{result['root']}`")
    lines.append(f"- generated_at_utc: {result.get('generated_at_utc', '')}")
    lines.append("")
    s = result["summary"]
    lines.append(
        f"**清单编号 {s['total']} 项：{s['pass']} 通过 / {s['fail']} 失败 / {s['blocked']} 阻塞 / "
        f"{s['not_run']} 未运行 / {s['not_applicable']} 不适用。**"
    )
    hs = result["historical_summary"]
    lines.append(
        f"**H01–H07：{hs['total']} 项，{hs['pass']} 通过 / {hs['fail']} 失败 / {hs['blocked']} 阻塞。**"
    )
    lines.append("")
    lines.append("## 按清单编号")
    lines.append("")
    lines.append("| 编号 | 状态 | 结论 | 子项 | 证据 |")
    lines.append("|---|---|---|---|---|")
    for item_id in CHECKLIST_ORDER:
        item = result["by_id"][item_id]
        npass = sum(1 for x in item["subchecks"] if x["status"] == "pass")
        lines.append(
            f"| {item_id} | {STATUS_ZH[item['status']]} `{item['status']}` | {item['title']} | "
            f"{npass}/{len(item['subchecks'])} | {len(item['evidence'])} paths in results_by_id.json |"
        )
    lines.append("")
    lines.append("## H01–H07 历史结果")
    lines.append("")
    lines.append("| 编号 | 状态 | 证据等级 | 关键实测 |")
    lines.append("|---|---|---|---|")
    for hid in H_ORDER:
        item = result["historical"][hid]
        actual = item["subchecks"][0]["actual"] if item.get("subchecks") else None
        lines.append(
            f"| {hid} | {STATUS_ZH[item['status']]} | {item.get('evidence_level', '')} | "
            f"{_short(actual, 300)} |"
        )
    lines.append("")
    lines.append("## 单场原始数据贯通（独立选场 SIM06:curl）")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(result["single_session_chain"]["actual"], ensure_ascii=False, indent=1)[:5000])
    lines.append("```")
    lines.append("")
    lines.append(f"单场链 all_match = **{result['single_session_chain']['ok']}**。"
                 " 证据等级 = saved A08 预测 + 原始波形已交 LOSO 模型；不是在线因果/端侧/独立实测。")
    lines.append("")
    lines.append("## A05-B4 自动段回测（与 H06/H07 给定段分开）")
    lines.append("")
    auto = result["a05_auto_backtest"]
    lines.append(
        f"status={auto['status']}；n_auto={auto['actual']['n_auto']}，match_status={auto['actual']['match_status']}；"
        f"primary AP 6D/9D = {auto['actual']['primary']['average_precision']['6']} / "
        f"{auto['actual']['primary']['average_precision']['9']}；"
        f"given_segment_ap_reused={auto['actual']['given_segment_ap_reused']}；"
        f"reference_without_any_auto={auto['actual']['reference_without_any_auto_prediction']}。"
    )
    lines.append("")
    lines.append("## 模型清单")
    lines.append("")
    lines.append(
        f"A10 {result['model_manifest_audit']['A10']['actual']}；"
        f"A05 auto {result['model_manifest_audit']['A05_auto']['actual']}。"
    )
    lines.append("")
    lines.append("## 阻塞项 / 限制")
    lines.append("")
    if result["blockers"]:
        lines.append("| 编号 | 子项 | 状态 | 原因 | 缺口上游 |")
        lines.append("|---|---|---|---|---|")
        for b in result["blockers"]:
            lines.append(
                f"| {b['checklist_id']} | {b['subcheck']} | {STATUS_ZH.get(b['status'], b['status'])} | "
                f"{b['reason']} | {'; '.join(b.get('missing_upstream') or [])} |"
            )
    for lim in result["unresolved_limitations"]:
        lines.append(f"- **{lim['id']}**：{lim['reason']}（{lim['owner']}）")
    lines.append("")
    lines.append("## 最小失败样例 / 缺陷")
    lines.append("")
    for defect in result.get("defects", []):
        lines.append(f"- **{defect['defect_id']}** ({defect['severity']}, owner {defect['owner']}): {defect['title']}")
        lines.append(f"  - expected: {_short(defect['expected'], 300)}")
        lines.append(f"  - actual: {_short(defect['actual'], 500)}")
        lines.append(f"  - first deviation: {_short(defect['first_deviation'], 300)}")
        lines.append(f"  - impact: {_short(defect['impact'], 300)}")
    lines.append("")
    for closure in result.get("closed_defects", []):
        lines.append(f"- **{closure['defect_id']} 已关闭** (closed in {closure.get('closed_in')}, owner {closure.get('owner')}): {closure.get('title')}")
        lines.append(f"  - 复测: {_short(closure.get('actual'), 500)}")
        lines.append(f"  - 原失败记录保留: {_short(closure.get('original_failure'), 300)}")
    lines.append("完整对象在 `minimal_failure_examples.json` 与 `batch4_result.json` 的 `closed_defects`。")
    lines.append("")
    lines.append("## 证据与重跑")
    lines.append("")
    lines.append("- 逐项 expected/actual/tolerance/first_deviation/证据 sha：`results_by_id.json`；完整：`batch4_result.json`。")
    lines.append("- H01–H07：`historical_h01_h07.json`；A05 自动回测：`a05_auto_backtest.json`；单场链：`single_session_chain.json`。")
    lines.append("- 重跑命令：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch4/run_batch4_acceptance.py`")
    ts = result.get("tests_rerun", {})
    if ts:
        lines.append(
            "- 上游重跑：A09 " + str((ts.get("A09") or {}).get("tests", "?")) +
            " / A10 " + str((ts.get("A10") or {}).get("tests", "?")) +
            " / A11 " + str((ts.get("A11") or {}).get("tests", "?")) +
            " / A05 " + str((ts.get("A05") or {}).get("tests", "?")) +
            " / 全库 " + str((ts.get("all") or {}).get("tests", "?")) +
            " passed；A18 第4批新增 " + str((ts.get("A18_batch4") or {}).get("tests", "?")) + " passed。"
        )
    return "\n".join(lines) + "\n"


def _evidence_index(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "a18.acceptance.batch4.evidence_index.v1",
        "by_id": {
            item_id: {"evidence": result["by_id"][item_id]["evidence"],
                      "subchecks": [s["name"] for s in result["by_id"][item_id]["subchecks"]]}
            for item_id in CHECKLIST_ORDER
        },
        "historical": {hid: result["historical"][hid]["evidence"] for hid in H_ORDER},
        "important_paths": {
            "expected_fixture": "tests/fixtures/acceptance/batch4/expected.v1.json",
            "a00_integration": "docs/integration/batch4_integration.md",
            "a00_audit": "experiments/A00/batch4_integration/",
            "a09": "experiments/A09/",
            "a10": "experiments/A10/",
            "a11": "experiments/A11/",
            "a05_batch4": "experiments/A05/batch4/",
            "models_a10": "models/A10/",
            "models_a05_auto": "models/A05/auto_segment/1.0.0/",
            "tests_logs": "experiments/A18/batch4/",
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    result = run_batch4_acceptance()
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    test_summary_path = EVIDENCE_DIR / "test_summary.json"
    if test_summary_path.is_file():
        result["tests_rerun"] = json.loads(test_summary_path.read_text(encoding="utf-8"))
    result["commands"] = [
        "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch4/run_batch4_acceptance.py",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A09/ --junitxml=experiments/A18/batch4/pytest_A09.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A10/ --junitxml=experiments/A18/batch4/pytest_A10.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A11/ --junitxml=experiments/A18/batch4/pytest_A11.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A05/ --junitxml=experiments/A18/batch4/pytest_A05.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --junitxml=experiments/A18/batch4/pytest_all.xml",
    ]
    (OUT_DIR / "batch4_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "results_by_id.json").write_text(
        json.dumps({"schema_version": "a18.acceptance.batch4.by_id.v1",
                    "acceptance_version": BATCH4_VERSION,
                    "summary": result["summary"], "by_id": result["by_id"]},
                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "historical_h01_h07.json").write_text(
        json.dumps(result["historical"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "a05_auto_backtest.json").write_text(
        json.dumps(result["a05_auto_backtest"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "single_session_chain.json").write_text(
        json.dumps(result["single_session_chain"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "blockers.json").write_text(
        json.dumps({"blockers": result["blockers"], "unresolved_limitations": result["unresolved_limitations"]},
                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "minimal_failure_examples.json").write_text(
        json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "evidence_index.json").write_text(
        json.dumps(_evidence_index(result), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "summary.md").write_text(render_summary(result), encoding="utf-8")
    print(f"A18 batch4 {BATCH4_VERSION}: summary={result['summary']} historical={result['historical_summary']}")
    print(f"chain ok={result['single_session_chain']['ok']} defects={len(result['defects'])}")
    print(f"wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
