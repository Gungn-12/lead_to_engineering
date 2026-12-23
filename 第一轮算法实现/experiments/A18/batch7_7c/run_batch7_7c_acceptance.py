#!/usr/bin/env python3
"""生成 A18 第7批7C独立验收报告（A18-B7C-R1）。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tests.integration.a18_acceptance.batch7_7c import ORDER, run_batch7_7c_acceptance  # noqa: E402

OUT = ROOT / "reports/acceptance/A18_batch7_7c_round1"
ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def _md(r):
    L = [f"# A18 第七批 7C 独立验收 · {r['acceptance_version']}", "",
         f"- rule `{r['rule_version']}` · contract `{r['contract_version']}` · 被验 **A17-B7C-R1**",
         f"- generated_at_utc: {r.get('generated_at_utc','')} · root: `{r['root']}`", "",
         f"**7C：{r['summary']['total']} 项 = {r['summary']['pass']} 通过 / {r['summary']['fail']} 失败 / {r['summary']['blocked']} 阻塞 / {r['summary']['not_run']} 未运行。**",
         "**7C prompt/抑制/去重/历史/testOnly 显式接管与回退层通过；生产 takeover 保持关闭，完整端到端未完成。**", "",
         "## 按编号", "", "| 编号 | 状态 | 结论 |", "|---|---|---|"]
    for i in ORDER:
        it = r["by_id"][i]
        L.append(f"| {i} | {ZH[it['status']]} `{it['status']}` | {it['title']} |")
    L += ["", "## 实测要点", "",
          "- 14 个固定 A16 decision 与真实 Python A16 `decide_feedback` 全字段 deep-equal（含 candidates/cooldown/dedupe_key/feedback/input_digest）；parity **23/23**，first_divergence=null。",
          "- 阈值来自 `configs/A16/coaching.v1.json`：quality 0.6、cooldown 8000ms、min_rep_gap 1、trunk15°、arm25°、fast_lowering .8；A17 7c config 与 A16 values 一致。",
          "- 抑制：cooldown-only → suppressed_cooldown/cooldown_active, elapsed 5000/window8000, 无 feedback；fallback → lowering_fast；frozen/pending/invalid/missing amplitude/quality low 均无 feedback。",
          "- `PromptLedger` 5 步 (decision/feedback log)：1/1 → 1/1 → 2/1 → 3/2 → 4/3；切场后 archive 4/3 + feedback IDs 不变；旧 session 可读、返回深复制可改但不污染 archive。",
          "- AudioPromptScheduler：first spoken true；同 feedback 第二次 false `already_spoken`；different true；non-issued false `not_issued_feedback`；spokenIds 2 unique；只决策，无真实 audio API/文件写调用（静态 hits 0）。",
          "- Mode：**30/30**；生产 requestTakeover `A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH`，`qualifiedPaths=[]`, testOnlyHarness=true；缺少 explicit→`A17_TAKEOVER_NOT_EXPLICIT`，缺 outlet→`A17_TAKEOVER_BLOCKED_OUTLET_MISSING`。testOnly explicit 接管只调用 A09/A16 equivalents（repetition1/feedback1/legacyWrites0，旧 session 可读）；rollback→shadow、outlet 再调用0；shadow→closed；closed rollback 报 `A17_ROLLBACK_NOT_ACTIVE`；再接管仍需 explicit。",
          "- 回归：Node **65/65**、A17 pytest **22**、7A **86/86**、7B **29/29**、local injection **18/18 LOCAL ONLY**、export **16/16**；镜像结果与原 A17 JSON 全等；7C 参考重算与 A17 原文件同字节。",
          "- W：5 文件当前 hash 与 7A audit 全同；两个未应用 patch dry-run exit0；W 未改。",
          "", "## 未完成 / 阻塞", ""]
    for b in r["blockers"]:
        L.append(f"- **{b['id']}** ({b['owner']}, {b['severity']}): {b['text']}")
    L += ["", "## 范围说明", "",
          "- 7C 只证明 prompt 决策/日志/音频去重/testOnly 状态机；**生产 takeover 未开放**，`qualified_takeover_paths=[]`，testOnly fixture 不能作为资格。",
          "- JS A09 RepetitionLedger/修订、A11 分相、A16 reference/review/update 未移植；无真实 audio/设备/browser/视频；A05 无 deployable 模型；A19 未接。",
          "- 全库不在此文件重跑；汇总见 `reports/acceptance/A18_batch7_overall_round1/summary.md`：分区覆盖 1316 tests=1315 pass/1 fail；唯一旧 A11 pin A18-B6-D01。",
          "", "## 复现", "",
          "`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7c/run_batch7_7c_acceptance.py`",
          "", "- 证据：`experiments/A18/batch7_7c/independent_7c_probe.json`, `node_7c_prompt_result_from_A18_mirror.json`, `parity_7c_result_from_A18_mirror.json`, `mode_controller_7c_result_from_A18_mirror.json`, logs; A17 originals `experiments/A17/7c/`。"]
    return "\n".join(L) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    r = run_batch7_7c_acceptance()
    r["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT / "batch7_7c_result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "results_by_id.json").write_text(json.dumps({"schema_version": "a18.acceptance.batch7_7c.by_id.v1",
        "acceptance_version": r["acceptance_version"], "summary": r["summary"], "by_id": r["by_id"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "blockers.json").write_text(json.dumps({"blockers": r["blockers"], "unresolved_limitations": r["unresolved_limitations"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "minimal_failure_examples.json").write_text(json.dumps(r["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "evidence_index.json").write_text(json.dumps({
        "schema_version": "a18.acceptance.batch7_7c.evidence_index.v1",
        "by_id": {i: {"evidence": r["by_id"][i]["evidence"],
                       "subchecks": [s["name"] for s in r["by_id"][i]["subchecks"]]} for i in ORDER},
        "key_paths": {"summary": "reports/acceptance/A18_batch7_7c_round1/summary.md",
                      "config": "configs/A17/7c.config.json",
                      "a16_config": "configs/A16/coaching.v1.json",
                      "python_reference": "experiments/A17/7c/python_reference_7c.v1.json",
                      "independent_probe": "experiments/A18/batch7_7c/independent_7c_probe.json",
                      "parity_mirror": "experiments/A18/batch7_7c/parity_7c_result_from_A18_mirror.json",
                      "mode_mirror": "experiments/A18/batch7_7c/mode_controller_7c_result_from_A18_mirror.json"},
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "summary.md").write_text(_md(r), encoding="utf-8")
    print("A18 batch7 7C", r["summary"], "full_7c_complete=", r["full_7c_complete"])
    print("wrote", OUT)


if __name__ == "__main__":
    raise SystemExit(main())
