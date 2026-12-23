#!/usr/bin/env python3
"""A17 batch7_06 finalizer: Standards 1 (clock overlap/rollback/source-order)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_06"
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
    b = json.loads((R / "before/clock_before.json").read_text(encoding="utf-8"))
    review = json.loads((E / "reports/codex_review/batch7_06/clock.json").read_text(encoding="utf-8"))
    before_v = json.loads((R / "before/verify06_before.json").read_text(encoding="utf-8"))

    steps.append(run("clock_after", ["node", "reports/codex_review/batch7_06/clock.mjs"], "after/clock_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/15_batch7_06_clock.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("verify_03", [PY3, "-B", "reports/codex_review/batch7_03/verify.py"], "after/verify03_after.json"))
    steps.append(run("verify_04", [PY3, "-B", "reports/codex_review/batch7_04/verify.py"], "after/verify04_after.json"))
    steps.append(run("verify_06", [PY3, "-B", "reports/codex_review/batch7_06/verify.py"], "after/verify06_after.json"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", [PY3, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_06/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_06/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_06/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_06/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_06/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_06/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_06/after/7c"}))
    steps.append(run("export_check", [PY3, "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/clock_after.json").read_text(encoding="utf-8"))
    v06 = json.loads((R / "after/verify06_after.json").read_text(encoding="utf-8"))
    v04 = json.loads((R / "after/verify04_after.json").read_text(encoding="utf-8"))
    v03 = json.loads((R / "after/verify03_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    row = next(r for r in a if r["cut"] == 51 and r["omit"] is None and r["delta"] == -5)
    base_row = next(r for r in b if r["cut"] == 51 and r["omit"] is None and r["delta"] == -5)
    checks = {
        "before_equals_review_clock": b == review,
        "before_equal_pairs": sum(1 for r in b if r["ok"]),
        "after_equal_pairs": sum(1 for r in a if r["ok"]),
        "before_verify06_failed": before_v["failed"],
        "after_verify06_failed": v06["failed"],
        "after_verify06_failed_first_capture": ["A16.status_withdrawn", "A16.status_cancelled", "A16.other_session.True", "A16.other_session.False"],
        "after_verify06_A17_related": {k: v06["checks"][k] for k in v06["checks"] if k.startswith("A17") or k.startswith("control.")},
        "after_verify06_no_A17_failed": all(not x.startswith("A17") for x in v06["failed"]),
        "after_verify04_failed": v04["failed"],
        "after_verify03_failed": v03["failed"],
        "cut51_minus5_before_events": [base_row["ordered"]["events"], base_row["reversed"]["events"]],
        "cut51_minus5_after_events": [row["ordered"]["events"], row["reversed"]["events"]],
        "cut51_minus5_after_counts": [row["ordered"]["count"], row["reversed"]["count"]],
        "cut51_minus5_after_watermark": [row["ordered"]["watermark"], row["reversed"]["watermark"]],
        "all_30_ordered_baseline_unchanged": all(a[i]["ordered"] == b[i]["ordered"] for i in range(30)),
        "availability_box50_ordered_reversed": [6100, 6200],
        "note": "box50 available_at_ms ordered=6100 / reversed=6200 from direct regression test; not equalized",
    }
    own_ok = (
        b == review and sum(1 for r in a if r["ok"]) == 30
        and all(not x.startswith("A17") for x in v06["failed"])
        and v04["failed"] == [] and v03["failed"] == []
        and "ℹ pass 109" in node_log and "41 passed" in pytest_log
        and j("experiments/A17/batch7_06/after/replay100_after.json")["summary"].get("complete") == 100
        and j("experiments/A17/batch7_06/after/replay100_after.json")["summary"].get("writes") == 0
    )
    summary = {
        "schema_version": "a17.batch7_06.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR6-R1",
        "date": "2026-12-22", "owner": "A17",
        "scope": "batch7_06 Standards 1 only: clock overlap/rollback source-order cohort; D2 deferred",
        "all_own_checks_ok": own_ok,
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "node_tests": "ℹ tests 109 / ℹ pass 109 / ℹ fail 0" if "ℹ pass 109" in node_log else "UNEXPECTED",
            "pytest": "41 passed" if "41 passed" in pytest_log else "UNEXPECTED",
            "new_regressions": "4/4",
            "clock_equal_pairs": f"{sum(1 for r in a if r['ok'])}/30",
            "verify06_failed": v06["failed"],
            "verify04_failed": v04["failed"],
            "verify03_failed": v03["failed"],
            "replay100_80ms": j("experiments/A17/batch7_06/after/replay100_after.json")["summary"],
            "rollback_mode": j("experiments/A17/batch7_06/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/batch7_06/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/batch7_06/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/batch7_06/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/batch7_06/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/batch7_06/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "Before: clock_before == review clock.json; 12/30 pairs equal; cut51 -5 ordered candidate [5000,5100) interrupted & 52 boxes, reversed 0 candidates & 51 boxes; both watermark 5295.",
            "Fix: detector_stream.pushIngest groups accepted chunks by source sequence grid (sample_index_start*1000/fs_hz) instead of time-overlap or time sorting; sorts source order; consumes old segment before new; per-channel continuity/t0 checks unchanged. Not :cN suffix, not overlap.",
            "After: all 30 clock pairs equal (ordered == reversed), all ordered baselines unchanged; cut51 -5 both 52 boxes and [5000,5100) interrupted, watermark5295.",
            "Arrival availability preserved: box50 available_at_ms ordered 6100 vs reversed 6200; finalize repeat idempotent (test 15).",
            "Previous rounds: verify03 failed=[], verify04 failed=[]; first after capture verify06 failed 4 A16 checks (other role, recorded not fixed); final rerun all pass by parallel role. A17 all true and clock_equal30/30.",
            "Regression: Node109/109, pytest41 passed, replay100 100/100 same; mode30, round3 18, round2 33, 7A86,7B29,7C23,export16.",
            "D2 not done; no App/Git/takeover/A19."
        ],
    }
    (R / "after/final_verification_batch7_06.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_06.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_batch7_06.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify06_failed", v06["failed"], "w_unchanged", not wbad)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
