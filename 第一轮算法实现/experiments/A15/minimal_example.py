"""Run from E: python3 -B experiments/A15/minimal_example.py (synthetic only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import (  # noqa: E402
    decompose_delays,
    pair_bilateral,
    shoulder_arm_metrics,
)
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402

SESSION = "sess-a15-minimal"
SET = "set-a15-minimal"
CLOCK = "clock-a15-minimal"


def shoulder_node(site: str, intervals: list[list[float]]) -> dict:
    return {
        "id": f"node-{site}",
        "revision": 1,
        "side": "left",
        "body_site": site,
        "calibration_id": f"cal-left-{site}",
        "calibration_version": "synthetic-v1",
        "reference_id": f"ref-left-{site}",
        "activity_intervals_ms": intervals,
    }


def main() -> dict:
    synergy = shoulder_arm_metrics(
        {
            "shoulder": shoulder_node("shoulder", [[0, 100]]),
            "arm": shoulder_node("upper_arm", [[50, 150]]),
        }
    )

    a09 = RepetitionLedger(session_id=SESSION, set_id=SET)
    a09.ingest_candidates(
        main=[
            {
                "id": "L1",
                "side": "left",
                "kind": "activity",
                "start_ms": 1120.0,
                "end_ms": 2700.0,
                "event_time_ms": 2700.0,
                "available_at_ms": 2800.0,
                "source_path": "arm-ring",
                "source_ids": ["stream-left-arm"],
                "score": 1.0,
            },
            {
                "id": "R1",
                "side": "right",
                "kind": "activity",
                "start_ms": 1000.0,
                "end_ms": 2500.0,
                "event_time_ms": 2500.0,
                "available_at_ms": 2600.0,
                "source_path": "arm-ring",
                "source_ids": ["stream-right-arm"],
                "score": 1.0,
            },
        ]
    )
    enriched = []
    for leaf in a09.active_reps().side_leaves:
        item = leaf.to_dict()
        item.update(
            body_site="upper_arm",
            clock_group_id=CLOCK,
            calibration_id=f"cal-{leaf.side}-upper-arm",
            calibration_version="synthetic-v1",
            reference_id=f"ref-{leaf.side}-upper-arm",
            onset_ms=1120.0 if leaf.side == "left" else 1000.0,
            top_entry_ms=1650.0 if leaf.side == "left" else 1500.0,
            top_exit_ms=1750.0 if leaf.side == "left" else 1600.0,
        )
        enriched.append(item)
    pairing = pair_bilateral(
        [item for item in enriched if item["side"] == "left"],
        [item for item in enriched if item["side"] == "right"],
    )
    delays = decompose_delays(
        pairing.matches[0], {"onset_diff_ms": 40.0, "up_diff_ms": 60.0}
    )
    written = a09.ingest_pairing_receipts(pairing.receipts)
    replay = a09.ingest_pairing_receipts(pairing.receipts)
    return {
        "evidence_grade": "synthetic_constructed_example_not_measured",
        "shoulder_arm": {
            "status": synergy.status,
            "valid_intersection_ms": list(synergy.valid_intersection or []),
            "iou": synergy.iou,
            "coverage": {
                "shoulder": synergy.coverage_shoulder,
                "arm": synergy.coverage_arm,
            },
            "trajectory_status": synergy.trajectory_status,
        },
        "pairing": {
            "status": pairing.status,
            "mode": pairing.mode,
            "pairing_version": pairing.pairing_version,
            "left_id": pairing.matches[0].left_id,
            "left_revision": pairing.matches[0].left_revision,
            "right_id": pairing.matches[0].right_id,
            "right_revision": pairing.matches[0].right_revision,
            "receipt_kind": pairing.receipts[0]["kind"],
            "summary_suggestion": pairing.receipts[0]["payload"]["summary_suggestion"],
        },
        "decomposition": {
            "onset_difference_ms": delays.onset.value,
            "onset_interval_ms": list(delays.onset.interval or []),
            "up_duration_difference_ms": delays.up_duration.value,
            "up_duration_interval_ms": list(delays.up_duration.interval or []),
            "confirmed_claims": list(delays.confirmed_claims),
        },
        "a09_actual_writer": {
            "before_event_units": 2,
            "after_event_units": written.counts.event_units,
            "after_bilateral_groups": written.counts.bilateral_groups,
            "replay_changed": replay.changed,
            "replay_event_units": replay.counts.event_units,
        },
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
