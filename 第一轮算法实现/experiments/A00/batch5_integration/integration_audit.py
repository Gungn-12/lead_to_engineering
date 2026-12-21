#!/usr/bin/env python3
"""A00-B5-I1 top-level integration audit of the fifth batch."""

from __future__ import annotations

import importlib.metadata as metadata
import importlib.util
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
    import smartmuscle.alignment as alignment
    import smartmuscle.classification as classification
    import smartmuscle.emg_features as emg_features
    import smartmuscle.orientation as orientation
    import smartmuscle.phase as phase
    import smartmuscle.repetitions as repetitions
    import smartmuscle.vision as vision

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
    installed["vqf"] = (
        metadata.version("vqf") if importlib.util.find_spec("vqf") is not None else None
    )
    installed["pandas_reproduction_only"] = (
        metadata.version("pandas") if importlib.util.find_spec("pandas") is not None else None
    )

    mdf = _json(HERE / "three_mdf_timeaxis_range_audit.json")
    chain = _json(HERE / "real_upstream_chain_audit.json")
    model_manifest = _json(HERE / "model_manifest_audit.json")
    prior_h = _json(E / "experiments/A00/batch4_integration/historical_h01_h07_audit.json")

    roles = ("a06", "a07", "a09", "a10", "a11", "a12", "a13")
    role_tests = {role: _junit(HERE / f"test_results_{role}.xml") for role in roles}
    all_tests = _junit(HERE / "test_results_all.xml")
    all_excl = _junit(HERE / "test_results_all_excluding_a18_stale.xml")
    prior = _junit(HERE / "test_results_prior_excluding_a18_stale.xml")
    upstream_links = _junit(HERE / "test_results_upstream_links.xml")
    role_sum = sum(item["tests"] for item in role_tests.values())
    partition_ok = (
        role_sum + prior["tests"] == 959
        and all_tests["tests"] == 960
        and all_tests["failures"] == 1
        and all_excl["tests"] == 959
        and all_excl["failures"] == 0
    )
    full_suite_ok = all_tests["failures"] == 0 and all_tests["errors"] == 0
    stale_failure = (
        all_tests["failure_details"][0]["nodeid"]
        if all_tests["failure_details"]
        else None
    )
    expected_stale = (
        "tests.unit.A18.test_batch4_acceptance::test_batch4_known_a09_notice_defect_minimal"
    )

    manifest_logs = {
        role: HERE / f"{role.upper()}_manifest_check.log"
        for role in ("A06", "A07", "A09", "A12", "A13")
    }
    manifest_logs["A10_batch5"] = HERE / "A10_batch5_manifest_check.log"
    manifest_logs["A11_batch5"] = HERE / "A11_batch5_manifest_check.log"
    file_manifest_summary = {}
    for name, path in manifest_logs.items():
        lines = path.read_text(encoding="utf-8").splitlines()
        file_manifest_summary[name] = {
            "log": str(path.relative_to(E)),
            "files": len(lines),
            "ok": all(line.endswith(": OK") for line in lines),
        }

    checks = {
        "dependencies_declared": all(dependency_ok.values()),
        "three_mdf_profiles": mdf["all_ok"],
        "time_axis_isolation": mdf["time_axis"]["ok"],
        "rom_statistics": mdf["rom_statistics"]["ok"],
        "real_upstream_chain": chain["all_ok"],
        "model_manifest_b5": model_manifest["all_ok"],
        "prior_H01_H07_still_ok": prior_h["all_ok"] is True,
        "new_role_tests_all_pass": all(
            item["failures"] == 0 and item["errors"] == 0 for item in role_tests.values()
        ),
        "targeted_upstream_links_pass": upstream_links["failures"] == 0,
        "test_partition": partition_ok,
        "all_suite_excluding_known_stale_pass": all_excl["failures"] == 0,
        "all_current_manifests_pass": all(
            item["ok"] for item in file_manifest_summary.values()
        ),
    }
    payload = {
        "audit": "A00-B5-I1 batch-five integration",
        "all_ok": bool(all(full_suite_ok for _ in [0]) and all(checks.values())),
        "scope_checks_ok": all(checks.values()),
        "full_suite_ok": full_suite_ok,
        "status": "BLOCKED_BY_STALE_A18_ACCEPTANCE_TEST" if not full_suite_ok else "pass",
        "first_divergence": {
            "owner": "A18",
            "nodeid": stale_failure,
            "expected_by_old_test": "A09 RecomputeNotice.to_a00_notice_has_affected_ids is False",
            "actual_now": "A09-B5-R1 fixed it to True; A18-B4 acceptance datum is stale",
            "classification": "stale_acceptance_test_not_product_regression",
            "next_action": "A18 must refresh batch4 acceptance data/tests; A00 does not edit A18 files.",
        } if not full_suite_ok else None,
        "versions": {
            "smartmuscle": getattr(smartmuscle, "__version__", None),
            "contract": getattr(smartmuscle, "__contract_version__", None),
            "A06": getattr(orientation, "__version__", None),
            "A07": getattr(emg_features, "MODULE_VERSION", None),
            "A09": getattr(repetitions, "MODULE_VERSION", None),
            "A10": getattr(classification, "MODULE_VERSION", None),
            "A11": getattr(phase, "MODULE_VERSION", None),
            "A12": getattr(alignment, "MODULE_VERSION", None),
            "A13": getattr(vision, "MODULE_VERSION", None),
        },
        "dependencies": {
            "declared": dependencies,
            "required_declared": dependency_ok,
            "installed": installed,
            "vqf_availability": orientation.vqf_availability(),
            "package_include": pyproject["tool"]["setuptools"]["packages"]["find"]["include"],
        },
        "checks": checks,
        "tests": {
            "roles": role_tests,
            "prior_excluding_a18_stale": prior,
            "all": all_tests,
            "all_excluding_a18_stale": all_excl,
            "targeted_upstream_links": upstream_links,
            "role_sum": role_sum,
            "role_plus_prior": role_sum + prior["tests"],
        },
        "file_manifests": file_manifest_summary,
        "prior_historical_H01_H07": {
            "source": "experiments/A00/batch4_integration/historical_h01_h07_audit.json",
            "all_ok": prior_h["all_ok"],
            "rows": prior_h["rows"],
        },
        "evidence": {
            "mdf_time_axis_rom": "three_mdf_timeaxis_range_audit.json",
            "real_upstream_chain": "real_upstream_chain_audit.json",
            "model_manifest": "model_manifest_audit.json",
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
        "versions": payload["versions"],
    }, ensure_ascii=False))
    # Exit 0 for successfully recorded integration evidence; status exposes the
    # one external stale-test failure rather than hiding it.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

