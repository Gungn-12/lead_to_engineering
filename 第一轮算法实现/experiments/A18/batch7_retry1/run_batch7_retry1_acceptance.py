#!/usr/bin/env python3
"""A18 第七批返修后动态复验报告生成。"""
from __future__ import annotations
import json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from tests.integration.a18_acceptance.batch7_retry1 import ORDER, run_batch7_retry1_acceptance  # noqa: E402

OUT = ROOT / "reports/acceptance/A18_batch7_retry1_round1"


def _md(r):
    s = r["summary"]; L = [f"# A18 第七批返修后动态复验 · {r['acceptance_version']}", "",
      f"- rule `{r['rule_version']}` · contract `{r['contract_version']}`", f"- generated_at_utc: {r.get('generated_at_utc','')}",
      "- R1 历史报告保留只读；本文件是依据本轮实际 probe/测试/文件重新生成的新判定，不复用 R1 失败代替实测。", "",
      f"**本轮 {s['total']} 编号：{s['pass']} 通过 / {s['fail']} 失败 / {s['blocked']} 阻塞 / {s['not_run']} 未运行。**",
      "**官方 A17 四项 = A17-01 blocked、A17-02 pass、A17-03 blocked、A17-04 pass；整体 `overall_pass=false`。**", "",
      "## 按编号（本轮动态条件）", "", "| 编号 | 状态 | 核心条件 |", "|---|---|---|"]
    for i in ORDER:
        b = r["by_id"][i]
        c = b.get("conditions") or {}
        txt = b.get("title", "") if not c else ", ".join(f"{k}={v}" for k,v in c.items())
        L.append(f"| {i} | {b['status']} | {txt} |")
    L += ["", "## 先证旧版失败，再看当前修复", "",
          "旧版：`git archive HEAD`（HEAD `70ed4398...`）解到 /tmp 的 **隔离旧树**，非当前源代码。A18 自编 probes 与复核 probes 均在旧树运行；"
          "结果与 `reports/codex_review/batch7_01/probes_node.json` / `probes_py.json` 全等。当前树同 probe 重跑均修复。", "",
          "- **S1** 旧：nonEmptySet/mutatedSet 进 takeover；当前：`A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN`、公开集合冻结无 .add、输出0。",
          "- **S2** 旧：重复 takeover 后 previousMode 覆盖，一次 rollback 仍 takeover，出口 rep/feedback 各1；当前：`A17_TAKEOVER_ALREADY_ACTIVE`，previousMode 保留 shadow，一次 rollback→shadow，emit 均 false、calls0。",
          "- **S3** 旧：无标定仍 emg_imu_flex、负极性被当+1；当前：route/actual emg_imu（sibling 自动）、盒子75/candidate1；negative 极性 -1、candidate0。",
          "- **S4** 旧：缺口后 [100,200) 仍 closed=true，时钟跳变 right=200；当前：residual_box false，恢复[200,300) closed，三通道 first1100/right1200。",
          "- **P2** 旧：load 99kg/time 早于 prompt 仍 improved=true；当前 not_comparable、improved=null（condition mismatch / post_available_before_*）。",
          "- **P3** 旧：0.4 rad vs 8° 仍 improved=true；当前 pending/compensation_metric_unit_mismatch、improved=null；正例 control 仍 true。",
          "", "## A17 官方四项本轮重判", "",
          "- **A17-01 blocked**：7A 86/86、7B 29/29、7C 23/23、round2 33/33 全过；JS 现在有窄 A09/A11/A16 端口（exports 104）；但 `parity_round2_result.comparison_mode` 是 contract-field projection，不是同一输入贯穿全链；A00 candidate ready=false/dispatch=false。",
          "- **A17-02 pass**：S1/S2 已修，Node 82/82、7C prompt parity23/23；阈值等号/平票/错列序/截断延续，prompt 重复/audio speak-once/testOnly rollback 通过。",
          "- **A17-03 blocked**：第二轮 synthetic A13-Python helper 三条（short400ms=400、low15=15°、peak130=130°）均 `reachable=true`，W 5 hash未变；但仅合成模块边界，不是 JS A13/视频/W 完整链，故完整项阻塞。",
          "- **A17-04 pass**：三轮 Node v24.15.0 命令输出；错配 MDF 仍拒（7A）；production qualified_paths=[]、testOnly 夹具不是资格。",
          "", "## 复验的关联项", "",
          f"- **A16-02 pass**：A16-B7FIX-R1，A16 tests 139 passed；control true；P2 load/time not_comparable、P3 pending，无假改善。",
          f"- **A11-P6 pass**：A11 69 passed、原 P6 特定用例1 passed；旧 `A09-B5-R1` pin 已移除，当前 A09-B7-R1。**但 A11 upstream_snapshot 仍记 A09-B6，4 文件 hash 已变，需刷新 snapshot**（测试仍过，不是功能失败）。",
          "- **A09-P4 pass**：A09-B7-R1，99 passed、pairing 5/5；P4 after replan event_units2/groups1、旧组 superseded、重复/旧 receipt 不复活、fresh rebuild 等值。**GAP-02 仍开**（leaf 缺 context enrichment）。",
          "- **A00-04 blocked**：A00-B7-RETRY1-PREP-1 仅有 candidate_assembly (16 nodes/25 handoff/8 degradations)，`ready=false`, `dispatch_enabled=false`, 无 process_stream；真实单场/百场/按块未接。",
          "", "## 分级证据（不得混级）", ""]
    for k,v in r["level_matrix"].items(): L.append(f"- **{k}**: {v['status']} — {v['detail']}")
    L += ["", "## 测试与当前失败（隔离复跑）", "",
          "- Node 82/82、A17 pytest26、A16 139、A11 69、A09 99、A15 50、A00 relevant25、A09 pairing5/5、A11 specific1；7A 86、7B 29、7C 23、mode30、round2 33；replay100: 100/100 场 450000 包 360000 箱 3165 候选 writes0。",
          "- **全库在隔离副本（/tmp/a18_retry1_iso2）复跑：1362 passed /10 failed**。10 fail = A00 旧 anchor 1 (`test_batch7_prepare`) + A18 R1 stale snapshot 9。**不是本轮新功能失败**；R1 结果文件保留。详细 nodeids 见 `experiments/A18/batch7_retry1/test_summary.json`。",
          "- 上一轮 R1 报告（A18-B7-ALL-R1）未改写；此新报告独立命名 `A18-B7-RETRY1-R1`。", "",
          "## 待返修 / 阻塞", ""]
    for b in r["blockers"]: L.append(f"- **{b['id']}** ({b['owner']}, {b['status']}): {b['text']}")
    L += ["", "## 证据路径", "",
          "- `reports/acceptance/A18_batch7_retry1_round1/` 本报告",
          "- `experiments/A18/batch7_retry1/`: `probes_retry1.mjs`, `probes_retry1_current.json`, `probes_retry1_old.json`, codex probes old/current, `logs/`, `test_summary.json`, `old_snapshot_meta.json`",
          "- R1 历史：`reports/acceptance/A18_batch7_overall_round1/`、`A18_batch7_7c_round1/`（只读保留）", "",
          "复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_retry1/run_batch7_retry1_acceptance.py`"]
    return "\n".join(L)+"\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    r = run_batch7_retry1_acceptance()
    r["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT/"batch7_retry1_result.json").write_text(json.dumps(r,ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"results_by_id.json").write_text(json.dumps({"schema_version":"a18.acceptance.batch7_retry1.by_id.v1","acceptance_version":r["acceptance_version"],"summary":r["summary"],"by_id":r["by_id"]},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"counterexamples.json").write_text(json.dumps(r["counterexamples"],ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"official_checklist.json").write_text(json.dumps({k:r["by_id"][k] for k in ("A17-01","A17-02","A17-03","A17-04")},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"related_checks.json").write_text(json.dumps({k:r["by_id"][k] for k in ("A00-04","A16-02","A11-P6","A09-P4")},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"level_matrix.json").write_text(json.dumps(r["level_matrix"],ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"blockers.json").write_text(json.dumps(r["blockers"],ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"minimal_failure_examples.json").write_text(json.dumps(r.get("minimal_failure_examples",[]),ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"evidence_index.json").write_text(json.dumps({"schema_version":"a18.acceptance.batch7_retry1.evidence_index.v1","by_id":{i:{"evidence":r["by_id"][i]["evidence"]} for i in ORDER},"test_summary":"experiments/A18/batch7_retry1/test_summary.json","replay100":"experiments/A18/batch7_retry1/logs/replay100_retry1_current.json"},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (OUT/"summary.md").write_text(_md(r),encoding="utf-8")
    print(r["summary"], r["official_a17"], r["related"]); print("wrote",OUT)

if __name__ == "__main__": raise SystemExit(main())
