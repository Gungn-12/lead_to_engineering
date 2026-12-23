#!/usr/bin/env python3
"""A17 7A · final verification: run all A17 commands, capture exit codes/logs,
clean the JS-test temp dir, and write the A17 file_manifest.sha256.

Writes only inside configs/A17, deployment, experiments/A17, models/bundles,
tests/unit/A17, docs/modules/A17.md, reports/handoff/A17_交接报告.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A17/7a"

ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def run(name: str, cmd: list[str], log_name: str):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(E), env=ENV, capture_output=True, text=True, timeout=900)
    dt = time.time() - t0
    (OUT / log_name).write_text(p.stdout + p.stderr, encoding="utf-8")
    entry = {
        "name": name,
        "cmd": cmd,
        "exit_code": p.returncode,
        "seconds": round(dt, 3),
        "log": f"experiments/A17/7a/{log_name}",
        "stdout_tail": p.stdout[-500:],
        "stderr_tail": p.stderr[-500:],
    }
    print(name, "exit", p.returncode, f"{dt:.2f}s")
    return entry


def main() -> int:
    # remove JS-test temp leftovers (own directory only)
    tmp = OUT / "tmp_js_tests"
    if tmp.exists():
        shutil.rmtree(tmp)

    steps = []
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "export_check_7a.log"))
    steps.append(run("node_parity", ["node", "deployment/cli/run_parity_7a.mjs"], "node_parity_7a_run.log"))
    steps.append(run("real_threshold", ["node", "deployment/cli/real_threshold_parity_7a.mjs"], "real_threshold_parity_7a.log"))
    steps.append(
        run("demo_first_divergence", ["node", "deployment/cli/demo_first_divergence_7a.mjs"], "first_divergence_demo.log")
    )
    steps.append(
        run(
            "node_test",
            [
                "node",
                "--test",
                "deployment/tests/01_bundle_loader.test.mjs",
                "deployment/tests/02_parity.test.mjs",
                "deployment/tests/03_numerics.test.mjs",
            ],
            "node_test_7a.log",
        )
    )
    steps.append(
        run(
            "pytest",
            [
                "python3",
                "-B",
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "tests/unit/A17/",
                "-q",
                "--junitxml=experiments/A17/7a/pytest_7a.xml",
            ],
            "pytest_7a.log",
        )
    )

    node_v = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    py_v = sys.version.split()[0]
    result = {
        "schema_version": "a17.7a.final_verification.v1",
        "owner": "A17",
        "delivery_version": "A17-B7A-R1",
        "node_version": node_v,
        "python_version": py_v,
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps),
        "steps": steps,
    }
    (OUT / "final_verification_7a.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # ---- file manifest across all A17-authorized paths ----
    roots = [
        "configs/A17",
        "deployment",
        "experiments/A17",
        "models/bundles",
        "tests/unit/A17",
    ]
    single = ["docs/modules/A17.md", "reports/handoff/A17_交接报告.md"]
    files: list[Path] = []
    for r in roots:
        base = E / r
        if base.exists():
            files.extend(p for p in base.rglob("*") if p.is_file())
    for s in single:
        p = E / s
        if p.exists():
            files.append(p)
    files = sorted(set(files))
    manifest_path = OUT / "file_manifest.sha256"
    lines = []
    for p in files:
        if p.resolve() == manifest_path.resolve():
            continue
        rel = p.relative_to(E).as_posix()
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{digest}  {rel}")
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("file_manifest entries:", len(lines))
    print(json.dumps({"all_exit_zero": result["all_exit_zero"]}, ensure_ascii=False))
    return 0 if result["all_exit_zero"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
