#!/usr/bin/env python3
"""A17 round-3 · final verification for the single fixed-vector chain."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E = Path(__file__).resolve().parents[3]
R = E / "experiments/A17/round3"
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
    steps.append(run("build_reference", ["python3", "-B", "experiments/A17/round3/build_round3_reference.py"], "build_round3_reference.log"))
    steps.append(run("single_chain_parity", ["node", "deployment/cli/run_round3_chain.mjs"], "run_round3_chain.log"))
    tests = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    steps.append(run("node_test_suite", ["node", "--test", *tests], "node_test_round3.log"))
    steps.append(run("pytest_a17", ["python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/unit/A17/", "-q", "--junitxml=experiments/A17/round3/pytest_round3.xml"], "pytest_round3.log"))
    steps.append(run("regression_round2", ["node", "deployment/cli/run_round2_parity.mjs"], "regression/round2/run_round2_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/round3/regression/round2"}))
    steps.append(run("regression_7a", ["node", "deployment/cli/run_parity_7a.mjs", "--quiet"], "regression/7a/run_parity_7a.log", {"A17_EVIDENCE_DIR": "experiments/A17/round3/regression/7a"}))
    steps.append(run("regression_7b", ["node", "deployment/cli/run_7b_parity.mjs"], "regression/7b/run_7b_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/round3/regression/7b"}))
    steps.append(run("regression_7c", ["node", "deployment/cli/run_7c_parity.mjs"], "regression/7c/run_7c_parity.log", {"A17_EVIDENCE_DIR": "experiments/A17/round3/regression/7c"}))
    steps.append(run("regression_mode", ["node", "deployment/cli/run_7c_mode_check.mjs"], "regression/7c/run_7c_mode_check.log", {"A17_EVIDENCE_DIR": "experiments/A17/round3/regression/7c"}))
    steps.append(run("export_check", ["python3", "-B", "deployment/export_model.py", "--check"], "export_check.log"))

    def j(rel):
        return json.loads((E / rel).read_text(encoding="utf-8"))

    chain = j("experiments/A17/round3/chain_parity_round3_result.json")
    node_log = (R / "node_test_round3.log").read_text(encoding="utf-8")
    pytest_log = (R / "pytest_round3.log").read_text(encoding="utf-8")
    summary = {
        "schema_version": "a17.round3.final_verification.v1",
        "delivery_version": "A17-B7-ROUND3-R1",
        "date": "2026-12-21", "owner": "A17",
        "all_exit_zero": all(s["exit_code"] == 0 for s in steps),
        "steps": steps,
        "counts": {
            "single_chain_parity": chain["summary"],
            "node_tests": "ℹ tests 86 / ℹ pass 86 / ℹ fail 0" if "ℹ pass 86" in node_log else "UNEXPECTED",
            "pytest": "29 passed" if "29 passed" in pytest_log else "UNEXPECTED",
            "round2_regression": j("experiments/A17/round3/regression/round2/parity_round2_result.json")["summary"],
            "7a": j("experiments/A17/round3/regression/7a/node_parity_7a_result.json")["summary"],
            "7b": j("experiments/A17/round3/regression/7b/parity_7b_result.json")["summary"],
            "7c": j("experiments/A17/round3/regression/7c/parity_7c_result.json")["summary"],
            "mode": j("experiments/A17/round3/regression/7c/mode_controller_7c_result.json")["summary"],
        },
        "single_chain": {
            "description": "ONE fixed 7B SMB1 stream: decode -> ShadowSession candidate -> wholeSessionFeatures -> classifyWholeSession (A10) -> A09 event rev1/rev2 -> A11 historical phase -> A16 decideFeedback (synthetic ROM evidence fixture) -> PromptLedger -> AudioPromptScheduler.",
            "comparison_mode": chain["comparison_mode"],
            "first_divergence": chain["summary"]["first_divergence"],
            "candidate_id": chain["stages"]["candidate"]["candidate_id"],
            "predicted_class": chain["stages"]["classification"]["predicted_class"],
            "turn_time_ms": chain["stages"]["a11"]["resolution"]["turn_time_ms"],
            "feedback_status": chain["stages"]["feedback"]["decision"]["status"],
            "feedback_selected": chain["stages"]["feedback"]["decision"]["selected"],
            "prompt_feedback_id": chain["stages"]["feedback"]["prompt_feedback_id"],
            "audio_spoken_once": len(chain["stages"]["audio"]["spoken_ids"]) == 1,
            "corrected_divergence_found_while_building": [
                "a11.turn_candidates.grid.imu_first_index: expected 500, got 0",
                "a16.feedback_decision.input_digest: float-vs-int canonicalization; fixed by using int decision_time_ms 5900",
            ],
        },
        "notes": [
            "independent A17 adapter on the 7B fixed stream; A00 is still A00-B7-RETRY1-PREP-1 candidate (ready=false dispatch_enabled=false) and A00-B7-RETRY1-FREEZE-1 did not close A17-01/A17-03.",
            "production takeover remains disabled: qualified_takeover_paths=[]",
            "feedback_evidence is a synthetic A16 ROM evidence fixture used only for chain wiring, not a measured ROM result.",
            "A11/A16/A09 ports remain narrow; see docs/modules/A17.md §23–27 and round3 README.",
        ],
    }
    (R / "final_verification_round3.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audit7a = json.loads((E / "experiments/A17/7a/source_audit_7a.json").read_text(encoding="utf-8"))
    wbase = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio")
    wbad = []
    for key, val in audit7a["file_hashes"].items():
        if key.startswith("W/"):
            name = key.split("/")[-1]
            if hashlib.sha256((wbase / name).read_bytes()).hexdigest() != val:
                wbad.append(key)
    w = {"schema_version": "a17.round3.w_unchanged.v1", "w_files_unchanged": not wbad, "changed": wbad}
    (R / "w_unchanged_round3.json").write_text(json.dumps(w, indent=1) + "\n", encoding="utf-8")

    files = []
    for root in ["configs/A17", "deployment", "experiments/A17", "models/bundles", "tests/unit/A17"]:
        base = E / root
        if base.exists():
            files += [p for p in base.rglob("*") if p.is_file()]
    files += [E / "docs/modules/A17.md", E / "reports/handoff/A17_交接报告.md"]
    files = sorted(set(files))
    man = R / "file_manifest_round3.sha256"
    lines = []
    for p in files:
        if p.resolve() == man.resolve():
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(E).as_posix()}")
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest entries", len(lines), "all_exit_zero", summary["all_exit_zero"], "w_unchanged", w["w_files_unchanged"])
    return 0 if summary["all_exit_zero"] and w["w_files_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
