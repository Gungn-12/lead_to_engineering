"""Batch 7 repair round 1 - reproduce P4 / A15-B6-GAP-01 on the current A09.

The scenario is the minimal T4 replan from A15:
  * right R1 [1000,2200), R2 [3000,4200); left L1 rev1 [1020,2220) -> L1 rev2 [3020,4220)
  * A15 `CoordinationLedger` first emits L1(rev1)+R1; after the left revision it
    emits new finalized receipts for L1(rev2)+R2.
  * A09-B6 (before repair): old L1-R1 group stays; the new receipt is rejected.

Read-only for upstream; writes only under experiments/A09/batch7_01/ when the
caller redirects stdout there.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import CoordinationLedger  # noqa: E402
from smartmuscle.repetitions import MODULE_VERSION, RepetitionLedger  # noqa: E402

SESSION = "sess-a15-p4"
SET = "set-a15-p4"
CLOCK = "clock-a15-p4"


def event(side, index, start, length=1200.0, revision=1, prefix=None):
    prefix = prefix or side[0].upper()
    return {
        "id": f"{prefix}{index}",
        "revision": revision,
        "side": side,
        "body_site": "upper_arm",
        "start_ms": float(start),
        "end_ms": float(start + length),
        "countable": True,
        "status": "confirmed",
        "session_id": SESSION,
        "set_id": SET,
        "clock_group_id": CLOCK,
        "calibration_id": f"cal-{side}-upper-arm",
        "calibration_version": "synthetic-v1",
        "reference_id": f"ref-{side}-upper-arm",
    }


def candidate(side, cid, start, end, revision=1):
    return {
        "id": cid,
        "side": side,
        "kind": "activity",
        "start_ms": float(start),
        "end_ms": float(end),
        "event_time_ms": float(end),
        "available_at_ms": float(end + 100.0),
        "source_path": "arm-ring",
        "source_ids": [f"stream-{side}-arm"],
        "score": 1.0,
        "revision": revision,
    }


def make_a09():
    ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    ledger.ingest_candidates(
        main=[
            candidate("left", "L1", 1020.0, 2220.0),
            candidate("right", "R1", 1000.0, 2200.0),
            candidate("right", "R2", 3000.0, 4200.0),
        ]
    )
    return ledger


def receipt_summary(receipts):
    out = []
    for receipt in receipts:
        p = receipt.get("payload", {})
        out.append(
            {
                "id": receipt["id"],
                "status": receipt["status"],
                "pairing_status": p.get("pairing_status"),
                "pairing_version": p.get("pairing_version"),
                "group_event_id": p.get("group_event_id"),
                "member_ids": p.get("member_ids"),
                "member_roles": p.get("member_roles"),
                "reason": p.get("reason"),
                "left_revision": p.get("left_revision"),
                "right_revision": p.get("right_revision"),
                "summary_suggestion": p.get("summary_suggestion"),
            }
        )
    return out


def main():
    state = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    for message_id, item in (
        ("r1", event("right", 1, 1000.0, prefix="rep-R")),
        ("r2", event("right", 2, 3000.0, prefix="rep-R")),
        ("l1", event("left", 1, 1020.0, prefix="rep-L")),
    ):
        state.ingest(item, message_id=message_id)
    first = state.advance_watermark(5000.0)

    a09 = make_a09()
    before = a09.active_reps()
    first_written = a09.ingest_pairing_receipts(first.new_receipts)
    mid = a09.active_reps()

    revised = state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    final_snapshot = state.snapshot()

    # BEFORE-FIX call: the old A15 gap reproduction only handed new receipts.
    second_written = a09.ingest_pairing_receipts(revised.new_receipts)
    after = a09.active_reps()

    payload = {
        "probe": "A09 batch7_01 P4 / A15-B6-GAP-01 reproduction",
        "module_version_at_reproduction": MODULE_VERSION,
        "phase": "before_fix",
        "input": {
            "R1": [1000.0, 2200.0],
            "R2": [3000.0, 4200.0],
            "L1_rev1": [1020.0, 2220.0, 1],
            "L1_rev2": [3020.0, 4220.0, 2],
        },
        "a15_first": {
            "pairing_version": first.pairing.pairing_version if first.pairing else None,
            "new_receipts": receipt_summary(first.new_receipts),
        },
        "a15_revision": {
            "action": revised.action,
            "notes": list(revised.notes),
            "pairing_version": revised.pairing.pairing_version if revised.pairing else None,
            "new_matches": [
                [m.left_id, m.left_revision, m.right_id, m.right_revision]
                for m in revised.pairing.matches
            ],
            "new_receipts": receipt_summary(revised.new_receipts),
            "snapshot_finalized_receipts": receipt_summary(final_snapshot.finalized_receipts),
        },
        "a09_after_first_pairing": {
            "counts": mid.counts.to_dict(),
            "groups": [
                [g.group_event_id, list(g.member_ids), g.pairing_version]
                for g in mid.bilateral_groups
            ],
        },
        "a09_after_revision_ingest": {
            "counts": after.counts.to_dict(),
            "groups": [
                [g.group_event_id, list(g.member_ids), g.pairing_version]
                for g in after.bilateral_groups
            ],
            "receipt_results": list(second_written.receipt_results),
            "rejected_reasons": [
                item.get("reason")
                for item in second_written.receipt_results
                if item["status"] == "rejected"
            ],
            "changed": second_written.changed,
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
