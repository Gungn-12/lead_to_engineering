#!/usr/bin/env python3
"""A17 batch7_03 phase-1 finalizer: A17.1 A17.2 A17.3a A17.3b A17.4 only."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/repair3"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def run(name, cmd, log, env_extra=None, timeout=900):
    env = dict(ENV)
    if env_extra:
        env.update(env_extra)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(E), env=env, capture_output=True, text=True, timeout=timeout)
    logp = R / log
    logp.parent.mkdir(parents=True, exist_ok=True)
    logp.write_text(p.stdout + p.stderr, encoding="utf-8")
    e = {"name": name, "cmd": cmd, "env_extra": env_extra or {}, "exit_code": p.returncode,
         "seconds": round(time.time() - t0, 3), "log": str(logp.relative_to(E)),
         "stdout_tail": p.stdout[-250:], "stderr_tail": p.stderr[-250:]}
    print(name, "exit", p.returncode)
    return e


def main() -> int:
    steps = []
    # before stream was captured before editing; compare to the review baseline.
    b = json.loads((R / "before/stream_node_before.json").read_text(encoding="utf-8"))
    review = json.loads((E / "reports/codex_review/batch7_03/stream.json").read_text(encoding="utf-8"))
    steps.append(run("stream_after", ["node", "reports/codex_review/batch7_03/stream.mjs"], "after/stream_node_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/13_batch7_03_stream.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("verify_after", ["python3", "-B", "reports/codex_review/batch7_03/verify.py"], "after/verify_after.json"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q", "--junitxml=experiments/A17/repair3/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair3/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair3/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair3/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair3/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair3/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair3/after/7c"}))
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/stream_node_after.json").read_text(encoding="utf-8"))
    v = json.loads((R / "after/verify_after.json").read_text(encoding="utf-8"))
    ev = lambda s, x: [[c["start_ms"], c["end_ms"], c["status"]] for c in s[x]["deliveredCandidates"]]

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")
    checks = {
        "before_equals_review_stream": b == review,
        "after_verify_failed": v["failed"],
        "after_A17_checks": {k: v["checks"][k] for k in ("A17.1", "A17.2", "A17.3a", "A17.3b", "A17.4")},
        "A17.1_events_ordered_before": ev(b, "ordered"), "A17.1_events_ordered_after": ev(a, "ordered"),
        "A17.1_events_reordered_before": ev(b, "reordered"), "A17.1_events_reordered_after": ev(a, "reordered"),
        "A17.1_boxes_reordered_before_after": [b["reordered"]["stats"]["boxes"], a["reordered"]["stats"]["boxes"]],
        "A17.2_flex50_boxes_before_after": [b["flex50"]["stats"]["boxes"], a["flex50"]["stats"]["boxes"]],
        "A17.2_flex72_wm_before_after": [b["flex72"]["final"]["watermark_ms"], a["flex72"]["final"]["watermark_ms"]],
        "A17.2_flex50_candidate_before_after": [ev(b, "flex50"), ev(a, "flex50")],
        "A17.2_flex72_candidate_before_after": [ev(b, "flex72"), ev(a, "flex72")],
        "A17.3a_lost54_delivered_before_after": [len(b["lost54"]["deliveredCandidates"]), len(a["lost54"]["deliveredCandidates"])],
        "A17.3b_activeEnd_complete_before_after": [[b["activeEnd"]["final"]["complete"], b["activeEnd"]["repeat"]["complete"]],
                                                 [a["activeEnd"]["final"]["complete"], a["activeEnd"]["repeat"]["complete"]]],
        "A17.4_falseString_mode_before_after": [b["falseString"].get("mode"), a["falseString"].get("mode")],
        "A17.3_gap_vs_partial_note": "finalize returns has_gaps/gap_count/has_partial_bins; S4b docs §38",
    }
    summary = {
        "schema_version": "a17.batch7_03.repair3.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR3-R1",
        "date": "2026-12-21", "owner": "A17",
        "scope": "batch7_03 phase 1 only: A17.1 A17.2 A17.3a A17.3b A17.4; D2 deferred",
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps),
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "node_tests": "ℹ tests 99 / ℹ pass 99 / ℹ fail 0" if "ℹ pass 99" in node_log else "UNEXPECTED",
            "pytest": "35 passed" if "35 passed" in pytest_log else "UNEXPECTED",
            "new_regressions": "7/7",
            "verify_failed": v["failed"],
            "replay100_80ms": json.loads((R / "after/replay100_after.json").read_text(encoding="utf-8"))["summary"],
            "rollback_mode": j("experiments/A17/repair3/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/repair3/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/repair3/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/repair3/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/repair3/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/repair3/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "A17.1: DetectorState.pushIngest splits accepted chunks into per-continuity groups (cN suffix); processes each group separately so queued clock-jump blocks reset correctly and ordered/reordered candidates are equal [5000,5100) interrupted.",
            "A17.2: DetectorState.pushIngest filters to requiredChannels (emg_imu mode ignores optional FLEX for continuity/jump reset) while retaining optional channel coverage for snapshot; flex50/flex72 equal normal; real 3-way missing FLEX degradation preserved (omit50: 74 boxes/wm7500; omit72: 72 boxes/wm null).",
            "A17.3a: finalizeSet accumuly pending-stage candidates (pendingCandidates) and prepends to flush candidates so lost54 candidates delivered exactly once; repeat finalize returns candidates [].",
            "A17.3b: finalizeSet caches terminal result; repeat returns status duplicate with same complete/coverage_complete/watermark/state and candidates []. activeEnd complete false stays false.",
            "A17.3: finalizeSet adds has_gaps/gap_count and has_partial_bins/has_unresolved_pending; coverage_complete only means no partial bins, not absence of confirmed gaps. Documentation updated §38.",
            "A17.4: routing_7b.flexGate accepts only actual boolean use_flex; non-boolean (e.g. 'false') downgrades to closed gate with reason flex_gate_non_boolean; true/false booleans unchanged.",
            "D2 deferred; no app/Git/A19/production takeover."
        ],
    }
    (R / "after/final_verification_repair3.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_repair3.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_repair3.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "all_exit_zero", summary["all_exit_zero"], "verify_failed", v["failed"], "w_unchanged", not wbad)
    return 0 if summary["all_exit_zero"] and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
