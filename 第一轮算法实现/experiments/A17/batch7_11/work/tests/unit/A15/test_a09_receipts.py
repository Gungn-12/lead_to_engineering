"""Real A09-B5 integration: A15 receipts are written/idempotent only in A09."""

from __future__ import annotations

from smartmuscle.coordination import pair_bilateral
from smartmuscle.core import validate_record
from smartmuscle.repetitions import RepetitionLedger

from a15_helpers import (
    CLOCK_GROUP,
    SESSION_ID,
    SET_ID,
    a09_ledger_and_enriched_leaves,
    split_for_pairing,
    ten_right_missing_left_fifth,
)


def _enrich_live_leaves(ledger: RepetitionLedger) -> list[dict]:
    enriched = []
    for event in ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm",
            clock_group_id=CLOCK_GROUP,
            calibration_id=f"cal-{event.side}-upper-arm",
            calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        enriched.append(payload)
    return enriched


def test_real_a09_ten_right_left_missing_fifth_writes_nine_groups_once_and_replay_does_not_recount():
    left, right = ten_right_missing_left_fifth()
    left_starts = [event["start_ms"] for event in left]
    right_starts = [event["start_ms"] for event in right]
    ledger, enriched = a09_ledger_and_enriched_leaves(
        left_starts,
        right_starts,
        left_labels=[event["id"] for event in left],
        right_labels=[event["id"] for event in right],
    )
    view_before = ledger.active_reps()
    assert len(view_before.side_leaves) == 19
    assert view_before.counts.event_units == 19
    assert view_before.counts.bilateral_groups == 0
    boundaries_before = {
        event.id: (event.start_ms, event.end_ms, event.revision)
        for event in view_before.side_leaves
    }

    left_events, right_events = split_for_pairing(enriched)
    pairing = pair_bilateral(left_events, right_events, "synchronous", None)
    assert pairing.status == "partial"
    assert len(pairing.matches) == 9 and len(pairing.unpaired) == 1
    assert all(
        member.startswith("rep-")
        for member in [m.left_id for m in pairing.matches]
        + [m.right_id for m in pairing.matches]
    )
    assert all(validate_record(receipt).valid for receipt in pairing.receipts)

    # A15 only returned Evidence; nothing was counted until the real A09 call.
    assert ledger.counts().event_units == 19
    result = ledger.ingest_pairing_receipts(pairing.receipts)
    assert result.changed is True
    assert result.counts.completed_roundtrip == 19
    assert result.counts.bilateral_groups == 9
    assert (
        result.counts.event_units == 10
    )  # 9 aggregate parents + the unpaired right leaf
    statuses = [item["status"] for item in result.receipt_results]
    assert statuses.count("grouped") == 9
    assert statuses.count("unpaired") == 1
    unpaired_result = next(
        item for item in result.receipt_results if item["status"] == "unpaired"
    )
    assert unpaired_result["reason"] == "no_compatible_counterpart_within_limits"
    assert unpaired_result["member_ids"] == ["rep-R5"]

    groups = {group.group_event_id: group for group in result.bilateral_groups}
    assert len(groups) == 9
    assert {m.group_event_id for m in pairing.matches} == set(groups)
    for match in pairing.matches:
        group = groups[match.group_event_id]
        assert group.member_ids == (match.left_id, match.right_id)
        assert group.member_roles == (
            (match.left_id, "left"),
            (match.right_id, "right"),
        )
        assert group.counts_as_single_event is True
        assert group.status == "confirmed"

    # Both member leaves stay active, countable and retain their own boundaries;
    # the parent stores only the envelope and is not a replacement parent.
    after_events = {event.id: event for event in result.events}
    assert len(after_events) == 19
    assert boundaries_before == {
        event_id: (event.start_ms, event.end_ms, event.revision)
        for event_id, event in after_events.items()
    }
    assert all(event.countable for event in after_events.values())
    assert result.replacement_records == ()
    # Ten right leaves remain; left has nine; the missing left 5th was never fabricated.
    assert {e.id for e in after_events.values() if e.side == "right"} == {
        f"rep-R{i}" for i in range(1, 11)
    }
    assert {e.id for e in after_events.values() if e.side == "left"} == {
        f"rep-L{i}" for i in range(1, 11) if i != 5
    }
    assert "rep-R5" not in {
        member for group in groups.values() for member in group.member_ids
    }

    replay = ledger.ingest_pairing_receipts(pairing.receipts)
    assert replay.changed is False
    assert replay.counts.event_units == 10
    assert replay.counts.completed_roundtrip == 19
    assert replay.counts.bilateral_groups == 9
    assert len(replay.duplicate_evidence_ids) == 10
    assert replay.new_group_ids == ()
    # Replay in reverse delivery order is also the same message-idempotent result.
    replay_reversed = ledger.ingest_pairing_receipts(list(reversed(pairing.receipts)))
    assert replay_reversed.changed is False
    assert replay_reversed.counts.event_units == 10
    assert len(replay_reversed.bilateral_groups) == 9


