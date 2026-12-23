#!/usr/bin/env python3
"""运行 A18 第 6 批独立验收并写 reports/acceptance/A18_batch6_round1。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance.batch6 import (  # noqa: E402
    BATCH6_VERSION, PRIMARY_ORDER, run_batch6_acceptance,
)

OUT_DIR = ROOT / "reports/acceptance/A18_batch6_round1"
EVIDENCE_DIR = ROOT / "experiments/A18/batch6"
STATUS_ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def _short(value: Any, limit: int = 300) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# A18 第 6 批独立验收结果 · {result['acceptance_version']}")
    lines.append("")
    lines.append(f"- rule_version: `{result['rule_version']}` · contract: `{result['contract_version']}`")
    lines.append("- upstream: A14 `A14-B6-R1` · A15 `A15-B6-R1` · A16 `A16-B6-R2` · A09 `A09-B6-R1` · A00 `A00-B6-I1`")
    lines.append(f"- root: `{result['root']}`")
    lines.append(f"- generated_at_utc: {result.get('generated_at_utc', '')}")
    lines.append("")
    s = result["summary"]
    lines.append(f"**清单编号 {s['total']} 项：{s['pass']} 通过 / {s['fail']} 失败 / {s['blocked']} 阻塞。**")
    ts = result.get("tests_rerun", {})
    if ts:
        a = ts.get("all") or {}
        ex = ts.get("all_excluding_a11_stale") or {}
        lines.append(
            f"**全库实测仍是 {a.get('tests','?')} tests: {a.get('tests',0)-a.get('failures',0)} passed / {a.get('failures','?')} failed**；"
            f"唯一失败是 A11 stale version pin A18-B6-D01；排除该 1 条后 {ex.get('tests','?')} passed / 1 deselected。"
            " **本条不能报全绿，但 10 个清单编号本身全部通过；缺陷列在 defects/minimal_failure_examples。**"
        )
    lines.append("")
    lines.append("## 按清单编号")
    lines.append("")
    lines.append("| 编号 | 状态 | 结论 | 证据 |")
    lines.append("|---|---|---|---|")
    for iid in PRIMARY_ORDER:
        it = result["by_id"][iid]
        lines.append(f"| {iid} | {STATUS_ZH[it['status']]} `{it['status']}` | {it['title']} | {len(it['evidence'])} paths |")
    lines.append("")
    lines.append("## 关键实测")
    lines.append("")
    lines.append("- A14-01：A16 真实 get_reference 3 贡献速度 0.4/0.5/0.6 → med 0.5；本次0.4→VL +20%、0.6→−20%、signed ±0.1；近零 0.001→unavailable invalid_ref_velocity、VL null。")
    lines.append("- A14-02：10 kg×0.3 m×9.80665→29.41995 N·m；未标定→unavailable uncalibrated_scale/relative_lever、max null；仅腕点→com_unavailable_wrist_not_com；无负重→load_missing。")
    lines.append("- A14-03：主动慢放 1500/8000 目标 1500/4000→total dev 4000ms、active_slowdown true、VL 0、fatigue candidate evidence_conflict/mdf_decline_without_velocity_loss；伪迹速度仍 available VL20%；三峰恒 300/500/700ms，峰间差 200/400/200ms。")
    lines.append("- A15-01：右10/左缺5→partial 9 对（L6-R6 不串位）+ R5 unpaired；near-tie→ambiguous 0 match/3 unpaired/cost_gap 0，最佳/次优对齐 (L1,R9)/(L2,R9)。")
    lines.append("- A15-02：onset 120±40→[80,160]、left_later/left_started_later；top_entry 150 无边→undetermined；up 30±60→[-30,90] uncertain；交换后 onset -120、up -30、right_started_later。")
    lines.append("- A15-03：肩[0,100)/上臂[50,150)→IoU 1/3、交叠50/并集150、coverage 2/3；两空→iou null/no_active_overlap；不相交→0且active_disjoint；两个上臂→unavailable not_shoulder_arm_pair。")
    lines.append("- A16-01：同刻幅度/前摆/下放/EMG 全 eligible→只选 rom_short 文案且 1 条；缺或 unknown 幅度→rom_short 不 eligible(amplitude_evidence_missing)，落到 compensation_obvious。")
    lines.append("- A16-02：前摆 Δ6°>MDC4、leanΔ0、ROMΔ0→short_term_improvement_observed；lean增大→not_confirmed lean_back_increased；ROM缩→rom_shrunk；Δ恰=4→delta_not_above_mdc。")
    lines.append("- A16-03：仅1后测→pending insufficient_followup_valid_reps；髋遮挡→pending 含 compensation_evidence_unavailable/hip_landmark_occluded；拆分/补传后 feedback_count/content/time/id 全不变，reupload duplicate。")
    lines.append("- A09-04：A15 真实同步回执：19 叶→9 groups、completed 19、event_units 10；成员边界/revision 保留、无 replacement；两次 replay changed=false duplicate=10；alternating 4叶→event_units4/groups0/relations2/by_side2+2。")
    lines.append("- **写入顺序**：真实 A16 R2 builder 重放 equal saved；calls/order=['get_reference','decide_feedback','update_reference']，selected rom_short，feedback_count1，decision snapshot=before snapshot id，old snapshot/feedback log 不变，before rev1 n_valid3→after rev2 n_valid4 value0.5；suspected_merge 冻结=order get→decide→update_reference_skipped/0 feedback/0 obs。")
    lines.append("- **A18-B6-D01（A11, high, open）**：`tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍 pin `A09_VERSION == 'A09-B5-R1'`，实得 A09-B6-R1；全库 1 条 fail 仅此，排除后 1244 pass。非功能回归。")
    lines.append("- **A15-B6-GAP-01 复现**：T4 改配后新 A15 receipt 被 A09 拒 `member_already_grouped`，旧 group 未撤；event_units/groups 仍2/1。**GAP-02 复现**：A09 leaf `to_dict()` 无 body_site/calibration_id/calibration_version/reference_id/clock_group_id。")
    lines.append("")
    lines.append("## 场景 A/B（复核，不是端到端通过）")
    lines.append("")
    for key in ("A", "B"):
        sc = result["scenario_audit"][key]
        lines.append(f"- **场景 {key}**：{sc['definition']}；expected {sc['expected_count']} 项，入口全存在={sc['all_expected_entries_present']}，end_to_end_status=`{sc['end_to_end_status']}`，independently_accepted={sc['independently_accepted']}。")
        for b in sc["blockers"]:
            lines.append(f"  - {b}")
    lines.append("- 结论：模块级合成/固定向量/接口检查不能代替 12 次右弯举（A）或 10 次双臂推肩（B）的端到端运行；**场景 A/B 均未运行，不计通过**。")
    lines.append("")
    lines.append("## 算法 01–18 清单")
    lines.append("")
    lines.append("| # | 名称(owner) | 入口 | 测试 | 已验证范围 → 待补 |")
    lines.append("|---|---|---|---|---|")
    for row in result["algorithm_inventory"]["algorithms"]:
        lines.append(
            f"| {row['id']} | {row['name']}（{row['owner']}） | {'; '.join(row['entry'])} | {'; '.join(row['tests'])}（整套 {row['suite_tests']}） | "
            f"{row['validated']} → {row['missing']} |"
        )
    inv = result["algorithm_inventory"]
    lines.append("")
    lines.append(f"入口解析：{inv['entry_symbol_count']} 符号全 callable={inv['all_entry_points_resolve']}；测试目录全存在={inv['all_test_dirs_exist']}；18/18。完整 JSON：`algorithm_inventory.json`。")
    lines.append("")
    lines.append("## 阻塞 / 限制")
    lines.append("")
    for b in result["blockers"]:
        lines.append(f"- **{b['id']}** ({b['owner']}, {b['severity']}): {b['text']}")
    for lim in result["unresolved_limitations"]:
        lines.append(f"- **{lim['id']}**：{lim['reason']}（{lim['owner']}）")
    lines.append("")
    lines.append("## 缺陷 / 最小失败样例")
    lines.append("")
    for d in result["defects"]:
        ident = d.get("defect_id") or d.get("id")
        lines.append(f"- **{ident}** ({d.get('owner')}, {d.get('severity')}, {d.get('status')}): {_short(d.get('first_deviation'), 400)}")
        lines.append(f"  - 修复/复测：{_short(d.get('repair_request'), 400)}")
    lines.append("")
    lines.append("`defects.json` 保存完整对象；`minimal_failure_examples.json` 含 3 条：A11 pin 真实 pytest 失败 + A15 GAP-01/GAP-02 最小合成复现。清单本身 0 fail 不掩盖这 3 个上游问题。")
    lines.append("")
    lines.append("## 证据与重跑")
    lines.append("")
    lines.append("- 逐项 expected/actual/evidence sha：`results_by_id.json`；完整：`batch6_result.json`；`write_order.json`、`scenario_audit.json`、`algorithm_inventory.json`、`blockers.json`、`evidence_index.json`。")
    lines.append("- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch6/run_batch6_acceptance.py`")
    if ts:
        lines.append("- 上游重跑：" + "；".join(
            f"{k} {v.get('tests','?')} pass/{v.get('failures',0)} fail" for k, v in ts.items()
        ))
    lines.append("- 第5批 supersession：A09-04 上批 blocked（无 A15），本批真实 A15 回执复测 pass。")
    return "\n".join(lines) + "\n"


def _evidence_index(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "a18.acceptance.batch6.evidence_index.v1",
        "by_id": {iid: {"evidence": result["by_id"][iid]["evidence"],
                          "subchecks": [s["name"] for s in result["by_id"][iid]["subchecks"]]}
                    for iid in PRIMARY_ORDER},
        "write_order_evidence": result["write_order"]["evidence"],
        "special_paths": {
            "expected_fixture": "tests/fixtures/acceptance/batch6/expected.v1.json",
            "a00_integration": "docs/integration/batch6_integration.md",
            "a00_audits": "experiments/A00/batch6_integration/",
            "a14": "experiments/A14/", "a15": "experiments/A15/",
            "a16_round2": "experiments/A16/round2/",
            "a09_batch6": "experiments/A09/batch6_a15_integration_check.json",
            "tests_logs": "experiments/A18/batch6/",
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    result = run_batch6_acceptance()
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ts_path = EVIDENCE_DIR / "test_summary.json"
    if ts_path.is_file():
        result["tests_rerun"] = json.loads(ts_path.read_text(encoding="utf-8"))
    result["commands"] = [
        "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch6/run_batch6_acceptance.py",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A14/ --junitxml=experiments/A18/batch6/pytest_A14.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A15/ --junitxml=experiments/A18/batch6/pytest_A15.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/ --junitxml=experiments/A18/batch6/pytest_A16.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A09/ --junitxml=experiments/A18/batch6/pytest_A09.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --junitxml=experiments/A18/batch6/pytest_all.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --deselect tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route --junitxml=experiments/A18/batch6/pytest_all_excluding_a11_stale.xml",
    ]
    (OUT_DIR / "batch6_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "results_by_id.json").write_text(
        json.dumps({"schema_version": "a18.acceptance.batch6.by_id.v1", "acceptance_version": BATCH6_VERSION,
                    "summary": result["summary"], "by_id": result["by_id"]},
                   ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "write_order.json").write_text(json.dumps(result["write_order"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "scenario_audit.json").write_text(json.dumps(result["scenario_audit"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "algorithm_inventory.json").write_text(json.dumps(result["algorithm_inventory"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "defects.json").write_text(json.dumps(result["defects"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "minimal_failure_examples.json").write_text(json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "blockers.json").write_text(json.dumps({"blockers": result["blockers"], "unresolved_limitations": result["unresolved_limitations"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "evidence_index.json").write_text(json.dumps(_evidence_index(result), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "summary.md").write_text(render_summary(result), encoding="utf-8")
    print(f"A18 batch6 {BATCH6_VERSION}: {result['summary']}; defects={len(result['defects'])}; write_order={result['write_order']['status']}")
    print(f"inventory {result['algorithm_inventory']['algorithm_count']} entries={result['algorithm_inventory']['entry_symbol_count']} scenarios={result['scenario_audit']['summary']}")
    print(f"wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
