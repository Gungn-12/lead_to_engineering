"""A17 7C · pytest: prompt suppression / history / audio dedupe / mode transitions."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node runtime unavailable")

REF = "experiments/A17/7c/python_reference_7c.v1.json"
PARITY = "experiments/A17/7c/parity_7c_result.json"
NODE_OUT = "experiments/A17/7c/node_7c_prompt_result.json"
MODE = "experiments/A17/7c/mode_controller_7c_result.json"
CFG = "configs/A17/7c.config.json"


SCRATCH = E / "experiments/A17/repair1/test_scratch/pytest_7c"
SCRATCH.mkdir(parents=True, exist_ok=True)


def read_json(rel: str):
    return json.loads((E / rel).read_text(encoding="utf-8"))


def _run_cli(script: str):
    env = dict(os.environ)
    env["A17_EVIDENCE_DIR"] = str(SCRATCH)
    p = subprocess.run([NODE, script], cwd=str(E), capture_output=True, text=True, timeout=300, env=env)
    assert p.returncode == 0, p.stderr[-2000:]
    return p


def prompt_parity():
    _run_cli("deployment/cli/run_7c_parity.mjs")
    return json.loads((SCRATCH / "parity_7c_result.json").read_text(encoding="utf-8")), json.loads(
        (SCRATCH / "node_7c_prompt_result.json").read_text(encoding="utf-8")
    )


def mode_result():
    _run_cli("deployment/cli/run_7c_mode_check.mjs")
    return json.loads((SCRATCH / "mode_controller_7c_result.json").read_text(encoding="utf-8"))


def test_7c_reference_cases_and_python_a16_recompute():
    ref = read_json(REF)
    assert ref["config_version"] == "A16-CFG-B6-R2"
    assert len(ref["cases"]) == 14
    statuses = {c["id"]: c["expected"]["status"] for c in ref["cases"]}
    assert statuses["priority_select_rom"] == "issued"
    assert statuses["duplicate_dedupe_key"] == "duplicate"
    assert statuses["suppressed_cooldown_only_rom"] == "suppressed_cooldown"
    assert statuses["cooldown_fallback_to_lowering_fast"] == "issued"
    assert statuses["frozen_suspected_merge"] == "frozen_suspected_merge"
    assert statuses["pending_confirmation"] == "pending_confirmation"
    assert statuses["invalid_rep"] == "not_eligible"
    assert statuses["message_id_first"] == "issued"
    assert statuses["duplicate_message_id"] == "duplicate"

    # independent Python recompute of two representative cases using real A16
    from smartmuscle.coaching import decide_feedback

    for cid in ("priority_select_rom", "suppressed_cooldown_only_rom", "cooldown_fallback_to_lowering_fast"):
        c = next(x for x in ref["cases"] if x["id"] == cid)
        got = decide_feedback(c["rep"], c["evidence"], c["history"]).to_dict()
        assert got == c["expected"], cid


@needs_node
def test_7c_prompt_parity_cli_23_of_23():
    r, _ = prompt_parity()
    assert r["summary"]["ok"] is True
    assert r["summary"]["total_checks"] == 23
    assert r["summary"]["passed"] == 23
    assert r["summary"]["failed"] == 0
    assert r["summary"]["first_divergence"] is None
    assert all(c["ok"] for c in r["checks"])


@needs_node
def test_7c_mode_controller_check_30_of_30_and_production_takeover_blocked():
    r = mode_result()
    assert r["summary"]["ok"] is True
    assert r["summary"]["total_checks"] == 30
    assert r["summary"]["passed"] == 30
    assert r["production_qualified_paths"] == []
    assert r["testOnlyHarness"] is True
    assert r["calls"]["legacyWrites"] == 0
    by_id = {c["id"]: c for c in r["checks"]}
    assert by_id["production_takeover_blocked_no_qualified_path"]["ok"] is True
    assert by_id["rollback_returns_to_previous_shadow"]["ok"] is True
    assert by_id["old_session_still_readable_during_takeover"]["ok"] is True
    assert by_id["takeover_emit_uses_only_a09_equiv_outlet"]["ok"] is True
    assert by_id["takeover_emit_uses_only_a16_equiv_outlet"]["ok"] is True


@needs_node
def test_7c_ledger_flow_and_audio_dedupe_are_recorded():
    ref = read_json(REF)
    _, node = prompt_parity()
    assert node["ledger_flow"] == ref["ledger_flow"]
    assert len(ref["ledger_flow"]) == 5
    assert ref["ledger_flow"][2]["status"] == "suppressed_cooldown"
    assert ref["ledger_flow"][2]["feedback_log_len"] == 1
    assert ref["ledger_flow"][2]["decision_log_len"] == 2
    assert ref["ledger_before_switch"] == ref["ledger_after_switch"]
    # audio speak-once: first issued speaks, duplicate same id does not
    log = node["audio_log"]
    assert log[0]["spoken"] is True
    assert log[1]["spoken"] is False and log[1]["reason"] == "already_spoken"
    assert log[2]["spoken"] is True
    assert log[3]["spoken"] is False
    assert len(node["audio_spoken_ids"]) == 2


def test_7c_production_has_no_qualified_takeover_path():
    cfg = read_json(CFG)
    assert cfg["qualified_takeover_paths"] == []
    assert cfg["modes"]["takeover"].startswith("present in RuntimeModeController")
    assert len(cfg["capability_classification"]["not_implemented"]) > 0
    assert any("takeover" in x for x in cfg["capability_classification"]["not_implemented"])
    # 7B local injection was explicitly NOT end-to-end; it must not enable takeover
    li = read_json("experiments/A17/7b/local_injection_7b_result.json")
    assert li["not_end_to_end"] is True
