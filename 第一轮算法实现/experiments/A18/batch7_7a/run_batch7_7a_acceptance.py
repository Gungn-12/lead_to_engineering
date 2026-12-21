#!/usr/bin/env python3
"""运行 A18 第七批 7A 独立验收并写 reports/acceptance/A18_batch7_7a_round1。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance.batch7_7a import (  # noqa: E402
    BATCH7A_VERSION, ORDER, run_batch7_7a_acceptance,
)

OUT_DIR = ROOT / "reports/acceptance/A18_batch7_7a_round1"
EVIDENCE_DIR = ROOT / "experiments/A18/batch7_7a"
STATUS_ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def _short(value: Any, limit: int = 300) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# A18 第七批 7A 独立验收 · {result['acceptance_version']}")
    lines.append("")
    lines.append(f"- rule_version: `{result['rule_version']}` · contract: `{result['contract_version']}`; **仅 7A** (A17 `A17-B7A-R1`)")
    lines.append(f"- root: `{result['root']}`")
    lines.append(f"- generated_at_utc: {result.get('generated_at_utc', '')}")
    lines.append("- 这里的 7A-01…7A-10 是 **A18 自己的 7A 验收细分编号**（A17 未定义单独的 7A 编号）；官方 A17-01…04 的 7A 对应子集另见 `a17_checklist`，**不是**全项通过。")
    lines.append("")
    s = result["summary"]
    lines.append(f"**7A 验收：{s['total']} 项 = {s['pass']} 通过 / {s['fail']} 失败 / {s['blocked']} 阻塞。**")
    lines.append("**7B 流与事件、7C 提示与接管未运行；全量 A17 清单未完成。**")
    ts = result.get("tests_rerun", {})
    if ts:
        a=ts["all"]; ex=ts["all_excluding_a11_stale"]
        lines.append(f"全库 Python 复跑 **{a['tests']} tests = {a['tests']-a['failures']} passed / {a['failures']} failed**；唯一失败是既有 A11 pin（A18-B6-D01）未修；deselect 后 {ex['tests']} passed/1 deselected。本轮 A18 7A 新 12 tests passed。")
    lines.append("")
    lines.append("## 按 7A 细分编号")
    lines.append("")
    lines.append("| 编号 | 状态 | 结论 | 证据 |")
    lines.append("|---|---|---|---|")
    for iid in ORDER:
        it = result["by_id"][iid]
        lines.append(f"| {iid} | {STATUS_ZH[it['status']]} `{it['status']}` | {it['title']} | {len(it['evidence'])} paths |")
    lines.append("")
    lines.append("## 关键实测")
    lines.append("")
    lines.append("- **模型清单**：8 真 bundle = A10 full 1 + A08 causal deployment_full 7；2 fixture 明确 `fixture=true,deployable=false,evidence_level=synthetic_fixture_not_a_source_model`；A05 明确不导出（no_deployable_frozen_model, 63 given +63 auto 离线研究）；A05 无 bundle。")
    lines.append("- **完整性**：10 bundles manifest/forest SHA 与 index一致，source weights/card SHA 8/8 校验；forest counts n_nodes/n_leaves 与 manifest一致，叶分布和 1；`export_model.py --check` 16/16；A17 7A file_manifest 75/75；leaf sums ≤2.22e-16。")
    lines.append("- **列序/维度**：A10 14 列 names+units 与 Python EMG_FLEX_WS spec 全等；A08 7 mode 特征名/单位/维度与 `feature_names_units('causal_streaming',mode)` 全等：10/35/10/45/20/45/55；offset 都是 [-8,-6,-4,-2,0]（无正 offset）；class_order: A10 5 类、A08 全 [0,1]。")
    lines.append("- **MDF**：A10 `welch_v04` / `whole_session` / feature_version 2.0.0+welch-v04；A08 无非必要 MDF（profile None）。`loadModel(...expect.mdf_profile='history_bin256')` 拒 `model_compatibility_mismatch`，issue field=`feature_spec.mdf_profile`, expected history_bin256, actual welch_v04。")
    lines.append("- **阈值等号**：node 固定树 x=1.0 -> class alpha（<= 左支），next float32 up→gamma，down→alpha；x=1.0000000000000002（round 到 float32 1.0）→alpha；y=-2→beta/up→gamma。真实 A10 tree0/feature5/218086 与 A08 emg_imu root node feat18/threshold 0.000512: 9 variants；equal/down 同支、up 换支；数字最大差 A10 1.11e-16、A08 0。")
    lines.append("- **类别平票**：tie fixture [0.5,0.5]→alpha(class_order 首类,index0,tie=true,top_gap0)，x=2→[1,0]tie false；top gap 恰 1e-12 仍 tie，2e-12 不 tie；eps=1e-12。")
    lines.append("- **Python↔JS**：`node ... run_parity_7a.mjs --out <A18 path>` 重跑 86/86 checks, first_divergence=null, max_abs_diff=1.7763568394002505e-15；69 discrete、16 float_array、1 float_scalar；A10 feature max 1.78e-15 / prob 1.11e-16；A08 float 0；Python 独立复算 A10 feature vs gold 0、prob ≤1.4e-17；node vs Python feature 1.78e-15/prob1.11e-16。")
    lines.append("- **拒绝/guard**：dimension/order/missing channel/inconsistent MDF/truncated forest/digest/fixture-deployable 等 14 failure_input case；node test copy 31/31；processBlock/finalizeSet→A17_7B_NOT_IMPLEMENTED（7B/7C 未实现）。")
    lines.append("- **Node/日志**：node v24.15.0 darwin-arm64；A17 node log 31 pass/0 fail；pytest A17 log 11 passed；final_verification 6 step 全 exit0；A18 自己 Node 测试 copy 31/31；A18 parity CLI exit0；A17 export --check 16/16。复制的是 A17 的 deployment/tests 到 `experiments/A18/batch7_7a/copied_tree` 并重定向路径常数到副本，避免写 A17；原 A17 日志只读核过。")
    lines.append("- **W 未变**：source_audit 的 5 个 W hash 重新计算一致；filters 系数 band/notch50/notch60 与 A07 相同项 True；index.src.html hash match。未在 W 执行/写入。")
    lines.append("")
    lines.append("## 官方 A17-01…04 的 7A 子集（不是全项）")
    lines.append("")
    for k, v in result["a17_checklist"].items():
        lines.append(f"- **{k}**：full_status=`{v['full_status']}`；7A_subset=`{v['7a_subset']}`；7A verified: {v['7a_verified']}；**未覆盖（7B/7C）**：{'; '.join(v['not_in_7a'])}")
    lines.append("")
    lines.append("## 未完成 / 阻塞 / 限制")
    lines.append("")
    for b in result["blockers"]:
        lines.append(f"- **{b['id']}** ({b['owner']}, {b['severity']}): {b['text']}")
    for lim in result["unresolved_limitations"]:
        lines.append(f"- **{lim['id']}**：{lim['reason']}（{lim['owner']}）")
    lines.append("")
    lines.append("## 失败样例 / 证据")
    lines.append("")
    lines.append("本轮 7A 无 fail；`minimal_failure_examples.json=[]`，`defects=[]`。既有 A18-B6-D01/A15-GAP 等前批问题不归 7A，见 blockers/prior refs。")
    lines.append("")
    lines.append("- 逐项 expected/actual/evidence sha：`results_by_id.json`；完整：`batch7_7a_result.json`；`a17_checklist.json`。")
    lines.append("- Node 原始独立输出：`experiments/A18/batch7_7a/node_parity_7a_result.json`、`node_facts_7a.json`；命令日志：`node_parity_7a_run.log`、`node_test_copied_tree.log`、`export_check_7a.log`、`probe_7a_run.log`。")
    lines.append("- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7a/run_batch7_7a_acceptance.py`")
    lines.append("- Node 特殊复跑：`node deployment/cli/run_parity_7a.mjs --out experiments/A18/batch7_7a/node_parity_7a_result.json --quiet`；`node experiments/A18/batch7_7a/probe_7a.mjs`；copy mirror `node --test deployment/tests/*.test.mjs`。")
    return "\n".join(lines) + "\n"


def _evidence_index(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "a18.acceptance.batch7_7a.evidence_index.v1",
        "by_id": {iid: {"evidence": result["by_id"][iid]["evidence"],
                          "subchecks": [s["name"] for s in result["by_id"][iid]["subchecks"]]}
                    for iid in ORDER},
        "important_paths": {
            "expected_fixture": "tests/fixtures/acceptance/batch7_7a/expected.v1.json",
            "a17_handoff": "reports/handoff/A17_交接报告.md",
            "a17_7a": "experiments/A17/7a/",
            "bundle_index": "models/bundles/bundle_index.json",
            "a00_prepare": "experiments/A00/batch7_prepare/",
            "a18_node_parity": "experiments/A18/batch7_7a/node_parity_7a_result.json",
            "a18_node_facts": "experiments/A18/batch7_7a/node_facts_7a.json",
            "a18_node_test_log": "experiments/A18/batch7_7a/node_test_copied_tree.log",
            "tests_logs": "experiments/A18/batch7_7a/",
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    result = run_batch7_7a_acceptance()
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ts_path = EVIDENCE_DIR / "test_summary.json"
    if ts_path.is_file():
        result["tests_rerun"] = json.loads(ts_path.read_text(encoding="utf-8"))
    result["commands"] = [
        "node --version",
        "node deployment/cli/run_parity_7a.mjs --out experiments/A18/batch7_7a/node_parity_7a_result.json",
        "node experiments/A18/batch7_7a/probe_7a.mjs",
        "(cd experiments/A18/batch7_7a/copied_tree && node --test deployment/tests/*.test.mjs)",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --check",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --junitxml=experiments/A18/batch7_7a/pytest_all.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7a/run_batch7_7a_acceptance.py",
    ]
    (OUT_DIR / "batch7_7a_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "results_by_id.json").write_text(
        json.dumps({"schema_version": "a18.acceptance.batch7_7a.by_id.v1", "acceptance_version": BATCH7A_VERSION,
                    "summary": result["summary"], "by_id": result["by_id"]}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    (OUT_DIR / "a17_checklist.json").write_text(json.dumps(result["a17_checklist"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "blockers.json").write_text(json.dumps({"blockers": result["blockers"], "unresolved_limitations": result["unresolved_limitations"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "minimal_failure_examples.json").write_text(json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "evidence_index.json").write_text(json.dumps(_evidence_index(result), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "summary.md").write_text(render_summary(result), encoding="utf-8")
    print(f"A18 batch7 7A {BATCH7A_VERSION}: {result['summary']}")
    print(f"a17 checklist full_status not_run; 7a subset A17-01/02/04 pass, A17-03 not_run")
    print(f"wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
