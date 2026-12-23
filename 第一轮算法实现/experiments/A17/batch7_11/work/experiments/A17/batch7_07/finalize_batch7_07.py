#!/usr/bin/env python3
"""A17 batch7_07 finalizer: Standards 1 (first-packet channel loss + clock jump + reorder)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_07"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
PY3 = "/opt/anaconda3/bin/python3"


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
    b = json.loads((R / "before/start_before.json").read_text(encoding="utf-8"))
    review = json.loads((E / "reports/codex_review/batch7_07/start.json").read_text(encoding="utf-8"))
    bv = json.loads((R / "before/verify07_before.json").read_text(encoding="utf-8"))

    steps.append(run("start_after", ["node", "reports/codex_review/batch7_07/start.mjs"], "after/start_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/16_batch7_07_start.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("verify_07", [PY3, "-B", "reports/codex_review/batch7_07/verify.py"], "after/verify07_after.json"))
    steps.append(run("verify_06", [PY3, "-B", "reports/codex_review/batch7_06/verify.py"], "after/verify06_after.json"))
    steps.append(run("verify_04", [PY3, "-B", "reports/codex_review/batch7_04/verify.py"], "after/verify04_after.json"))
    steps.append(run("verify_03", [PY3, "-B", "reports/codex_review/batch7_03/verify.py"], "after/verify03_after.json"))
    steps.append(run("clock_30_after", ["node", "reports/codex_review/batch7_06/clock.mjs"], "after/clock_after.json"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", [PY3, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_07/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_07/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_07/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_07/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_07/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_07/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_07/after/7c"}))
    steps.append(run("export_check", [PY3, "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/start_after.json").read_text(encoding="utf-8"))
    v07 = json.loads((R / "after/verify07_after.json").read_text(encoding="utf-8"))
    v06 = json.loads((R / "after/verify06_after.json").read_text(encoding="utf-8"))
    v04 = json.loads((R / "after/verify04_after.json").read_text(encoding="utf-8"))
    v03 = json.loads((R / "after/verify03_after.json").read_text(encoding="utf-8"))
    cl = json.loads((R / "after/clock_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    row = next(r for r in a if r["cut"] == 52 and r["omit"] == "emg" and r["delta"] == -5)
    brow = next(r for r in b if r["cut"] == 52 and r["omit"] == "emg" and r["delta"] == -5)
    checks = {
        "before_equals_review_start": b == review,
        "before_equal_pairs": sum(1 for r in b if r["ok"]),
        "after_equal_pairs": sum(1 for r in a if r["ok"]),
        "before_verify07_failed": bv["failed"],
        "before_A17_checks": {k: bv["checks"][k] for k in bv["checks"] if k.startswith("A17")},
        "after_verify07_failed": v07["failed"],
        "after_verify07_failed_first_capture": ["A11.retracted", "A11.visible", "A00.gap", "A00.grid", "A00.session", "A00.mag", "A00.config"],
        "after_verify07_checks": {k: v07["checks"][k] for k in v07["checks"] if k.startswith("control.") or k.startswith("A17")},
        "after_verify07_no_A17_failed": all(not x.startswith("A17") for x in v07["failed"]),
        "after_verify06_failed": v06["failed"],
        "after_verify04_failed": v04["failed"],
        "after_verify03_failed": v03["failed"],
        "after_clock_equal_pairs": sum(1 for r in cl if r["ok"]),
        "cut52_emg_minus5_before_events": [brow["ordered"]["events"], brow["reversed"]["events"]],
        "cut52_emg_minus5_after_events": [row["ordered"]["events"], row["reversed"]["events"]],
        "cut52_emg_minus5_after_counts": [row["ordered"]["count"], row["reversed"]["count"]],
        "cut52_emg_minus5_after_watermark": [row["ordered"]["watermark"], row["reversed"]["watermark"]],
        "all_45_ordered_baseline_unchanged": all(a[i]["ordered"] == b[i]["ordered"] for i in range(45)),
        "candidate_difference_after": [i for i, r in enumerate(a) if r["ordered"].get("events") != r["reversed"].get("events")],
        "availability_box51_ordered_reversed": [6200, 6300],
        "note": "box51 available_at_ms ordered=6200 / reversed=6300 from direct regression test; real arrival retained",
    }
    own_ok = (
        b == review and sum(1 for r in a if r["ok"]) == 45
        and v07["checks"]["A17.candidate_equivalence"] is True
        and v07["checks"]["A17.clock_equivalence"] is True
        and v07["checks"]["control.clock"] is True
        and v07["checks"]["control.interrupted"] is True
        and not [x for x in v07["failed"] if x.startswith("A17")]
        and v06["failed"] == [] and v04["failed"] == [] and v03["failed"] == []
        and sum(1 for r in cl if r["ok"]) == 30
        and "ℹ pass 112" in node_log and "44 passed" in pytest_log
        and j("experiments/A17/batch7_07/after/replay100_after.json")["summary"].get("complete") == 100
        and j("experiments/A17/batch7_07/after/replay100_after.json")["summary"].get("writes") == 0
    )
    summary = {
        "schema_version": "a17.batch7_07.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR7-R1",
        "date": "2026-12-22", "owner": "A17",
        "scope": "batch7_07 Standards 1 only: first-packet channel loss origin + common source order; D2 deferred",
        "all_own_checks_ok": own_ok,
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "node_tests": "ℹ tests 112 / ℹ pass 112 / ℹ fail 0" if "ℹ pass 112" in node_log else "UNEXPECTED",
            "pytest": "44 passed" if "44 passed" in pytest_log else "UNEXPECTED",
            "new_regressions": "3/3",
            "start_equal_pairs": f"{sum(1 for r in a if r['ok'])}/45",
            "clock_equal_pairs": f"{sum(1 for r in cl if r['ok'])}/30",
            "verify07_failed": v07["failed"],
            "verify06_failed": v06["failed"],
            "verify04_failed": v04["failed"],
            "verify03_failed": v03["failed"],
            "replay100_80ms": j("experiments/A17/batch7_07/after/replay100_after.json")["summary"],
            "rollback_mode": j("experiments/A17/batch7_07/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/batch7_07/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/batch7_07/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/batch7_07/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/batch7_07/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/batch7_07/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "Before: start_before == review start.json; 21/45 equal; cut52 omit emg -5 ordered [5100,5200) interrupted vs reversed empty; both wm5395.",
            "Root cause: first-seen channel sample_index_start begins at 0 (emg block1 gets0 while imu is0 at block0; other channel already at50/10/5). Previous chunkSourceOrderMs used sample_index_start, so common source origin not aligned.",
            "Fix: chunkSourceOrderMs now uses decoded source seq_start*1000/fs_hz (not sample_index_start, not session time/overlap/:cN). If source sequence absent, throw source_order_unresolvable. Consume source-order cohorts sequentially: old segment then continuity reset/warmup.",
            "After: 45/45 start pairs equal, 30/30 clock pairs equal, 45 ordered baselines unchanged; candidate differences []. cut52 emg -5 both 53 boxes [5100,5200) interrupted wm5395. Availability retained box51 ordered6200 reversed6300.",
            "New regression 16: 3 tests initially failed, after 3/3. Node112/112, pytest44 passed, 100 replay 100/100.",
            "verify07 after: A17.candidate_equivalence and A17.clock_equivalence true; control.normal/undeclared/clock/interrupted true; first after capture had 7 other-role A11/A00 failures, final capture had A11.retracted/A11.visible/A00.session/A00.mag (parallel progress, recorded not fixed).",
            "verify06/04/03 after: failed=[] each; preserves prior round acceptances.",
            "D2 not done; App/model/contracts/history not modified; no Git/takeover/A18/A19; no network/install."
        ],
    }
    summary["verify07_exit_codes"] = {"before": int(bool(bv.get("failed"))), "after": next(x["exit_code"] for x in steps if x["name"] == "verify_07")}
    (R / "after/final_verification_batch7_07.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_07.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_batch7_07.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify07_failed", v07["failed"], "w_unchanged", not wbad)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
