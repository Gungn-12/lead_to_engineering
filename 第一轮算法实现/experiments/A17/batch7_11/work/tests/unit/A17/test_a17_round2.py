"""A17 round-2 · narrow JS A09/A11/A16 port and visual-candidate chain evidence."""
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
D = E / "experiments/A17/round2"
SCRATCH = D / "test_scratch/pytest_round2"
SCRATCH.mkdir(parents=True, exist_ok=True)


def j(name):
    return json.loads((D / name).read_text(encoding="utf-8"))


def test_round2_reference_and_versions():
    inp = j("round2_inputs.v1.json")
    ref = j("python_reference_round2.v1.json")
    assert ref["delivery_version"] == "A17-B7-ROUND2-R1"
    assert ref["versions"]["a09"] == "A09-B7-R1"
    assert ref["versions"]["a16"] == "A16-B7FIX-R1"
    assert len(inp["a13_visual_cases"]) == 3
    assert [s["name"] for s in ref["a09_trace"]] == [
        "ingest_rev1", "duplicate_rev1", "ingest_rev2", "duplicate_rev2",
        "old_rev1_after_rev2", "conflicting_rev2",
    ]


@needs_node
def test_round2_parity_cli_33_of_33_and_first_divergence_null():
    env = dict(os.environ, A17_EVIDENCE_DIR=str(SCRATCH))
    p = subprocess.run([NODE, "deployment/cli/run_round2_parity.mjs"], cwd=str(E),
                       capture_output=True, text=True, timeout=300, env=env)
    assert p.returncode == 0, p.stderr[-2000:]
    r = json.loads((SCRATCH / "parity_round2_result.json").read_text(encoding="utf-8"))
    assert r["summary"]["ok"] is True
    assert r["summary"]["total_checks"] == 33
    assert r["summary"]["passed"] == 33
    assert r["summary"]["failed"] == 0
    assert r["summary"]["first_divergence"] is None
    assert all(c["ok"] for c in r["checks"])
    assert len(r["visual_chain"]) == 3 and all(v["reachable"] for v in r["visual_chain"])


def test_round2_visual_cases_are_individually_satisfied():
    inp = j("round2_inputs.v1.json")
    v = {c["id"]: c["metrics"] for c in inp["a13_visual_cases"]}
    assert v["short_400ms"]["duration_ms"] < 800
    assert v["low_15deg"]["rom_deg"] < 20
    assert v["peak_130_not_145"]["max_elbow_deg"] < 145
    assert v["peak_130_not_145"]["a11_elbow_qualified"] is True
    # all three reached the Python A09 ledger as countable leaves
    for c in inp["a13_visual_cases"]:
        assert c["a13"]["visual_status"] == "available"
        assert c["a13"]["candidate_count"] == 1


def test_round2_node_result_covers_a09_a11_a16_and_visual():
    n = json.loads((D / "node_round2_result.json").read_text(encoding="utf-8"))
    assert n["delivery_version"] == "A17-B7-ROUND2-R1"
    assert len(n["a09_trace"]) == 6
    assert n["a11"]["turn_candidates"]["preferred"] == "axis_plus_flex"
    assert n["a11"]["resolution"]["turn_time_ms"] == 1200.0
    assert n["a16"]["reference_snapshot_projection"]["values"]["elbow_rom_deg"] == 100
    assert n["a16"]["update_reference"]["accepted"] is True
    assert n["a16"]["feedback_decision"]["status"] == "issued"
    assert len(n["a13_visual_cases"]) == 3
