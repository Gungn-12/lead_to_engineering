"""Run real A09-B5 as the sole writer of bilateral groups and verify replay.

All A15/A09 inputs are deterministic synthetic records.  This is an offline
API/integration check, not a device, online-causal or independent measurement.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import (  # noqa: E402
    CoordinationLedger,
    pair_bilateral,
)
from smartmuscle.core import validate_records  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402

SESSION = "sess-a15-integration"
SET = "set-a15-integration"
CLOCK = "clock-a15-integration"


def event(side, index, start, length=1200.0, revision=1, prefix=None, **overrides):
    prefix = prefix or side[0].upper()
    payload = {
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
    payload.update(overrides)
    return payload


def make_a09(left_start, right_start, *, length=1200.0):
    ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    main = []
    for side, start in (("left", left_start), ("right", right_start)):
        main.append(
            {
                "id": f"{side[0].upper()}1",
                "side": side,
                "kind": "activity",
                "start_ms": float(start),
                "end_ms": float(start + length),
                "event_time_ms": float(start + length),
                "available_at_ms": float(start + length + 100.0),
                "source_path": "arm-ring",
                "source_ids": [f"stream-{side}-arm"],
                "score": 1.0,
            }
        )
    ledger.ingest_candidates(main=main)
    return ledger


def enrich(ledger):
    result = []
    for leaf in ledger.active_reps().side_leaves:
        item = leaf.to_dict()
        item.update(
            body_site="upper_arm",
            clock_group_id=CLOCK,
            calibration_id=f"cal-{leaf.side}-upper-arm",
            calibration_version="synthetic-v1",
            reference_id=f"ref-{leaf.side}-upper-arm",
        )
        result.append(item)
    return result


def main():
    right = [event("right", i, 10_000.0 + i * 2_000.0) for i in range(1, 11)]
    left = [event("left", i, 10_020.0 + i * 2_000.0) for i in range(1, 11) if i != 5]
    a09 = RepetitionLedger(session_id=SESSION, set_id=SET)
    main_candidates = []
    for item in left + right:
        main_candidates.append(
            {
                "id": item["id"],
                "side": item["side"],
                "kind": "activity",
                "start_ms": item["start_ms"],
                "end_ms": item["end_ms"],
                "event_time_ms": item["end_ms"],
                "available_at_ms": item["end_ms"] + 100.0,
                "source_path": "arm-ring",
                "source_ids": [f"stream-{item['side']}-arm"],
                "score": 1.0,
            }
        )
    a09.ingest_candidates(main=main_candidates)
    before = a09.active_reps()
    boundaries_before = {
        e.id: [e.start_ms, e.end_ms, e.revision] for e in before.side_leaves
    }
    enriched = enrich(a09)
    pairing = pair_bilateral(
        [e for e in enriched if e["side"] == "left"],
        [e for e in enriched if e["side"] == "right"],
    )
    schema_check = validate_records(
        pairing.receipts, require_references=False, require_sources=False
    )
    after = a09.ingest_pairing_receipts(pairing.receipts)
    after_boundaries = {e.id: [e.start_ms, e.end_ms, e.revision] for e in after.events}
    replay = a09.ingest_pairing_receipts(pairing.receipts)

    # Equal-cost ambiguity on real A09 leaves: both left intervals touch each
    # other and straddle the right interval; A09 must create zero groups.
    ambiguous_ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    ambiguous_ledger.ingest_candidates(
        main=[
            {
                "id": "L1",
                "side": "left",
                "kind": "activity",
                "start_ms": 0.0,
                "end_ms": 600.0,
                "event_time_ms": 600.0,
                "available_at_ms": 610.0,
                "source_path": "arm-ring",
                "source_ids": ["stream-left-arm"],
                "score": 1.0,
            },
            {
                "id": "L2",
                "side": "left",
                "kind": "activity",
                "start_ms": 600.0,
                "end_ms": 1200.0,
                "event_time_ms": 1200.0,
                "available_at_ms": 1210.0,
                "source_path": "arm-ring",
                "source_ids": ["stream-left-arm"],
                "score": 1.0,
            },
            {
                "id": "R9",
                "side": "right",
                "kind": "activity",
                "start_ms": 300.0,
                "end_ms": 900.0,
                "event_time_ms": 900.0,
                "available_at_ms": 910.0,
                "source_path": "arm-ring",
                "source_ids": ["stream-right-arm"],
                "score": 1.0,
            },
        ]
    )
    amb_enriched = enrich(ambiguous_ledger)
    ambiguous = pair_bilateral(
        [e for e in amb_enriched if e["side"] == "left"],
        [e for e in amb_enriched if e["side"] == "right"],
    )
    amb_written = ambiguous_ledger.ingest_pairing_receipts(ambiguous.receipts)
    amb_replayed = ambiguous_ledger.ingest_pairing_receipts(ambiguous.receipts)

    evidence = {
        "evidence_grade": "synthetic_records_with_real_A09_B5_code_no_independent_measurement",
        "a09_version": "A09-B5-R1",
        "a15_version": "A15-B6-R1",
        "required_ten_right_left_missing_fifth": {
            "before": before.counts.to_dict(),
            "expected": {"matches": 9, "unpaired": ["rep-R5"], "receipt_count": 10},
            "a15": {
                "status": pairing.status,
                "match_count": len(pairing.matches),
                "paired_ids": [[m.left_id, m.right_id] for m in pairing.matches],
                "unpaired": [[u.id, u.side, u.reason] for u in pairing.unpaired],
                "receipt_count": len(pairing.receipts),
                "pairing_version": pairing.pairing_version,
                "all_receipts_schema_valid_set_level": schema_check.valid,
            },
            "a09_after": after.counts.to_dict(),
            "a09_receipt_status_counts": {
                status: sum(
                    1 for item in after.receipt_results if item["status"] == status
                )
                for status in sorted({item["status"] for item in after.receipt_results})
            },
            "a09_unpaired_receipt": next(
                item for item in after.receipt_results if item["status"] == "unpaired"
            ),
            "a09_groups": [
                {
                    "group_event_id": g.group_event_id,
                    "member_ids": list(g.member_ids),
                    "member_roles": g.roles_mapping(),
                    "start_ms": g.start_ms,
                    "end_ms": g.end_ms,
                    "counts_as_single_event": g.counts_as_single_event,
                }
                for g in after.bilateral_groups
            ],
            "member_boundaries_preserved": boundaries_before == after_boundaries,
            "member_count_still_19": len(after.events) == 19,
            "replacement_records_empty": after.replacement_records == (),
            "replay": {
                "changed": replay.changed,
                "duplicate_evidence_count": len(replay.duplicate_evidence_ids),
                "counts": replay.counts.to_dict(),
                "new_group_ids": list(replay.new_group_ids),
            },
            "counting_statement": (
                "A09 alone wrote 9 groups; its unified event_units is 10 "
                "(9 bilateral parents + the unpaired right leaf), while "
                "completed_roundtrip stays 19 side leaves."
            ),
        },
        "near_tied_ambiguity_never_grouped": {
            "a15_status": ambiguous.status,
            "a15_matches": len(ambiguous.matches),
            "a15_cost_gap": ambiguous.ambiguity["cost_gap"]
            if ambiguous.ambiguity
            else None,
            "a15_receipt_statuses": [r["status"] for r in ambiguous.receipts],
            "a09_after": amb_written.counts.to_dict(),
            "a09_receipt_results": amb_written.receipt_results,
            "a09_replay_changed": amb_replayed.changed,
        },
    }
    (HERE / "a09_integration_evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # T4 corrective rematch cannot retract an already-written old A09 group via
    # the current receipt API.  Keep a minimal real-A09 reproduction as a gap.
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
    first_suggestion = state.advance_watermark(5000.0)
    gap_a09 = make_a09(1020.0, 1000.0)  # plus a second right leaf R2
    gap_a09.ingest_candidates(
        main=[
            {
                "id": "R2",
                "side": "right",
                "kind": "activity",
                "start_ms": 3000.0,
                "end_ms": 4200.0,
                "event_time_ms": 4200.0,
                "available_at_ms": 4300.0,
                "source_path": "arm-ring",
                "source_ids": ["stream-right-arm"],
                "score": 1.0,
            }
        ]
    )
    first_written = gap_a09.ingest_pairing_receipts(first_suggestion.new_receipts)
    revised = state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    second_written = gap_a09.ingest_pairing_receipts(revised.new_receipts)
    gap = {
        "id": "A15-B6-GAP-01",
        "severity": "medium",
        "owner": "A09 (receipt revision/retract API); A15 state already recomputes",
        "task_claim": "T4 can revise pairing; A09 is the sole writer",
        "minimal_synthetic_input": {
            "right": [[1000.0, 2200.0, "rep-R1"], [3000.0, 4200.0, "rep-R2"]],
            "left_revision_1": [1020.0, 2220.0, "rep-L1", 1],
            "left_revision_2": [3020.0, 4220.0, "rep-L1", 2],
        },
        "a15_revision_result": {
            "action": revised.action,
            "new_matches": [
                [m.left_id, m.left_revision, m.right_id, m.right_revision]
                for m in revised.pairing.matches
            ],
            "notes": list(revised.notes),
        },
        "a09_first_written_counts": first_written.counts.to_dict(),
        "a09_after_revision_ingest_counts": second_written.counts.to_dict(),
        "a09_after_revision_receipt_results": second_written.receipt_results,
        "first_diff": (
            "The A09 ledger still has the old rep-L1+rep-R1 group; the new "
            "rep-L1(rev2)+rep-R2 receipt is rejected member_already_grouped. "
            "Counts remain those of the old pairing."
        ),
        "workaround": (
            "A15 emits a new pairing_version/receipt id and marks "
            "requires_replay.  Rebuild a fresh A09 ledger from the complete "
            "full-history side candidates/evidence, then ingest only the new "
            "final receipt set; do not patch A09 files or manually ungroup."
        ),
        "required_followup": (
            "A09 to accept receipt revision/supersedes or offer an atomic "
            "set rebuild API for changed bilateral relation membership."
        ),
    }
    (HERE / "unresolved_interface_gap.json").write_text(
        json.dumps(gap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "a09_after_event_units": after.counts.event_units,
                "a09_after_completed_roundtrip": after.counts.completed_roundtrip,
                "a09_after_groups": after.counts.bilateral_groups,
                "a09_replay_changed": replay.changed,
                "ambiguous_a09_groups": amb_written.counts.bilateral_groups,
                "t4_gap_rejected": [
                    r["reason"]
                    for r in second_written.receipt_results
                    if r["status"] == "rejected"
                ],
            },
            ensure_ascii=False,
        )
    )
    passed = (
        after.counts.event_units == 10
        and after.counts.completed_roundtrip == 19
        and after.counts.bilateral_groups == 9
        and replay.changed is False
        and amb_written.counts.bilateral_groups == 0
        and gaps_found(second_written)
    )
    return 0 if passed else 1


def gaps_found(result):
    return any(
        item["status"] == "rejected" and item.get("reason") == "member_already_grouped"
        for item in result.receipt_results
    )


if __name__ == "__main__":
    raise SystemExit(main())
