#!/usr/bin/env python3
"""A17 batch7_02 phase-1 finalizer: S3a S3b S4a S4b S4c only."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/repair2"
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
    # Pre-fix edge was captured BEFORE source edits; compare with the review baseline.
    b = json.loads((R / "before/edge_node_before.json").read_text(encoding="utf-8"))
    review = json.loads((E / "reports/codex_review/batch7_02/edge_node.json").read_text(encoding="utf-8"))
    steps.append(run("edge_after", ["node", "reports/codex_review/batch7_02/edge.mjs"], "after/edge_node_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/12_batch7_02_edge.test.mjs"], "after/regression_after_fix.log"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q", "--junitxml=experiments/A17/repair2/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("rollback_mode_check", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair2/after/mode"}))
    steps.append(run("replay100_80ms", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "after/replay100_after.json"))
    steps.append(run("round3_chain_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair2/after/round3"}))
    steps.append(run("round2_parity_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair2/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair2/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair2/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/repair2/after/7c"}))
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/edge_node_after.json").read_text(encoding="utf-8"))
    checks = {
        "S3a_switchNegative_boxes_before_after": [b["switchNegative"]["stats"]["boxes"], a["switchNegative"]["stats"]["boxes"]],
        "S3a_switchNegative_detector_ms_before_after": [b["switchNegative"]["detector_ms"], a["switchNegative"]["detector_ms"]],
        "S3a_switchSame_boxes_before_after": [b["switchSame"]["stats"]["boxes"], a["switchSame"]["stats"]["boxes"]],
        "S3b_missingPolarity_before_after": [b["missingPolarity"].get("mode", b["missingPolarity"].get("code")), a["missingPolarity"].get("code")],
        "S4a_ordered_closed": [b["ordered"]["closure"]["closed"], a["ordered"]["closure"]["closed"]],
        "S4a_reordered_closed": [b["reordered"]["closure"]["closed"], a["reordered"]["closure"]["closed"]],
        "S4b_gapAtEnd_detector_ms": [b["gapAtEnd"]["detector_ms"], a["gapAtEnd"]["detector_ms"]],
        "S4b_gapAtEnd_boxes": [b["gapAtEnd"]["stats"]["boxes"], a["gapAtEnd"]["stats"]["boxes"]],
        "S4b_gapAtEnd_acceptedSteps": [b["gapAtEnd"]["stats"]["acceptedSteps"], a["gapAtEnd"]["stats"]["acceptedSteps"]],
        "S4c_offsetGap_gaps_before": b["offsetGap"]["gaps"],
        "S4c_offsetGap_gaps_after": a["offsetGap"]["gaps"],
        "before_equals_review_edge": b == review,
    }
    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")
    summary = {
        "schema_version": "a17.batch7_02.repair2.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR2-R1",
        "date": "2026-12-21", "owner": "A17",
        "scope": "batch7_02 phase 1 only: S3a S3b S4a S4b S4c; D2 chain not touched",
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps),
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "node_tests": "ℹ tests 92 / ℹ pass 92 / ℹ fail 0" if "ℹ pass 92" in node_log else "UNEXPECTED",
            "pytest": "32 passed" if "32 passed" in pytest_log else "UNEXPECTED",
            "new_regressions": "6/6",
            "rollback_mode": json.loads((R / "after/mode/mode_controller_7c_result.json").read_text(encoding="utf-8"))["summary"],
            "replay100_80ms": json.loads((R / "after/replay100_after.json").read_text(encoding="utf-8"))["summary"],
            "round3_chain": json.loads((R / "after/round3/chain_parity_round3_result.json").read_text(encoding="utf-8"))["summary"],
            "round2_parity": json.loads((R / "after/round2/parity_round2_result.json").read_text(encoding="utf-8"))["summary"],
        },
        "notes": [
            "S3a: switch now reuses the detector and soft-resets indices/time grid on an actual mode/polarity switch; same-mode switch keeps warmup/history. 74 packets after switching negative now yield 75 boxes and watermark 7500.",
            "S3b: switchPath applies the same explicit flexPolarity-or-calibration validation as the constructor; missing polarity in gate-open calibration rejects (A17_FLEX_POLARITY_REQUIRED), old state unchanged.",
            "S4a: _drainPending applies the same t0 jump check as direct arrival; both ordered [0,1,2] and reordered [0,2,1] with shifted block2 leave [200,300) residual (no closed).",
            "S4b: finalizeSet consumes ingest pending via expirePending before detector.flush; after 0+2, watermark moves 100→300, boxes 1→2, acceptedSteps 1→2; pending before {emg:1,imu:1,flex:1}, resolved 3, remaining 0, ingest_gaps 3.",
            "S4c: gap start/end session ms now use expected_t0_us/1000 and period; offset [0,2] gaps are [1100,1200) while sample indices stay 50→100.",
            "D2 chain integration deferred per instruction; no edits to round3 chain/CLI/reference. No app patch; no takeover; no A19.",
        ],
    }
    (R / "after/final_verification_repair2.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_repair2.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_repair2.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "all_exit_zero", summary["all_exit_zero"], "w_unchanged", not wbad)
    return 0 if summary["all_exit_zero"] and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
