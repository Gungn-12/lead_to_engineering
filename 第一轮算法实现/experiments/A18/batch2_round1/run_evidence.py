"""运行全部 A18 scope，写 reports/acceptance 与本轮 evidence_summary.json。

从 E 执行::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch2_round1/run_evidence.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance import (  # noqa: E402
    ACCEPTANCE_VERSION,
    RULE_VERSION,
    run_acceptance,
    write_outputs,
)
from tests.integration.a18_acceptance.common import load_golden, sha256_file  # noqa: E402


def main() -> int:
    result = run_acceptance(include_timestamp=True)
    out_dir = ROOT / "reports/acceptance/A18_batch2_round1"
    written = write_outputs(result, out_dir)

    baseline_checks = {c["id"]: c for c in result["scopes"]["baseline"]["checks"]}
    contract_checks = {c["id"]: c for c in result["scopes"]["contracts"]["checks"]}
    golden = load_golden(ROOT, "baseline_golden.v1.json")
    expected_files = sorted((ROOT / "tests/fixtures/acceptance/expected").glob("*.json"))
    fixture_sha = {p.name: sha256_file(p) for p in expected_files}

    summary = {
        "schema_version": "a18.acceptance.evidence_summary.v1",
        "acceptance_version": ACCEPTANCE_VERSION,
        "rule_version": RULE_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": "PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance --scope all --out reports/acceptance/A18_batch2_round1",
        "scope_status": result["scope_status"],
        "totals": result["totals"],
        "defect_count": result["defect_count"],
        "exit_code": result["exit_code"],
        "key_baseline": {
            "main_target": baseline_checks["BL-03"]["actual"],
            "f1_fractions": baseline_checks["BL-04"]["actual"],
            "detector_counts": baseline_checks["BL-02"]["actual"],
            "boundary_flag_agreement": baseline_checks["BL-06"]["actual"],
            "fold_count": baseline_checks["BL-07"]["actual"]["fold_count"],
            "fold0_test_rows": baseline_checks["BL-07"]["actual"]["fold0_test_rows"],
            "joint_tp_delta_sum": baseline_checks["BL-08"]["actual"]["joint_tp_delta_sum"],
        },
        "key_contracts": {
            "record_types": contract_checks["CT-01"]["actual"]["record_type_count"],
            "valid_records": contract_checks["CT-03"]["actual"]["records"],
            "invalid_oracle": contract_checks["CT-04"]["actual"]["oracle_code_matches"],
            "coverage_cases": contract_checks["CT-06"]["actual"]["cases"],
            "ledger_steps": contract_checks["CT-08"]["actual"]["steps_compared"],
            "mdf_profiles": contract_checks["CT-09"]["actual"]["profile_names"],
        },
        "expected_fixture_sha256": fixture_sha,
        "baseline_golden_inputs": golden["inputs"],
        "not_run_scope_missing_upstream": {
            scope: result["scopes"][scope]["missing_upstream"]
            for scope in ("causal", "integration", "parity", "support")
        },
        "evidence_note": "契约/保存预测离线独立复算；不是重训、因果回放、端侧或独立实测",
    }
    evidence_path = ROOT / "experiments/A18/batch2_round1/evidence_summary.json"
    evidence_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"A18 {ACCEPTANCE_VERSION}: scope_status={result['scope_status']}")
    print(f"totals={result['totals']} defects={result['defect_count']} exit_code={result['exit_code']}")
    for path in written:
        print(f"wrote {path}")
    print(f"wrote {evidence_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
