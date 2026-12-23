#!/usr/bin/env python3
"""A17 round-2 · rerun reference/parity/tests/regressions and write the manifest."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/round2"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def run(name, cmd, log, env_extra=None, timeout=900):
    env = dict(ENV)
    if env_extra:
        env.update(env_extra)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(E), env=env, capture_output=True, text=True, timeout=timeout)
    dt = round(time.time() - t0, 3)
    logp = R / log
    logp.parent.mkdir(parents=True, exist_ok=True)
    logp.write_text(p.stdout + p.stderr, encoding="utf-8")
    e = {"name": name, "cmd": cmd, "env_extra": env_extra or {}, "exit_code": p.returncode,
         "seconds": dt, "log": str(logp.relative_to(E)), "stdout_tail": p.stdout[-300:], "stderr_tail": p.stderr[-300:]}
    print(name, "exit", p.returncode, f"{dt}s")
    return e


def main() -> int:
    steps = []
    steps.append(run("build_reference", ["python3", "-B", "experiments/A17/round2/build_round2_reference.py"], "build_round2_reference.log"))
    steps.append(run("round2_parity", ["node", "deployment/cli/run_round2_parity.mjs"], "run_round2_parity.log"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "node_test_round2.log"))
    steps.append(run("pytest_a17", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q", "--junitxml=experiments/A17/round2/pytest_round2.xml"], "pytest_round2.log"))
    steps.append(run("regression_7a", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "regression/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/round2/regression/7a"}))
    steps.append(run("regression_7b", ["node", "deployment/cli/run_7b_parity.mjs"], "regression/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/round2/regression/7b"}))
    steps.append(run("regression_7c", ["node", "deployment/cli/run_7c_parity.mjs"], "regression/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/round2/regression/7c"}))
    steps.append(run("regression_mode", ["node", "deployment/cli/run_7c_mode_check.mjs"], "regression/7c/run_7c_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/round2/regression/7c"}))
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "export_check.log"))
    steps.append(run("repair1_recheck_7c", ["node", "deployment/cli/run_7c_parity.mjs"], "regression/7c/recheck_7c.log", {"A17_EVIDENCE_DIR": "experiments/A17/round2/regression/7c"}))

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    got = j("experiments/A17/round2/parity_round2_result.json")
    node_log = (R / "node_test_round2.log").read_text(encoding="utf-8")
    pytest_log = (R / "pytest_round2.log").read_text(encoding="utf-8")
    node_results = {"node_tests": "ℹ tests 82 / ℹ pass 82 / ℹ fail 0" if "ℹ pass 82" in node_log else "UNEXPECTED",
                    "pytest": "26 passed" if "26 passed" in pytest_log else "UNEXPECTED"}
    counts = {
        "a17_round2_parity": got["summary"],
        "node": node_results,
        "regressions": {
            "7a": j("experiments/A17/round2/regression/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/round2/regression/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/round2/regression/7c/parity_7c_result.json")["summary"],
            "mode": j("experiments/A17/round2/regression/7c/mode_controller_7c_result.json")["summary"],
        },
        "visual_chain": got["visual_chain"],
    }
    all_exit = all(s["exit_code"] == 0 for s in steps)
    summary = {
        "schema_version": "a17.round2.final_verification.v1",
        "delivery_version": "A17-B7-ROUND2-R1",
        "date": "2026-12-21", "owner": "A17",
        "all_exit_zero": all_exit,
        "steps": steps,
        "counts": counts,
        "notes": [
            "round-2 JS port is narrow: A09 single-leaf revision subset; A11 historical only; A16 pure reference + review P2/P3 subset; vision A11 and extended not ported.",
            "production takeover remains disabled: qualified_takeover_paths=[]",
            "A13 visual candidates were built from the real local A13 Python synthetic helpers; they reached JS A09 only (not a video end-to-end chain).",
        ],
    }
    (R / "final_verification_round2.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # W must remain unchanged (5 studio files audited in 7A)
    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            now = hashlib.sha256((wbase / name).read_bytes()).hexdigest()
            if now != val:
                wbad.append(key)
    w = {"schema_version": "a17.round2.w_unchanged.v1", "w_files_unchanged": not wbad, "changed": wbad}
    (R / "w_unchanged_round2.json").write_text(json.dumps(w, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_round2.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "all_exit_zero", all_exit, "w_unchanged", w["w_files_unchanged"])
    return 0 if all_exit and w["w_files_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
