#!/usr/bin/env python3
"""A00-B6-I1 top-level integration audit for batch six."""

from __future__ import annotations

import importlib.metadata as metadata
import json
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _junit(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    if suite is None:
        raise AssertionError(f"no testsuite in {path}")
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
        "timestamp": suite.attrib.get("timestamp"),
        "failure_details": failures,
    }


def main() -> int:
    if str(E) not in sys.path:
        sys.path.insert(0, str(E))
    import smartmuscle
    import smartmuscle.coaching as coaching
    import smartmuscle.coordination as coordination
    import smartmuscle.performance as performance
    import smartmuscle.repetitions as repetitions

    inventory = _json(HERE / "algorithm_inventory.json")
    scenario = _json(HERE / "scenario_order_audit.json")
    prior_h = _json(E / "experiments/A00/batch4_integration/historical_h01_h07_audit.json")

    roles = ("a14", "a15", "a16", "a09")
    role_tests = {role: _junit(HERE / f"test_results_{role}.xml") for role in roles}
    all_tests = _junit(HERE / "test_results_all.xml")
    all_excl = _junit(HERE / "test_results_all_excluding_a11_stale.xml")
    prior = _junit(HERE / "test_results_prior_excluding_a11_stale.xml")
    role_sum = sum(item["tests"] for item in role_tests.values())
    partition_ok = (
        role_sum + prior["tests"] == 1234
        and all_tests["tests"] == 1235
        and all_tests["failures"] == 1
        and all_excl["tests"] == 1234
        and all_excl["failures"] == 0
    )
    full_suite_ok = all_tests["failures"] == 0 and all_tests["errors"] == 0
    failure_node = (
        all_tests["failure_details"][0]["nodeid"]
        if all_tests["failure_details"] else None
    )

    manifest_files = {
        "A09": HERE / "A09_manifest_check.log",
        "A14": HERE / "A14_manifest_check.log",
        "A15": HERE / "A15_manifest_check.log",
        "A16_round2": HERE / "A16_round2_manifest_check.log",
    }
    manifest_summary = {}
    for name, path in manifest_files.items():
        lines = path.read_text(encoding="utf-8").splitlines()
        manifest_summary[name] = {
            "log": str(path.relative_to(E)),
            "files": len(lines),
            "ok": all(line.endswith(": OK") for line in lines),
        }

    pyproject = tomllib.loads((E / "pyproject.toml").read_text(encoding="utf-8"))
    dependencies = list(pyproject["project"]["dependencies"])
    required = ("jsonschema", "numpy", "scikit-learn", "joblib")
    dependency_ok = {
        name: any(dep.split(";")[0].strip().startswith(name) for dep in dependencies)
        for name in required
    }
    installed = {
        name: metadata.version(name)
        for name in ("jsonschema", "numpy", "scikit-learn", "joblib", "pytest")
    }

    checks = {
        "dependencies_declared": all(dependency_ok.values()),
        "algorithm_01_18_entries": inventory["all_entry_points_resolve"],
        "scenario_and_write_order_checks": scenario["all_checks_ok"],
        "prior_H01_H07_still_ok": prior_h["all_ok"] is True,
        "new_role_tests_all_pass": all(
            item["failures"] == 0 and item["errors"] == 0 for item in role_tests.values()
        ),
        "all_current_manifests_pass": all(
            item["ok"] for item in manifest_summary.values()
        ),
        "test_partition": partition_ok,
        "all_suite_excluding_known_stale_pass": all_excl["failures"] == 0,
    }
    expected_failure = (
        "tests.unit.A11.test_a11_batch5_integration::"
        "test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route"
    )
    payload = {
        "audit": "A00-B6-I1 batch-six integration",
        "all_ok": bool(full_suite_ok and all(checks.values())),
        "scope_checks_ok": all(checks.values()),
        "full_suite_ok": full_suite_ok,
        "status": "BLOCKED_BY_STALE_A11_A09_VERSION_PIN"
        if not full_suite_ok else "pass",
        "first_divergence": {
            "owner": "A11",
            "nodeid": failure_node,
            "is_expected_known": failure_node == expected_failure,
            "failure": "assert 'A09-B6-R1' == 'A09-B5-R1'",
            "location": "tests/unit/A11/test_a11_batch5_integration.py:83 (duplicate at :84)",
            "cause": "A09-B6-R1 correctly bumped MODULE_VERSION for A15 receipt integration; A11-B5 test still pins the old A09 version.",
            "classification": "stale_version_pin_in_A11_test_not_business_regression",
            "next_action": "A11 must refresh its A09 version pin (or compare capability/interface, not old version); A00 does not edit A11.",
        },
        "versions": {
            "smartmuscle": getattr(smartmuscle, "__version__", None),
            "contract": getattr(smartmuscle, "__contract_version__", None),
            "A09": getattr(repetitions, "MODULE_VERSION", None),
            "A14": getattr(performance, "MODULE_VERSION", None),
            "A15": getattr(coordination, "ALGORITHM_VERSION", None),
            "A16": getattr(coaching, "MODULE_VERSION", None),
        },
        "dependencies": {
            "declared": dependencies,
            "required_declared": dependency_ok,
            "installed": installed,
            "package_include": pyproject["tool"]["setuptools"]["packages"]["find"]["include"],
        },
        "checks": checks,
        "tests": {
            "roles": role_tests,
            "prior_excluding_a11_stale": prior,
            "all": all_tests,
            "all_excluding_a11_stale": all_excl,
            "role_sum": role_sum,
            "role_plus_prior": role_sum + prior["tests"],
        },
        "file_manifests": manifest_summary,
        "algorithm_inventory": {
            "file": "algorithm_inventory.json",
            "count": inventory["algorithm_count"],
            "all_entries_resolve": inventory["all_entry_points_resolve"],
        },
        "scenario_review": {
            "file": "scenario_order_audit.json",
            "all_checks_ok": scenario["all_checks_ok"],
            "scenario_A_status": scenario["scenarios"]["A"]["end_to_end_status"],
            "scenario_B_status": scenario["scenarios"]["B"]["end_to_end_status"],
            "not_claimed_accepted": scenario["scenarios"]["independently_accepted"] is False,
            "prompt_reference_write_order": scenario["prompt_reference_write_order"][
                "normal_cycle"
            ]["order"],
        },
        "prior_historical_H01_H07": {
            "source": "experiments/A00/batch4_integration/historical_h01_h07_audit.json",
            "all_ok": prior_h["all_ok"],
            "rows": prior_h["rows"],
        },
        "evidence": {
            "algorithm_inventory": "algorithm_inventory.json",
            "scenario_order": "scenario_order_audit.json",
            "upstream_snapshot": "upstream_snapshot_b6.sha256",
        },
    }
    (HERE / "integration_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "all_ok": payload["all_ok"],
        "scope_checks_ok": payload["scope_checks_ok"],
        "full_suite_ok": payload["full_suite_ok"],
        "checks": checks,
        "first_divergence": payload["first_divergence"],
        "versions": payload["versions"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
