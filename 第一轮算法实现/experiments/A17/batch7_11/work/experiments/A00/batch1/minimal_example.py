#!/usr/bin/env python3
"""Minimal first-batch A00 run: empty config, one synthetic T1 envelope.

Run from anywhere with Python's bytecode writer disabled:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch1/minimal_example.py
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from smartmuscle.pipeline import build_pipeline  # noqa: E402


PACKET = {
    "message_id": "demo-0001",
    "kind": "test.detection_candidate",
    "time_scale": "T1",
    "session_id": "sess-demo",
    "set_id": "set-demo",
    "rep_id": None,
    "revision": 0,
    "event_time_ms": 1000.0,
    "available_at_ms": 1260.0,
    "source_ids": ["emg-right-01", "imu-right-01"],
    "dedupe_key": "test:emg-right-01:clock-1:seq-100",
    "payload": {"candidate": {"start_ms": 1000.0, "end_ms": 1200.0}},
}


def main() -> int:
    pipeline = build_pipeline()
    report = pipeline.diagnostics()
    first = pipeline.process_stream(PACKET)
    duplicate = pipeline.process_stream(PACKET)
    output = {
        "diagnostics": report.as_dict(),
        "first_dispatch": asdict(first),
        "duplicate_dispatch": asdict(duplicate),
        "latest_available_at_ms_diagnostic_only": pipeline.latest_available_at_ms,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

