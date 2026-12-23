"""Batch 6: real A15 ``pair_bilateral`` receipts into the A09 ledger.

A15 receives enriched copies of the actual A09 side leaves (the caller must
attach body_site / calibration / reference / clock metadata; A09 leaves alone do
not carry those fields).  A15 emits A01 ``bilateral_relation_receipt`` evidence
only; A09 remains the sole writer of groups, ``event_units`` and counts.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from smartmuscle.coordination import pair_bilateral
from smartmuscle.core import validate_record
from smartmuscle.repetitions import RepetitionLedger

from a09_helpers import main_candidate

E = Path(__file__).resolve().parents[3]


def _load_a15_helpers():
    path = E / "tests" / "unit" / "A15" / "a15_helpers.py"
    spec = importlib.util.spec_from_file_location("a09_a15_helpers", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


a15_helpers = _load_a15_helpers()


def _ledger_with_leaves(specs):
    """Build an A09 ledger from (side, label, start, end) and enrich for A15."""

    ledger = RepetitionLedger(session_id="sess-a15-synth", set_id="set-a15-synth")
    candidates = [
        main_candidate(
            label,
            start,
            end,
            side=side,
            source=f"stream-{side}-arm",
            available_at=end + 100.0,
        )
        for side, label, start, end in specs
    ]
    ledger.ingest_candidates(main=candidates)
    enriched = []
    for event in ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm",
            clock_group_id=a15_helpers.CLOCK_GROUP,
            calibration_id=f"cal-{event.side}-upper-arm",
            calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        enriched.append(payload)
    return ledger, enriched


def _split(enriched):
    return a15_helpers.split_for_pairing(enriched)


def test_real_a15_missing_fifth_sync_writes_nine_groups_once_and_keeps_boundaries():
    left_events, right_events = a15_helpers.ten_right_missing_left_fifth()
    ledger, enriched = a15_helpers.a09_ledger_and_enriched_leaves(
        [event["start_ms"] for event in left_events],
        [event["start_ms"] for event in right_events],
        left_labels=[event["id"] for event in left_events],
        right_labels=[event["id"] for event in right_events],
    )
    before = ledger.active_reps()
    assert len(before.side_leaves) == 19
    assert before.counts.event_units == 19
    assert before.counts.bilateral_groups == 0
    assert before.counts.alternating_relations == 0
    boundaries = {event.id: (event.start_ms, event.end_ms, event.revision) for event in before.events}
    left, right = _split(enriched)
    pairing = pair_bilateral(left, right, "synchronous", None)
    assert pairing.status == "partial"
    assert len(pairing.matches) == 9 and len(pairing.unpaired) == 1
    assert all(mode["status"] == "available" for mode in pairing.receipts if mode["payload"]["pairing_status"] == "paired")
    assert all(validate_record(receipt).valid for receipt in pairing.receipts)
    # A15 returns Evidence only: nothing is written/counted until A09 ingests.
    assert ledger.counts().event_units == 19

    result = ledger.ingest_pairing_receipts(pairing.receipts)
    assert result.changed is True
    assert result.counts.completed_roundtrip == 19
    assert result.counts.bilateral_groups == 9
    assert result.counts.event_units == 10  # 9 synchronous aggregates + 1 unpaired right leaf
    assert result.counts.by_side["left"]["completed_roundtrip"] == 9
    assert result.counts.by_side["right"]["completed_roundtrip"] == 10
    assert result.counts.alternating_relations == 0
    statuses = [item["status"] for item in result.receipt_results]
    assert statuses.count("grouped") == 9 and statuses.count("unpaired") == 1
    unpaired = next(item for item in result.receipt_results if item["status"] == "unpaired")
    assert unpaired["reason"] == "no_compatible_counterpart_within_limits"
    assert unpaired["member_ids"] == ["rep-R5"] or unpaired["member_ids"] == [
        event_id for event_id in unpaired["member_ids"]
    ]
    # A persisted snapshot exposes the trace (unpaired receipt is not dropped).
    persisted = ledger.active_reps().receipt_results
    assert any(item["status"] == "unpaired" for item in persisted)

    groups = {group.group_event_id: group for group in result.bilateral_groups}
    assert len(groups) == 9
    assert {match.group_event_id for match in pairing.matches} == set(groups)
    for match in pairing.matches:
        group = groups[match.group_event_id]
        assert group.member_ids == (match.left_id, match.right_id)
        assert group.member_roles == ((match.left_id, "left"), (match.right_id, "right"))
        assert group.counts_as_single_event is True and group.status == "confirmed"
        assert group.pairing_version == pairing.pairing_version
        assert group.mode == "synchronous"
        record = group.to_record()
        assert validate_record(record).valid
    # Members remain the countable leaves with their own boundaries/revisions.
    after = {event.id: event for event in result.events}
    assert len(after) == 19
    assert {event_id: (event.start_ms, event.end_ms, event.revision) for event_id, event in after.items()} == boundaries
    assert all(event.countable for event in after.values())
    assert result.replacement_records == ()
    assert "rep-R5" not in {member for group in groups.values() for member in group.member_ids}
    assert after["rep-R5"].countable is True

    # Replay identical receipts: nothing new is written and counts never move.
    for replay in (ledger.ingest_pairing_receipts(pairing.receipts),
                   ledger.ingest_pairing_receipts(list(reversed(pairing.receipts)))):
        assert replay.changed is False
        assert replay.counts.event_units == 10
        assert replay.counts.completed_roundtrip == 19
        assert replay.counts.bilateral_groups == 9
        assert len(replay.duplicate_evidence_ids) == 10
        assert replay.new_group_ids == ()
        assert len(replay.bilateral_groups) == 9
    assert ledger.active_reps().counts.event_units == 10


def test_real_a15_ambiguous_near_tie_receipts_create_zero_groups_and_keep_three_leaves():
    ledger, enriched = _ledger_with_leaves(
        [
            ("left", "L1", 0.0, 600.0),
            ("left", "L2", 600.0, 1200.0),
            ("right", "R9", 300.0, 900.0),
        ]
    )
    left, right = _split(enriched)
    pairing = pair_bilateral(left, right, "synchronous")
    assert pairing.status == "ambiguous" and pairing.matches == ()
    assert len(pairing.receipts) == 3
    assert all(receipt["status"] == "pending" for receipt in pairing.receipts)
    assert all(len(receipt["payload"]["member_ids"]) == 1 for receipt in pairing.receipts)

    result = ledger.ingest_pairing_receipts(pairing.receipts)
    assert result.changed is False
    assert result.counts.completed_roundtrip == 3
    assert result.counts.event_units == 3
    assert result.counts.bilateral_groups == 0
    assert result.bilateral_groups == ()
    assert {item["status"] for item in result.receipt_results} == {"unpaired"}
    assert {item["reason"] for item in result.receipt_results} == {"ambiguous_pairing_near_tie"}
    replay = ledger.ingest_pairing_receipts(pairing.receipts)
    assert replay.changed is False and replay.counts.event_units == 3


def test_real_a15_alternating_receipts_keep_side_counts_not_one_aggregate():
    ledger, enriched = _ledger_with_leaves(
        [
            ("left", "L1", 0.0, 500.0),
            ("left", "L2", 2000.0, 2500.0),
            ("right", "R1", 1000.0, 1500.0),
            ("right", "R2", 3000.0, 3500.0),
        ]
    )
    left, right = _split(enriched)
    # synchronous mode cannot pair these non-overlapping alternating turns
    assert pair_bilateral(left, right, "synchronous").matches == ()
    pairing = pair_bilateral(left, right, "alternating")
    assert pairing.mode == "alternating" and pairing.status == "matched"
    assert [(match.left_id, match.right_id) for match in pairing.matches] == [
        ("rep-L1", "rep-R1"),
        ("rep-L2", "rep-R2"),
    ]
    assert all(
        "keep_side_counts" in receipt["payload"]["summary_suggestion"]
        for receipt in pairing.receipts
    )
    result = ledger.ingest_pairing_receipts(pairing.receipts)
    # Alternating training is counted per side: 4 leaves stay 4 event units.
    assert result.counts.completed_roundtrip == 4
    assert result.counts.event_units == 4
    assert result.counts.bilateral_groups == 0
    assert result.bilateral_groups == ()
    assert result.counts.alternating_relations == 2
    assert len(result.alternating_relations) == 2
    assert result.counts.by_side["left"]["completed_roundtrip"] == 2
    assert result.counts.by_side["right"]["completed_roundtrip"] == 2
    assert all(relation.counts_as_single_event is False for relation in result.alternating_relations)
    assert all(relation.mode == "alternating" for relation in result.alternating_relations)
    assert {relation.group_event_id for relation in result.alternating_relations} == {
        match.group_event_id for match in pairing.matches
    }
    assert {item["status"] for item in result.receipt_results} == {"alternating_side_counts"}
    assert all(item["counts_as_single_event"] is False for item in result.receipt_results)
    replay = ledger.ingest_pairing_receipts(pairing.receipts)
    assert replay.changed is False
    assert replay.counts.event_units == 4
    assert replay.counts.alternating_relations == 2
    assert replay.new_alternating_ids == ()
    assert ledger.active_reps().counts.event_units == 4


def test_real_a15_single_side_unpaired_receipt_is_persisted_without_grouping():
    ledger, enriched = _ledger_with_leaves([("left", "L1", 0.0, 1200.0)])
    left, right = _split(enriched)
    pairing = pair_bilateral(left, right, "synchronous")  # right side is empty
    assert pairing.status == "unpaired"
    assert len(pairing.matches) == 0 and len(pairing.receipts) == 1
    assert pairing.receipts[0]["payload"]["pairing_status"] == "unpaired"
    assert pairing.receipts[0]["payload"]["member_ids"] == ["rep-L1"]
    assert pairing.receipts[0]["payload"]["reason"] == "counterpart_side_empty"
    result = ledger.ingest_pairing_receipts(pairing.receipts)
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert result.counts.bilateral_groups == 0
    assert result.counts.alternating_relations == 0
    assert result.receipt_results[-1]["status"] == "unpaired"
    assert result.receipt_results[-1]["reason"] == "counterpart_side_empty"
    assert result.receipt_results[-1]["member_ids"] == ["rep-L1"]
    # the unpaired trace stays visible in snapshots and the leaf is not grouped
    view = ledger.active_reps()
    assert view.receipt_results[-1]["status"] == "unpaired"
    assert [event.id for event in view.events] == ["rep-L1"]
    assert view.counts.event_units == 1
