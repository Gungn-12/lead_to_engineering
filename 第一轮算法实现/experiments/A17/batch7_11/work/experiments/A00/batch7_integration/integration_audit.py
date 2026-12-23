#!/usr/bin/env python3
"""A00-B7-I1: batch-seven integration audit (7C and overall no-scale state)."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
W = E.parent / "工程文档" / "1. 软件部分" / "SmartMuscle-source"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def junit(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    if suite is None:
        raise AssertionError(path)
    failures = []
    for case in suite.iter("testcase"):
        failure = case.find("failure")
        if failure is not None:
            failures.append({
                "nodeid": case.attrib.get("classname", "") + "::" + case.attrib.get("name", ""),
                "message": failure.attrib.get("message", ""),
            })
    return {
        "file": str(path.relative_to(E)),
        "tests": int(suite.attrib["tests"]),
        "failures": int(suite.attrib["failures"]),
        "errors": int(suite.attrib["errors"]),
        "skipped": int(suite.attrib["skipped"]),
        "time_s": float(suite.attrib["time"]),
        "failure_details": failures,
    }


def main() -> int:
    prep = load(E / "experiments/A00/batch7_prepare/verification_result.v1.json")
    all_tests = junit(HERE / "test_results_all.xml")
    excl = junit(HERE / "test_results_all_excluding_a11_stale.xml")
    a17py = junit(HERE / "test_results_a17.xml")
    node_log = (HERE / "node_tests.log").read_text(encoding="utf-8")
    node_tests = int(re.search(r"^ℹ tests\s+(\d+)\s*$", node_log, re.M).group(1))
    node_pass = int(re.search(r"^ℹ pass\s+(\d+)\s*$", node_log, re.M).group(1))
    node_fail = int(re.search(r"^ℹ fail\s+(\d+)\s*$", node_log, re.M).group(1))
    p7a = load(HERE / "rerun_7a_parity.json")["summary"]
    p7b = load(HERE / "rerun_7b_parity.json")["summary"]
    p7c = load(HERE / "rerun_7c_parity.json")["summary"]
    m7c = load(HERE / "rerun_7c_mode.json")
    n7b = load(HERE / "rerun_7b_node.json")
    wrec = load(E / "experiments/A17/7c/w_unchanged_7c.json")
    w_now = {}
    for recorded in wrec["w_files"]:
        rel = recorded.split("W/", 1)[1]
        actual = hashlib.sha256((W / rel).read_bytes()).hexdigest()
        w_now[recorded] = {
            "actual_sha256": actual,
            "expected_sha256": wrec["w_files"][recorded]["sha256_7a"],
            "unchanged": actual == wrec["w_files"][recorded]["sha256_7a"],
        }
    a18_7a = load(E / "reports/acceptance/A18_batch7_7a_round1/batch7_7a_result.json")
    a18_7b = load(E / "reports/acceptance/A18_batch7_7b_round1/batch7_7b_result.json")
    a18_7c_dir = E / "reports/acceptance/A18_batch7_7c_round1"
    a18_7c = a18_7c_dir.exists()
    inv = load(E / "experiments/A00/batch6_integration/algorithm_inventory.json")
    manifest_log = HERE / "A17_7c_manifest_check.log"
    manifest_ok = manifest_log.exists() and all(
        line.endswith(": OK") for line in manifest_log.read_text().splitlines()
    )
    source = load(E / "models/bundles/bundle_index.json")
    baseline = load(HERE / "batch8_baseline_digest.v1.json")
    no_scale = load(HERE / "no_scale_chain_audit.json")

    checks = {
        "batch7_prepare_revalidated": prep["all_checks_ok"] is True,
        "all_18_algorithm_entries_present": inv["all_entry_points_resolve"] is True,
        "a17_python_tests_pass": a17py["failures"] == 0 and a17py["errors"] == 0 and a17py["tests"] == 22,
        "node_tests_65_pass": (node_tests, node_pass, node_fail) == (65, 65, 0),
        "parity_7a_86": p7a["total_checks"] == p7a["passed"] == 86 and p7a["failed"] == 0,
        "parity_7b_29": p7b["total_checks"] == p7b["passed"] == 29 and p7b["failed"] == 0,
        "parity_7c_23": p7c["total_checks"] == p7c["passed"] == 23 and p7c["failed"] == 0,
        "mode_7c_30_pass": m7c["summary"]["total_checks"] == m7c["summary"]["passed"] == 30
        and m7c["summary"]["failed"] == 0,
        "shadow_7b_zero_writes": (
            n7b["runtime_mode"] == "shadow"
            and n7b["read_only"] is True
            and n7b["stats"]["blocksDecoded"] == 75
            and n7b["stats"]["acceptedSteps"] == 75
            and n7b["stats"]["boxes"] == 75
            and n7b["stats"]["candidates"] == 1
            and all(n7b["stats"].get(k, 0) == 0 for k in
                    ("ledgerWrites", "countWrites", "promptWrites", "audioCalls"))
        ),
        "production_takeover_closed": (
            m7c["production_qualified_paths"] == []
            and m7c["summary"]["ok"] is True
            and m7c["testOnlyHarness"] is True
        ),
        "w_core_files_unchanged": all(v["unchanged"] for v in w_now.values())
        and wrec["all_unchanged"] is True,
        "a17_current_manifest_137_ok": manifest_ok and sum(1 for _ in manifest_log.open()) == 137,
        "a19_not_included": baseline["versions"]["a19_included"] is False
        and load(E / "experiments/A00/batch7_prepare/contract_dependency_status.v1.json")["a19_included"] is False,
        "bundle_index_8_real_2_fixture": source["bundle_count"] == 8 and source["fixture_count"] == 2,
        "baseline_digest_written": baseline["schema_version"] == "a00.batch7.batch8_baseline_digest.v1",
        "no_scale_chain_audit_recorded": no_scale["a19_included"] is False
        and no_scale["full_no_scale_chain_complete"] is False,
        "python_excluding_stale_1294": excl["tests"] == 1294 and excl["failures"] == 0,
        "test_partition": (a17py["tests"], all_tests["tests"], all_tests["failures"])
        == (22, 1295, 1),
    }
    payload = {
        "audit": "A00-B7-I1 batch-seven integration / 7C / overall review",
        "all_ok": bool(all(checks.values()) and all_tests["failures"] == 0),
        "scope_checks_ok": all(checks.values()),
        "full_suite_ok": all_tests["failures"] == 0 and all_tests["errors"] == 0,
        "status": "BLOCKED_BY_A11_STALE_PIN_AND_7C_ACCEPTANCE_NOT_RUN",
        "first_divergence": {
            "nodeid": all_tests["failure_details"][0]["nodeid"] if all_tests["failure_details"] else None,
            "owner": "A11",
            "location": "tests/unit/A11/test_a11_batch5_integration.py:83-84",
            "failure": "assert 'A09-B6-R1' == 'A09-B5-R1'",
            "classification": "stale_A09_version_pin_not_business_regression",
            "next_action": "A11 refresh the old A09 pin or assert capability; A00 does not edit A11.",
        },
        "versions": {
            "A17_7a": "A17-B7A-R1",
            "A17_7b": "A17-B7B-R1",
            "A17_7c": "A17-B7C-R1",
            "contract": "1.0.0",
            "node": "v24.15.0",
            "python": "3.13.9",
            "A16_threshold_source": "A16-CFG-B6-R2",
            "a19_included": False,
        },
        "checks": checks,
        "tests": {
            "python_all": all_tests,
            "python_excluding_a11_stale": excl,
            "python_A17": a17py,
            "node": {"tests": node_tests, "passed": node_pass, "failed": node_fail},
        },
        "node_outputs": {
            "7a": p7a,
            "7b": p7b,
            "7c": p7c,
            "7c_mode": m7c["summary"],
            "7b_stats": n7b["stats"],
            "7b_final": n7b["final"],
            "7b_not_in_js_scope": load(HERE / "rerun_7b_parity.json").get("not_in_js_scope"),
        },
        "rollback": {
            "production_qualified_paths": m7c["production_qualified_paths"],
            "testOnlyHarness": m7c["testOnlyHarness"],
            "checks": {
                name: next(c["ok"] for c in m7c["checks"] if c["id"] == name)
                for name in (
                    "rollback_returns_to_previous_shadow",
                    "after_rollback_outlets_not_called",
                    "old_session_readable_after_rollback",
                    "rollback_from_shadow_closes",
                    "rollback_when_closed_throws",
                    "re_takeover_still_requires_explicit",
                    "takeover_needs_explicit_true",
                )
            },
            "meaning": "rollback was verified only in the explicit testOnly fixture state machine; production takeover remains fail-closed (no qualified path).",
        },
        "w_original_app": {
            "audited_root": str(W),
            "files": w_now,
            "patch_dry_run": {
                name: {"exit_code": v.get("exit_code"), "applied": v.get("applied")}
                for name, v in wrec.get("patch_dry_run", {}).items()
            },
            "scope": "A17-audited 5 W studio core files; patch files not applied",
        },
        "overall_acceptance": {
            "decision": "not_complete_pending_A18_7C_and_JS_A09_A11_A16_ports",
            "a18_7a": a18_7a["summary"],
            "a18_7b": a18_7b["summary"],
            "a18_7b_full_complete": a18_7b["full_7b_complete"],
            "a18_7b_verdict": a18_7b["full_7b_verdict"],
            "a18_7c_acceptance_present": a18_7c,
            "A17_final_claim_boundary": "7C prompt layer testable / production takeover closed; JS A09/A11 and A16 reference/review/update not ported",
        },
        "baseline_digest_file": "batch8_baseline_digest.v1.json",
        "no_scale_chain": {
            "file": "no_scale_chain_audit.json",
            "full_no_scale_chain_complete": no_scale["full_no_scale_chain_complete"],
            "why_not_complete": no_scale["why_not_complete"],
        },
        "baseline_summary": {
            "fixed_replay_sha256": baseline["inputs"]["fixed_replay"]["sha256"],
            "bundle_index_sha256": baseline["models"]["bundle_index"]["sha256"],
            "bundle_count": baseline["models"]["bundle_count"],
            "configs": {k: v["sha256"] for k, v in baseline["parameters"].items()
                        if isinstance(v, dict) and "sha256" in v},
        },
    }
    (HERE / "integration_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps({
        "all_ok": payload["all_ok"],
        "scope_checks_ok": payload["scope_checks_ok"],
        "full_suite_ok": payload["full_suite_ok"],
        "checks": checks,
        "tests": {"python_all": all_tests["tests"], "fail": all_tests["failures"],
                  "node": node_tests},
        "status": payload["status"],
    }, ensure_ascii=False, indent=2))
    # This script records an open failure rather than hiding it.  Its own run
    # is successful when the evidence file is written; callers must read
    # all_ok/full_suite_ok rather than treat exit 0 as a green result.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
