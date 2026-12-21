"""Batch 6 evidence: real A15 ``pair_bilateral`` receipts -> A09 ledger.

Synthetic side leaves (real A09 ledger) + real A15-B6-R1 pairing + real A09
receipt ingestion.  Writes only ``experiments/A09/batch6_a15_integration_check.json``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.coordination import (  # noqa: E402
    ALGORITHM_VERSION as A15_MODULE_VERSION,
    pair_bilateral,
)
from smartmuscle.core import validate_record  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402

OUT = Path(__file__).resolve().parent / "batch6_a15_integration_check.json"
A09_MODULE_VERSION = "A09-B6-R1"
CHECKS: list[dict] = []


def _load_a15_helpers():
    path = E / "tests" / "unit" / "A15" / "a15_helpers.py"
    spec = importlib.util.spec_from_file_location("a09_batch6_a15_helpers", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


HELPERS = _load_a15_helpers()


def check(name: str, condition: bool, detail=None) -> None:
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"check failed: {name} ({detail!r})")


def build_ledger(specs):
    ledger = RepetitionLedger(session_id="sess-a15-synth", set_id="set-a15-synth")
    candidates = [
        {
            "id": label, "side": side, "kind": "activity",
            "start_ms": float(start), "end_ms": float(end),
            "event_time_ms": float(end), "available_at_ms": float(end + 100),
            "source_path": "arm-ring", "source_ids": [f"stream-{side}-arm"],
            "score": 1.0,
        }
        for side, label, start, end in specs
    ]
    ledger.ingest_candidates(main=candidates)
    enriched = []
    for event in ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm",
            clock_group_id=HELPERS.CLOCK_GROUP,
            calibration_id=f"cal-{event.side}-upper-arm",
            calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        enriched.append(payload)
    return ledger, enriched


def split(enriched):
    return [e for e in enriched if e["side"] == "left"], [e for e in enriched if e["side"] == "right"]


def main() -> int:
    # ---- 1. missing fifth: 10 right + 9 left, 9 synchronous pairs + 1 unpaired
    left_events, right_events = HELPERS.ten_right_missing_left_fifth()
    ledger, enriched = HELPERS.a09_ledger_and_enriched_leaves(
        [event["start_ms"] for event in left_events],
        [event["start_ms"] for event in right_events],
        left_labels=[event["id"] for event in left_events],
        right_labels=[event["id"] for event in right_events],
    )
    before = ledger.active_reps()
    boundaries = {e.id: (e.start_ms, e.end_ms, e.revision) for e in before.events}
    check("before_19_leaves_event_units_19",
          before.counts.completed_roundtrip == 19 and before.counts.event_units == 19)
    left, right = split(enriched)
    pairing = pair_bilateral(left, right, "synchronous", None)
    check("a15_missing_fifth_partial_9_pairs_1_unpaired",
          pairing.status == "partial" and len(pairing.matches) == 9 and len(pairing.unpaired) == 1)
    check("a15_receipts_are_a01_valid",
          all(validate_record(receipt).valid for receipt in pairing.receipts))
    check("a15_only_returns_evidence_a09_not_yet_written",
          ledger.counts().event_units == 19 and ledger.counts().bilateral_groups == 0)
    written = ledger.ingest_pairing_receipts(pairing.receipts)
    check("a09_writes_9_sync_groups_event_units_10",
          written.counts.bilateral_groups == 9
          and written.counts.completed_roundtrip == 19
          and written.counts.event_units == 10)
    check("a09_side_counts_9_left_10_right",
          written.counts.by_side["left"]["completed_roundtrip"] == 9
          and written.counts.by_side["right"]["completed_roundtrip"] == 10)
    check("member_boundaries_and_revisions_preserved",
          boundaries == {e.id: (e.start_ms, e.end_ms, e.revision) for e in written.events})
    check("all_19_leaves_still_countable_and_no_replacement_record",
          len(written.events) == 19 and all(e.countable for e in written.events)
          and written.replacement_records == ())
    check("no_member_reused_rep_R5_unpaired",
          "rep-R5" not in {m for g in written.bilateral_groups for m in g.member_ids})
    status_counts = {}
    for item in written.receipt_results:
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
    check("receipt_results_9_grouped_1_unpaired", status_counts == {"grouped": 9, "unpaired": 1})
    unpaired = next(item for item in written.receipt_results if item["status"] == "unpaired")
    check("unpaired_receipt_reason_and_member_kept",
          unpaired["reason"] == "no_compatible_counterpart_within_limits"
          and unpaired["member_ids"] == ["rep-R5"])
    check("snapshot_persists_receipt_results",
          any(item["status"] == "unpaired" for item in ledger.active_reps().receipt_results))
    check("group_pairing_version_and_members_match_a15",
          all(g.pairing_version == pairing.pairing_version
              and g.mode == "synchronous"
              and g.counts_as_single_event is True
              and validate_record(g.to_record()).valid
              for g in written.bilateral_groups))
    replay = ledger.ingest_pairing_receipts(pairing.receipts)
    check("sync_replay_changed_false_no_new_group",
          replay.changed is False and replay.new_group_ids == ()
          and replay.counts.event_units == 10
          and len(replay.duplicate_evidence_ids) == 10)
    rev = ledger.ingest_pairing_receipts(list(reversed(pairing.receipts)))
    check("sync_replay_reversed_order_idempotent",
          rev.changed is False and rev.counts.event_units == 10)

    # ---- 2. ambiguous near tie: zero groups, 3 single-member pending receipts
    amb_ledger, amb_enriched = build_ledger(
        [("left", "L1", 0.0, 600.0), ("left", "L2", 600.0, 1200.0),
         ("right", "R9", 300.0, 900.0)]
    )
    al, ar = split(amb_enriched)
    ambiguous = pair_bilateral(al, ar, "synchronous")
    check("a15_ambiguity_near_tie_zero_matches",
          ambiguous.status == "ambiguous" and len(ambiguous.matches) == 0
          and len(ambiguous.receipts) == 3)
    amb_written = amb_ledger.ingest_pairing_receipts(ambiguous.receipts)
    check("ambiguous_receipts_create_zero_groups_and_keep_3_units",
          amb_written.counts.bilateral_groups == 0 and amb_written.counts.event_units == 3
          and amb_written.changed is False)
    check("ambiguous_unpaired_reason_is_kept",
          {item["reason"] for item in amb_written.receipt_results} == {"ambiguous_pairing_near_tie"}
          and {item["status"] for item in amb_written.receipt_results} == {"unpaired"})

    # ---- 3. alternating: record relation but keep side counts (no aggregate unit)
    alt_ledger, alt_enriched = build_ledger(
        [("left", "L1", 0.0, 500.0), ("left", "L2", 2000.0, 2500.0),
         ("right", "R1", 1000.0, 1500.0), ("right", "R2", 3000.0, 3500.0)]
    )
    ll, rr = split(alt_enriched)
    check("synchronous_mode_cannot_pair_alternating_turns",
          pair_bilateral(ll, rr, "synchronous").matches == ())
    alternating = pair_bilateral(ll, rr, "alternating")
    check("a15_alternating_matched_2",
          alternating.status == "matched" and len(alternating.matches) == 2)
    alt_written = alt_ledger.ingest_pairing_receipts(alternating.receipts)
    check("alternating_keeps_side_counts_event_units_4",
          alt_written.counts.completed_roundtrip == 4
          and alt_written.counts.event_units == 4
          and alt_written.counts.bilateral_groups == 0
          and alt_written.counts.alternating_relations == 2)
    check("alternating_by_side_2_2",
          alt_written.counts.by_side["left"]["completed_roundtrip"] == 2
          and alt_written.counts.by_side["right"]["completed_roundtrip"] == 2)
    check("alternating_relations_are_not_single_event_groups",
          alt_written.bilateral_groups == ()
          and all(rel.counts_as_single_event is False for rel in alt_written.alternating_relations)
          and {item["status"] for item in alt_written.receipt_results} == {"alternating_side_counts"})
    alt_replay = alt_ledger.ingest_pairing_receipts(alternating.receipts)
    check("alternating_replay_not_rewritten",
          alt_replay.changed is False and alt_replay.counts.event_units == 4
          and alt_replay.new_alternating_ids == ())

    # ---- 4. one-sided unpaired: no group, unpaired trace, independent leaf stays 1
    one_ledger, one_enriched = build_ledger([("left", "L1", 0.0, 1200.0)])
    ol, orr = split(one_enriched)
    one = pair_bilateral(ol, orr, "synchronous")
    check("a15_empty_side_unpaired_single_receipt",
          one.status == "unpaired" and len(one.matches) == 0 and len(one.receipts) == 1
          and one.receipts[0]["payload"]["reason"] == "counterpart_side_empty")
    one_written = one_ledger.ingest_pairing_receipts(one.receipts)
    check("empty_side_receipt_leaves_independent_leaf_1_and_no_group",
          one_written.counts.event_units == 1 and one_written.counts.bilateral_groups == 0
          and one_written.receipt_results[-1]["status"] == "unpaired"
          and one_written.receipt_results[-1]["member_ids"] == ["rep-L1"])

    payload = {
        "schema_version": "a09.batch6.a15_integration_check.v1",
        "module_version": A09_MODULE_VERSION,
        "a15_module_version": A15_MODULE_VERSION,
        "contract_version": "1.0.0",
        "evidence_level": "synthetic_records_with_real_a15_and_real_a09",
        "note": "A15 receives enriched copies of real A09 side leaves (caller supplies body_site/calibration/reference/clock). All outputs are synthetic, no real device/video.",
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for item in CHECKS if item["ok"]),
        "checks": CHECKS,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"a15 integration checks: {payload['checks_passed']}/{payload['checks_total']} passed")
    return 0 if payload["checks_passed"] == payload["checks_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
