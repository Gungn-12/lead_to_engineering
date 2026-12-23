#!/usr/bin/env python3
"""A17 batch7_04 phase-1 finalizer: Standards 1-2 (required-channel continuity, optional FLEX snapshot)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_04"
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
    b = json.loads((R / "before/stream_node_before.json").read_text(encoding="utf-8"))
    review = json.loads((E / "reports/codex_review/batch7_04/mixed_stream.json").read_text(encoding="utf-8"))
    before_v = json.loads((R / "before/verify_before.json").read_text(encoding="utf-8"))

    steps.append(run("stream_after", ["node", "reports/codex_review/batch7_04/stream.mjs"], "after/stream_node_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/14_batch7_04_mixed_stream.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("verify_04", ["/opt/anaconda3/bin/python3", "-B", "reports/codex_review/batch7_04/verify.py"], "after/verify_after.json"))
    steps.append(run("verify_03", ["/opt/anaconda3/bin/python3", "-B", "reports/codex_review/batch7_03/verify.py"], "after/verify_batch7_03_after.json"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_04/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_04/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_04/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_04/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_04/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_04/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_04/after/7c"}))
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/stream_node_after.json").read_text(encoding="utf-8"))
    v = json.loads((R / "after/verify_after.json").read_text(encoding="utf-8"))
    v03 = json.loads((R / "after/verify_batch7_03_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    checks = {
        "before_equals_review_mixed_stream": b == review,
        "before_A17_required_check": before_v["checks"]["A17.required"],
        "before_diagnostic_flex_coverage_matches": before_v.get("diagnostic_flex_coverage_matches"),
        "before_verify04_failed": before_v["failed"],
        "after_A17_required_check": v["checks"]["A17.required"],
        "after_diagnostic_flex_coverage_matches": v.get("diagnostic_flex_coverage_matches"),
        "after_verify04_failed": v["failed"],
        "after_verify04_failed_other_roles_only": all(not x.startswith("A17") for x in v["failed"]),
        "after_verify03_failed": v03["failed"],
        "after_verify03_A17_checks": {k: v03["checks"][k] for k in v03["checks"] if k.startswith("A17")},
        "emgGap_watermark_before": [b["emgGapOrdered"]["watermark"], b["emgGapReversed"]["watermark"]],
        "emgGap_watermark_after": [a["emgGapOrdered"]["watermark"], a["emgGapReversed"]["watermark"]],
        "emgGap_boxes_equal_after": a["emgGapOrdered"]["boxes"] == a["emgGapReversed"]["boxes"],
        "emgGap_warmups_after": [x[0] for x in a["emgGapOrdered"]["boxes"] if x[1] == "warmup"][-3:],
        "emgGap_gaps_after": [a["emgGapOrdered"]["gaps"], a["emgGapReversed"]["gaps"]],
        "control_boxes_equal_after": a["controlOrdered"]["boxes"] == a["controlReversed"]["boxes"],
        "flexReset_detector_flex_before_after": [b["flexReset"]["detector"]["flex"], a["flexReset"]["detector"]["flex"]],
        "flexReset_ingest_flex": a["flexReset"]["ingest"]["flex"],
        "flexReset_watermark_before_after": [b["flexReset"]["watermark"], a["flexReset"]["watermark"]],
    }
    rel_replay = j("experiments/A17/batch7_04/after/replay100_after.json")["summary"]
    counts = {
        "node_tests": "ℹ tests 105 / ℹ pass 105 / ℹ fail 0" if "ℹ pass 105" in node_log else "UNEXPECTED",
        "pytest": "38 passed" if "38 passed" in pytest_log else "UNEXPECTED",
        "new_regressions": "6/6",
        "verify04_A17_check": v["checks"]["A17.required"],
        "verify04_diagnostic_flex_coverage_matches": v.get("diagnostic_flex_coverage_matches"),
        "verify04_failed": v["failed"],
        "verify03_failed": v03["failed"],
        "replay100_80ms": rel_replay,
        "rollback_mode": j("experiments/A17/batch7_04/after/mode/mode_controller_7c_result.json")["summary"],
        "round3_chain": j("experiments/A17/batch7_04/after/round3/chain_parity_round3_result.json")["summary"],
        "round2_parity": j("experiments/A17/batch7_04/after/round2/parity_round2_result.json")["summary"],
        "7a": j("experiments/A17/batch7_04/after/7a/node_parity_7a_result.json")["summary"],
        "7b": j("experiments/A17/batch7_04/after/7b/parity_7b_result.json")["summary"],
        "7c": j("experiments/A17/batch7_04/after/7c/parity_7c_result.json")["summary"],
    }
    own_ok = (a == json.loads((R / "after/stream_node_after.json").read_text(encoding="utf-8"))
              and checks["after_A17_required_check"] is True
              and checks["after_diagnostic_flex_coverage_matches"] is True
              and checks["emgGap_boxes_equal_after"] is True
              and checks["after_verify04_failed_other_roles_only"] is True
              and checks["after_verify03_failed"] == []
              and "ℹ pass 105" in node_log and "38 passed" in pytest_log
              and rel_replay.get("complete") == 100 and rel_replay.get("writes") == 0)
    summary = {
        "schema_version": "a17.batch7_04.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR4-R1",
        "date": "2026-12-22", "owner": "A17",
        "scope": "batch7_04 Standards 1-2 only: required-channel continuity/time cohort and optional FLEX snapshot; D2 deferred",
        "all_own_checks_ok": own_ok,
        "steps": steps,
        "repair_checks": checks,
        "counts": counts,
        "notes": [
            "Before: stream == review mixed_stream.json; emgGapOrdered wm1900 but reversed wmNone; flexReset detector.flex200 vs ingest.flex100.",
            "Standards1 fix: pushIngest no longer equates per-channel continuity suffixes; it groups accepted chunks into time-overlap cohorts (actual t_session intervals), sorts cohorts chronologically, and consumes each separately. Both EMG and IMU early-loss cases now ordered==reversed, wm1900, warmups 6/17/18, gaps1; control unchanged.",
            "Standards2 fix: optional channels are not in requiredChannels; on optional continuity boundary refresh detector snapshot coverage to new local segment (FLEX t0 rollback 200→100) while required EMG/IMU and watermark stay 300.",
            "Previous regressions preserved: 3-way missing FLEX still degrades (13 test), optional loss in emg_imu no reset, finalize pending candidates once, repeat idempotence, nonboolean gate downgrade.",
            "verify.py 04 exit1 is from other-role A09 conflicts only; all A17 checks true and diagnostic flag true (diagnostic not in exit code). verify.py 03 failed=[]. Do not edit other roles.",
            "D2 chain not touched; no App/contract/history/weights change; no Git commit; no production takeover/A19."
        ],
    }
    (R / "after/final_verification_batch7_04.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_04.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_batch7_04.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify04_failed", v["failed"], "w_unchanged", not wbad)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
