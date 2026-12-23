#!/usr/bin/env python3
"""A00-B4-I1 top-level integration audit for A09/A10/A11/A05-B4."""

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


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _junit(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    if suite is None:
        raise AssertionError(f"no testsuite in {path}")
    return {
        "file": str(path.relative_to(E)),
        "tests": int(suite.attrib["tests"]),
        "failures": int(suite.attrib["failures"]),
        "errors": int(suite.attrib["errors"]),
        "skipped": int(suite.attrib["skipped"]),
        "time_s": float(suite.attrib["time"]),
        "timestamp": suite.attrib.get("timestamp"),
    }


def main() -> int:
    if str(E) not in sys.path:
        sys.path.insert(0, str(E))
    import smartmuscle
    import smartmuscle.acquisition as acquisition
    import smartmuscle.calibration as calibration
    import smartmuscle.classification as classification
    import smartmuscle.detection as detection
    import smartmuscle.emg_quality as quality
    import smartmuscle.phase as phase
    import smartmuscle.repetitions as repetitions

    pyproject = tomllib.loads((E / "pyproject.toml").read_text(encoding="utf-8"))
    dependencies = list(pyproject["project"]["dependencies"])
    required = (
        "jsonschema",
        "numpy",
        "scikit-learn",
        "joblib",
    )
    dependency_ok = {
        name: any(dep.split(";")[0].strip().startswith(name) for dep in dependencies)
        for name in required
    }
    installed = {
        name: metadata.version(name)
        for name in ("jsonschema", "numpy", "scikit-learn", "joblib", "pytest")
    }
    # pandas is used only by an A10 reproduction script in this batch, not by
    # a production module.  Record its installed version separately.
    try:
        installed["pandas_reproduction_only"] = metadata.version("pandas")
    except metadata.PackageNotFoundError:
        installed["pandas_reproduction_only"] = None

    e2e = _json(HERE / "end_to_end_session_audit.json")
    hist = _json(HERE / "historical_h01_h07_audit.json")
    model_manifest = _json(HERE / "model_manifest_audit.json")
    tests = {
        "all": _junit(HERE / "test_results_all.xml"),
        "a09": _junit(HERE / "test_results_a09.xml"),
        "a10": _junit(HERE / "test_results_a10.xml"),
        "a11": _junit(HERE / "test_results_a11.xml"),
        "a05": _junit(HERE / "test_results_a05.xml"),
        "prior": _junit(HERE / "test_results_prior.xml"),
    }
    all_pass = all(
        item["failures"] == 0 and item["errors"] == 0 for item in tests.values()
    )
    partition_sum = (
        tests["a09"]["tests"]
        + tests["a10"]["tests"]
        + tests["a11"]["tests"]
        + tests["a05"]["tests"]
        + tests["prior"]["tests"]
    )
    test_partition_ok = partition_sum == tests["all"]["tests"] == 625
    versions = {
        "smartmuscle": getattr(smartmuscle, "__version__", None),
        "contract": getattr(smartmuscle, "__contract_version__", None),
        "A05_runtime_module": getattr(quality, "MODULE_VERSION", None),
        "A05_batch4_delivery": model_manifest["a05"]["manifests"]["auto"][
            "delivery_version"
        ],
        "A09": getattr(repetitions, "MODULE_VERSION", None),
        "A10": getattr(classification, "MODULE_VERSION", None),
        "A11": getattr(phase, "MODULE_VERSION", None),
        "A02": getattr(acquisition, "__version__", None),
        "A04": getattr(calibration, "__version__", None),
        "A08": getattr(detection, "MODULE_VERSION", None),
    }
    payload = {
        "audit": "A00-B4-I1 batch-four integration",
        "all_ok": bool(
            e2e["all_ok"]
            and hist["all_ok"]
            and model_manifest["all_ok"]
            and all_pass
            and test_partition_ok
            and all(dependency_ok.values())
        ),
        "versions": versions,
        "dependencies": {
            "declared": dependencies,
            "required_declared": dependency_ok,
            "installed": installed,
            "package_include": pyproject["tool"]["setuptools"]["packages"]["find"][
                "include"
            ],
        },
        "checks": {
            "end_to_end_session": e2e["all_ok"],
            "historical_h01_h07": hist["all_ok"],
            "model_manifests": model_manifest["all_ok"],
            "tests_all_pass": all_pass,
            "tests_partition_625": test_partition_ok,
            "dependencies_declared": all(dependency_ok.values()),
        },
        "end_to_end_stages": {
            key: value["ok"] for key, value in e2e["stages"].items()
        },
        "h01_h07": {key: value["ok"] for key, value in hist["rows"].items()},
        "tests": tests,
        "test_partition_sum": partition_sum,
        "evidence_files": {
            name: str((HERE / name).relative_to(E))
            for name in (
                "end_to_end_session_audit.json",
                "historical_h01_h07_audit.json",
                "model_manifest_audit.json",
            )
        },
    }
    (HERE / "integration_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "all_ok": payload["all_ok"],
                "checks": payload["checks"],
                "versions": versions,
                "test_partition_sum": partition_sum,
            },
            ensure_ascii=False,
        )
    )
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
