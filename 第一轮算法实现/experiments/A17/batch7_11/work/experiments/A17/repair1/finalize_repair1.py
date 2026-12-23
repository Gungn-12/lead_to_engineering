#!/usr/bin/env python3
"""A17 repair1 · rerun all checks into after/ (never overwriting 7A/B/C evidence),
collect the before→after S1–S4 table, check W untouched, write the manifest."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/repair1"
AFTER = R / "after"
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(name, cmd, log, env_extra=None, timeout=900):
    env = dict(ENV)
    if env_extra:
        env.update(env_extra)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(E), env=env, capture_output=True, text=True, timeout=timeout)
    dt = round(time.time() - t0, 3)
    logp = AFTER / log
    logp.parent.mkdir(parents=True, exist_ok=True)
    logp.write_text(p.stdout + p.stderr, encoding="utf-8")
    e = {"name": name, "cmd": cmd, "env_extra": env_extra or {}, "exit_code": p.returncode,
         "seconds": dt, "log": str(logp.relative_to(E)), "stdout_tail": p.stdout[-250:],
         "stderr_tail": p.stderr[-250:]}
    print(name, "exit", p.returncode, f"{dt}s")
    return e


def main() -> int:
    steps = []
    # Reprobes on the fixed implementation (before evidence is stored separately).
    steps.append(run("probes_after", ["node", "reports/codex_review/batch7_01/probes.mjs"], "probes_node_after.json",
                     timeout=300))
    enva = {"A17_EVIDENCE_DIR": "experiments/A17/repair1/after/7a"}
    steps.append(run("7a_parity", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "7a/run_parity_7a.log", enva))
    steps.append(run("7a_real_threshold", ["node", "deployment/cli/real_threshold_parity_7a.mjs"], "7a/real_threshold.log", enva))
    steps.append(run("7a_first_divergence_demo", ["node", "deployment/cli/demo_first_divergence_7a.mjs"], "7a/demo_first_divergence.log", enva))
    enval = {"A17_EVIDENCE_DIR": "experiments/A17/repair1/after/7b"}
    steps.append(run("7b_parity", ["node", "deployment/cli/run_7b_parity.mjs"], "7b/run_7b_parity.log", enval))
    steps.append(run("7b_local_injection", ["python3", "-B", "experiments/A17/7b/verify_local_injection_7b.py"], "7b/local_injection.log", enval))
    envc = {"A17_EVIDENCE_DIR": "experiments/A17/repair1/after/7c"}
    steps.append(run("7c_parity", ["node", "deployment/cli/run_7c_parity.mjs"], "7c/run_7c_parity.log", envc))
    steps.append(run("7c_mode_check", ["node", "deployment/cli/run_7c_mode_check.mjs"], "7c/run_7c_mode_check.log", envc))
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "export_check.log"))
    steps.append(run("node_test_suite", ["node", "--test", *[str(p.relative_to(E)) for p in sorted((E / "deployment/tests").glob("*.test.mjs"))]], "node_test_repair1.log"))
    steps.append(run("pytest_a17", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q", "--junitxml=experiments/A17/repair1/after/pytest_repair1.xml"], "pytest_repair1.log"))
    steps.append(run("replay100_after", ["node", "experiments/A17/repair1/replay100_repair1.mjs"], "replay100_after.json"))
    steps.append(run("loss_80ms_compare", ["node", "experiments/A17/repair1/loss_80ms_compare.mjs"], "loss_80ms_compare.log"))
    # loss script prints a summary; restore its JSON from stdout was written to log: need capture output json separately.
    # (loss script writes after/loss_80ms_compare.json before printing.)

    before = json.loads((R / "before/probes_node_before.json").read_text(encoding="utf-8"))
    after = json.loads((AFTER / "probes_node_after.json").read_text(encoding="utf-8"))

    def zero(rec):
        return rec.get("feedback", 0) == 0 and rec.get("rep", 0) == 0

    s_checks = {
        "S1_qualification_blocked": {
            "before": {"nonEmptySet": before["nonEmptySet"], "mutatedSet": before["mutatedSet"]},
            "after": {"nonEmptySet": after["nonEmptySet"], "mutatedSet": after["mutatedSet"]},
            "ok": zero(after["nonEmptySet"]) and zero(after["mutatedSet"])
                  and after["nonEmptySet"].get("code") == "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN"
                  and after["default"].get("code") == "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH",
        },
        "S2_repeat_takeover": {
            "before": before["repeatTestOnly"], "after": after["repeatTestOnly"],
            "ok": zero(after["repeatTestOnly"]) and after["repeatTestOnly"].get("code") == "A17_TAKEOVER_ALREADY_ACTIVE",
        },
        "S3_route_gate_polarity": {
            "before": {"uncalibrated": before["uncalibrated"], "negative": before["negative"]},
            "after": {"uncalibrated": after["uncalibrated"], "negative": after["negative"]},
            "ok": after["uncalibrated"]["actual"] == after["uncalibrated"]["route"] == "emg_imu"
                  and after["uncalibrated"]["candidates"] == 1
                  and after["negative"]["polarity"] == -1
                  and after["negative"]["actual"] == "emg_imu_flex",
        },
        "S4_gap": {
            "before": before["gap"], "after": after["gap"],
            "ok": after["gap"]["absent"]["closed"] is False
                  and after["gap"]["absent"]["reason"] == "residual_box"
                  and after["gap"]["recovered"]["closed"] is True,
        },
        "S4_clock_jump": {
            "before": [c["right"] for c in before["clockJump"]],
            "after": [c["right"] for c in after["clockJump"]],
            "ok": all(c["right"] == 1200 and c["first"] == 1100 for c in after["clockJump"]),
        },
        "dataReplay_unchanged_after_fix": before["dataReplay"] == after["dataReplay"],
    }

    # read post counts
    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    p7a = j("experiments/A17/repair1/after/7a/node_parity_7a_result.json")["summary"]
    p7a_t = j("experiments/A17/repair1/after/7a/real_threshold_parity_7a_result.json")["summary"]
    p7b = j("experiments/A17/repair1/after/7b/parity_7b_result.json")["summary"]
    p7b_i = j("experiments/A17/repair1/after/7b/local_injection_7b_result.json")["summary"]
    p7c = j("experiments/A17/repair1/after/7c/parity_7c_result.json")["summary"]
    pm = j("experiments/A17/repair1/after/7c/mode_controller_7c_result.json")["summary"]
    replay = j("experiments/A17/repair1/after/replay100_after.json")
    loss = j("experiments/A17/repair1/after/loss_80ms_compare.json")

    # W unchanged + patch dry-runs (not applied)
    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wf = {}
    for key, val in audit7a["file_hashes"].items():
        if not key.startswith("W/"):
            continue
        name = key.split("/")[-1]
        now = sha(wbase / name)
        wf[key] = {"sha256_7a": val, "sha256_now": now, "unchanged": now == val}
    patch_checks = {}
    for patch in ["第一轮算法实现/deployment/patches/w_shadow_wiring.proposed.patch",
                  "第一轮算法实现/deployment/patches/w_prompt_takeover_wiring.proposed.patch"]:
        p = subprocess.run(["git", "apply", "--check", "--verbose",
                            "--directory=工程文档/1. 软件部分/SmartMuscle-source", patch],
                           cwd=str(E.parent), capture_output=True, text=True, timeout=120)
        patch_checks[patch.split("/")[-1]] = {"exit_code": p.returncode, "applied": False,
                                               "output_tail": (p.stdout + p.stderr)[-300:]}

    # old evidence untouched since 7C manifest (intentional source/CLI/test edits excluded)
    old_lines = (E / "experiments/A17/7c/file_manifest_7c.sha256").read_text(encoding="utf-8").splitlines()
    old_missing = []
    for line in old_lines:
        h, rel = line.split("  ", 1)
        p = E / rel
        if not p.exists() or sha(p) != h:
            old_missing.append(rel)
    old_evidence_changed = [x for x in old_missing if x.startswith("experiments/A17/7a/") or x.startswith("experiments/A17/7b/") or x.startswith("experiments/A17/7c/")]

    wdoc = {"schema_version": "a17.repair1.w_unchanged.v1", "w_files": wf,
            "all_unchanged": all(v["unchanged"] for v in wf.values()), "patch_dry_run": patch_checks}
    (AFTER / "w_unchanged_repair1.json").write_text(json.dumps(wdoc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    node_log = (AFTER / "node_test_repair1.log").read_text(encoding="utf-8")
    pytest_log = (AFTER / "pytest_repair1.log").read_text(encoding="utf-8")
    summary = {
        "schema_version": "a17.repair1.final_verification.v1",
        "delivery_version": "A17-B7C-REPAIR1",
        "round": "第七批返修第一轮",
        "owner": "A17", "date": "2026-12-21",
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps) and all(v["exit_code"] == 0 for v in patch_checks.values()),
        "steps": steps,
        "repair_checks": s_checks,
        "counts": {
            "7a": p7a, "7a_real_threshold": p7a_t, "7b": p7b, "7b_local_injection": p7b_i,
            "7c": p7c, "mode": pm,
            "node_tests": "ℹ tests 74 / ℹ pass 74 / ℹ fail 0" if "ℹ pass 74" in node_log else "UNEXPECTED",
            "pytest": "22 passed" if "22 passed" in pytest_log else "UNEXPECTED",
            "replay100": replay["summary"], "loss80": loss["comparison"],
        },
        "w_unchanged": wdoc["all_unchanged"],
        "patch_dry_run_exit_codes": {k: v["exit_code"] for k, v in patch_checks.items()},
        "old_7c_manifest_mismatches": old_missing,
        "old_evidence_changed": old_evidence_changed,
        "old_evidence_note": "expected CLI/src/test edits only; old 7A/B/C result JSON preserved (old_evidence_changed should be empty or only helper scripts)",
        "new_evidence_root": "experiments/A17/repair1/after",
        "before_evidence_root": "experiments/A17/repair1/before",
    }
    (AFTER / "final_verification_repair1.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_repair1.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{sha(p)}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines))
    print("all_exit_zero", summary["all_exit_zero"], "w unchanged", wdoc["all_unchanged"])
    print("repair checks", {k: (v if not isinstance(v, dict) else v.get("ok", v)) for k, v in s_checks.items()})
    return 0 if summary["all_exit_zero"] and all(v.get("ok") for k, v in s_checks.items() if k != "dataReplay_unchanged_after_fix") and s_checks["dataReplay_unchanged_after_fix"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
