"""contracts scope 独立验收（直接读 schema/样例/冻结摘要/覆盖与水位/MDF）。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from tests.integration.a18_acceptance import contracts_acceptance
from tests.integration.a18_acceptance.runner import run_scope

ROOT = Path(__file__).resolve().parents[3]


def test_contracts_scope_passes_10_of_10():
    result = run_scope("contracts")
    assert result["status"] == "pass", [
        (c["id"], c["status"], c.get("first_deviation")) for c in result["checks"] if c["status"] != "pass"
    ]
    assert result["summary"] == {
        "total": 10, "pass": 10, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0
    }
    assert result["defects"] == []


def test_contracts_scope_key_actuals():
    result = run_scope("contracts")
    checks = {check["id"]: check for check in result["checks"]}
    assert checks["CT-01"]["actual"]["oneof_branches"] == 30
    assert checks["CT-02"]["actual"] == {
        "freeze_id_present": True,
        "freeze_entries": 12,
        "freeze_mismatches": 0,
        "a01_manifest_entries": 64,
        "a01_manifest_mismatches": 0,
    }
    assert checks["CT-03"]["actual"]["records"] == 58
    assert checks["CT-03"]["actual"]["record_types_covered"] == 30
    assert checks["CT-04"]["actual"]["by_detector"] == {"json_schema": 2, "semantic": 8, "strict_json": 1}
    assert checks["CT-04"]["actual"]["oracle_code_matches"] == 11
    assert checks["CT-04"]["actual"]["a01_code_matches"] == 11
    assert checks["CT-06"]["actual"]["independent_mismatches"] == 0
    assert checks["CT-06"]["actual"]["a01_mismatches"] == 0
    assert checks["CT-07"]["actual"]["independent_mismatches"] == 0
    assert checks["CT-08"]["actual"]["step_mismatches"] == 0
    assert checks["CT-08"]["actual"]["session_isolation"] is True
    assert checks["CT-09"]["actual"]["interchangeable"] is False
    assert checks["CT-10"]["actual"]["mismatch_profile_compatible"] is False
    assert checks["CT-10"]["actual"]["mismatch_scope_compatible"] is False
    assert checks["CT-10"]["actual"]["missing_profile_compatible"] is False


def test_semantic_oracle_catches_minimal_mutations():
    base = json.loads(
        (ROOT / "tests/fixtures/contracts/valid/00_base_bundle.json").read_text(encoding="utf-8")
    )
    assert contracts_acceptance.semantic_violations(base) == []

    records = copy.deepcopy(base)
    metric = next(r for r in records if r.get("record_type") == "metric" and r.get("value") is None)
    metric.pop("reason", None)
    codes = [v["code"] for v in contracts_acceptance.semantic_violations(records)]
    assert "MISSING_REASON" in codes

    records = copy.deepcopy(base)
    wm = next(r for r in records if r.get("record_type") == "watermark")
    wm["watermark_ms"] = wm["watermark_ms"] + 1.0
    codes = [v["code"] for v in contracts_acceptance.semantic_violations(records)]
    assert "WATERMARK_VALUE_MISMATCH" in codes

    records = copy.deepcopy(base)
    cov = next(r for r in records if r.get("record_type") == "coverage_boundary")
    cov["sample_count"] = int(cov["sample_count"]) - 1
    codes = [v["code"] for v in contracts_acceptance.semantic_violations(records)]
    assert "COVERAGE_RIGHT_MISMATCH" in codes


def test_contracts_rules_and_outcomes_same_ids():
    rules = json.loads((ROOT / "configs/A18/acceptance_rules.v1.json").read_text(encoding="utf-8"))
    config_ids = [c["id"] for c in rules["scopes"]["contracts"]["checks"]]
    result = run_scope("contracts")
    assert [c["id"] for c in result["checks"]] == config_ids
    assert len(config_ids) == len(set(config_ids)) == 10
