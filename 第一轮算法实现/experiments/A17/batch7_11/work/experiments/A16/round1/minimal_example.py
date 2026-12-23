#!/usr/bin/env python3
"""A16 round-1 minimal get_reference example (run from E).

Expected output (also saved as minimal_example_output.txt):
  value 100.0
  revision 1
  snapshot_id a16refp-...
  status available
  record_valid True
  a00 values {'elbow_rom_deg': 100.0}
  contract entry reason None
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coaching import get_reference  # noqa: E402
from smartmuscle.core import validate_record  # noqa: E402

CONDITIONS = {
    "action_variant": "curl/dumbbell/right_sagittal",
    "load_kg": 8.0,
    "camera_position": "right_sagittal",
    "side": "right",
    "wear_orientation": "band_arrow_proximal_to_distal",
    "strap_tightness": "3",
    "calibration_version": "cal-a04-demo-v1",
}


def observation(rep_id: str, value: float, t_ms: float) -> dict:
    return {
        "observation_id": f"obs-{rep_id}-rom-r1",
        "rep_id": rep_id,
        "revision": 1,
        "event_version": f"{rep_id}@1",
        "phase": "concentric",
        "metric_key": "elbow_rom_deg",
        "domain": "kinematics",
        "value": value,
        "unit": "deg",
        "quality": 0.9,
        "status": "available",
        "valid": True,
        "event_time_ms": t_ms,
        "available_at_ms": t_ms + 100.0,
        "measurement_definition": "elbow_rom.v1",
        "set_id": "set-1",
        "session_id": "session-demo",
        "subject_id": "subject-demo",
        "day_id": "2026-12-20",
        "conditions": dict(CONDITIONS),
    }


def main() -> int:
    context = {
        "subject_id": "subject-demo",
        "session_id": "session-demo",
        "set_id": "set-1",
        "day_id": "2026-12-21",
        "conditions": dict(CONDITIONS),
        "metric_queries": [
            {
                "metric_key": "elbow_rom_deg",
                "phase": "concentric",
                "unit": "deg",
                "measurement_definition": "elbow_rom.v1",
                "domain": "kinematics",
            }
        ],
        "observations": [
            observation("rep-1", 95.0, 1000.0),
            observation("rep-2", 100.0, 2000.0),
            observation("rep-3", 105.0, 3000.0),
        ],
    }
    snapshot = get_reference(context, 5000.0)
    print("value", snapshot.value("elbow_rom_deg"))
    print("revision", snapshot.revision)
    print("snapshot_id", snapshot.snapshot_id)
    print("status", snapshot.statuses["elbow_rom_deg"])
    print("record_valid", validate_record(snapshot.to_record()).valid)
    print("a00 values", snapshot.to_a00_context()["values"])
    entry = snapshot.to_dict()["entries"][0]
    print("contract entry reason", entry.get("reason"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
