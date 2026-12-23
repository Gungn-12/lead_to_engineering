#!/usr/bin/env python3
"""A00-B6-I1: scenario A/B coverage and prompt/reference write-order review."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

HERE = Path(__file__).resolve().parent
ROUND2 = E / "experiments/A16/round2"
OUT = HERE / "scenario_order_audit.json"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_builder() -> Any:
    path = ROUND2 / "build_round2_evidence.py"
    spec = importlib.util.spec_from_file_location("a00_b6_a16_builder", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    builder = _load_builder()
    saved = _json(ROUND2 / "round2_integration_evidence.json")
    cycle = builder.build_cycle_evidence()
    frozen = builder.build_frozen_cycle_evidence()
    inventory = _json(HERE / "algorithm_inventory.json")
    a15_checks = _json(E / "experiments/A15/required_checks.json")
    a09_a15 = _json(E / "experiments/A09/batch6_a15_integration_check.json")
    a15_gap = _json(E / "experiments/A15/unresolved_interface_gap.json")
    batch6_acceptance_dirs = sorted(
        str(path.relative_to(E)) for path in (E / "reports/acceptance").glob("A18_batch6*")
    )

    ids = {row["id"] for row in inventory["algorithms"]}
    scenario_a = [f"{value:02d}" for value in range(1, 15)] + ["16", "17"]
    scenario_b = [f"{value:02d}" for value in range(1, 19)]
    cycle_ok = cycle == saved["cycle_order_a14"]
    frozen_ok = frozen == saved["frozen_suspected_merge"]
    order_ok = (
        cycle_ok
        and frozen_ok
        and cycle["calls"] == ["get_reference", "decide_feedback", "update_reference"]
        and cycle["order"] == ["get_reference", "decide_feedback", "update_reference"]
        and cycle["decision_snapshot_matches_frozen_snapshot"] is True
        and cycle["old_snapshot_unchanged"] is True
        and cycle["feedback_count"] == 1
        and cycle["snapshot_before"]["revision"] == 1
        and cycle["snapshot_after"]["revision"] == 2
        and cycle["snapshot_before"]["n_valid"] == 3
        and cycle["snapshot_after"]["n_valid"] == 4
        and cycle["snapshot_before"]["value_mps"] == 0.5
        and cycle["snapshot_after"]["value_mps"] == 0.5
        and frozen["order"]
        == ["get_reference", "decide_feedback", "update_reference_skipped"]
        and frozen["decision_status"] == "frozen_suspected_merge"
        and frozen["feedback_count"] == 0
        and frozen["n_observations"] == 0
    )
    scenario_ok = (
        ids == set(scenario_b)
        and set(scenario_a) < ids
        and len(scenario_a) == 16
        and len(scenario_b) == 18
        and a15_checks["case_count"] == 15
        and a15_checks["passed"] == 15
        and a15_checks["failed"] == 0
        and a09_a15["checks_total"] == 26
        and a09_a15["checks_passed"] == 26
        and a15_gap["id"] == "A15-B6-GAP-01"
    )
    payload = {
        "audit": "A00-B6-I1 scenario A/B coverage and prompt/reference write order",
        "all_checks_ok": bool(order_ok and scenario_ok),
        "scenarios": {
            "A": {
                "definition": "单臂环+固定标定侧拍；12次右侧坐姿哑铃弯举；覆盖01–14、16、17共16项",
                "expected_algorithm_ids": scenario_a,
                "all_expected_entries_present": set(scenario_a) < ids,
                "end_to_end_status": "not_run_no_single_scenario_run",
                "available_evidence": "仅逐模块的合成/固定向量/接口证据与 A14↔A16/A13 适配样例；A16 有一轮短的 reference→prompt→update 合成 cycle",
                "blockers": [
                    "无真实侧拍关键点/视频、真机校准、真实同步到达",
                    "无 A00 runtime ModuleBinding / T1–T4 调度接线",
                    "A06 官方 vqf 未安装；A11 完整四阶段无独立标签",
                    "A16 的真实 MDC 标定与 A14 真实编码器/负重未到位",
                ],
            },
            "B": {
                "definition": "三同步节点(右肩+左右上臂)+双侧可见相机；10次双臂坐姿推肩；补全15、18",
                "expected_algorithm_ids": scenario_b,
                "all_expected_entries_present": ids == set(scenario_b),
                "end_to_end_status": "not_run_no_single_scenario_run",
                "available_evidence": "A15 15/15 synthetic required checks；A09 26/26 real A15→A09 receipt checks（9 groups/event_units10、缺#5留空不串位）；A16 A15 evidence adapter 合成验证",
                "blockers": [
                    "无三节点同步硬件/双侧相机/实测时钟误差与独立校准",
                    "A09 receipt 改配/撤回 API 缺口 A15-B6-GAP-01 未修",
                    "A09 leaf 不携带 calibration/reference/clock 上下文 A15-B6-GAP-02；需调用方包装",
                    "无 A00 runtime 注册",
                ],
            },
            "A18_batch6_acceptance_dirs": batch6_acceptance_dirs,
            "independently_accepted": False,
            "claim_boundary": "这些是模块级合成证据与适配器通过；不是完整场景A/B的端到端或实测通过。",
        },
        "prompt_reference_write_order": {
            "ok": bool(order_ok),
            "recomputed_equals_saved_round2_evidence": bool(cycle_ok and frozen_ok),
            "normal_cycle": {
                "calls": cycle["calls"],
                "order": cycle["order"],
                "snapshot_before": cycle["snapshot_before"],
                "snapshot_after": cycle["snapshot_after"],
                "feedback_count": cycle["feedback_count"],
                "decision_snapshot_matches_frozen_snapshot": cycle[
                    "decision_snapshot_matches_frozen_snapshot"
                ],
                "old_snapshot_unchanged": cycle["old_snapshot_unchanged"],
                "feedback_log_unchanged_after_read_and_review": cycle[
                    "feedback_log_unchanged_after_read_and_review"
                ],
                "selected": cycle["decision"]["selected"],
                "a14_velocity_loss_pct": cycle["a14_velocity_loss_pct"],
            },
            "frozen_suspected_merge": {
                "order": frozen["order"],
                "decision_status": frozen["decision_status"],
                "feedback_count": frozen["feedback_count"],
                "n_observations": frozen["n_observations"],
                "skipped_update_reason": frozen["skipped_update_reason"],
            },
            "interpretation": "read frozen as-of reference -> decide/append feedback with that snapshot -> write the reference update only after the decision; prior snapshot/feedback immutable. suspected_merge freezes and skips update.",
            "source": "experiments/A16/round2/round2_integration_evidence.json, replay of builder functions",
            "evidence_class": "synthetic fixed vectors + real A14/A16 code; not measured",
        },
        "scenario_evidence": {
            "a15_required_checks": {
                "case_count": a15_checks["case_count"],
                "passed": a15_checks["passed"],
                "failed": a15_checks["failed"],
            },
            "a09_a15_receipt_checks": {
                "checks_total": a09_a15["checks_total"],
                "checks_passed": a09_a15["checks_passed"],
            },
            "unresolved_a15_a09_gap": {
                "id": a15_gap["id"],
                "owner": a15_gap["owner"],
                "severity": a15_gap["severity"],
            },
        },
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_checks_ok": payload["all_checks_ok"],
                      "order_ok": order_ok, "scenario_ok": scenario_ok,
                      "order": cycle["calls"]}, ensure_ascii=False))
    return 0 if payload["all_checks_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

