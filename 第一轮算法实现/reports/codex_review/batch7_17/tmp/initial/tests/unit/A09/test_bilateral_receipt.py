"""A09-04 (batch-6 reserved entry): A15 pairing receipts and aggregate counting."""

from __future__ import annotations

from smartmuscle.core import validate_record
from smartmuscle.repetitions import RepetitionLedger
from a09_helpers import bilateral_receipt, main_candidate


def _paired_ledger() -> RepetitionLedger:
    ledger = RepetitionLedger(session_id="sess-bil", set_id="set-bil")
    ledger.ingest_candidates(
        main=[
            main_candidate("L", 18000, 19500, side="left", source="left-arm"),
            main_candidate("R", 18050, 19600, side="right", source="right-arm"),
        ]
    )
    return ledger


def test_bilateral_receipt_makes_one_aggregate_without_overwriting_member_bounds():
    ledger = _paired_ledger()
    assert ledger.counts().event_units == 2
    receipt = bilateral_receipt(("rep-L", "rep-R"))
    result = ledger.ingest_pairing_receipts([receipt])
    assert result.changed is True
    assert result.counts.completed_roundtrip == 2
    assert result.counts.event_units == 1
    assert result.counts.bilateral_groups == 1
    (group,) = result.bilateral_groups
    assert group.group_event_id == "bg-1"
    assert group.member_ids == ("rep-L", "rep-R")
    assert group.roles_mapping() == {"rep-L": "left", "rep-R": "right"}
    assert (group.start_ms, group.end_ms) == (18000.0, 19600.0)
    assert group.counts_as_single_event is True and group.status == "confirmed"
    assert group.to_record()["role"] == "bilateral_parent"
    assert validate_record(group.to_record()).valid

    # members remain active countable leaves with untouched own boundaries
    members = {e.id: e for e in result.events}
    assert (members["rep-L"].start_ms, members["rep-L"].end_ms) == (18000.0, 19500.0)
    assert (members["rep-R"].start_ms, members["rep-R"].end_ms) == (18050.0, 19600.0)
    assert all(e.countable for e in members.values())
    # this is a pairing aggregate, NOT a split/supersede parent
    assert result.replacement_records == ()
    assert ledger.history_events("rep-L")[-1].status == "confirmed"
    assert ledger.history_events("rep-R")[-1].status == "confirmed"
    assert result.counts.by_side["left"]["completed_roundtrip"] == 1
    assert result.counts.by_side["right"]["completed_roundtrip"] == 1


def test_repeated_receipt_replay_is_idempotent_and_counts_once():
    ledger = _paired_ledger()
    receipt = bilateral_receipt(("rep-L", "rep-R"))
    first = ledger.ingest_pairing_receipts([receipt])
    notices_after_first = len(first.recompute_notices)
    assert first.counts.event_units == 1
    for _ in range(2):
        replay = ledger.ingest_pairing_receipts([receipt])
        assert replay.changed is False
        assert replay.counts.event_units == 1
        assert replay.counts.completed_roundtrip == 2
        assert replay.counts.bilateral_groups == 1
        assert len(replay.bilateral_groups) == 1
        assert len(replay.recompute_notices) == notices_after_first
        assert replay.new_group_ids == ()
    # a second evidence record with the same group payload is also a duplicate
    other = bilateral_receipt(("rep-L", "rep-R"), evidence_id="ev-bilateral-receipt-2")
    again = ledger.ingest_pairing_receipts([other])
    assert again.counts.event_units == 1
    assert len(again.bilateral_groups) == 1
    assert again.receipt_results[-1]["status"] == "duplicate"


def test_single_side_empty_pair_keeps_independent_event_counted():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("L", 0, 1500, side="left", source="left-arm")])
    receipt = bilateral_receipt(
        ["rep-L"],
        group_event_id=None,
        payload_extra={"pairing_status": "unpaired", "reason": "second_side_missing"},
    )
    result = ledger.ingest_pairing_receipts([receipt])
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert result.counts.bilateral_groups == 0
    assert result.bilateral_groups == ()
    assert result.receipt_results[-1]["status"] == "unpaired"
    assert result.receipt_results[-1]["reason"] == "second_side_missing"
    assert [e.id for e in result.events] == ["rep-L"]


def test_two_member_receipt_with_missing_member_is_unpaired_not_counted_twice():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("R", 0, 1000, side="right", source="right-arm")])
    receipt = bilateral_receipt(("rep-DOES-NOT-EXIST", "rep-R"), evidence_id="ev-receipt-missing")
    result = ledger.ingest_pairing_receipts([receipt])
    assert result.counts.event_units == 1
    assert result.counts.bilateral_groups == 0
    assert result.receipt_results[-1]["status"] == "unpaired"
    assert "rep-DOES-NOT-EXIST" in result.receipt_results[-1]["missing_member_ids"]
    assert [e.id for e in result.events] == ["rep-R"]


def test_receipt_with_wrong_side_or_role_is_rejected():
    ledger = _paired_ledger()
    bad = bilateral_receipt(
        ("rep-L", "rep-R"),
        evidence_id="ev-bad-roles",
        roles={"rep-L": "right", "rep-R": "left"},
    )
    result = ledger.ingest_pairing_receipts([bad])
    assert result.counts.event_units == 2
    assert result.counts.bilateral_groups == 0
    assert result.receipt_results[-1]["status"] == "rejected"
    assert result.receipt_results[-1]["reason"] == "member_side_mismatch"


def test_receipt_before_members_exist_groups_when_members_arrive():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    receipt = bilateral_receipt(("rep-L", "rep-R"))
    first = ledger.ingest_pairing_receipts([receipt])
    assert first.counts.bilateral_groups == 0
    assert first.receipt_results[-1]["status"] == "unpaired"
    result = ledger.ingest_candidates(
        main=[
            main_candidate("L", 18000, 19500, side="left", source="left-arm"),
            main_candidate("R", 18050, 19600, side="right", source="right-arm"),
        ]
    )
    assert result.counts.completed_roundtrip == 2
    assert result.counts.event_units == 1
    assert result.counts.bilateral_groups == 1
    assert result.changed is True


def test_group_event_id_conflict_is_rejected_and_member_cannot_be_in_two_groups():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(
        main=[
            main_candidate("L", 0, 1000, side="left", source="left-arm"),
            main_candidate("R1", 0, 1000, side="right", source="right-arm"),
            main_candidate("R2", 1200, 2200, side="right", source="right-arm"),
        ]
    )
    ledger.ingest_pairing_receipts([bilateral_receipt(("rep-L", "rep-R1"), group_event_id="bg-1")])
    assert ledger.counts().event_units == 2  # 3 leaves - 2 + 1
    conflict = bilateral_receipt(
        ("rep-L", "rep-R2"), group_event_id="bg-1", evidence_id="ev-conflict"
    )
    result = ledger.ingest_pairing_receipts([conflict])
    assert result.counts.bilateral_groups == 1
    assert result.receipt_results[-1]["status"] == "rejected"
    assert result.receipt_results[-1]["reason"] == "group_event_id_conflict"

    second_group = bilateral_receipt(
        ("rep-L", "rep-R2"), group_event_id="bg-2", evidence_id="ev-second-group"
    )
    result = ledger.ingest_pairing_receipts([second_group])
    assert result.receipt_results[-1]["status"] == "rejected"
    assert result.receipt_results[-1]["reason"] == "member_already_grouped"
    assert result.counts.bilateral_groups == 1
    assert result.counts.event_units == 2
