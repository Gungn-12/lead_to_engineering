#!/usr/bin/env python3
"""A17 7B · final verification: run all 7B commands, capture exit codes/logs,
check W files unchanged, patch dry-run, and write file_manifest_7b.sha256.

Writes only under A17-authorized paths.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A17/7b"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def run(name: str, cmd: list[str], log_name: str, cwd: Path | None = None):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(cwd or E), env=ENV, capture_output=True, text=True, timeout=900)
    dt = time.time() - t0
    (OUT / log_name).write_text(p.stdout + p.stderr, encoding="utf-8")
    entry = {
        "name": name,
        "cmd": cmd,
        "exit_code": p.returncode,
        "seconds": round(dt, 3),
        "log": f"experiments/A17/7b/{log_name}",
        "stdout_tail": p.stdout[-400:],
        "stderr_tail": p.stderr[-400:],
    }
    print(name, "exit", p.returncode, f"{dt:.2f}s")
    return entry


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    steps = []
    steps.append(
        run(
            "build_reference",
            ["python3", "-B", "experiments/A17/7b/build_7b_reference.py"],
            "build_7b_reference.log",
        )
    )
    steps.append(
        run("node_7b_parity", ["node", "deployment/cli/run_7b_parity.mjs"], "run_7b_parity.log")
    )
    steps.append(
        run(
            "local_injection",
            ["python3", "-B", "experiments/A17/7b/verify_local_injection_7b.py"],
            "local_injection_7b.log",
        )
    )
    steps.append(
        run("regression_7a_parity", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "regression_7a_parity_7b.log")
    )
    steps.append(
        run("regression_export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "regression_export_check_7b.log")
    )
    test_files = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_7b", ["node", "--test", *test_files], "node_test_7b.log"))
    steps.append(
        run(
            "pytest_7b",
            [
                "python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q",
                "--junitxml=experiments/A17/7b/pytest_7b.xml",
            ],
            "pytest_7b.log",
        )
    )

    # ---- W unchanged + patch dry-run ----
    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    w_keys = [k for k in audit7a["file_hashes"] if k.startswith("W/")]
    w_now = {}
    for key in w_keys:
        name = key.split("/")[-1]
        p = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio") / name
        w_now[key] = {
            "sha256_7a": audit7a["file_hashes"][key],
            "sha256_now": sha_file(p),
            "unchanged": sha_file(p) == audit7a["file_hashes"][key],
        }
    patch_rel = "第一轮算法实现/deployment/patches/w_shadow_wiring.proposed.patch"
    p_dry = subprocess.run(
        [
            "git", "apply", "--check", "--verbose",
            "--directory=工程文档/1. 软件部分/SmartMuscle-source",
            patch_rel,
        ],
        cwd=str(E.parent), capture_output=True, text=True, timeout=120,
    )
    wdoc = {
        "schema_version": "a17.7b.w_unchanged_check.v1",
        "w_files": w_now,
        "all_unchanged": all(v["unchanged"] for v in w_now.values()),
        "patch_path": "deployment/patches/w_shadow_wiring.proposed.patch",
        "patch_applied": False,
        "patch_dry_run_exit_code": p_dry.returncode,
        "patch_dry_run_output": (p_dry.stdout + p_dry.stderr)[-800:],
    }
    (OUT / "w_unchanged_7b.json").write_text(json.dumps(wdoc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    node_v = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    result = {
        "schema_version": "a17.7b.final_verification.v1",
        "owner": "A17",
        "delivery_version": "A17-B7B-R1",
        "node_version": node_v,
        "python_version": sys.version.split()[0],
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps) and p_dry.returncode == 0,
        "steps": steps,
        "w_unchanged": wdoc["all_unchanged"],
        "patch_dry_run_exit_code": p_dry.returncode,
    }
    (OUT / "final_verification_7b.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # ---- file manifest across all A17-authorized paths ----
    roots = ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]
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
    manifest_path = OUT / "file_manifest_7b.sha256"
    lines = []
    for p in files:
        if p.resolve() == manifest_path.resolve():
            continue
        rel = p.relative_to(E).as_posix()
        lines.append(f"{sha_file(p)}  {rel}")
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("file_manifest_7b entries:", len(lines))
    print(json.dumps({"all_exit_zero": result["all_exit_zero"], "w_unchanged": wdoc["all_unchanged"]}, ensure_ascii=False))
    return 0 if result["all_exit_zero"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
