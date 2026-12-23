"""A17 7B · pytest checks for SMB1 stream / watermark / shadow replay parity.

The 7B scope is the read-only shadow replay: raw SMB1 -> decode -> ingest
watermark -> A08 streaming boxes/candidate.  A09/A11 downstream is checked by
injected-intermediate LOCAL tests only (see `verify_local_injection_7b.py`).
"""

from __future__ import annotations

import hashlib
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

STREAM = "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"
REF = "experiments/A17/7b/python_reference_7b.v1.json"
NODE_OUT = "experiments/A17/7b/node_7b_replay_result.json"
PARITY = "experiments/A17/7b/parity_7b_result.json"


SCRATCH = E / "experiments/A17/repair1/test_scratch/pytest_7b"
SCRATCH.mkdir(parents=True, exist_ok=True)


def read_json(rel: str):
    return json.loads((E / rel).read_text(encoding="utf-8"))


def scratch_json(name: str):
    return json.loads((SCRATCH / name).read_text(encoding="utf-8"))


def test_7b_stream_sha_and_reference_identity():
    stream = read_json(STREAM)
    ref = read_json(REF)
    digest = hashlib.sha256(("\n".join(stream["lines"]) + "\n").encode("utf-8")).hexdigest()
    assert digest == stream["sha256"]
    assert ref["stream_sha256"] == stream["sha256"]
    assert stream["n_bins"] == 75 == len(stream["lines"])
    assert ref["n_bins"] == 75
    assert len(ref["decode"]["summaries"]) == 75
    assert len(ref["ingest"]["steps"]) == 75
    assert ref["detector"]["mode"] == "emg_imu"
    assert len(ref["detector"]["boxes"]) == 75
    assert len(ref["detector"]["candidates"]) == 1
    assert stream["synthetic"] is True and stream["not_real_human_data"] is True


def test_7b_python_raw_stream_end_to_end_reference_values():
    ref = read_json(REF)
    cand = ref["detector"]["candidates"][0]
    assert (cand["candidate_id"], cand["start_ms"], cand["end_ms"]) == (
        "a08:emg_imu:a17-7b-demo:c1", 5000.0, 5700.0,
    )
    assert cand["status"] == "closed" and cand["complete"] is True
    assert cand["reason"] == "hysteresis_exit_confirmed"
    assert cand["available_at_ms"] == 5800.0
    assert cand["onset_available_at_ms"] == 5100.0
    assert cand["n_bins"] == 7
    assert abs(cand["score"] - 0.6856902356902358) < 1e-15
    assert ref["detector"]["flush"]["complete"] is True
    assert ref["detector"]["flush"]["coverage_complete"] is True
    assert ref["detector"]["final_snapshot"]["machine_state"] == "rest"
    assert ref["detector"]["final_snapshot"]["next_box_index"] == 75

    a09 = ref["a09"]
    assert a09["first_ingest"]["counts"]["completed_roundtrip"] == 1
    assert a09["first_ingest"]["counts"]["event_units"] == 1
    assert a09["first_ingest"]["events"][0]["id"] == "rep-a08:emg_imu:a17-7b-demo:c1"
    assert a09["first_ingest"]["events"][0]["countable"] is True
    assert a09["duplicate_ingest"]["changed"] is False
    assert a09["duplicate_ingest"]["revision"] == 1
    assert a09["duplicate_ingest"]["duplicate_candidate_ids"] == ["a08:emg_imu:a17-7b-demo:c1"]
    rev = a09["revision2_ingest"]["events"][0]
    assert rev["revision"] == 2 and rev["start_ms"] == 5000.0 and rev["end_ms"] == 5650.0
    assert rev["status"] == "confirmed" and rev["countable"] is True
    assert [h["revision"] for h in a09["history"]] == [1, 2]
    assert a09["conflict_error"]["code"] == "CANDIDATE_REVISION_CONFLICT"
    assert a09["order_error"]["code"] == "CANDIDATE_REVISION_ORDER"

    a11 = ref["a11"]["phase_resolution"]
    assert a11["status"] == "available"
    assert a11["turn_time_ms"] == 5560.0
    assert [(p["phase_type"], p["start_ms"], p["end_ms"]) for p in a11["phases"]] == [
        ("concentric", 5000.0, 5560.0),
        ("eccentric", 5560.0, 5700.0),
    ]
    assert all(p["status"] == "pending" for p in a11["phases"])
    assert a11["four_stage_complete"] is False


