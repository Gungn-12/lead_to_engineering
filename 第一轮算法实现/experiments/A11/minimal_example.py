"""Minimal public-entry example with deterministic synthetic signals.

Run from E:

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/minimal_example.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.phase import resolve_phases, turn_candidates  # noqa: E402

OUT = Path(__file__).resolve().parent


def main() -> int:
    rep = {
        "id": "example-rep-1",
        "session_id": "example-session",
        "set_id": "example-set",
        "revision": 1,
        "source_ids": ["example-synthetic-source"],
        "start_ms": 0,
        "end_ms": 6000,
    }
    t = np.arange(0, 6000, 10)
    gyro = np.zeros((len(t), 3))
    gyro[:, 0] = np.where(t < 1000, 1.0, -0.2)  # synthetic 1 s up + 5 s down
    flex_t = np.arange(0, 6020, 20)
    flex = np.interp(flex_t, [0, 1000, 1800, 6000], [50.0, 100.0, 80.0, 55.0])
    signals = {"imu": np.column_stack([np.zeros((len(t), 3)), gyro]), "flex": flex}

    historical = turn_candidates(rep, signals)  # frozen public signature
    extended = turn_candidates(
        rep,
        signals,
        strategy="extended",
        target_rhythm_ms={"concentric_ms": 1000, "eccentric_ms": 5000},
    )
    baseline_resolution = resolve_phases(rep, historical, None, None)
    extended_resolution = resolve_phases(rep, extended, None, None)
    records = baseline_resolution.to_a01_records(rep)
    valid = [validate_record(record).valid for record in records]
    if not all(valid):
        raise AssertionError("minimal A01 phase records did not validate")
    payload = {
        "evidence_level": "deterministic_synthetic_minimal_call_not_performance",
        "input": {
            "rep": rep,
            "signal_shape": {"imu": [len(t), 9], "flex": [len(flex)]},
            "clock": "session_ms; IMU native 100 Hz, FLEX native 50 Hz",
            "synthetic_truth_about_ms": 1000.0,
        },
        "historical": {
            "candidate_status": historical.status,
            "selected_candidate": historical.preferred,
            "turn_time_ms": baseline_resolution.turn_time_ms,
            "resolution_status": baseline_resolution.status,
            "phases": [phase.to_dict() for phase in baseline_resolution.phases],
        },
        "extended": {
            "candidate_status": extended.status,
            "selected_candidate": extended.preferred,
            "search_phase_window": [extended.search_low_phase, extended.search_high_phase],
            "turn_time_ms": extended_resolution.turn_time_ms,
            "resolution_status": extended_resolution.status,
            "four_stage_complete": extended_resolution.four_stage_complete,
            "reasons": list(extended_resolution.reasons),
            "phases": [phase.to_dict() for phase in extended_resolution.phases],
        },
        "a01_records_valid": valid,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    (OUT / "minimal_example_output.json").write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
