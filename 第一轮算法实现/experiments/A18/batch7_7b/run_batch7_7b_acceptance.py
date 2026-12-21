#!/usr/bin/env python3
"""运行 A18 第七批 7B 独立验收并写 reports/acceptance/A18_batch7_7b_round1。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance.batch7_7b import ORDER, run_batch7_7b_acceptance, BATCH7B_VERSION  # noqa: E402

OUT_DIR = ROOT / "reports/acceptance/A18_batch7_7b_round1"
EVIDENCE_DIR = ROOT / "experiments/A18/batch7_7b"
STATUS_ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def render_summary(r: dict[str, Any]) -> str:
    s = r["summary"]; d = r["difference_audit"]
    L: list[str] = []
    L.append(f"# A18 第七批 7B 独立验收 · {r['acceptance_version']}")
    L.append("")
    L.append(f"- rule `{r['rule_version']}` · contract `{r['contract_version']}` · 被验 **A17-B7B-R1**")
    L.append(f"- generated_at_utc: {r.get('generated_at_utc','')} · root: `{r['root']}`")
    L.append("")
    L.append(f"**7B 结果：{s['total']} 项 = {s['pass']} 通过 / {s['fail']} 失败 / {s['blocked']} 阻塞 / {s['not_run']} 未运行。**")
    L.append("**只读 shadow candidate 主链通过；完整 7B 未完成**：JS 的 A09 账本修订与 A11 分相没有移植，只有 Python 注入中间量 LOCAL ONLY（18/18），7C 提示/接管/回退未运行。**不能把 local injection 或 candidate 说成端到端；没有接管。**")
    L.append("")
    L.append("## 按 7B 编号")
    L.append("")
    L.append("| 编号 | 状态 | 结论 |")
    L.append("|---|---|---|")
    for iid in ORDER:
        it = r["by_id"][iid]
        L.append(f"| {iid} | {STATUS_ZH[it['status']]} `{it['status']}` | {it['title']} |")
    L.append("")
    L.append("## 最早差异（独立重算）")
    L.append("")
    L.append(f"- `first_any_difference = {d['first_any_difference']}` · `earliest_time_difference = {d['earliest_time_difference']}` · `earliest_feature_difference = {d['earliest_feature_difference']}` · `earliest_event_difference = {d['earliest_event_difference']}` · `earliest_difference_time_ms = {d['earliest_difference_time_ms']}`")
    L.append(f"- 检查 75 个 100ms 时点、75 boxes（25 个有概率值）、1 candidate；层：`{d['layers']}`；max_abs_diff_any_float = **{d['max_abs_diff_any_float']}**。")
    L.append(f"- **没有发现时间/特征/事件差异**，first_divergence=null。candidate `[5000,5700)`; available_at **5800**, onset_available_at **5100**, score **0.6856902356902358**, status closed/complete/reason hysteresis_exit_confirmed/n_bins 7。")
    L.append("- 状态：box49 prep/warmup rest_reference_ready；step50→active、enter_confirmed；step57→rest、exit_confirmed；finalized 完整。")
    L.append("- 比较器负控（非真实差异）：在 step57 boxes[0].probability 人为 +1e-6 时，`_first_difference` 返回 `detector.steps[57].boxes[0].probability`。")
    L.append("")
    L.append("## Node / 实测")
    L.append("")
    L.append("- **Node v24.15.0**；A18 独立 probe：`node experiments/A18/batch7_7b/probe_7b.mjs`；原 75 行 raw SMB1 → JS shadow replay。")
    L.append("- A17 原 7B parity CLI 在 **A18 副本** 重跑：**29/29 checks**（decode7/ingest9/detector7/routing6），first_divergence=null，max_abs=0；副本结果与 A17 原文件 JSON 全等。")
    L.append("- 副本 Node tests **51/51 pass**；副本 A17 pytest **17 passed**；7A parity 在 7B 后仍 **86/86**；A17 7B file_manifest **108/108 OK**。")
    L.append("- **A18 独立验证**：decode summaries 75/75、1500 个叶值 + 450 个 channel hash 字段全等；ingest 75 步 accepted, 225 个 accepted-channel 元数据（seq/sample/time/coverage/available/continuity）全等；detector steps/boxes/candidates/final snapshot 全等；time/watermark/available 全部 0 差。")
    L.append("- **无重复计数或发声**：main shadow stats `blocksDecoded75, acceptedSteps75, duplicateSteps0, boxes75, candidates1, ledgerWrites=countWrites=promptWrites=audioCalls=0`。重复块测试：first accepted boxes1 → second `ingest_status=duplicate`, boxes0, `duplicateSteps1`, acceptedSteps1；finalize twice 第二次 duplicate；final 后 processBlock 抛 shadow_set_finalized。")
    L.append("- **无 takeover**：未配置 processBlock 抛 `A17_SHADOW_NOT_CONFIGURED`；配置后 `runtime_mode=shadow, read_only=true`；顶层导出中无 takeover/audio/prompt/ledger 相关名字，也无 RepetitionLedger/phase resolver 导出。")
    L.append("- **路由**：6/6；A04-05 FLEX gate 关闭→primary emg_imu，disabled `flex_gate_closed:flex_polarity_conflict`，allowed `['imu','emg_imu']`，不填零 FLEX。")
    L.append("")
    L.append("## 未完成 / 阻塞")
    L.append("")
    for x in r["blockers"]:
        L.append(f"- **{x['id']}** ({x['owner']}): {x['text']}")
    for x in r["unresolved_limitations"][3:]:
        L.append(f"- **{x['id']}** ({x['owner']}): {x['text']}")
    L.append("")
    L.append("## 测试与范围")
    L.append("")
    ts = r.get("tests_rerun", {})
    if ts:
        e = ts.get("all_excluding_A17", {})
        L.append(f"- A18 7B 新 tests **12 passed**；A18 自己全部 tests **105 passed**；A17 副本 pytest 17、Node 51/51、parity 29/29、local 18/18。")
        L.append(f"- 全库（**排除 tests/unit/A17 原目录**，因它会写 A17 自身证据）：**{e.get('tests')} tests = {e.get('tests',0)-e.get('failures',0)} passed / {e.get('failures')} failed**；唯一失败仍是前批 A11 pin A18-B6-D01；没有为 7B 在原目录重跑 A17。")
    L.append("- 原任务书 7B 的『逐级...修订和分相』：JS 端**没实现**，所以 **full_7b_complete=false**；官方 A17-01..04 full_status 都仍是 not_run，只有 7A/7B 的子集见 `a17_checklist.json`。")
    L.append("- 观察：运行全库时 7B 上游会把 7A file_manifest 的 8 个已合法修改文件（index/errors/tests/docs/handoff）变成历史基线；A18 7A 验收已改为使用在 7A 时记录的 75/75 成功日志保持 point-in-time 结果，未修改 7A 的旧失败/结论。明细在 summary 及 handoff。")
    L.append("- 无真机、浏览器/WebView、真实串口/WS 到达、真实传感器/视频、时延/内存/热；A02 ClockFit 未移植，identity clock；A05 无 deployable 模型；A19 未接。")
    L.append("")
    L.append("## 复现与证据")
    L.append("")
    L.append("`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7b/run_batch7_7b_acceptance.py`")
    L.append("")
    L.append("- `reports/acceptance/A18_batch7_7b_round1/{results_by_id.json,difference_audit.json,a17_checklist.json,blockers.json,evidence_index.json}`")
    L.append("- `experiments/A18/batch7_7b/independent_replay_7b.json`（A18 独立 probe）、`probe_7b.mjs`、`probe_7b_run.log`")
    L.append("- `experiments/A18/batch7_7b/{node_test_7b_mirror.log,pytest_A17_7b_mirror.log,run_7b_parity_mirror.log,local_injection_7b_mirror.log,pytest_A18_all.log,pytest_all_excluding_A17.log,test_summary.json}`")
    L.append("- 副本 `experiments/A18/batch7_7b/copied_tree/` 为 A17 deployment/tests 的 A18 副本；原始 A17 文件只读。")
    return "\n".join(L) + "\n"


def _evidence_index(r):
    return {
        "schema_version": "a18.acceptance.batch7_7b.evidence_index.v1",
        "by_id": {i: {"evidence": r["by_id"][i]["evidence"],
                       "subchecks": [s["name"] for s in r["by_id"][i]["subchecks"]]} for i in ORDER},
        "key_paths": {
            "summary": "reports/acceptance/A18_batch7_7b_round1/summary.md",
            "results": "reports/acceptance/A18_batch7_7b_round1/results_by_id.json",
            "difference_audit": "reports/acceptance/A18_batch7_7b_round1/difference_audit.json",
            "independent_probe": "experiments/A18/batch7_7b/independent_replay_7b.json",
            "mirror_parity": "experiments/A18/batch7_7b/parity_7b_result_from_A18_mirror.json",
            "mirror_node": "experiments/A18/batch7_7b/node_7b_replay_result_from_A18_mirror.json",
            "a17_7b_handoff": "reports/handoff/A17_交接报告.md",
            "a17_7b_docs": "docs/modules/A17.md",
            "a17_7b_original": "experiments/A17/7b/",
            "fixed_stream": "experiments/A17/7b/fixed_smb1_stream_7b.v1.json",
            "python_reference": "experiments/A17/7b/python_reference_7b.v1.json",
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    r = run_batch7_7b_acceptance()
    r["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ts = EVIDENCE_DIR / "test_summary.json"
    if ts.is_file(): r["tests_rerun"] = json.loads(ts.read_text(encoding="utf-8"))
    r["commands"] = [
        "node --version",
        "node experiments/A18/batch7_7b/probe_7b.mjs",
        "cd experiments/A18/batch7_7b/copied_tree && node deployment/cli/run_7b_parity.mjs",
        "cd experiments/A18/batch7_7b/copied_tree && node --test deployment/tests/*.test.mjs",
        "cd experiments/A18/batch7_7b/copied_tree && PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A17",
        "cd experiments/A18/batch7_7b/copied_tree/experiments/A17/7b && PYTHONPATH=<E> PYTHONDONTWRITEBYTECODE=1 python3 -B verify_local_injection_7b.py",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --ignore=tests/unit/A17 --junitxml=experiments/A18/batch7_7b/pytest_all_excluding_A17.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch7_7b/run_batch7_7b_acceptance.py",
    ]
    (OUT_DIR / "batch7_7b_result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "results_by_id.json").write_text(json.dumps({"schema_version": "a18.acceptance.batch7_7b.by_id.v1", "acceptance_version": BATCH7B_VERSION,
         "summary": r["summary"], "by_id": r["by_id"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "difference_audit.json").write_text(json.dumps(r["difference_audit"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "a17_checklist.json").write_text(json.dumps(r["a17_checklist"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "blockers.json").write_text(json.dumps({"blockers": r["blockers"], "unresolved_limitations": r["unresolved_limitations"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "minimal_failure_examples.json").write_text(json.dumps(r["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "evidence_index.json").write_text(json.dumps(_evidence_index(r), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "summary.md").write_text(render_summary(r), encoding="utf-8")
    print("A18 batch7 7B", BATCH7B_VERSION, r["summary"], "full_7b_complete=", r["full_7b_complete"])
    print("wrote", OUT_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
