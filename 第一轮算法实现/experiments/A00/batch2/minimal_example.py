#!/usr/bin/env python3
"""A00-B1-R2 minimal run: formal contract-1.0.0 envelope on an empty registry."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from smartmuscle.core import validate_runtime_envelope  # noqa: E402
from smartmuscle.pipeline import build_pipeline  # noqa: E402


PACKET = {
    "envelope_version": "1.0.0",
    "message_id": "demo-0002",
    "kind": "test.detection_candidate",
    "time_scale": "T1",
    "session_id": "sess-demo",
    "set_id": "set-demo",
    "rep_id": None,
    "set_revision": 0,
    "event_time_ms": 1000.0,
    "available_at_ms": 1260.0,
    "source_ids": ["stream-emg-1", "stream-imu-1"],
    "dedupe_key": "test:stream-emg-1:clock-1:seq-100",
    "payload": {"candidate": {"start_ms": 1000.0, "end_ms": 1200.0}},
}


def main() -> int:
    validation = validate_runtime_envelope(PACKET, expected_time_scale="T1")
    pipeline = build_pipeline()
    report = pipeline.diagnostics()
    first = pipeline.process_stream(PACKET)
    duplicate = pipeline.process_stream(PACKET)
    output = {
        "a01_envelope_valid": validation.valid,
        "diagnostics": report.as_dict(),
        "first_dispatch": asdict(first),
        "duplicate_dispatch": asdict(duplicate),
        "latest_available_at_ms_diagnostic_only": pipeline.latest_available_at_ms,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if validation.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())

