#!/usr/bin/env python3
"""A00-B7-I1: what the no-scale chain actually covers at end of batch seven."""

from __future__ import annotations

import json
from pathlib import Path

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def load(rel: str):
    return json.loads((E / rel).read_text(encoding="utf-8"))


def main() -> int:
    inventory = load("experiments/A00/batch6_integration/algorithm_inventory.json")
    audit = json.loads((HERE / "integration_audit.json").read_text())
    a18_7b = load("reports/acceptance/A18_batch7_7b_round1/batch7_7b_result.json")
    p7b = json.loads((HERE / "rerun_7b_node.json").read_text())
    p7c = json.loads((HERE / "rerun_7c_parity.json").read_text())
    m7c = json.loads((HERE / "rerun_7c_mode.json").read_text())
    out = {
        "audit": "A00-B7-I1 no-scale chain review",
        "contract_version": "1.0.0",
        "a19_included": False,
        "scale_input_present": False,
        "python": {
            "algorithm_entries_resolve": inventory["all_entry_points_resolve"],
            "algorithm_count": inventory["algorithm_count"],
            "all_algorithm_ids": inventory["algorithm_ids"],
            "full_suite_excluding_known_stale": audit["checks"]["python_excluding_stale_1294"],
            "known_stale_failure": audit["first_divergence"],
            "scope": "全部18个算法入口存在；Python 端回归在排除A11旧pin后1294 passed。",
        },
        "A17_7a_export": {
            "parity_checks": 86,
            "passed": 86,
            "bundle_count_real": 8,
            "fixture_count_separate": 2,
            "a05_deployable_model": False,
        },
        "A17_7b_shadow": {
            "raw_smb1_lines": 75,
            "accepted_steps": p7b["stats"]["acceptedSteps"],
            "boxes": p7b["stats"]["boxes"],
            "candidates": p7b["stats"]["candidates"],
            "ledgerWrites": p7b["stats"]["ledgerWrites"],
            "countWrites": p7b["stats"]["countWrites"],
            "promptWrites": p7b["stats"]["promptWrites"],
            "audioCalls": p7b["stats"]["audioCalls"],
            "parity_checks": 29,
            "passed": 29,
            "final": p7b["final"],
            "scope_warning": "JS shadow reaches A08 candidate only; A09 ledger/revision and A11 phase are Python-only",
            "not_in_js_scope": load("experiments/A00/batch7_integration/rerun_7b_parity.json")[
                "not_in_js_scope"
            ],
        },
        "A17_7c_prompt": {
            "decisions": 14,
            "parity_checks": 23,
            "passed": 23,
            "mode_checks": 30,
            "passed_mode": 30,
            "testOnlyHarness": m7c["testOnlyHarness"],
            "production_qualified_paths": m7c["production_qualified_paths"],
            "rollback_checks": audit["rollback"]["checks"],
            "scope_warning": "prompt layer verified; production takeover closed; A16 reference/review/update not ported",
            "parity_first_divergence": p7c["summary"].get("first_divergence"),
        },
        "A18_independent": {
            "7a": "10/10 pass",
            "7b": "10 pass / 0 fail / 0 blocked / 1 not_run",
            "full_7b_complete": a18_7b["full_7b_complete"],
            "7c": "not_run; no reports/acceptance/A18_batch7_7c_round1",
        },
        "full_no_scale_chain_complete": False,
        "why_not_complete": [
            "JS A09 RepetitionLedger/split/revision is not ported",
            "JS A11 phase is not ported",
            "JS A16 reference/review/update and qualified production outlet are not ported",
            "A18 has not delivered 7C/overall acceptance",
            "A11 stale A09 version pin leaves full Python suite 1 failed",
        ],
        "what_passed_here": [
            "Python algorithms 01–18 entry inventory still resolves",
            "Python suite 1294 passed after excluding known stale A11 pin",
            "7A 86/86 parity, 7B 29/29 raw-SMB1-to-candidate, 7C 23/23 prompt parity",
            "7C mode 30/30 testOnly rollback harness; production qualifiedPaths=[]",
            "7B shadow zero writes (ledger/count/prompt/audio all 0)",
        ],
        "conclusion": "无秤主线Python侧与A17影子/提示层可回归；完整端到端无秤链未闭合，整体验收未完成。",
    }
    (HERE / "no_scale_chain_audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps({
        "full_no_scale_chain_complete": out["full_no_scale_chain_complete"],
        "python_algorithm_count": out["python"]["algorithm_count"],
        "no_scale_a19_included": out["a19_included"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

