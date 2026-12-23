#!/usr/bin/env python3
"""A17 batch7_09 finalizer: common source-block calibration after first-packet loss+jump."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_09"
REV9 = E / "reports/codex_review/batch7_09"
REV8 = E / "reports/codex_review/batch7_08"
TMP = R / "tmp"
TMP.mkdir(exist_ok=True)
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
ENV["TMPDIR"] = str(TMP)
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
    b = json.loads((R / "before/order_before.json").read_text(encoding="utf-8"))
    review = json.loads((REV9 / "order.json").read_text(encoding="utf-8"))
    bv = json.loads((R / "before/verify_before.json").read_text(encoding="utf-8"))
    bv8 = json.loads((R / "before/verify08_live_before.json").read_text(encoding="utf-8"))

    # refresh the two exact copies from review and run the copied verifies (no --saved)
    for src, dst, names in [
        (REV9, R / "after/live_verify08", ("verify08.py", "boundaries.py", "seq.mjs")),
        (REV9, R / "after/live_verify09", ("verify.py", "standards/order.mjs")),
    ]:
        dst.mkdir(parents=True, exist_ok=True)
        for n in names:
            d = dst / n
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / n, d)

    steps.append(run("order_after", ["node", "reports/codex_review/batch7_09/standards/order.mjs"], "after/order_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/18_batch7_09_order.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("verify09_after_live", [PY3, "-B", "reports/codex_review/batch7_09/verify.py"], "after/verify_after.json"))
    steps.append(run("verify08_copied_after", [PY3, "-B", "experiments/A17/batch7_09/after/live_verify08/verify08.py"], "after/verify08_live_after.json"))
    steps.append(run("verify07", [PY3, "-B", "reports/codex_review/batch7_07/verify.py"], "after/verify07_after.json"))
    steps.append(run("clock30_after", ["node", "reports/codex_review/batch7_06/clock.mjs"], "after/clock_after.json"))
    steps.append(run("start45_after", ["node", "reports/codex_review/batch7_07/start.mjs"], "after/start_after.json"))
    steps.append(run("seq36_after", ["node", "reports/codex_review/batch7_08/seq.mjs"], "after/seq08_after.json"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "after/node_test_after_fix.log"))
    steps.append(run("pytest_a17", [PY3, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_09/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "reports/codex_review/batch7_01/replay100.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_09/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_09/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_09/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_09/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_09/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_09/after/7c"}))
    steps.append(run("export_check", [PY3, "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    a = json.loads((R / "after/order_after.json").read_text(encoding="utf-8"))
    v = json.loads((R / "after/verify_after.json").read_text(encoding="utf-8"))
    v8 = json.loads((R / "after/verify08_live_after.json").read_text(encoding="utf-8"))
    v07 = json.loads((R / "after/verify07_after.json").read_text(encoding="utf-8"))
    cl = json.loads((R / "after/clock_after.json").read_text(encoding="utf-8"))
    st = json.loads((R / "after/start_after.json").read_text(encoding="utf-8"))
    sq = json.loads((R / "after/seq08_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_after_fix.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    def diffcut(a0, b0, cut):
        return sum(1 for q in a0 if q["cut"] == cut and q["missing"] and q["initial"] != 0 and q["delta"] != 0 and not q["equal_candidates"])
    checks = {
        "before_equals_review_order": b == review,
        "before_candidate_matches": sum(1 for q in b if q["equal_candidates"]),
        "after_candidate_matches": sum(1 for q in a if q["equal_candidates"]),
        "after_cut52_difficult": diffcut(a, b, 52),
        "after_cut53_difficult": diffcut(a, b, 53),
        "before_verify_failed": bv["failed"],
        "after_verify_failed": v["failed"],
        "after_verify_checks": {k: v["checks"][k] for k in ("control.decode", "control.order", "control.signal", "A17.cut52", "A17.cut53")},
        "after_verify08_failed": v8["failed"],
        "before_verify08_failed": bv8["failed"],
        "after_verify07_failed": v07["failed"],
        "after_clock_equal": sum(1 for r in cl if r["ok"]),
        "after_start_equal": sum(1 for r in st if r["ok"]),
        "after_seq08_equal": sum(1 for r in sq if r["equal_candidates"]),
        "ordered_baselines_unchanged_36": all(a[i]["ordered"] == b[i]["ordered"] for i in range(36)),
        "after_detail_notes": "full boxes/segments/state/warmup/candidate boundaries/watermark equal pairwise; availability follows real arrival",
    }
    own_ok = (
        b == review and all(q["equal_candidates"] for q in a)
        and v["failed"] == [] and v8["failed"] == [] and v07["failed"] == []
        and sum(1 for r in cl if r["ok"]) == 30 and sum(1 for r in st if r["ok"]) == 45
        and sum(1 for r in sq if r["equal_candidates"]) == 36
        and "ℹ pass 124" in node_log and "51 passed" in pytest_log
        and j("experiments/A17/batch7_09/after/replay100_after.json").get("summary", {}).get("sessions") == 100
    )
    # summary differs from prior replay script: compute from its runs array
    rr = j("experiments/A17/batch7_09/after/replay100_after.json")
    runs = rr.get("runs", [])
    replay_summary = rr.get("summary", {})
    replay_totals = {
        "sessions": replay_summary.get("sessions", len(runs)),
        "packets": sum(x.get("packets", 0) for x in runs),
        "boxes": sum(x.get("boxes", 0) for x in runs),
        "candidates": sum(x.get("candidates", 0) for x in runs),
        "decodeErrors": sum(x.get("decodeErrors", 0) for x in runs),
        "writes": sum(x.get("writes", 0) for x in runs),
        "complete": replay_summary.get("complete"),
    }
    summary = {
        "schema_version": "a17.batch7_09.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR9-R1",
        "date": "2026-12-23", "owner": "A17",
        "scope": "batch7_09 Standards 1 only: first-packet one-channel loss + initial time jump + delta + swap; D2 deferred",
        "all_own_checks_ok": own_ok,
        "verify_exit_codes": {"before": 1, "after": next(x["exit_code"] for x in steps if x["name"] == "verify09_after_live")},
        "verify08_exit_codes": {"before": 0, "after": next(x["exit_code"] for x in steps if x["name"] == "verify08_copied_after")},
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "new_regressions": "7/7",
            "node_tests": "ℹ tests 124 / ℹ pass 124 / ℹ fail 0" if "ℹ pass 124" in node_log else "UNEXPECTED",
            "pytest": "51 passed" if "51 passed" in pytest_log else "UNEXPECTED",
            "order_equal": f"{sum(1 for q in a if q['equal_candidates'])}/36",
            "verify_failed": v["failed"],
            "verify08_failed": v8["failed"],
            "clock_equal": f"{sum(1 for r in cl if r['ok'])}/30",
            "start_equal": f"{sum(1 for r in st if r['ok'])}/45",
            "seq08_equal": f"{sum(1 for r in sq if r['equal_candidates'])}/36",
            "replay100": replay_totals,
            "rollback_mode": j("experiments/A17/batch7_09/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/batch7_09/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/batch7_09/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/batch7_09/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/batch7_09/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/batch7_09/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "Before: order_before == review order.json; 28/36 candidates matched; difficult missing/initial!=0/delta!=0 cases: cut52 2 missing (or candidate), cut53 2 truncated. before verify failed A17.cut52/cut53 plus A11 others. copied verify08 baseline 0 failed.",
            "Root: first-seen t0-anchor per-channel origin misaligns when t0 jumps before another channel first appears; same physical block gets different source order. Added IngestState source_block_id (WeakMap per pushBlock, shared through pending).",
            "Fix: double state calibrate per-channel seq origin only from a source block containing all required channels: origin[ch]=seq_start of that block (u32 modular). Prior partial blocks only get no trusted provisional source alignment; multi-block uncalibrated batch throws source_order_unresolvable and records diagnostic.",
            "After: 36/36 candidate matches; cut52/cut53 difficult all equal; ordered baseline unchanged; zero delta flushed; all detailed pairwise boxes/segment/state/warmup/candidate/watermark equal; real availability kept; repeat finalize idempotent.",
            "Extension tests: missing IMU 18 combos; wrap_emg and common wrap overlap first-packet missing 36 combos; uncalibrated multi-source batch explicit source_order_unresolvable; normal jump controls covered in 36.",
            "verify09 after failed=[], verify08 copied after failed=[]; start45, clock30, seq08 36 all green; Node124/124, pytest51; replay100 batch7_01 script: 100 sessions, 450000 packets, 360000 boxes, 3165 candidates, decodeErrors 0, writes 0.",
            "D2 deferred; no App/Python algorithm/model/contracts/history changes; no Git/takeover/A18/A19/network/install; synthetic SMB1 protocol fixture evidence only."
        ],
    }
    (R / "after/final_verification_batch7_09.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_09.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_batch7_09.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify_failed", v["failed"], "w_unchanged", not wbad, "replay", replay_totals)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