def test_7b_routing_conditional_flex_gate_values():
    ref = read_json(REF)
    by_id = {c["id"]: c for c in ref["routing"]}
    assert by_id["no_calibration__emg_imu_flex"]["expected"]["primary"] == "emg_imu"
    assert by_id["a04_02_three_trials__emg_imu_flex"]["expected"]["primary"] == "emg_imu_flex"
    assert by_id["a04_05_uncalibrated__emg_imu_flex"]["expected"]["primary"] == "emg_imu"
    assert "flex_gate_closed" in by_id["a04_05_uncalibrated__emg_imu_flex"]["expected"]["disabled_reasons"]["emg_imu_flex"]
    assert by_id["a04_05_uncalibrated__emg_imu_flex"]["expected"]["flex_gate"]["reason"] == "flex_polarity_conflict"
    # never zero-fill FLEX: the emg_imu fallback is explicitly allowed
    assert "emg_imu" in by_id["a04_05_uncalibrated__emg_imu_flex"]["expected"]["allowed_modes"]
    assert "emg_imu_flex" not in by_id["a04_05_uncalibrated__emg_imu_flex"]["expected"]["allowed_modes"]


@needs_node
def test_7b_js_shadow_parity_cli_passes():
    env = dict(os.environ)
    env["A17_EVIDENCE_DIR"] = str(SCRATCH)
    p = subprocess.run(
        [NODE, "deployment/cli/run_7b_parity.mjs"], cwd=str(E), capture_output=True, text=True, timeout=300, env=env
    )
    assert p.returncode == 0, p.stderr[-2000:]
    parity = scratch_json("parity_7b_result.json")
    assert parity["summary"]["ok"] is True
    assert parity["summary"]["total_checks"] == 29
    assert parity["summary"]["passed"] == 29
    assert parity["summary"]["failed"] == 0
    assert parity["summary"]["first_divergence"] is None
    assert parity["summary"]["max_abs_diff_any_float"] == 0
    assert parity["checks_group_counts"] == {"decode": 7, "ingest": 9, "detector": 7, "routing": 6}

    node_out = scratch_json("node_7b_replay_result.json")
    assert node_out["runtime_mode"] == "shadow"
    assert node_out["read_only"] is True
    assert node_out["stats"]["blocksDecoded"] == 75
    assert node_out["stats"]["boxes"] == 75
    assert node_out["stats"]["candidates"] == 1
    assert node_out["stats"]["ledgerWrites"] == 0
    assert node_out["stats"]["countWrites"] == 0
    assert node_out["stats"]["promptWrites"] == 0
    assert node_out["stats"]["audioCalls"] == 0
    assert node_out["stats"]["decodeErrors"] == 0
    assert node_out["final"]["complete"] is True


def test_7b_local_injection_result_is_explicitly_local_only():
    p = read_json("experiments/A17/7b/local_injection_7b_result.json")
    assert p["method"] == "INJECTED_INTERMEDIATE_LOCAL_ONLY"
    assert p["not_end_to_end"] is True
    assert p["summary"]["ok"] is True
    assert p["summary"]["total_checks"] == 18
    assert p["summary"]["failed"] == 0
    # do not claim an end-to-end JS A09/A11 port
    assert "NOT ported to JS" in p["caveat"]
    assert p["first_failure"] is None


def test_7b_lists_unfinished_gaps_not_claimed():
    """7B explicitly lists what is NOT in JS: A09/A11 downstream local-only."""
    parity = read_json(PARITY)
    text = " ".join(parity["not_in_js_scope"])
    assert "A09" in text and "A11" in text and "7C" in text
    assert " NOT ported to JS" in text