def test_real_a09_ambiguous_pairing_receipts_create_zero_groups_and_keep_three_independent_leaves():
    ledger = RepetitionLedger(session_id=SESSION_ID, set_id=SET_ID)
    # Touching same-side intervals do not overlap each other, while both straddle
    # the right interval.  Both possible matches have equal time lag and IoU.
    candidates = [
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
            "end_ms": 1_200.0,
            "event_time_ms": 1_200.0,
            "available_at_ms": 1_210.0,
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
    ledger.ingest_candidates(main=candidates)
    assert ledger.counts().event_units == 3
    enriched = _enrich_live_leaves(ledger)
    left = [e for e in enriched if e["side"] == "left"]
    right = [e for e in enriched if e["side"] == "right"]
    pairing = pair_bilateral(left, right)
    assert pairing.status == "ambiguous" and pairing.matches == ()
    assert pairing.ambiguity["cost_gap"] == 0.0
    assert len(pairing.receipts) == 3
    assert all(receipt["status"] == "pending" for receipt in pairing.receipts)
    assert all(
        len(receipt["payload"]["member_ids"]) == 1 for receipt in pairing.receipts
    )

    result = ledger.ingest_pairing_receipts(pairing.receipts)
    assert result.counts.event_units == 3
    assert result.counts.bilateral_groups == 0
    assert result.bilateral_groups == ()
    assert {item["status"] for item in result.receipt_results} == {"unpaired"}
    assert {item["reason"] for item in result.receipt_results} == {
        "ambiguous_pairing_near_tie"
    }
    assert result.changed is False
    replay = ledger.ingest_pairing_receipts(pairing.receipts)
    assert replay.changed is False and replay.counts.event_units == 3


def test_paired_receipt_carries_both_revisions_pairing_version_and_summary_suggestion():
    ledger, enriched = a09_ledger_and_enriched_leaves([1_020.0], [1_000.0])
    left, right = split_for_pairing(enriched)
    pairing = pair_bilateral(left, right)
    assert pairing.status == "matched" and len(pairing.receipts) == 1
    payload = pairing.receipts[0]["payload"]
    assert payload["left_id"] == "rep-L1" and payload["right_id"] == "rep-R1"
    assert payload["left_revision"] == payload["right_revision"] == 1
    assert payload["pairing_version"] == pairing.pairing_version
    assert payload["summary_suggestion"] == "count_as_one_bilateral_parent"
    assert payload["counts_as_single_event_suggestion"] is True
    assert payload["mode"] == "synchronous"
    assert payload["member_roles"] == {"rep-L1": "left", "rep-R1": "right"}
    assert validate_record(pairing.receipts[0]).valid
    result = ledger.ingest_pairing_receipts(pairing.receipts)
    assert result.counts.event_units == 1
    assert result.counts.bilateral_groups == 1
