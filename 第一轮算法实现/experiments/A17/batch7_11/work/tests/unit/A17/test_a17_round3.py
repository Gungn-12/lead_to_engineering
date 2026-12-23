"""A17 round-3 · one fixed 7B stream through the JS chain, and the non-zero rep-grid fix."""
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
D = E / "experiments/A17/round3"
SCRATCH = D / "test_scratch/pytest_round3"
SCRATCH.mkdir(parents=True, exist_ok=True)


def j(name):
    return json.loads((D / name).read_text(encoding="utf-8"))


def test_round3_single_chain_reference_exists():
    ref = j("python_reference_round3.v1.json")
    inp = j("round3_inputs.v1.json")
    assert ref["delivery_version"] == "A17-B7-ROUND3-R1"
    assert inp["n_lines"] == 75
    assert ref["decode"]["n_decoded"] == 75
    assert ref["classification"]["status"] == "available"
    assert ref["classification"]["predicted_class"] == "lateral_raise"
    assert ref["a09"]["rev2"]["revision"] == 2
    assert ref["a11"]["turn_candidates"]["preferred"] == "axis_plus_flex"
    assert ref["feedback"]["decision"]["status"] == "issued"


@needs_node
def test_round3_chain_cli_18_of_18_and_first_divergence_null():
    env = dict(os.environ, A17_EVIDENCE_DIR=str(SCRATCH))
    p = subprocess.run([NODE, "deployment/cli/run_round3_chain.mjs"], cwd=str(E),
                       capture_output=True, text=True, timeout=300, env=env)
    assert p.returncode == 0, p.stderr[-2000:]
    r = json.loads((SCRATCH / "chain_parity_round3_result.json").read_text(encoding="utf-8"))
    assert r["summary"]["ok"] is True
    assert r["summary"]["total_checks"] == 18
    assert r["summary"]["passed"] == 18
    assert r["summary"]["failed"] == 0
    assert r["summary"]["first_divergence"] is None
    assert all(c["ok"] for c in r["checks"])
    st = r["stages"]
    assert st["candidate"]["candidate_id"] == "a08:emg_imu:a17-7b-demo:c1"
    assert len(st["whole_session"]["values"]) == 14
    assert st["classification"]["predicted_class"] == "lateral_raise"
    assert st["a09"]["rev2"]["end_ms"] == 5650
    assert st["a11"]["resolution"]["turn_time_ms"] == 5520
    assert st["feedback"]["decision"]["status"] == "issued"
    assert st["feedback"]["prompt_log_len"] == 1
    assert st["audio"]["spoken_ids"] == ["a16fb-522e4997e951e11caa77"]


@needs_node
def test_round3_nonzero_start_grid_equals_python_and_round2_still_33():
    r = j("chain_parity_round3_result.json")
    g = r["stages"]["a11"]["turn_candidates"]["grid"]
    assert g["imu_first_index"] == 500
    assert g["imu_last_index"] == 564
    assert g["flex_anchor_first_ms"] == 5000
    assert g["flex_anchor_last_ms"] == 5640
    assert g["flex_anchor_count"] == 33
    # round2 parity is rerun separately below in isolation
    from subprocess import run
    scratch = SCRATCH / "round2"
    scratch.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, A17_EVIDENCE_DIR=str(scratch))
    p = run([NODE, "deployment/cli/run_round2_parity.mjs"], cwd=str(E), capture_output=True, text=True, timeout=300, env=env)
    assert p.returncode == 0, p.stderr[-500:]
    q = json.loads((scratch / "parity_round2_result.json").read_text(encoding="utf-8"))
    assert q["summary"]["passed"] == 33 and q["summary"]["first_divergence"] is None
