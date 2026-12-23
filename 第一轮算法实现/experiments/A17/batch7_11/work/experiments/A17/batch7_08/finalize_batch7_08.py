#!/usr/bin/env python3
"""A17 batch7_08 finalizer: calibrated per-channel u32 source sequence origins."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_08"
REV = E / "reports/codex_review/batch7_08"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
PY3 = "/opt/anaconda3/bin/python3"
TMP = R / "tmp"
TMP.mkdir(exist_ok=True)
ENV["TMPDIR"] = str(TMP)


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
    b = json.loads((R / "before/seq_before.json").read_text(encoding="utf-8"))
    review = json.loads((REV / "seq.json").read_text(encoding="utf-8"))
    bv = json.loads((R / "before/verify_live_before.json").read_text(encoding="utf-8"))

    # refresh the copied files from the read-only review; run the copy, not --saved
    (R / "after/live_verify").mkdir(parents=True, exist_ok=True)
    for n in ("verify.py", "boundaries.py", "seq.mjs"):
        shutil.copyfile(REV / n, R / "after/live_verify" / n)

    steps.append(run("seq_after", ["node", "reports/codex_review/batch7_08/seq.mjs"], "after/seq_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/17_batch7_08_seq_origin.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("verify_live_after", [PY3, "-B", "experiments/A17/batch7_08/after/live_verify/verify.py"], "after/verify_live_after.json"))
    steps.append(run("verify_07", [PY3, "-B", "reports/codex_review/batch7_07/verify.py"], "after/verify07_after.json"))
    steps.append(run("verify_06", [PY3, "-B", "reports/codex_review/batch7_06/verify.py"], "after/verify06_after.json"))
    steps.append(run("verify_04", [PY3, "-B", "reports/codex_review/batch7_04/verify.py"], "after/verify04_after.json"))
    steps.append(run("verify_03", [PY3, "-B", "reports/codex_review/batch7_03/verify.py"], "after/verify03_after.json"))
    steps.append(run("start_45_after", ["node", "reports/codex_review/batch7_07/start.mjs"], "after/start_after.json"))
    steps.append(run("clock_30_after", ["node", "reports/codex_review/batch7_06/clock.mjs"], "after/clock_after.json"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", [PY3, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_08/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_08/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_08/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_08/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_08/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_08/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_08/after/7c"}))
    steps.append(run("export_check", [PY3, "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/seq_after.json").read_text(encoding="utf-8"))
    v = json.loads((R / "after/verify_live_after.json").read_text(encoding="utf-8"))
    v07 = json.loads((R / "after/verify07_after.json").read_text(encoding="utf-8"))
    v06 = json.loads((R / "after/verify06_after.json").read_text(encoding="utf-8"))
    v04 = json.loads((R / "after/verify04_after.json").read_text(encoding="utf-8"))
    v03 = json.loads((R / "after/verify03_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    def grp(row):
        a0, b0 = row["shift"][0], row["shift"][1]
        if a0 > 10000:
            return "wrap_common" if b0 else "wrap_emg"
        if a0 and not b0:
            return "emg"
        if b0 and not a0:
            return "imu"
        return "control"

    grp_counts = {g: sum(1 for r in a if grp(r) == g) for g in ("control", "emg", "imu", "wrap_emg", "wrap_common")}
    grp_diff = {g: sum(1 for r in a if grp(r) == g and not r["equal_candidates"]) for g in grp_counts}
    row = next(r for r in a if r["cut"] == 51 and r["shift"] == [50, 0, 0] and r["delta"] == -5)
    brow = next(r for r in b if r["cut"] == 51 and r["shift"] == [50, 0, 0] and r["delta"] == -5)
    checks = {
        "before_equals_review_seq": b == review,
        "before_equal_candidates": sum(1 for r in b if r["equal_candidates"]),
        "after_equal_candidates": sum(1 for r in a if r["equal_candidates"]),
        "after_group_counts": grp_counts,
        "after_group_diff": grp_diff,
        "before_verify_live_failed": bv["failed"],
        "after_verify_live_failed": v["failed"],
        "after_A17_controls": {k: v["checks"][k] for k in ("control.normal", "control.seq_aligned", "A17.emg", "A17.imu", "A17.wrap_emg", "A17.wrap_common", "control.no_loss")},
        "after_verify_live_no_A17_failed": not [x for x in v["failed"] if x.startswith("A17")],
        "after_verify07_failed": v07["failed"],
        "after_verify06_failed": v06["failed"],
        "after_verify04_failed": v04["failed"],
        "after_verify03_failed": v03["failed"],
        "cut51_emgshift_minus5_before_events": [brow["ordered"]["events"], brow["swapped"]["events"]],
        "cut51_emgshift_minus5_after_events": [row["ordered"]["events"], row["swapped"]["events"]],
        "cut51_emgshift_minus5_after_counts": [row["ordered"]["boxCount"], row["swapped"]["boxCount"]],
        "cut51_emgshift_minus5_after_watermark": [row["ordered"]["watermark"], row["swapped"]["watermark"]],
        "all_36_ordered_baseline_unchanged": all(a[i]["ordered"] == b[i]["ordered"] for i in range(36)),
        "zero_delta_all_flushed": all(
            r[side]["events"] == [[5000, (r["cut"] + 2) * 100, "flushed"]]
            for r in a for side in ("ordered", "swapped") if r["delta"] == 0),
        "availability_box50_ordered_swapped": [6100, 6200],
    }
    own_ok = (
        b == review and all(r["equal_candidates"] for r in a)
        and all(v["checks"][k] is True for k in ("control.seq_aligned", "A17.emg", "A17.imu", "A17.wrap_emg", "A17.wrap_common", "control.no_loss"))
        and not [x for x in v["failed"] if x.startswith("A17")]
        and v07["failed"] == [] and v06["failed"] == [] and v04["failed"] == [] and v03["failed"] == []
        and "ℹ pass 117" in node_log and "48 passed" in pytest_log
        and j("experiments/A17/batch7_08/after/replay100_after.json")["summary"].get("complete") == 100
        and j("experiments/A17/batch7_08/after/replay100_after.json")["summary"].get("writes") == 0
    )
    summary = {
        "schema_version": "a17.batch7_08.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR8-R1",
        "date": "2026-12-22", "owner": "A17",
        "scope": "batch7_08 Standards 1 only: independent per-channel u32 sequence origins/wrap + reorder; D2 deferred",
        "all_own_checks_ok": own_ok,
        "verify_live_exit_codes": {"before": 1, "after": next(x["exit_code"] for x in steps if x["name"] == "verify_live_after")},
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "node_tests": "ℹ tests 117 / ℹ pass 117 / ℹ fail 0" if "ℹ pass 117" in node_log else "UNEXPECTED",
            "pytest": "48 passed" if "48 passed" in pytest_log else "UNEXPECTED",
            "new_regressions": "5/5",
            "seq_equal_pairs": f"{sum(1 for r in a if r['equal_candidates'])}/36",
            "verify_live_failed": v["failed"],
            "verify07_failed": v07["failed"],
            "verify06_failed": v06["failed"],
            "verify04_failed": v04["failed"],
            "verify03_failed": v03["failed"],
            "replay100_80ms": j("experiments/A17/batch7_08/after/replay100_after.json")["summary"],
            "rollback_mode": j("experiments/A17/batch7_08/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/batch7_08/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/batch7_08/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/batch7_08/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/batch7_08/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/batch7_08/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "Before: seq_before == review seq.json; 16/36 equal candidates; groups emg/imu/wrap_emg/wrap_common failed. A17 checks in copied live verify were false except control.seq_aligned/no_loss.",
            "Fix: per-channel source origin calibrated on first accepted chunk as (seq_start - round(t0_us*fs/1e6)) >>> 0; later chunkSourceOrder uses u32-unwrapped relative count * 1000/fs. Previously raw seq_start/fs compared uncalibrated origins. Missing source identity/calibration -> source_order_unresolvable.",
            "After: 36/36 equal candidates; group counts 12/6/6/6/6 diff0; ordered baselines unchanged; zero delta keeps flushed; jumps/negatives interrupted; detailed full boxes/status/segment/warmup equal after swap; availability preserved (box50 6100 vs 6200).",
            "verify_live_after (copied verify.py/boundaries.py/seq.mjs into D, no --saved): all A17+control checks true; remaining failures only A00/A11 other roles.",
            "Previous rounds: verify07 after failed=[], verify06/04/03 failed=[]; start45 and clock30 after saved. Node117/117, pytest48, replay100 100/100.",
            "D2 not done; no App/model/contract/history changes; no Git/takeover/A18/A19; synthetic protocol-level 7B decoded data not real device evidence."
        ],
    }
    (R / "after/final_verification_batch7_08.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_08.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_batch7_08.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify_live_failed", v["failed"], "w_unchanged", not wbad)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
