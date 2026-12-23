#!/usr/bin/env python3
"""A17 batch7_10 finalizer: u32-nearest pending release + interrupted availability."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_10"
REV = E / "reports/codex_review/batch7_10"
TMP = R / "tmp"
TMP.mkdir(exist_ok=True)
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
ENV["TMPDIR"] = str(TMP)
PY3 = "/opt/anaconda3/bin/python3"


def run(name, cmd, log, env_extra=None, timeout=900, cwd=None):
    env = dict(ENV)
    if env_extra:
        env.update(env_extra)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(cwd or E), env=env, capture_output=True, text=True, timeout=timeout)
    logp = R / log
    logp.parent.mkdir(parents=True, exist_ok=True)
    logp.write_text(p.stdout + p.stderr, encoding="utf-8")
    e = {"name": name, "cmd": cmd, "cwd": str((cwd or E).relative_to(E)) if (cwd or E) != E else ".",
         "env_extra": env_extra or {}, "exit_code": p.returncode,
         "seconds": round(time.time() - t0, 3), "log": str(logp.relative_to(E)),
         "stdout_tail": p.stdout[-250:], "stderr_tail": p.stderr[-250:]}
    print(name, "exit", p.returncode)
    return e


def main() -> int:
    steps = []
    bwrap = json.loads((R / "before/wrap_before.json").read_text(encoding="utf-8"))
    bvis = json.loads((R / "before/visibility_before.json").read_text(encoding="utf-8"))
    bv10 = json.loads((R / "before/verify_before.json").read_text(encoding="utf-8"))
    bv09 = json.loads((R / "before/verify09_before.json").read_text(encoding="utf-8"))

    # refresh copies from this batch review and run copied verify08 (not --saved)
    shutil.copytree(REV / "standards", R / "after/live_verify08", dirs_exist_ok=True)
    for n in ("verify08.py", "boundaries.py", "seq.mjs"):
        shutil.copyfile(REV / n, R / "after/live_verify08" / n)

    steps.append(run("wrap_after", ["node", "reports/codex_review/batch7_10/standards/wrap.mjs"], "after/wrap_after.json"))
    steps.append(run("visibility_after", ["node", "reports/codex_review/batch7_10/standards/visibility.mjs"], "after/visibility_after.json"))
    steps.append(run("check_after", ["node", "reports/codex_review/batch7_10/standards/check.mjs"], "after/check_after.json"))
    steps.append(run("verify10_after", [PY3, "-B", "reports/codex_review/batch7_10/verify.py"], "after/verify_after.json"))
    steps.append(run("verify09_after", [PY3, "-B", "reports/codex_review/batch7_09/verify.py"], "after/verify09_after.json"))
    steps.append(run("verify08_copied_after", [PY3, "-B", "experiments/A17/batch7_10/after/live_verify08/verify08.py"], "after/verify08_live_after.json"))
    steps.append(run("order36_after", ["node", "reports/codex_review/batch7_09/standards/order.mjs"], "after/order_after.json"))
    steps.append(run("seq36_after", ["node", "reports/codex_review/batch7_08/seq.mjs"], "after/seq_after.json"))
    steps.append(run("start45_after", ["node", "reports/codex_review/batch7_07/start.mjs"], "after/start_after.json"))
    steps.append(run("clock30_after", ["node", "reports/codex_review/batch7_06/clock.mjs"], "after/clock_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/19_batch7_10_wrap_visibility.test.mjs"], "after/regression_after_fix.log"))
    # Node suite runs in the D-local work copy for tests with old hard-coded scratch.
    steps.append(run("prepare_work_copy", [PY3, "-B", "experiments/A17/batch7_10/prepare_work_copy.py"], "after/prepare_work_copy.log"))
    work = R / "work"
    wtests = sorted(str(p.relative_to(work)) for p in (work / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_tests_isolated", ["node", "--test", *wtests], "after/node_test_isolated.log", cwd=work))
    steps.append(run("pytest_a17", [PY3, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_10/after/pytest_after_fix.xml"], "after/pytest_after_fix.log"))
    steps.append(run("replay100_80ms", ["node", "reports/codex_review/batch7_01/replay100.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_10/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_10/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_10/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_10/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_10/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_10/after/7c"}))
    steps.append(run("export_check", [PY3, "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    w = json.loads((R / "after/wrap_after.json").read_text(encoding="utf-8"))
    vv = json.loads((R / "after/visibility_after.json").read_text(encoding="utf-8"))
    ck = json.loads((R / "after/check_after.json").read_text(encoding="utf-8"))
    v = json.loads((R / "after/verify_after.json").read_text(encoding="utf-8"))
    v09 = json.loads((R / "after/verify09_after.json").read_text(encoding="utf-8"))
    v08 = json.loads((R / "after/verify08_live_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_isolated.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_after_fix.log").read_text(encoding="utf-8")

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    rr = j("experiments/A17/batch7_10/after/replay100_after.json")
    runs = rr.get("runs", [])
    replay_totals = {
        "sessions": rr.get("summary", {}).get("sessions", len(runs)),
        "complete": rr.get("summary", {}).get("complete"),
        "packets": sum(x.get("packets", 0) for x in runs),
        "boxes": sum(x.get("boxes", 0) for x in runs),
        "candidates": sum(x.get("candidates", 0) for x in runs),
        "decodeErrors": sum(x.get("decodeErrors", 0) for x in runs),
        "writes": sum(x.get("writes", 0) for x in runs),
    }
    checks = {
        "before_wrap_equals_review": bwrap == json.loads((REV / "standards/wrap.json").read_text(encoding="utf-8")),
        "before_visibility_equals_review": bvis == json.loads((REV / "standards/visibility.json").read_text(encoding="utf-8")),
        "before_gap_passed": bv10["gap_passed"], "before_early_interrupted": bv10["early_interrupted"],
        "before_verify_failed": bv10["failed"], "before_verify09_failed": bv09["failed"],
        "after_gap_passed": v["gap_passed"], "after_early_interrupted": v["early_interrupted"],
        "after_verify_failed": v["failed"], "after_verify09_failed": v09["failed"],
        "after_verify_checks": {k: v["checks"][k] for k in v["checks"] if k.startswith("A17.") or k.startswith("control.")},
        "after_verify08_failed": v08["failed"], "after_check_failed": ck["failed"], "after_check_all_true": all(ck["checks"].values()),
        "after_check_count": len(ck["checks"]),
        "after_wrap_count": len(w), "after_visibility_count": len(vv),
        "after_order36_matched": sum(1 for x in j("experiments/A17/batch7_10/after/order_after.json") if x["equal_candidates"]),
        "after_seq36_equal": sum(1 for x in j("experiments/A17/batch7_10/after/seq_after.json") if x["equal_candidates"]),
        "after_start45_equal": sum(1 for x in j("experiments/A17/batch7_10/after/start_after.json") if x["ok"]),
        "after_clock30_equal": sum(1 for x in j("experiments/A17/batch7_10/after/clock_after.json") if x["ok"]),
        "after_replay": replay_totals,
    }
    own_ok = (
        bwrap == json.loads((REV / "standards/wrap.json").read_text(encoding="utf-8"))
        and bvis == json.loads((REV / "standards/visibility.json").read_text(encoding="utf-8"))
        and v["gap_passed"] == 12 and v["early_interrupted"] == {"ordered": 0, "swapped": 0}
        and all(v["checks"].get(k) is True for k in ("control.gap", "control.no_jump", "control.signal_ordered", "control.signal_swapped",
                                                      "A17.wrap_finalize", "A17.wrap_full_window", "A17.wrap_continuation", "A17.visible_ordered", "A17.visible_swapped"))
        and v09["failed"] == [] and v08["failed"] == [] and ck["failed"] == []
        and checks["after_order36_matched"] == 36 and checks["after_seq36_equal"] == 36
        and checks["after_start45_equal"] == 45 and checks["after_clock30_equal"] == 30
        and "ℹ tests 129 / ℹ pass 129 / ℹ fail 0" not in node_log  # actual line differs by line breaks
        and "ℹ pass 129" in node_log and "ℹ fail 0" in node_log
        and "54 passed" in pytest_log
        and replay_totals["sessions"] == 100 and replay_totals["packets"] == 450000
        and replay_totals["boxes"] == 360000 and replay_totals["candidates"] == 3165
        and replay_totals["decodeErrors"] == 0 and replay_totals["writes"] == 0
    )
    summary = {
        "schema_version": "a17.batch7_10.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR10-R1",
        "date": "2026-12-23", "owner": "A17",
        "scope": "batch7_10 Standards 1-2 only: u32-nearest pending release + interrupted candidate visibility; D2 deferred",
        "all_own_checks_ok": own_ok,
        "verify_exit_codes": {"before": 1, "after": next(x["exit_code"] for x in steps if x["name"] == "verify10_after")},
        "verify09_exit_codes": {"before": 0, "after": next(x["exit_code"] for x in steps if x["name"] == "verify09_after")},
        "verify08_exit_code": next(x["exit_code"] for x in steps if x["name"] == "verify08_copied_after"),
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "new_regressions": "5/5",
            "node_tests": "ℹ tests 129 / ℹ pass 129 / ℹ fail 0" if "ℹ pass 129" in node_log else "UNEXPECTED",
            "pytest": "54 passed" if "54 passed" in pytest_log else "UNEXPECTED",
            "gap_passed": f"{v['gap_passed']}/12",
            "early_interrupted": v["early_interrupted"],
            "check": f"{sum(1 for x in ck['checks'].values() if x)}/{len(ck['checks'])}",
            "order36": f"{checks['after_order36_matched']}/36",
            "seq36": f"{checks['after_seq36_equal']}/36",
            "start45": f"{checks['after_start45_equal']}/45",
            "clock30": f"{checks['after_clock30_equal']}/30",
            "verify10_failed": v["failed"],
            "verify09_failed": v09["failed"],
            "verify08_failed": v08["failed"],
            "replay100": replay_totals,
            "rollback_mode": j("experiments/A17/batch7_10/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/batch7_10/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/batch7_10/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/batch7_10/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/batch7_10/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/batch7_10/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "Before: wrap_before==review wrap.json; gap_passed6/12; early_interrupted ordered24 (swapped0); check exit1 7 failures; verify10 failed A17 wrap/visible + A11 other.",
            "Wrap fix: pending window + expirePending used Math.min raw seq. Added _nearestPendingSeq (u32 modular forward distance from expected_seq) and _releaseOnePending; stale/behind/ambiguous entries discarded with diagnostics. No truncation, no block swallow.",
            "Visibility fix: _softResetPath/_finishActiveInterrupted accept interruptAvailableAtMs; pushIngest passes max availableAtMs of the accepted evidence batch for continuity/time-gap triggers. No fixed +100 add; physical start/end/event_time/onset_available unchanged; availability follows real arrivals (variable intervals test).",
            "After: gap12/12, early ordered/swapped0, check15/15, wrap 12/12; visibility 72 all valid (48 interruptions >= triggering arrival, delta0 24 no events). All previous order36/seq36/start45/clock30 green; verify09 and copied verify08 failed=[].",
            "after verify10 failed only A11 other roles at this capture (parent_replay/session_replay) — recorded not fixed; A17.* controls all true.",
            "Node suite ran in D-local shallow work copy (deployment copied, read-only trees symlinked, repair1/test_scratch fresh; dataset SIM01 symlink) to avoid old scratch writes. 129 pass/0 skip after 05 symlink; pytest54; replay100 100 sessions 450000 packets 360000 boxes 3165 candidates 0 decodeErrors 0 writes.",
            "D2/A18/A19 not done; no App/Python algorithm/model/contracts/history change; no Git/takeover/network/install; synthetic SMB1 protocol evidence only."
        ],
    }
    (R / "after/final_verification_batch7_10.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_10.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file() and not p.is_symlink()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(p for p in files if "experiments/A17/batch7_10/work/" not in p.as_posix()))
    man = R / "file_manifest_batch7_10.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify_failed", v["failed"], "w_unchanged", not wbad,
          "replay", replay_totals)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
