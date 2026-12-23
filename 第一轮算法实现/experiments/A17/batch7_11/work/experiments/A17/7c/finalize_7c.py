#!/usr/bin/env python3
"""A17 7C · final verification: run 7C commands, regressions, W unchanged,
patch dry-run, and write file_manifest_7c.sha256."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A17/7c"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def run(name, cmd, log_name, cwd=None):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(cwd or E), env=ENV, capture_output=True, text=True, timeout=900)
    dt = time.time() - t0
    (OUT / log_name).write_text(p.stdout + p.stderr, encoding="utf-8")
    entry = {
        "name": name, "cmd": cmd, "exit_code": p.returncode, "seconds": round(dt, 3),
        "log": f"experiments/A17/7c/{log_name}", "stdout_tail": p.stdout[-400:], "stderr_tail": p.stderr[-400:],
    }
    print(name, "exit", p.returncode, f"{dt:.2f}s")
    return entry


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    steps = []
    steps.append(run("build_reference", ["python3", "-B", "experiments/A17/7c/build_7c_reference.py"], "build_7c_reference.log"))
    steps.append(run("node_7c_prompt_parity", ["node", "deployment/cli/run_7c_parity.mjs"], "run_7c_parity.log"))
    steps.append(run("node_7c_mode_check", ["node", "deployment/cli/run_7c_mode_check.mjs"], "run_7c_mode_check.log"))
    steps.append(run("regression_7b_parity", ["node", "deployment/cli/run_7b_parity.mjs"], "regression_7b_parity_7c.log"))
    steps.append(run("regression_7b_local_injection", ["python3", "-B", "experiments/A17/7b/verify_local_injection_7b.py"], "regression_local_injection_7b_7c.log"))
    steps.append(run("regression_7a_parity", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "regression_7a_parity_7c.log"))
    steps.append(run("regression_export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "regression_export_check_7c.log"))
    test_files = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_7c", ["node", "--test", *test_files], "node_test_7c.log"))
    steps.append(run("pytest_7c", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q", "--junitxml=experiments/A17/7c/pytest_7c.xml"], "pytest_7c.log"))

    # W unchanged + patch dry-runs (not applied)
    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wfiles = {}
    for key, val in audit7a["file_hashes"].items():
        if not key.startswith("W/"):
            continue
        name = key.split("/")[-1]
        now = sha_file(wbase / name)
        wfiles[key] = {"sha256_7a": val, "sha256_now": now, "unchanged": now == val}
    patch_checks = {}
    for patch in [
        "第一轮算法实现/deployment/patches/w_shadow_wiring.proposed.patch",
        "第一轮算法实现/deployment/patches/w_prompt_takeover_wiring.proposed.patch",
    ]:
        p = subprocess.run(
            ["git", "apply", "--check", "--verbose", "--directory=工程文档/1. 软件部分/SmartMuscle-source", patch],
            cwd=str(E.parent), capture_output=True, text=True, timeout=120,
        )
        patch_checks[patch.split("/")[-1]] = {
            "exit_code": p.returncode, "applied": False, "output_tail": (p.stdout + p.stderr)[-500:],
        }
    wdoc = {
        "schema_version": "a17.7c.w_unchanged_check.v1",
        "w_files": wfiles,
        "all_unchanged": all(v["unchanged"] for v in wfiles.values()),
        "patch_dry_run": patch_checks,
    }
    (OUT / "w_unchanged_7c.json").write_text(json.dumps(wdoc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    node_v = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    result = {
        "schema_version": "a17.7c.final_verification.v1",
        "owner": "A17", "delivery_version": "A17-B7C-R1",
        "node_version": node_v, "python_version": sys.version.split()[0],
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps) and all(v["exit_code"] == 0 for v in patch_checks.values()),
        "steps": steps,
        "w_unchanged": wdoc["all_unchanged"],
        "patch_dry_run_exit_codes": {k: v["exit_code"] for k, v in patch_checks.items()},
    }
    (OUT / "final_verification_7c.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    roots = ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]
    single = ["docs/modules/A17.md", "reports/handoff/A17_交接报告.md"]
    files = []
    for r in roots:
        base = E / r
        if base.exists():
            files.extend(p for p in base.rglob("*") if p.is_file())
    for s in single:
        files.append(E / s)
    files = sorted(set(files))
    manifest_path = OUT / "file_manifest_7c.sha256"
    lines = []
    for p in files:
        if p.resolve() == manifest_path.resolve():
            continue
        lines.append(f"{sha_file(p)}  {p.relative_to(E).as_posix()}")
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("file_manifest_7c entries:", len(lines))
    print(json.dumps({"all_exit_zero": result["all_exit_zero"], "w_unchanged": wdoc["all_unchanged"]}, ensure_ascii=False))
    return 0 if result["all_exit_zero"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
