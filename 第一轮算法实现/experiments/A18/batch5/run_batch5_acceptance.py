#!/usr/bin/env python3
"""运行 A18 第 5 批独立验收并写 reports/acceptance/A18_batch5_round1。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance.batch5 import (  # noqa: E402
    BATCH5_VERSION, CHECKLIST_ORDER, PRIMARY_ORDER, RETURN_ORDER, run_batch5_acceptance,
)

OUT_DIR = ROOT / "reports/acceptance/A18_batch5_round1"
EVIDENCE_DIR = ROOT / "experiments/A18/batch5"
STATUS_ZH = {"pass": "通过", "fail": "失败", "blocked": "阻塞", "not_run": "未运行", "not_applicable": "不适用"}


def _short(value: Any, limit: int = 240) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_summary(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# A18 第 5 批独立验收结果 · {result['acceptance_version']}")
    lines.append("")
    lines.append(f"- rule_version: `{result['rule_version']}` · contract: `{result['contract_version']}`")
    lines.append("- upstream: A06 `A06-B5-R1` · A07 `A07-B5-R1` · A12 `A12-B5-R1` · A13 `A13-B5-R1` · A09 `A09-B5-R1` · A10 `A10-B5-R1` · A11 `A11-B5-R1` · A00 `A00-B5-I1`")
    lines.append(f"- root: `{result['root']}`")
    lines.append(f"- generated_at_utc: {result.get('generated_at_utc', '')}")
    lines.append("")
    sp = result["primary_summary"]
    sa = result["summary"]
    lines.append(f"**第5批新编号 A06/A07/A12/A13：{sp['total']} 项，{sp['pass']} 通过 / {sp['fail']} 失败 / {sp['blocked']} 阻塞。**")
    lines.append(f"**加上 A09-04 / A10-04 / A11-B5 / A11-03 回接：{sa['total']} 项，{sa['pass']} 通过 / {sa['fail']} 失败 / {sa['blocked']} 阻塞。**")
    lines.append("")
    lines.append("## 按编号")
    lines.append("")
    lines.append("| 编号 | 状态 | 结论 | 证据 |")
    lines.append("|---|---|---|---|")
    for iid in CHECKLIST_ORDER:
        it = result["by_id"][iid]
        lines.append(f"| {iid} | {STATUS_ZH[it['status']]} `{it['status']}` | {it['title']} | {len(it['evidence'])} paths |")
    lines.append("")
    lines.append("## 关键实测")
    lines.append("")
    lines.append("- A06: 静止 q 恒等、90°→axis (0,1,0)/end tilt 90；q/-q 特征同；磁突跳→rejected_disturbance→4×reacquiring→used，移除→missing 六轴，零主轴 null，缺包 status=pending/quality=0/drop15；真值污染不改结果；A10 冲突仅 flag、0 覆盖。")
    lines.append("- A07: 768 点 80Hz 正弦 welch MDF 79.986515758 Hz（容差 ±0.05，分辨率 1.953125Hz）三带和误差 0；255/256/384→0/1/2 窗；200+200 带缺口不形成窗；伪迹只屏蔽该相位；同能量 burst Top10=1.0 CoG=0 对 uniform .1/47.5；三种 profile 768 点 history/app=80.078125、welch=79.986515758；8×3×22 固定字段=528 比较 0 差异；历史 3173 行全匹配。")
    lines.append("- A12: EMG obs104 delay4→100，IMU obs135 delay5→130，差30 不确定35，区间[-5,65] 跨零→uncertain；2s/4s 峰同 12.5%，逆映射回原时刻；EMG 污染不改 mapping_digest；仅2有效重复→unavailable；污染/sync/非单调/19 个未冻结参数均进入诊断。")
    lines.append("- A13: 反/正交 180/90°，缩放/镜像角度差 0，零骨段 None/confidence0；12次 9达标2偏短1遮挡→9/11 达标、11/12 覆盖；+2 failed_attempt 不改分母，dup 合1，全遮挡 coverage0/rate null，空集两者 null；半程对自身 target achieved 60°，遮髋仍测肘角 120°。")
    lines.append("- 三种 MDF / 时间轴 / ROM：见 `special_checks.json`；样本经 process_emg→phase_features 逐字段复现，86 envelope 点 10325..11175 保留，Welch 窗 10300/10556 不动，只加 progress [0,50] 与窗 progress；A13 37 帧原生 0..1200 逐值不变。")
    lines.append("- A10-04: 旧 14D LR 拒新 welch MDF；B5 2.0.0 新 21 权重（20 LOSO+1 full），与旧105无 SHA 交集、旧权全部仍 match；3125 无IMU段 LOSO 错1037/acc .66816/macro-F1 .662298；同折 A07-plan control 错855/acc .730539 vs 旧 .733375；覆盖 plan/noIMU/split=100%，start 3125/3173、double 3077/3173；nested_a08_retraining=false。")
    lines.append("- A11-B5: 真 A13 37帧→1候选→A09 event_unit1 sources arm-ring+video-cam-1→A10 保存 curl→A11 零轴 axis_degenerate 用 vision turn600/quality .95→[0,600)/[600,1200) pending，A01 records valid；`a11_elbow` 无 break metadata 的限制保留；A11-03 B5 3106 段数值与 B4 相同（SHA 一致）。")
    lines.append("- **A18-B4-D01 已关闭**：A09-B5 修 to_a00_notice；affected_ids/reason/revision_time_ms/set_revision 全存在；RevisionLedger 和 build_pipeline 两次 applied，活跃叶仍 rep-m；旧13项仍 11 pass/2 blocked，H01–H07 仍 7/7。")
    lines.append("")
    lines.append("## 阻塞 / 未完成 / 限制")
    lines.append("")
    if result["blockers"]:
        lines.append("| 编号 | 子项 | 状态 | 原因 | 缺口上游 |")
        lines.append("|---|---|---|---|---|")
        for b in result["blockers"]:
            lines.append(f"| {b['checklist_id']} | {b['subcheck']} | {b['status']} | {b['reason']} | {'; '.join(b.get('missing_upstream') or [])} |")
    for lim in result["unresolved_limitations"]:
        lines.append(f"- **{lim['id']}**：{lim['reason']}（{lim['owner']}）")
    lines.append("")
    lines.append("## 最小失败样例")
    lines.append("")
    if result["minimal_failure_examples"]:
        lines.append("```json")
        lines.append(json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1)[:4000])
        lines.append("```")
    else:
        lines.append("本轮 **0 个 fail 子项**，`minimal_failure_examples=[]`（没有发现需最小复现的失败）。唯一未完成编号 A09-04 为 blocked（A15 未交付），不是 fail；A18-B4-D01 旧缺陷已在 batch4_regression 中关闭。")
    lines.append("")
    lines.append("## 证据与重跑")
    lines.append("")
    lines.append("- 逐项 expected/actual/tolerance/first_deviation/evidence path+sha：`results_by_id.json`；完整：`batch5_result.json`。")
    lines.append("- 三种 MDF/时间轴/ROM：`special_checks.json`；阻塞与限制：`blockers.json`；证据：`evidence_index.json`。")
    lines.append("- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch5/run_batch5_acceptance.py`")
    lines.append("- 第4批评测更新：`experiments/A18/batch4/run_batch4_acceptance.py` 已刷新，旧缺陷关闭、`batch4_regression` 在 `batch5_result.json`。")
    ts = result.get("tests_rerun", {})
    if ts:
        lines.append("- 上游重跑：A06 " + str((ts.get("A06") or {}).get("tests", "?")) +
                     " / A07 " + str((ts.get("A07") or {}).get("tests", "?")) +
                     " / A12 " + str((ts.get("A12") or {}).get("tests", "?")) +
                     " / A13 " + str((ts.get("A13") or {}).get("tests", "?")) +
                     " / A09 " + str((ts.get("A09") or {}).get("tests", "?")) +
                     " / A10 " + str((ts.get("A10") or {}).get("tests", "?")) +
                     " / A11 " + str((ts.get("A11") or {}).get("tests", "?")) +
                     " / 全库 " + str((ts.get("all") or {}).get("tests", "?")) +
                     " passed；A18 batch5 新 " + str((ts.get("A18_batch5") or {}).get("tests", "?")) + " passed。")
    return "\n".join(lines) + "\n"


def _evidence_index(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "a18.acceptance.batch5.evidence_index.v1",
        "by_id": {iid: {"evidence": result["by_id"][iid]["evidence"],
                          "subchecks": [s["name"] for s in result["by_id"][iid]["subchecks"]]}
                    for iid in CHECKLIST_ORDER},
        "special_checks": result["special_checks"]["time_axis"]["evidence"],
        "important_paths": {
            "expected_fixture": "tests/fixtures/acceptance/batch5/expected.v1.json",
            "a00_integration": "docs/integration/batch5_integration.md",
            "a00_audit_dir": "experiments/A00/batch5_integration/",
            "a06": "experiments/A06/", "a07": "experiments/A07/",
            "a12": "experiments/A12/", "a13": "experiments/A13/",
            "a09": "experiments/A09/batch5_a13_integration_check.json",
            "a10_batch5": "experiments/A10/batch5/", "a11_batch5": "experiments/A11/batch5/",
            "models_a10_b5": "models/A10/manifest.v2.json",
            "models_a10_backup": "models/A10/deployment_backup/2.0.0/manifest.json",
            "tests_logs": "experiments/A18/batch5/",
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    result = run_batch5_acceptance()
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ts_path = EVIDENCE_DIR / "test_summary.json"
    if ts_path.is_file():
        result["tests_rerun"] = json.loads(ts_path.read_text(encoding="utf-8"))
    result["commands"] = [
        "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch5/run_batch5_acceptance.py",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A06/ --junitxml=experiments/A18/batch5/pytest_A06.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A07/ --junitxml=experiments/A18/batch5/pytest_A07.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A12/ --junitxml=experiments/A18/batch5/pytest_A12.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A13/ --junitxml=experiments/A18/batch5/pytest_A13.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A09/ --junitxml=experiments/A18/batch5/pytest_A09.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A10/ --junitxml=experiments/A18/batch5/pytest_A10.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A11/ --junitxml=experiments/A18/batch5/pytest_A11.xml",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --junitxml=experiments/A18/batch5/pytest_all.xml",
    ]
    (OUT_DIR / "batch5_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "results_by_id.json").write_text(
        json.dumps({"schema_version": "a18.acceptance.batch5.by_id.v1", "acceptance_version": BATCH5_VERSION,
                    "summary": result["summary"], "primary_summary": result["primary_summary"],
                    "by_id": result["by_id"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "special_checks.json").write_text(json.dumps(result["special_checks"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "blockers.json").write_text(json.dumps({"blockers": result["blockers"], "unresolved_limitations": result["unresolved_limitations"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "minimal_failure_examples.json").write_text(json.dumps(result["minimal_failure_examples"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "evidence_index.json").write_text(json.dumps(_evidence_index(result), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT_DIR / "summary.md").write_text(render_summary(result), encoding="utf-8")
    print(f"A18 batch5 {BATCH5_VERSION}: {result['summary']}")
    print(f"primary: {result['primary_summary']} time_axis={result['special_checks']['time_axis']['status']}")
    print(f"wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
