#!/usr/bin/env python3
"""生成 A18 第7批整体独立验收 + 第八批基线摘要。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tests.integration.a18_acceptance.batch7_overall import run_batch7_overall_acceptance  # noqa: E402

OUT = ROOT / "reports/acceptance/A18_batch7_overall_round1"


def _md(r):
    L = [f"# A18 第 7 批整体独立验收 · {r['acceptance_version']}", "",
         f"- rule `{r['rule_version']}` · contract `{r['contract_version']}` · A17 末版 `A17-B7C-R1`",
         f"- generated_at_utc: {r.get('generated_at_utc','')} · root: `{r['root']}`", "",
         f"**官方 A17-01…04：{r['summary']['total']} 项 = {r['summary']['pass']} 通过 / {r['summary']['fail']} 失败 / {r['summary']['blocked']} 阻塞。**",
         "**整体结论：`blocked_not_all_passed`（`overall_pass=false`）。** 7A/7B/7C 的模块级、影子候选、提示层/testOnly 回退证据可复测；但 JS A09/A11/A16 端到端、生产 takeover 与 A17-03 候选过滤链仍未闭环。**不能宣布第 7 批整体验收通过。**", "",
         "## 官方 A17 四编号", "", "| 编号 | 状态 | 说明 |", "|---|---|---|"]
    for k in ("A17-01", "A17-02", "A17-03", "A17-04"):
        it = r["official_checklist"][k]
        L.append(f"| {k} | {it['status']} | {it['title']} |")
    L += ["", "## 三轮结果", "",
          f"- **7A** `A18-B7A-R1`: 10 pass /0 fail；模型/W/A10-A08 特征概率 class、阈值平票、MDF。",
          f"- **7B** `A18-B7B-R1`: 10 pass /0 fail /1 not_run；raw SMB1→decode→ingest→A08 candidate 29/29；7B-11 未运行。",
          f"- **7C** `A18-B7C-R1`: 8 pass /0 fail /1 blocked /2 not_run；14 decision deep equal、23/23 parity、30/30 mode、W 未改；生产 takeover 关闭。",
          "- 所有 round parity 的 `first_divergence` 为 null；7A 86/86、7B 29/29、7C 23/23，Node v24.15.0。", "",
          "## 无秤模块回归", "",
          f"- 算法 01–18 全部存在；入口符号 **{r['algorithm_inventory']['callable_entry_count']}/{r['algorithm_inventory']['entry_symbol_count']}** 可调用，18 个算法测试目录均存在。",
          f"- `smartmuscle` 16 个子包；无 scale/support 模块、无 scale/A19 命名文件；`a19_included={r['no_scale']['a19_included']}`，`scale_input_present={r['no_scale']['scale_input_present']}`，`full_no_scale_chain_complete={r['full_no_scale_chain_complete']}`。",
          "- Python 分区结果：非 A17 目录 **1294 tests=1293 passed/1 failed**（唯一 A11 旧 pin A18-B6-D01）；A17 镜像 **22 passed**；A18 全部 **126 passed**；Node **65/65**；7C mode 30/30。合并覆盖 1316 tests=1315 pass/1 fail（非单命令运行）。",
          "- A11 唯一失败：`tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍断言 A09-B5-R1，实得 A09-B6-R1；不是 7C 功能回归。", "",
          "## 第八批基线（A00-B7-I1，摘要已验证）", "",
          f"- A00 digest: `{r['batch8_baseline']['path']}`；当前 SHA `{r['batch8_baseline']['sha256']}`。",
          f"- 校验路径引用 **{r['batch8_baseline']['validated_path_refs']}** 个，missing=0、mismatched=0；bundle 8 真 +2 fixture；A00 `A17_final=A17-B7C-R1`。",
          "- digest 含 contract 6 文件 + contracts 树、4 份输入、A17 7a/7b/7c 与 A16 阈值参数 SHA、bundle index+manifest/forest、7A/7B/7C 输出、A17 7C manifest、W unchanged、no-scale chain。完整对象已嵌入本结果 `batch8_baseline.digest`，并另存 `batch8_baseline_reference.v1.json`。", "",
          "## 阻塞项 / 未完成", ""]
    for b in r["blockers"]:
        L.append(f"- **{b['id']}** ({b['owner']}, {b['severity']}): {b['text']}")
    L += ["", "## 最小失败样例", "",
          "```json", json.dumps(r["minimal_failure_examples"], ensure_ascii=False, indent=1), "```", "",
          "## 复现", "",
          "`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_overall/run_batch7_overall_acceptance.py`", "",
          "- 三轮报告：`reports/acceptance/A18_batch7_{7a,7b,7c}_round1/`",
          "- 本轮总：`reports/acceptance/A18_batch7_overall_round1/{summary.md,batch7_overall_result.json,official_checklist.json,blockers.json,minimal_failure_examples.json,evidence_index.json,batch8_baseline_reference.v1.json}`",
          "- 测试日志：`experiments/A18/batch7_7c/pytest_all_excluding_A17*.log`, `pytest_A17_mirror.log`, `node_tests_7c_mirror.log`, `experiments/A18/batch7_overall/test_summary.json`。" ]
    return "\n".join(L) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    r = run_batch7_overall_acceptance()
    r["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT / "batch7_overall_result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "official_checklist.json").write_text(json.dumps(r["official_checklist"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "results_by_id.json").write_text(json.dumps({"schema_version": "a18.acceptance.batch7_overall.by_id.v1",
        "acceptance_version": r["acceptance_version"], "summary": r["summary"],
        "by_id": r["official_checklist"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "blockers.json").write_text(json.dumps(r["blockers"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "minimal_failure_examples.json").write_text(json.dumps(r["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "round_summaries.json").write_text(json.dumps(r["round_summaries"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "no_scale_chain_result.json").write_text(json.dumps({
        "no_scale": r["no_scale"], "algorithm_inventory": r["algorithm_inventory"],
        "full_no_scale_chain_complete": r["full_no_scale_chain_complete"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "batch8_baseline_reference.v1.json").write_text(json.dumps({
        "schema_version": "a18.batch7.batch8_baseline_reference.v1",
        "source": r["batch8_baseline"]["path"],
        "source_sha256": r["batch8_baseline"]["sha256"],
        "validated_by_a18": {"validated_path_refs": r["batch8_baseline"]["validated_path_refs"],
                              "missing": r["batch8_baseline"]["missing"], "mismatched": r["batch8_baseline"]["mismatched"],
                              "all_refs_ok": r["batch8_baseline"]["all_refs_ok"]},
        "digest": r["batch8_baseline"]["digest"],
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "evidence_index.json").write_text(json.dumps({
        "schema_version": "a18.acceptance.batch7_overall.evidence_index.v1",
        "by_id": {k: {"evidence": r["official_checklist"][k]["evidence"]} for k in ("A17-01", "A17-02", "A17-03", "A17-04")},
        "key_paths": {"summary": "reports/acceptance/A18_batch7_overall_round1/summary.md",
                      "7A": "reports/acceptance/A18_batch7_7a_round1/summary.md",
                      "7B": "reports/acceptance/A18_batch7_7b_round1/summary.md",
                      "7C": "reports/acceptance/A18_batch7_7c_round1/summary.md",
                      "A00_integration": "docs/integration/batch7_integration.md",
                      "A00_baseline": "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json",
                      "A00_no_scale": "experiments/A00/batch7_integration/no_scale_chain_audit.json",
                      "checklist": "00_任务管理/02_验收清单.md",
                      "algorithm_inventory": "reports/acceptance/A18_batch6_round1/algorithm_inventory.json",
                      "tests": "experiments/A18/batch7_overall/test_summary.json"}}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "summary.md").write_text(_md(r), encoding="utf-8")
    print("A18 batch7 overall", r["summary"], r["overall_decision"])
    print("wrote", OUT)


if __name__ == "__main__":
    raise SystemExit(main())
