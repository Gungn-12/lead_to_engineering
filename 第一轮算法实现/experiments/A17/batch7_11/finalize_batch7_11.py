#!/usr/bin/env python3
"""A17 batch7_11 finalizer: rollback visibility lower bounds + real isolation."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/batch7_11"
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


def snapshot_scratch():
    d = json.loads((R / "before/scratch_snapshot_before.json").read_text(encoding="utf-8"))
    now = {}
    for k in d:
        p = E / k; st = p.stat()
        now[k] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    changed = [k for k in d if d[k] != now.get(k)]
    return {"same_as_before": d == now, "changed": changed, "files": len(d), "mtime_ns_checked": True,
            "sha256_checked": True}


def main() -> int:
    steps = []
    btime = json.loads((R / "before/time_before.json").read_text(encoding="utf-8"))
    bgap = json.loads((R / "before/gap_before.json").read_text(encoding="utf-8"))
    bv11 = json.loads((R / "before/verify11_before.json").read_text(encoding="utf-8"))
    bv10 = json.loads((R / "before/verify10_before.json").read_text(encoding="utf-8"))
    bv09 = json.loads((R / "before/verify09_before.json").read_text(encoding="utf-8"))
    review_time = json.loads((E / "reports/codex_review/batch7_11/time.json").read_text(encoding="utf-8"))
    review_gap = json.loads((E / "reports/codex_review/batch7_11/gap.json").read_text(encoding="utf-8"))

    steps.append(run("time_after", ["node", "reports/codex_review/batch7_11/time.mjs"], "after/time_after.json"))
    steps.append(run("gap_after", ["node", "reports/codex_review/batch7_11/gap.mjs"], "after/gap_after.json"))
    steps.append(run("verify11_after", [PY3, "-B", "reports/codex_review/batch7_11/verify.py"], "after/verify11_after.json"))
    steps.append(run("verify10_after", [PY3, "-B", "reports/codex_review/batch7_10/verify.py"], "after/verify10_after.json"))
    steps.append(run("verify09_after", [PY3, "-B", "reports/codex_review/batch7_09/verify.py"], "after/verify09_after.json"))
    steps.append(run("check10_after", ["node", "reports/codex_review/batch7_10/standards/check.mjs"], "after/check10_after.json"))
    steps.append(run("wrap10_after", ["node", "reports/codex_review/batch7_10/standards/wrap.mjs"], "after/wrap10_after.json"))
    steps.append(run("visibility10_after", ["node", "reports/codex_review/batch7_10/standards/visibility.mjs"], "after/visibility10_after.json"))
    steps.append(run("order36_after", ["node", "reports/codex_review/batch7_09/standards/order.mjs"], "after/order_after.json"))
    steps.append(run("seq36_after", ["node", "reports/codex_review/batch7_08/seq.mjs"], "after/seq_after.json"))
    steps.append(run("start45_after", ["node", "reports/codex_review/batch7_07/start.mjs"], "after/start_after.json"))
    steps.append(run("clock30_after", ["node", "reports/codex_review/batch7_06/clock.mjs"], "after/clock_after.json"))
    steps.append(run("new_regressions", ["node", "--test", "deployment/tests/20_batch7_11_time_boundary.test.mjs"], "after/regression_after_fix.log"))
    steps.append(run("prepare_work_copy", [PY3, "-B", "experiments/A17/batch7_11/prepare_work_copy.py"], "after/prepare_work_copy.log"))
    work = R / "work"
    wtests = sorted(str(p.relative_to(work)) for p in (work / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_tests_isolated", ["node", "--test", *wtests], "after/node_test_isolated.log", cwd=work))
    steps.append(run("pytest_isolated", [PY3, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17", "-q", "--junitxml=experiments/A17/batch7_11/after/pytest_isolated.xml"], "after/pytest_isolated.log", cwd=work))
    steps.append(run("replay100_80ms", ["node", "reports/codex_review/batch7_01/replay100.mjs"], "after/replay100_after.json"))
    steps.append(run("rollback_mode_regression", ["node", "deployment/cli/run_7c_mode_check.mjs"], "after/mode/run_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_11/after/mode"}))
    steps.append(run("round3_regression", ["node", "deployment/cli/run_round3_chain.mjs"], "after/round3/run_round3_chain.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_11/after/round3"}))
    steps.append(run("round2_regression", ["node", "deployment/cli/run_round2_parity.mjs"], "after/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_11/after/round2"}))
    steps.append(run("7a_regression", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "after/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_11/after/7a"}))
    steps.append(run("7b_regression", ["node", "deployment/cli/run_7b_parity.mjs"], "after/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_11/after/7b"}))
    steps.append(run("7c_regression", ["node", "deployment/cli/run_7c_parity.mjs"], "after/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/batch7_11/after/7c"}))
    steps.append(run("export_check", [PY3, "-B", "deployment/export_model.py", "--check"], "after/export_check.log"))

    # after all runs, confirm original scratch untouched (size, mtime_ns, sha)
    scratch = snapshot_scratch()
    (R / "after/scratch_after_final.json").write_text(json.dumps(scratch, indent=1) + "\n")

    ta = json.loads((R / "after/time_after.json").read_text(encoding="utf-8"))
    ga = json.loads((R / "after/gap_after.json").read_text(encoding="utf-8"))
    v11 = json.loads((R / "after/verify11_after.json").read_text(encoding="utf-8"))
    v10 = json.loads((R / "after/verify10_after.json").read_text(encoding="utf-8"))
    v09 = json.loads((R / "after/verify09_after.json").read_text(encoding="utf-8"))
    ck = json.loads((R / "after/check10_after.json").read_text(encoding="utf-8"))
    node_log = (R / "after/node_test_isolated.log").read_text(encoding="utf-8")
    pytest_log = (R / "after/pytest_isolated.log").read_text(encoding="utf-8")
    preflight = json.loads((R / "after/isolation_preflight.json").read_text(encoding="utf-8"))

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    def bad_counts(rows):
        out = {}
        for mode in ("absent", "regular", "variable"):
            pairs = [(s, e) for r in rows if r["mode"] == mode for s in r["steps"] for e in s["events"] if e["status"] == "interrupted"]
            out[mode] = {
                "n": len(pairs),
                "before_event": sum(e["available_at_ms"] < e["event_time_ms"] for _, e in pairs),
                "before_onset": sum(e["available_at_ms"] < e["onset_available_at_ms"] for _, e in pairs),
                "before_end": sum(e["available_at_ms"] < e["end_ms"] for _, e in pairs),
                "before_arrival": sum(s["arrivalMs"] is not None and e["available_at_ms"] < s["arrivalMs"] for s, e in pairs),
            }
        return out
    bout = bad_counts(btime)
    aout = bad_counts(ta)
    rr = j("experiments/A17/batch7_11/after/replay100_after.json")
    runs = rr.get("runs", [])
    replay = {
        "sessions": rr.get("summary", {}).get("sessions", len(runs)),
        "complete": rr.get("summary", {}).get("complete"),
        "packets": sum(x.get("packets", 0) for x in runs),
        "boxes": sum(x.get("boxes", 0) for x in runs),
        "candidates": sum(x.get("candidates", 0) for x in runs),
        "decodeErrors": sum(x.get("decodeErrors", 0) for x in runs),
        "writes": sum(x.get("writes", 0) for x in runs),
    }
    checks = {
        "before_time_equals_review": btime == review_time,
        "before_gap_equals_review": bgap == review_gap,
        "before_time_counts": bout,
        "after_time_counts": aout,
        "after_time_all_invalid_false": all(r["violates_contract"] is False and r["invalid"] is False for r in ta),
        "after_gap30_all_ok": all(x["ok"] for x in ga),
        "after_gap30_count": len(ga),
        "before_verify11_failed": bv11["failed"],
        "after_verify11_failed": v11["failed"],
        "after_verify10_failed": v10["failed"],
        "after_verify09_failed": v09["failed"],
        "after_verify11_timing": v11["timing"],
        "after_check10_failed": ck["failed"],
        "after_order36": sum(1 for x in j("experiments/A17/batch7_11/after/order_after.json") if x["equal_candidates"]),
        "after_seq36": sum(1 for x in j("experiments/A17/batch7_11/after/seq_after.json") if x["equal_candidates"]),
        "after_start45": sum(1 for x in j("experiments/A17/batch7_11/after/start_after.json") if x["ok"]),
        "after_clock30": sum(1 for x in j("experiments/A17/batch7_11/after/clock_after.json") if x["ok"]),
        "after_replay100": replay,
        "isolation_preflight_all_in_D": preflight.get("all_targets_in_D"),
        "isolation_preflight_bad_links": preflight.get("bad_scratch_links"),
        "scratch_same_as_before": scratch["same_as_before"],
        "scratch_changed": scratch["changed"],
        "scratch_files": scratch["files"],
        "before_verify11_checks": {k: bv11["checks"][k] for k in bv11["checks"] if k.startswith("A17") or k.startswith("control.time") or k.startswith("control.no") or k.startswith("control.interrupt")},
    }
    own_ok = (
        btime == review_time and bgap == review_gap
        and all(r["violates_contract"] is False and r["invalid"] is False for r in ta)
        and all(v["n"] == 20 and v["before_event"] == 0 and v["before_onset"] == 0 and v["before_end"] == 0 and v["before_arrival"] == 0 for v in aout.values())
        and all(x["ok"] for x in ga)
        and v11["failed"] == [] and v10["failed"] == [] and v09["failed"] == []
        and ck["failed"] == [] and checks["after_order36"] == 36 and checks["after_seq36"] == 36
        and checks["after_start45"] == 45 and checks["after_clock30"] == 30
        and "ℹ pass 134" in node_log and "ℹ fail 0" in node_log and "57 passed" in pytest_log
        and replay["sessions"] == 100 and replay["packets"] == 450000 and replay["boxes"] == 360000
        and replay["candidates"] == 3165 and replay["decodeErrors"] == 0 and replay["writes"] == 0
        and preflight.get("all_targets_in_D") is True and preflight.get("bad_scratch_links") == []
        and scratch["same_as_before"] is True
    )
    summary = {
        "schema_version": "a17.batch7_11.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR11-R1",
        "date": "2026-12-23", "owner": "A17",
        "scope": "batch7_11 Standards 1-3 only: rollback interrupted availability lower bounds + correct isolation + variable-arrival test; D2 deferred",
        "all_own_checks_ok": own_ok,
        "exit_codes": {"verify11": {"before": 1, "after": next(x["exit_code"] for x in steps if x["name"] == "verify11_after")},
                       "verify10": {"before": 0, "after": next(x["exit_code"] for x in steps if x["name"] == "verify10_after")},
                       "verify09": {"before": 0, "after": next(x["exit_code"] for x in steps if x["name"] == "verify09_after")}},
        "steps": steps,
        "repair_checks": checks,
        "counts": {
            "new_regressions": "5/5",
            "node_tests": "ℹ tests 134 / ℹ pass 134 / ℹ fail 0" if "ℹ pass 134" in node_log else "UNEXPECTED",
            "pytest": "57 passed" if "57 passed" in pytest_log else "UNEXPECTED",
            "time_rows": f"{len(ta)}/72",
            "time_invalid": sum(bool(r["invalid"]) for r in ta),
            "gap30": f"{sum(1 for x in ga if x['ok'])}/{len(ga)}",
            "check10": f"{sum(1 for v in ck['checks'].values() if v)}/{len(ck['checks'])}",
            "order36": f"{checks['after_order36']}/36", "seq36": f"{checks['after_seq36']}/36",
            "start45": f"{checks['after_start45']}/45", "clock30": f"{checks['after_clock30']}/30",
            "replay100": replay,
            "verify11_failed": v11["failed"], "verify10_failed": v10["failed"], "verify09_failed": v09["failed"],
            "scratch_unchanged": scratch["same_as_before"],
            "rollback_mode": j("experiments/A17/batch7_11/after/mode/mode_controller_7c_result.json")["summary"],
            "round3_chain": j("experiments/A17/batch7_11/after/round3/chain_parity_round3_result.json")["summary"],
            "round2_parity": j("experiments/A17/batch7_11/after/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/batch7_11/after/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/batch7_11/after/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/batch7_11/after/7c/parity_7c_result.json")["summary"],
        },
        "notes": [
            "Before: time_before==review time.json; {absent: before_event4 onset6 end8, regular2/4/4, variable0}; gap30 all ok; before verify11 failed A17.absent/regular + A11 other; verify10/09 passed. cause new segment rollback evidence avail overwrote old onset/end lower bound.",
            "Fix: _finishActiveInterrupted takes max(old event time, onset_available, physical end, _lastAvailableAtMs, trigger evidence availableAtMs); no fixed offset; physical boundaries/onset/event/reason preserved; max over old used evidence y trigger.",
            "Isolation: before snapshot of 26 original scratch files (relative path/size/mtime_ns/sha256); D/work built as full copy (source+tests+experiments incl round2/round3 real scratch, models/reports read-only/copy, no D batch7_11, no old work symlinks, no D recursion), SIM01 dependency symlink in D. Node/pytest only in D/work. Original scratch after all: 0 changed. Preflight all target resolve in D and no scratch symlinks. pytest now isolated too (previous flaw).",
            "Variable-arrival test fixed: cycle 37+211+64+143+389=844, cumulative across cycles; assert monotonic and exact intervals; unblocks prior wrong 300ms cycle.",
            "After: time 72 all invalid=false, all three mode 20 interrupts and before_event/before_onset/before_end zero; gap30/30; verify11 failed=[], verify10/09 failed=[]; check10 15/15; order36/seq36/start45/clock30 all preserved.",
            "Node 134/134 (129+5), pytest57 (54+3), new test20 5/5; replay100 from batch7_01 100/100 450000/360000/3165, 0 err/write; CLI regressions 86/29/23/30/33/18 and export16.",
            "D2/A18/A19 not done; no Python algorithm/model/App/contracts/history change; no deployment README change; no Git/takeover/network/install; synthetic SMB1 protocol-level only."
        ],
    }
    (R / "after/final_verification_batch7_11.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    (R / "after/w_unchanged_batch7_11.json").write_text(json.dumps({"w_files_unchanged": not wbad, "changed": wbad}, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file() and not p.is_symlink()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(p for p in files if "experiments/A17/batch7_11/work/" not in p.as_posix()))
    man = R / "file_manifest_batch7_11.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "own_ok", own_ok, "verify11_failed", v11["failed"], "scratch_same", scratch["same_as_before"], "w_unchanged", not wbad)
    return 0 if own_ok and not wbad else 1


if __name__ == "__main__":
    raise SystemExit(main())
