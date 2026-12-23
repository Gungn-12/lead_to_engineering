#!/usr/bin/env python3
"""Minimal executable A13 example (synthetic one-rep curl).

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A13/minimal_example.py

Expected: one tentative visual candidate 0-1200 ms, elbow trough 45 deg at
600 ms with confidence 0.95, ROM 120 deg -> achieved, summary 1/1 and 1/1.
Outputs the same JSON to stdout and experiments/A13/minimal_example_output.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]
sys.path.insert(0, str(E))
sys.path.insert(0, str(E / "tests" / "unit" / "A13"))

from a13_helpers import curl_series, full_target, rep  # noqa: E402
from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.phase.config import PhaseConfig  # noqa: E402
from smartmuscle.phase.vision import evaluate_elbow_minimum  # noqa: E402
from smartmuscle.vision import (  # noqa: E402
    assess_rom,
    extract_trajectory,
    summarize_rom,
    visual_candidates,
)


def main() -> int:
    frames = curl_series([(45.0, 165.0)])
    traj = extract_trajectory(frames, "side", "right")
    found = visual_candidates(traj)
    r = assess_rom(rep("rep-0", 0.0, 1200.0), full_target(), traj)
    summary = summarize_rom([r])
    a11 = evaluate_elbow_minimum(
        found.a11_elbow,
        {"id": "rep-0", "start_ms": 0, "end_ms": 1200, "side": "right"},
        predicted_class="curl",
        cfg=PhaseConfig(),
    )
    output = {
        "note": "synthetic one-rep curl; deterministic; no real video/keypoint data",
        "input": {
            "n_frames": len(frames),
            "view": "side",
            "side": "right",
            "rep": {"rep_id": "rep-0", "start_ms": 0.0, "end_ms": 1200.0,
                    "variant": "full", "predicted_class": "curl", "status": "confirmed"},
            "target": full_target(),
        },
        "extract_trajectory": {
            "trajectory_id": traj.trajectory_id,
            "n_frames": traj.n_frames,
            "t_ms": list(traj.t_ms),
            "elbow_angle_deg": list(traj.elbow_angle_deg),
            "visible": list(traj.visible),
            "confidence": list(traj.elbow_confidence),
            "view": traj.view,
            "projection": traj.projection,
            "side": traj.side,
            "qualified": traj.qualified,
            "source_ids": list(traj.source_ids),
            "version": traj.version,
        },
        "visual_candidates": {
            "status": found.status,
            "signal": found.signal,
            "n_candidates": len(found.candidates),
            "candidates": [
                {
                    "id": c["id"], "start_ms": c["start_ms"], "end_ms": c["end_ms"],
                    "score": c["score"], "status": c["status"], "countable": c["countable"],
                    "evidence_ids": c["evidence_ids"],
                }
                for c in found.candidates
            ],
            "turns": [
                {"time_ms": t["time_ms"], "elbow_angle_deg": t["elbow_angle_deg"],
                 "prominence_deg": t["prominence_deg"], "confidence": t["confidence"]}
                for t in found.turns
            ],
            "evidence_id": found.evidence[0]["id"],
            "validation": {
                "candidate_valid": validate_record(found.candidates[0]).valid,
                "evidence_valid": validate_record(found.evidence[0]).valid,
            },
        },
        "a11_elbow_minimum": {
            "status": a11.status,
            "reason": a11.reason,
            "time_ms": None if a11.candidate is None else a11.candidate.time_ms,
            "confidence": None if a11.candidate is None else a11.candidate.confidence,
            "prominence_deg": a11.prominence_deg,
        },
        "assess_rom": r.to_dict(),
        "summarize_rom": summary.to_dict(),
    }
    text = json.dumps(output, indent=2, ensure_ascii=False)
    (HERE / "minimal_example_output.json").write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
