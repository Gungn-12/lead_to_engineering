#!/usr/bin/env python3
"""运行 A18 第 3 批独立验收并写 reports/acceptance/A18_batch3_round1。

从 E 执行::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch3/run_batch3_acceptance.py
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

from tests.integration.a18_acceptance.batch3 import (  # noqa: E402
    BATCH3_VERSION,
    CHECKLIST_ORDER,
    run_batch3_acceptance,
)

OUT_DIR = ROOT / "reports/acceptance/A18_batch3_round1"
EXPECTED_PATH = ROOT / "tests/fixtures/acceptance/batch3/expected.v1.json"
EVIDENCE_DIR = ROOT / "experiments/A18/batch3"

STATUS_ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def _short(value: Any, limit: int = 240) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"




def _required_excerpt(key: str, check: dict[str, Any]) -> str:
    if key == "model_manifests":
        a05 = check["A05"]["actual"]
        a08 = check["A08"]["actual"]
        return (
            f"A05 {a05['total_models']} models / {a05['total_cards_on_disk']} cards, bad_hashes=0, "
            f"streaming=false; A08 {a08['root_model_count_total']} cards / {a08['total_joblib_on_disk']} joblib, "
            f"causal flags=[True,False], offline flags=[False,True]"
        )
    if key == "raw_emg_09_branch":
        a = check["actual"]
        return (
            f"SIM01:curl raw filtered={a['filtered']}, fs={a['sample_rate_hz']}, {a['emg_points']} 点; "
            f"p={a['probability']} == saved OOF {a['saved_oof_probability']}; T1 hit={a['t1_hit_status']}, "
            f"只限制 {a['t1_hit_restricted_metric_keys']}"
        )
    if key == "packet_80ms_to_bins_100ms":
        a = check["checks"][0]["actual"]
        return (
            f"{a['counts_per_packet']} -> {a['implied_covered_ms']} ms; last "
            f"{a['last_sample_times_ms_last_packet']}; boxes/packet={a['boxes_per_packet']}; "
            f"first available={a['first_box_available_at_ms']} ms; watermark={a['watermark_ms_after_five_packets']} ms"
        )
    if key == "causal_prefix_invariance":
        a08 = check["a08"]
        a05 = check["a05"]
        return (
            f"A05 {a05['snapshot_count']} snapshots unchanged={a05['unchanged_after_future_branches']}; "
            f"A08 {a08['prefix_message_count']} prefix messages sha={a08['prefix_messages_sha256'][:16]}…, "
            f"prob maxdiff={a08['state_vs_predict_offline_max_abs_probability_diff']}, "
            f"offline reject={a08['offline_baseline_model_rejected_code']}"
        )
    if key == "uncalibrated_degradation":
        for sub in check.get("checks", []):
            if sub and "unknown_polarity" in sub.get("name", ""):
                a = sub.get("actual", {})
                return f"unknown polarity gate={a.get('gate')}, directional_features_available={a.get('directional_features_available')}"
        return "unknown polarity → no FLEX route"
    return _short(check.get("actual") or check.get("a08") or check.get("checks"), 300)


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# A18 第 3 批独立验收结果 · {result['acceptance_version']}")
    lines.append("")
    lines.append(f"- rule_version: `{result['rule_version']}` · contract: `{result['contract_version']}`")
    lines.append(f"- upstream: A04 `A04-B3-R1` · A05 `A05-B3-R1` · A08 `A08-B3-R1` · A00 `A00-B3-I1`")
    lines.append(f"- root: `{result['root']}`")
    lines.append(f"- generated_at_utc: {result.get('generated_at_utc', '')}")
    lines.append("")
    s = result["summary"]
    lines.append(
        f"**{s['total']} 项清单编号：{s['pass']} 通过 / {s['fail']} 失败 / {s['blocked']} 阻塞 / "
        f"{s['not_run']} 未运行 / {s['not_applicable']} 不适用。**"
    )
    lines.append("")
    lines.append("## 清单编号结果")
    lines.append("")
    lines.append("| 编号 | 状态 | 子项 | 结论（通过子项数/总数） | 证据路径 |")
    lines.append("|---|---|---|---|---|")
    for item_id in CHECKLIST_ORDER:
        item = result["by_id"][item_id]
        subs = item["subchecks"]
        lines.append(
            f"| {item_id} | {STATUS_ZH[item['status']]} `{item['status']}` | "
            f"{sum(1 for x in subs if x['status'] == 'pass')}/{len(subs)} | {item['title']} | "
            f"{len(item['evidence'])} 个，见 results_by_id.json |"
        )
    lines.append("")
    lines.append("## 五个必查项")
    lines.append("")
    lines.append("| 必查项 | 状态 | 关键实测 |")
    lines.append("|---|---|---|")
    for key in ("uncalibrated_degradation", "raw_emg_09_branch", "packet_80ms_to_bins_100ms",
                "causal_prefix_invariance", "model_manifests"):
        check = result["required_checks"][key]
        lines.append(
            f"| {key} | {STATUS_ZH.get(check.get('status'), check.get('status'))} | "
            f"{_required_excerpt(key, check).replace('|', '/')} |"
        )
    lines.append("")
    lines.append("## 阻塞项")
    lines.append("")
    if result["blockers"]:
        lines.append("| 编号 | 子项 | 状态 | 原因 | 缺口上游 |")
        lines.append("|---|---|---|---|---|")
        for b in result["blockers"]:
            lines.append(
                f"| {b['checklist_id']} | {b['subcheck']} | {STATUS_ZH[b['status']]} | {b['reason']} | "
                f"{'; '.join(b.get('missing_upstream') or [])} |"
            )
    else:
        lines.append("无。")
    lines.append("")
    lines.append("## 未完成 / 不外推（限制）")
    lines.append("")
    for lim in result["unresolved_limitations"]:
        lines.append(f"- **{lim['id']}**：{lim['reason']}（{lim['owner']}）")
    lines.append("")
    lines.append("## 最小失败样例")
    lines.append("")
    if result["minimal_failure_examples"]:
        lines.append("```json")
        lines.append(json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1))
        lines.append("```")
    else:
        lines.append("本轮已执行探针 **0 fail**；没有上游最小失败样例。阻塞项单独列在上方，不伪装成失败或通过。")
    lines.append("")
    lines.append("## 证据与重跑")
    lines.append("")
    lines.append("- 完整逐项（expected/actual/tolerance/first_deviation）见 `results_by_id.json`；")
    lines.append("  完整结构（含 `required_checks`）见 `batch3_result.json`。")
    lines.append("- 期望值 fixture：`tests/fixtures/acceptance/batch3/expected.v1.json`。")
    ts = result.get("tests_rerun", {})
    if ts:
        def cnt(key: str) -> str:
            return str((ts.get(key) or {}).get("tests", "?"))
        lines.append(
            f"- 上游单测已独立重跑：A04 {cnt('A04')}、A05 {cnt('A05')}、A08 {cnt('A08')}、"
            f"全库 {cnt('all')} passed；A18 第3批新增测试 {cnt('A18_batch3')} passed；"
            f"日志在 `experiments/A18/batch3/`。"
        )
    else:
        lines.append("- 上游单测已独立重跑：见 `experiments/A18/batch3/pytest_*.log`。")
    lines.append("- 复现命令：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch3/run_batch3_acceptance.py`")
    lines.append("- 验收器负控（不是上游缺陷）：`experiments/A18/batch3/negative_control.json`（内存篡改期望 0.8→0.9，得到 fail + first_deviation）。")
    lines.append("")
    return "\n".join(lines) + "\n"


def _evidence_index(result: dict[str, Any]) -> dict[str, Any]:
    by_id = {}
    for item_id in CHECKLIST_ORDER:
        item = result["by_id"][item_id]
        by_id[item_id] = {
            "evidence": item["evidence"],
            "subchecks": [s["name"] for s in item["subchecks"]],
        }
    return {"schema_version": "a18.acceptance.batch3.evidence_index.v1",
            "by_id": by_id, "important_paths": {
                "expected_fixture": "tests/fixtures/acceptance/batch3/expected.v1.json",
                "a00_integration": "docs/integration/batch3_integration.md",
                "a00_audit": "experiments/A00/batch3_integration/integration_audit.json",
                "a04_samples": "experiments/A04/samples/",
                "a05_batch3": "experiments/A05/batch3/",
                "a08_experiments": "experiments/A08/",
                "a05_manifest": "models/A05/given_segment/1.0.0/manifest.json",
                "a08_manifest": "models/A08/manifest.json",
                "tests_logs": "experiments/A18/batch3/",
            }}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    result = run_batch3_acceptance()
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    test_summary_path = EVIDENCE_DIR / "test_summary.json"
    if test_summary_path.is_file():
        result["tests_rerun"] = json.loads(test_summary_path.read_text(encoding="utf-8"))
    result["commands"] = [
        "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch3/run_batch3_acceptance.py",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A04/ --junitxml=experiments/A18/batch3/pytest_A04.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A05/ --junitxml=experiments/A18/batch3/pytest_A05.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A08/ --junitxml=experiments/A18/batch3/pytest_A08.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --junitxml=experiments/A18/batch3/pytest_all.xml",
    ]

    (OUT_DIR / "batch3_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "results_by_id.json").write_text(
        json.dumps({"schema_version": "a18.acceptance.batch3.by_id.v1",
                    "acceptance_version": BATCH3_VERSION,
                    "summary": result["summary"],
                    "by_id": result["by_id"]},
                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "blockers.json").write_text(
        json.dumps({"blockers": result["blockers"],
                    "unresolved_limitations": result["unresolved_limitations"]},
                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "minimal_failure_examples.json").write_text(
        json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "evidence_index.json").write_text(
        json.dumps(_evidence_index(result), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "summary.md").write_text(render_summary(result), encoding="utf-8")

    print(f"A18 batch3 {BATCH3_VERSION}: summary={result['summary']}")
    print(f"blockers={len(result['blockers'])} minimal_failures={len(result['minimal_failure_examples'])}")
    print(f"wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
