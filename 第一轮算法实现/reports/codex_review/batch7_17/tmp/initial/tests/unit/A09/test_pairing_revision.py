"""Batch 7 repair round 1 (P4): T4 bilateral re-pairing, invalidation, replay.

Reproduces the A15-B6-GAP-01 flow: L1(rev1)+R1 -> L1(rev2)+R2 after the A15
``CoordinationLedger`` revision.  A09 is the sole count owner; A15 supplies
version/revision-bearing receipts; callers must attach the A15 node context
when enriching A09 side leaves (GAP-02 remains A00/A04/A15 work).
"""

from __future__ import annotations

import copy

import pytest

from smartmuscle.coordination import CoordinationLedger
from smartmuscle.repetitions import (
    CandidateInputError,
    EvidenceConflictError,
    RepetitionLedger,
)

SESSION = "sess-a15-p4"
SET = "set-a15-p4"
CLOCK = "clock-a15-p4"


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


def candidate(side, cid, start, end, revision=1, **overrides):
    payload = {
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
    payload.update(overrides)
    return payload


def _base_candidates():
    return [
        candidate("left", "L1", 1020.0, 2220.0),
        candidate("right", "R1", 1000.0, 2200.0),
        candidate("right", "R2", 3000.0, 4200.0),
    ]


def _initial_flow():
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

    ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    ledger.ingest_candidates(main=_base_candidates())
    first_written = ledger.ingest_pairing_receipts(first.new_receipts)
    assert first_written.counts.bilateral_groups == 1
    assert first_written.counts.event_units == 2
    assert first_written.counts.completed_roundtrip == 3
    assert first_written.bilateral_groups[0].member_ids == ("rep-L1", "rep-R1")

    revised = state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    return state, ledger, first, revised


def test_p4_t4_replan_l1r1_to_l1r2_is_atomic_preserves_history_and_notifies():
    state, ledger, first, revised = _initial_flow()
    old_group_id = ledger.active_reps().bilateral_groups[0].id
    old_pairing_version = ledger.active_reps().bilateral_groups[0].pairing_version
    assert revised.pairing is not None
    assert revised.pairing.matches[0].left_revision == 2
    assert revised.pairing.matches[0].right_revision == 1

    # Deliver the revised side leaf (L1 rev2, new boundary); the stale receipt
    # for L1 rev1 must no longer hold the old group.
    leaf_update = ledger.ingest_candidates(
        main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)]
    )
    assert leaf_update.counts.completed_roundtrip == 3
    assert leaf_update.counts.bilateral_groups == 0
    assert leaf_update.counts.event_units == 3
    assert old_group_id in leaf_update.superseded_group_ids
    assert ledger.active_reps().superseded_bilateral_groups[0].status == "superseded"
    assert ledger.active_reps().superseded_bilateral_groups[0].member_ids == ("rep-L1", "rep-R1")
    assert any(
        "rep-L1" in n.affected_ids and "rep-R1" in n.affected_ids for n in leaf_update.new_notices
    )

    snapshot_receipts = list(state.snapshot().finalized_receipts)
    assert len(snapshot_receipts) == 2
    # Out-of-order delivery of the snapshot must not matter.
    replan = ledger.replan_pairing_receipts(list(reversed(snapshot_receipts)))
    assert replan.changed is True
    assert replan.counts.completed_roundtrip == 3
    assert replan.counts.bilateral_groups == 1
    assert replan.counts.event_units == 2
    (group,) = replan.bilateral_groups
    assert group.member_ids == ("rep-L1", "rep-R2")
    assert group.pairing_version != old_pairing_version
    assert group.pairing_version == state.snapshot().pairing.pairing_version
    assert replan.receipt_results[0]["status"] in {"grouped", "unpaired"}

    pairing_notices = [n for n in replan.new_notices if n.reason == "pairing_replan"]
    assert len(pairing_notices) == 1
    notice = pairing_notices[0]
    assert set(notice.affected_ids) == {"rep-L1", "rep-R2"}
    assert notice.earliest_affected_ms == 3000.0
    assert notice.creates == () and notice.replaces == ()
    assert notice.set_revision == replan.recompute_notices[-1].set_revision

    # History is retained: the old group survives as a superseded version.
    history = ledger.active_reps().superseded_bilateral_groups
    assert len(history) == 1
    assert history[0].id == old_group_id
    assert history[0].revision == 2 and history[0].status == "superseded"
    assert history[0].member_ids == ("rep-L1", "rep-R1")

    # Replaying the same snapshot (any order) changes nothing, emits no notice.
    count_notices = len(ledger.recompute_notices())
    for replay in (
        ledger.replan_pairing_receipts(snapshot_receipts),
        ledger.replan_pairing_receipts(list(reversed(snapshot_receipts))),
    ):
        assert replay.changed is False
        assert replay.counts.event_units == 2
        assert replay.counts.bilateral_groups == 1
        assert replay.new_notices == ()
        assert len(ledger.recompute_notices()) == count_notices
    # Replaying the old receipt set after the replan does not resurrect L1-R1.
    old_replay = ledger.ingest_pairing_receipts(first.new_receipts)
    assert old_replay.changed is False
    assert old_replay.counts.event_units == 2
    assert old_replay.bilateral_groups[0].member_ids == ("rep-L1", "rep-R2")

    # "Equivalent rebuild": a fresh ledger with the same candidate history and
    # only the new finalized receipts gives the same counts and group relation.
    fresh = RepetitionLedger(session_id=SESSION, set_id=SET)
    fresh.ingest_candidates(main=_base_candidates())
    fresh.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    fresh_written = fresh.ingest_pairing_receipts(snapshot_receipts)
    assert fresh_written.counts.to_dict() == ledger.counts().to_dict()
    assert [g.member_ids for g in fresh_written.bilateral_groups] == [
        ("rep-L1", "rep-R2")
    ]
    assert fresh_written.bilateral_groups[0].pairing_version == group.pairing_version


def test_member_invalidation_noncountable_revision_removes_group_and_keeps_side_counts():
    ledger = RepetitionLedger(session_id="s", set_id="set-invalid")
    ledger.ingest_candidates(
        main=[
            candidate("left", "L1", 0.0, 1200.0, available_at_ms=1300.0),
            candidate("right", "R1", 0.0, 1200.0, available_at_ms=1300.0),
        ]
    )
    # A15 real receipt would be produced from enriched leaves; the essential
    # fields for this invalidation test are the member ids/revisions.
    _pair_receipt = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": "ev-a15-bil-rev-test-1",
        "revision": 1,
        "source_ids": ["rep-L1", "rep-R1"],
        "event_time_ms": 1200.0,
        "available_at_ms": 1300.0,
        "revision_time_ms": 1300.0,
        "kind": "bilateral_relation_receipt",
        "status": "available",
        "payload": {
            "pairing_status": "paired",
            "pairing_version": "A15-TEST:pair-v1",
            "group_event_id": "bg-test-invalid",
            "role": "bilateral_parent",
            "member_ids": ["rep-L1", "rep-R1"],
            "member_roles": {"rep-L1": "left", "rep-R1": "right"},
            "left_id": "rep-L1",
            "left_revision": 1,
            "right_id": "rep-R1",
            "right_revision": 1,
            "mode": "synchronous",
        },
    }
    grouped = ledger.ingest_pairing_receipts([_pair_receipt])
    assert grouped.counts.event_units == 1 and grouped.counts.bilateral_groups == 1
    # Member invalidation: L1 becomes an attempt (countable=False).
    invalidated = ledger.ingest_candidates(
        main=[candidate("left", "L1", 0.0, 1200.0, revision=2, complete=False, available_at_ms=1300.0)]
    )
    assert invalidated.counts.completed_roundtrip == 1
    assert invalidated.counts.bilateral_groups == 0
    assert invalidated.counts.event_units == 1
    assert len(invalidated.superseded_group_ids) == 1
    assert any(
        item["status"] == "unpaired" and item.get("reason") == "member_not_countable_leaf"
        for item in invalidated.receipt_results
    )
    assert ledger.active_reps().superseded_bilateral_groups[0].status == "superseded"
    # replay old receipt cannot bring the invalid group back
    replay = ledger.ingest_pairing_receipts([_pair_receipt])
    assert replay.changed is False and replay.counts.bilateral_groups == 0


def test_member_revision_mismatch_rejects_stale_receipt_after_leaf_revision():
    state, ledger, first, revised = _initial_flow()
    update = ledger.ingest_candidates(
        main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)]
    )
    assert update.counts.bilateral_groups == 0
    rejected = [
        item for item in update.receipt_results if item["status"] == "rejected"
    ]
    assert any(item.get("reason") == "member_revision_mismatch" for item in rejected)
    # The old L1-R1 group is recorded as superseded, not silently dropped.
    assert ledger.active_reps().superseded_bilateral_groups[0].member_ids == ("rep-L1", "rep-R1")


def test_out_of_order_new_receipts_then_leaf_revision_swaps_group_atomically():
    state, ledger, first, revised = _initial_flow()
    # New pairing version arrives BEFORE the revised leaf: it is not trusted
    # yet (member revision mismatch), and the old group remains until the leaf
    # revision arrives.
    early = ledger.ingest_pairing_receipts(revised.new_receipts)
    assert early.changed is False
    assert early.counts.bilateral_groups == 1
    assert early.bilateral_groups[0].member_ids == ("rep-L1", "rep-R1")
    assert any(
        item["status"] == "rejected" and item.get("reason") == "member_revision_mismatch"
        for item in early.receipt_results
    )
    # Now the leaf revision triggers one rebuild: old group -> new group.
    swapped = ledger.ingest_candidates(
        main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)]
    )
    assert swapped.changed is True
    assert swapped.counts.event_units == 2
    assert swapped.counts.bilateral_groups == 1
    assert swapped.bilateral_groups[0].member_ids == ("rep-L1", "rep-R2")
    assert len(swapped.superseded_group_ids) == 1
    assert any(
        {"rep-L1", "rep-R1", "rep-R2"} <= set(n.affected_ids) for n in swapped.new_notices
    )
    # The new receipts that were rejected early are now part of the new group.
    replay = ledger.ingest_pairing_receipts(revised.new_receipts)
    assert replay.changed is False and replay.counts.event_units == 2


def test_replan_is_atomic_on_bad_or_conflicting_receipt_and_empty_snapshot_restores():
    state, ledger, first, revised = _initial_flow()
    before = ledger.active_reps()
    before_counts = before.counts.to_dict()
    before_notices = len(before.recompute_notices)

    good = list(state.snapshot().finalized_receipts)
    with_payload_conflict = copy.deepcopy(first.new_receipts[0])
    with_payload_conflict["payload"]["reason"] = "tampered-content-for-conflict-test"

    with pytest.raises(EvidenceConflictError):
        ledger.replan_pairing_receipts([with_payload_conflict])
    assert ledger.counts().to_dict() == before_counts
    assert len(ledger.recompute_notices()) == before_notices
    assert [g.member_ids for g in ledger.active_reps().bilateral_groups] == [("rep-L1", "rep-R1")]

    with pytest.raises(CandidateInputError):
        ledger.replan_pairing_receipts([good[0], {"kind": "not_a_receipt", "id": "bad-1"}])
    assert ledger.counts().to_dict() == before_counts
    assert len(ledger.recompute_notices()) == before_notices
    assert [g.member_ids for g in ledger.active_reps().bilateral_groups] == [("rep-L1", "rep-R1")]

    # Empty snapshot clears active pairing but leaves the three countable
    # leaves intact (event_units becomes 3) and notifies the affected members.
    emptied = ledger.replan_pairing_receipts([])
    assert emptied.counts.bilateral_groups == 0
    assert emptied.counts.completed_roundtrip == 3
    assert emptied.counts.event_units == 3
    assert ledger.active_reps().superseded_bilateral_groups
    # An exact re-snapshot of the unchanged first receipts restores the group.
    restored = ledger.replan_pairing_receipts(first.new_receipts)
    assert restored.counts.bilateral_groups == 1
    assert restored.counts.event_units == 2
    assert restored.bilateral_groups[0].member_ids == ("rep-L1", "rep-R1")


def _ledger_after_l1r2():
    """A09 after the P4 sequence: leaf rev2 delivered and latest snapshot replanned."""

    state, ledger, first, revised = _initial_flow()
    ledger.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    latest = list(state.snapshot().finalized_receipts)
    applied = ledger.replan_pairing_receipts(latest)
    assert applied.changed is True
    assert applied.counts.event_units == 2
    assert applied.bilateral_groups[0].member_ids == ("rep-L1", "rep-R2")
    return state, ledger, first, latest


def test_p4a_stale_full_snapshot_rejected_atomically_preserves_new_pair_history_notices():
    state, ledger, first, latest = _ledger_after_l1r2()
    history_before = len(ledger.active_reps().superseded_bilateral_groups)
    notices_before = len(ledger.recompute_notices())

    # Replaying the OLD complete snapshot must not retire the newer valid pair.
    rejected = ledger.replan_pairing_receipts(list(first.new_receipts))
    assert rejected.changed is False
    assert rejected.counts.event_units == 2
    assert rejected.counts.bilateral_groups == 1
    assert [g.member_ids for g in rejected.bilateral_groups] == [("rep-L1", "rep-R2")]
    assert any("stale_pairing_snapshot_rejected" in note for note in rejected.notes)
    assert len(ledger.active_reps().superseded_bilateral_groups) == history_before
    assert len(ledger.recompute_notices()) == notices_before
    assert len(ledger.active_reps().bilateral_groups) == 1

    # The current snapshot is still accepted as an idempotent repeat.
    again = ledger.replan_pairing_receipts(latest)
    assert again.changed is False
    assert again.counts.event_units == 2
    assert len(ledger.recompute_notices()) == notices_before


def test_p4a_both_replacement_apis_reject_stale_snapshot_atomically():
    state, ledger, first, latest = _ledger_after_l1r2()
    history_before = len(ledger.active_reps().superseded_bilateral_groups)
    notices_before = len(ledger.recompute_notices())
    stale = list(first.new_receipts)

    first_rejected = ledger.replan_pairing_receipts(stale)
    second_rejected = ledger.ingest_pairing_receipts(stale, replace_existing=True)

    for rejected in (first_rejected, second_rejected):
        assert rejected.changed is False
        assert rejected.counts.event_units == 2
        assert rejected.counts.bilateral_groups == 1
        assert [g.member_ids for g in rejected.bilateral_groups] == [("rep-L1", "rep-R2")]
        assert any("stale_pairing_snapshot_rejected" in note for note in rejected.notes)
    assert len(ledger.active_reps().superseded_bilateral_groups) == history_before
    assert len(ledger.recompute_notices()) == notices_before
    assert [g.member_ids for g in ledger.active_reps().bilateral_groups] == [("rep-L1", "rep-R2")]


def test_p4a_reordered_repeated_snapshot_ok_mixed_invalid_snapshot_rejected_atomically():
    state, ledger, first, _ = _initial_flow()
    ledger.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    latest = list(state.snapshot().finalized_receipts)

    # Reordered + repeated exact receipts are benign: one group, 2 units.
    reordered = list(reversed(latest)) + list(latest)
    applied = ledger.replan_pairing_receipts(reordered)
    assert applied.changed is True
    assert applied.counts.event_units == 2
    assert [g.member_ids for g in applied.bilateral_groups] == [("rep-L1", "rep-R2")]

    history_after = len(ledger.active_reps().superseded_bilateral_groups)
    notices_after = len(ledger.recompute_notices())

    # Mixed stale (old paired receipt) + valid new snapshot must reject WHOLE.
    paired = next(r for r in latest if r["payload"].get("pairing_status") == "paired")
    mixed_old = latest + [first.new_receipts[0]]
    rejected = ledger.replan_pairing_receipts(mixed_old)
    assert rejected.changed is False
    assert rejected.counts.event_units == 2
    assert [g.member_ids for g in rejected.bilateral_groups] == [("rep-L1", "rep-R2")]
    assert len(ledger.active_reps().superseded_bilateral_groups) == history_after
    assert len(ledger.recompute_notices()) == notices_after

    # Tampered "current-looking" snapshot (bad member revision) also rejects whole.
    tampered = copy.deepcopy(paired)
    tampered["id"] = "ev-a15-bil-p4a-tampered-rev"
    tampered["payload"]["left_revision"] = 99
    rejected2 = ledger.replan_pairing_receipts([tampered])
    assert rejected2.changed is False
    assert rejected2.counts.event_units == 2
    assert len(ledger.active_reps().superseded_bilateral_groups) == history_after
    assert len(ledger.recompute_notices()) == notices_after
    assert ledger.active_reps().bilateral_groups[0].member_ids == ("rep-L1", "rep-R2")


def test_p4a_valid_withdrawal_snapshot_equals_fresh_rebuild():
    state, ledger, first, latest = _ledger_after_l1r2()
    before_history = len(ledger.active_reps().superseded_bilateral_groups)
    before_notices = len(ledger.recompute_notices())

    withdrawal = ledger.replan_pairing_receipts([])
    assert withdrawal.changed is True
    assert withdrawal.counts.completed_roundtrip == 3
    assert withdrawal.counts.event_units == 3
    assert withdrawal.counts.bilateral_groups == 0
    assert withdrawal.bilateral_groups == ()
    assert len(ledger.active_reps().superseded_bilateral_groups) == before_history + 1
    assert len(ledger.recompute_notices()) > before_notices

    # Equivalent fresh ledger from the same candidate history + empty snapshot.
    fresh = RepetitionLedger(session_id=SESSION, set_id=SET)
    fresh.ingest_candidates(main=_base_candidates())
    fresh.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    fresh_withdrawn = fresh.replan_pairing_receipts([])
    assert fresh_withdrawn.counts.to_dict() == withdrawal.counts.to_dict()
    assert fresh.active_reps().bilateral_groups == ()

    # After a valid withdrawal the old stale snapshot is still refused
    # (its member revision is stale); the 3 independent leaves remain.
    stale_after_withdrawal = ledger.replan_pairing_receipts(first.new_receipts)
    assert stale_after_withdrawal.changed is False
    assert stale_after_withdrawal.counts.event_units == 3
    assert stale_after_withdrawal.counts.bilateral_groups == 0
    assert len(ledger.recompute_notices()) == len(withdrawal.recompute_notices)


def _relation_state(ledger):
    view = ledger.active_reps()
    return {
        "counts": view.counts.to_dict(),
        "groups": [g.member_ids for g in view.bilateral_groups],
        "history": len(view.superseded_bilateral_groups),
        "notices": len(ledger.recompute_notices()),
        "receipt_results": [dict(item) for item in view.receipt_results],
        "evidence_ids": sorted(ledger._evidence),
        "superseded_receipt_ids": list(view.superseded_pairing_receipt_ids),
    }


def _send_pairing_snapshot(ledger, api, snapshot):
    if api == "replan":
        return ledger.replan_pairing_receipts(snapshot)
    return ledger.ingest_pairing_receipts(snapshot, replace_existing=True)


def _paired_receipt(snapshot):
    return next(r for r in snapshot if r["payload"].get("pairing_status") == "paired")


def test_a09_1a_missing_group_event_id_snapshot_rejected_atomically_both_apis():
    for api in ("replan", "replace"):
        _, ledger, first, latest = _ledger_after_l1r2()
        broken = copy.deepcopy(latest)
        pair = _paired_receipt(broken)
        pair["id"] = f"probe-missing-geid-{api}"
        del pair["payload"]["group_event_id"]
        before = _relation_state(ledger)
        result = _send_pairing_snapshot(ledger, api, broken)
        after = _relation_state(ledger)
        assert result.changed is False
        assert after == before
        assert after["counts"]["event_units"] == 2
        assert after["groups"] == [("rep-L1", "rep-R2")]
        assert any("missing_group_event_id" in note for note in result.notes)
        # Current snapshot repetition remains idempotent after the rejection.
        repeat = ledger.replan_pairing_receipts(latest)
        assert repeat.changed is False and repeat.counts.event_units == 2


def test_a09_1b_paired_receipt_with_one_member_snapshot_rejected_atomically_both_apis():
    for api in ("replan", "replace"):
        _, ledger, first, latest = _ledger_after_l1r2()
        broken = copy.deepcopy(latest)
        pair = _paired_receipt(broken)
        pair["id"] = f"probe-one-member-{api}"
        pair["payload"]["member_ids"] = ["rep-L1"]
        before = _relation_state(ledger)
        result = _send_pairing_snapshot(ledger, api, broken)
        after = _relation_state(ledger)
        assert result.changed is False
        assert after == before
        assert after["counts"]["event_units"] == 2
        assert after["groups"] == [("rep-L1", "rep-R2")]
        assert any("paired_requires_two_members" in note for note in result.notes)


def test_a09_1_valid_unpaired_snapshot_withdraws_and_current_snapshot_restores():
    state, ledger, first, latest = _ledger_after_l1r2()
    unpaired_only = [r for r in latest if r["payload"].get("pairing_status") == "unpaired"]
    assert unpaired_only, "latest snapshot must keep the valid unpaired trace"
    before_history = len(ledger.active_reps().superseded_bilateral_groups)
    before_notices = len(ledger.recompute_notices())

    withdrawal = ledger.replan_pairing_receipts(unpaired_only)
    assert withdrawal.changed is True
    assert withdrawal.counts.completed_roundtrip == 3
    assert withdrawal.counts.event_units == 3
    assert withdrawal.counts.bilateral_groups == 0
    assert len(ledger.active_reps().superseded_bilateral_groups) == before_history + 1
    assert len(ledger.recompute_notices()) == before_notices + 1

    restored = ledger.replan_pairing_receipts(latest)
    assert restored.changed is True
    assert restored.counts.event_units == 2
    assert restored.counts.bilateral_groups == 1
    assert [g.member_ids for g in restored.bilateral_groups] == [("rep-L1", "rep-R2")]
    # stale replay protection is still in force after the restoration
    history_after = len(ledger.active_reps().superseded_bilateral_groups)
    notice_after = len(ledger.recompute_notices())
    stale = ledger.replan_pairing_receipts(list(first.new_receipts))
    assert stale.changed is False and stale.counts.event_units == 2
    assert len(ledger.active_reps().superseded_bilateral_groups) == history_after
    assert len(ledger.recompute_notices()) == notice_after


# ---------------------------------------------------------------- batch 7_04
def _batch7_04_observable_state(ledger):
    """Full observable state: content, events, retired receipts, history, notices."""

    return {
        "view": ledger.active_reps().to_dict(),
        "evidence_digests": {
            evidence_id: stored.digest for evidence_id, stored in ledger._evidence.items()
        },
        "clock_ms": ledger._clock_ms,
        "set_revision_counter": ledger._set_revision_counter,
    }


def _batch7_04_snapshot(style, reverse):
    state, ledger, first, snap = _ledger_after_l1r2()
    ledger.ingest_candidates(main=[candidate("left", "L2", 1000.0, 2200.0)])
    orig = copy.deepcopy(next(r for r in snap if r["payload"]["pairing_status"] == "paired"))
    new = copy.deepcopy(orig)
    ids = ["rep-L2", "rep-R1"]
    new.update(id="aaa", source_ids=ids, interval={"start_ms": 1000.0, "end_ms": 2200.0})
    payload = new["payload"]
    payload.update(
        member_ids=ids,
        member_roles=dict(zip(ids, ["left", "right"])),
        left_id=ids[0],
        right_id=ids[1],
        left_revision=1,
        right_revision=1,
        left_index=1,
        right_index=0,
        left_minus_right_onset_ms=0.0,
        interval_overlap_ms=1200.0,
        interval_iou=1.0,
        match_cost=0.0,
    )
    if style == "control":
        payload["group_event_id"] = "bg-independent"
    elif style == "normalized_collision":
        # different raw keys, same rebuild group key after sanitize_id_token;
        # only the NEW receipt is edited (the orig evidence id/content already
        # exists in the evidence store and must not be conflict-replayed)
        original_gid = payload["group_event_id"]
        assert original_gid.startswith("bg-")
        payload["group_event_id"] = original_gid[:2] + "/" + original_gid[3:]
    # style == conflict: both use the same raw group_event_id
    return ledger, ([new, orig] if reverse else [orig, new])


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_04_group_event_id_conflict_rejected_atomically(api, reverse):
    ledger, snapshot = _batch7_04_snapshot("conflict", reverse)
    before = _batch7_04_observable_state(ledger)
    result = _send_pairing_snapshot(ledger, api, snapshot)
    after = _batch7_04_observable_state(ledger)
    assert result.changed is False
    assert before == after
    assert any("group_event_id_conflict" in note for note in result.notes)
    assert after["view"]["counts"]["event_units"] == 3
    assert [tuple(g["member_ids"]) for g in after["view"]["bilateral_groups"]] == [
        ("rep-L1", "rep-R2")
    ]
    assert len(after["view"]["superseded_bilateral_groups"]) == 1
    assert len(after["view"]["recompute_notices"]) == 5
    assert len(after["evidence_digests"]) == 4


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_04_normalized_group_key_collision_rejected_atomically(api, reverse):
    from smartmuscle.repetitions.grouping import sanitize_id_token

    ledger, snapshot = _batch7_04_snapshot("normalized_collision", reverse)
    orig_gid = next(r for r in snapshot if r["id"] != "aaa")["payload"]["group_event_id"]
    new_gid = next(r for r in snapshot if r["id"] == "aaa")["payload"]["group_event_id"]
    assert orig_gid != new_gid
    assert sanitize_id_token(orig_gid) == sanitize_id_token(new_gid)
    before = _batch7_04_observable_state(ledger)
    result = _send_pairing_snapshot(ledger, api, snapshot)
    after = _batch7_04_observable_state(ledger)
    assert result.changed is False
    assert before == after
    assert any("group_event_id_conflict" in note for note in result.notes)


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_04_distinct_group_keys_make_two_groups_and_repeat_idempotent(api, reverse):
    ledger, snapshot = _batch7_04_snapshot("control", reverse)
    before = _batch7_04_observable_state(ledger)
    assert before["view"]["counts"]["event_units"] == 3
    result = _send_pairing_snapshot(ledger, api, snapshot)
    after = _batch7_04_observable_state(ledger)
    assert result.changed is True
    assert after["view"]["counts"]["event_units"] == 2
    group_sets = {
        frozenset(g["member_ids"]) for g in after["view"]["bilateral_groups"]
    }
    assert group_sets == {frozenset(("rep-L1", "rep-R2")), frozenset(("rep-L2", "rep-R1"))}
    assert len(after["view"]["bilateral_groups"]) == 2
    assert len({g["group_event_id"] for g in after["view"]["bilateral_groups"]}) == 2
    assert len(after["view"]["superseded_bilateral_groups"]) == 1
    assert len(after["view"]["recompute_notices"]) == 6
    assert len(after["evidence_digests"]) == 5

    repeat = _send_pairing_snapshot(ledger, api, snapshot)
    assert repeat.changed is False
    assert _batch7_04_observable_state(ledger) == after


# ---------------------------------------------------------------- batch 7_06
def _batch7_06_snapshot(style, reverse):
    from smartmuscle.repetitions.grouping import sanitize_id_token

    state, ledger, first, snap = _ledger_after_l1r2()
    ledger.ingest_candidates(main=[candidate("left", "L2", 1000.0, 2200.0)])
    orig = copy.deepcopy(next(r for r in snap if r["payload"]["pairing_status"] == "paired"))
    new = copy.deepcopy(orig)
    ids = ["rep-L2", "rep-R1"]
    new.update(id="aaa", source_ids=ids, interval={"start_ms": 1000.0, "end_ms": 2200.0})
    payload = new["payload"]
    payload.update(
        member_ids=ids,
        member_roles=dict(zip(ids, ["left", "right"])),
        left_id=ids[0],
        right_id=ids[1],
        left_revision=1,
        right_revision=1,
        left_index=1,
        right_index=0,
        left_minus_right_onset_ms=0.0,
        interval_overlap_ms=1200.0,
        interval_iou=1.0,
        match_cost=0.0,
        mode="alternating",
        summary_suggestion="keep_side_counts",
        counts_as_single_event_suggestion=False,
    )
    sync_gid = orig["payload"]["group_event_id"]
    if style == "control":
        payload["group_event_id"] = "bg-independent"
    elif style == "normalized_collision":
        assert sync_gid.startswith("bg-")
        payload["group_event_id"] = sync_gid[:2] + "/" + sync_gid[3:]
    elif style == "stored_id_collision":
        # the alternating storage key equals the sync BilateralGroup.id
        payload["group_event_id"] = "bil-" + sanitize_id_token(sync_gid)
    # style "conflict": the alternating relation reuses the sync group_event_id
    return ledger, ([new, orig] if reverse else [orig, new])


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_06_mixed_mode_same_group_event_id_rejected_atomically(api, reverse):
    ledger, snapshot = _batch7_06_snapshot("conflict", reverse)
    before = _batch7_04_observable_state(ledger)
    result = _send_pairing_snapshot(ledger, api, snapshot)
    after = _batch7_04_observable_state(ledger)
    assert result.changed is False
    assert before == after
    assert any("group_event_id_conflict" in note for note in result.notes)
    # no new evidence/receipt/history/notice; active relations unchanged
    assert after["view"]["counts"]["event_units"] == 3
    assert [tuple(g["member_ids"]) for g in after["view"]["bilateral_groups"]] == [
        ("rep-L1", "rep-R2")
    ]
    assert after["view"]["alternating_relations"] == []
    assert len(after["view"]["superseded_bilateral_groups"]) == 1
    assert len(after["view"]["recompute_notices"]) == 5
    assert len(after["evidence_digests"]) == 4


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("style", ["normalized_collision", "stored_id_collision"])
def test_batch7_06_cross_mode_group_key_alias_collision_rejected_atomically(
    api, reverse, style
):
    from smartmuscle.repetitions.grouping import sanitize_id_token

    ledger, snapshot = _batch7_06_snapshot(style, reverse)
    sync_gid = next(r for r in snapshot if r["id"] != "aaa")["payload"]["group_event_id"]
    alt_gid = next(r for r in snapshot if r["id"] == "aaa")["payload"]["group_event_id"]
    assert sync_gid != alt_gid
    if style == "normalized_collision":
        assert sanitize_id_token(sync_gid) == sanitize_id_token(alt_gid)
    else:
        assert alt_gid == "bil-" + sanitize_id_token(sync_gid)
    before = _batch7_04_observable_state(ledger)
    result = _send_pairing_snapshot(ledger, api, snapshot)
    after = _batch7_04_observable_state(ledger)
    assert result.changed is False
    assert before == after
    assert any("group_event_id_conflict" in note for note in result.notes)


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_06_distinct_cross_mode_group_ids_valid_semantics_repeat_idempotent(
    api, reverse
):
    ledger, snapshot = _batch7_06_snapshot("control", reverse)
    before = _batch7_04_observable_state(ledger)
    assert before["view"]["counts"]["event_units"] == 3
    assert before["view"]["alternating_relations"] == []
    result = _send_pairing_snapshot(ledger, api, snapshot)
    after = _batch7_04_observable_state(ledger)
    assert result.changed is True
    assert after["view"]["counts"]["event_units"] == 3
    assert [tuple(g["member_ids"]) for g in after["view"]["bilateral_groups"]] == [
        ("rep-L1", "rep-R2")
    ]
    assert len(after["view"]["alternating_relations"]) == 1
    alt = after["view"]["alternating_relations"][0]
    assert alt["group_event_id"] == "bg-independent"
    assert alt["member_ids"] == ["rep-L2", "rep-R1"]
    assert alt["mode"] == "alternating"
    assert alt["counts_as_single_event"] is False
    assert after["view"]["counts"]["alternating_relations"] == 1
    assert len(after["view"]["superseded_bilateral_groups"]) == 1
    assert len(after["view"]["recompute_notices"]) == 6
    assert len(after["evidence_digests"]) == 5

    repeat = _send_pairing_snapshot(ledger, api, snapshot)
    assert repeat.changed is False
    assert _batch7_04_observable_state(ledger) == after


# ---------------------------------------------------------------- batch 7_14
def _batch7_14_two_leaf_flow():
    """Pair.py delayed vector: 2 leaves, watermark 5000, two unpaired old receipts."""

    state = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    state.ingest(event("right", 1, 3000.0, prefix="rep-R"), message_id="r1")
    state.ingest(event("left", 1, 1020.0, prefix="rep-L"), message_id="l1")
    first = state.advance_watermark(5000.0)
    old = list(state.snapshot().finalized_receipts)
    assert len(old) == 2
    assert all(r["payload"]["pairing_status"] == "unpaired" for r in old)
    assert [r["payload"]["member_ids"] for r in old] == [["rep-L1"], ["rep-R1"]]

    ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    ledger.ingest_candidates(
        main=[
            candidate("left", "L1", 1020.0, 2220.0),
            candidate("right", "R1", 3000.0, 4200.0),
        ]
    )
    return state, ledger, old, first


def _batch7_14_delayed_success(api, seen):
    state, ledger, old, first = _batch7_14_two_leaf_flow()
    if seen:
        _send_pairing_snapshot(ledger, api, old)
    state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    ledger.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    fresh = list(state.snapshot().finalized_receipts)
    assert len(fresh) == 1 and fresh[0]["payload"]["pairing_status"] == "paired"
    applied = _send_pairing_snapshot(ledger, api, fresh)
    assert applied.changed is True
    assert applied.counts.event_units == 1
    assert [g.member_ids for g in applied.bilateral_groups] == [("rep-L1", "rep-R1")]
    return ledger, old, fresh


def _batch7_14_observable_state(ledger):
    base = _batch7_04_observable_state(ledger)
    base["evidence_content"] = {
        evidence_id: stored.evidence.to_dict()
        for evidence_id, stored in ledger._evidence.items()
    }
    return base


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("seen", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_14_delayed_unpaired_snapshot_rejected_atomically(api, seen, reverse):
    ledger, old, fresh = _batch7_14_delayed_success(api, seen)
    assert ledger.counts().event_units == 1
    assert ledger.counts().completed_roundtrip == 2
    assert [g.member_ids for g in ledger.active_reps().bilateral_groups] == [
        ("rep-L1", "rep-R1")
    ]
    before = _batch7_14_observable_state(ledger)
    late = _send_pairing_snapshot(ledger, api, list(reversed(old)) if reverse else old)
    after = _batch7_14_observable_state(ledger)
    assert late.changed is False
    assert late.accepted_evidence_ids == ()
    assert after == before
    assert any("stale_pairing_snapshot_rejected" in note for note in late.notes)
    if not seen:
        # first late delivery has no known pairing_version: the member revision
        # validation (not a version-memory accident) must reject it.
        assert any("unpaired" in note and "revision" in note for note in late.notes)
    assert after["view"]["counts"]["event_units"] == 1
    assert after["view"]["counts"]["completed_roundtrip"] == 2
    # A further fresh snapshot is still an idempotent replay.
    replay = _send_pairing_snapshot(ledger, api, fresh)
    assert replay.changed is False
    assert _batch7_14_observable_state(ledger) == after


def _batch7_14_unpaired_withdraw_base():
    """A valid current unpaired snapshot (only R1) that would withdraw L1-R2."""

    state, ledger, first, latest = _ledger_after_l1r2()
    unpaired = [r for r in latest if r["payload"]["pairing_status"] == "unpaired"]
    assert len(unpaired) == 1
    assert unpaired[0]["payload"]["member_ids"] == ["rep-R1"]
    assert ledger.counts().event_units == 2
    return ledger, unpaired


_BATCH7_14_UNPAIRED_VARIANTS = {
    "renamed_member": ("invalid_pairing_snapshot_unpaired_member_not_active_leaf", "rep-L1", "member_id"),
    "right_revision": ("stale_pairing_snapshot_unpaired_member_revision_mismatch", "rep-R1", "revision"),
    "bool_revision": ("invalid_pairing_snapshot_unpaired_side_revision_type", "rep-R1", "revision"),
    "string_revision": ("invalid_pairing_snapshot_unpaired_side_revision_type", "rep-R1", "revision"),
    "wrong_side": ("invalid_pairing_snapshot_unpaired_member_side_mismatch", "rep-R1", "side"),
    "missing_side": ("invalid_pairing_snapshot_unpaired_missing_side", "rep-R1", "side"),
    "missing_revision": ("invalid_pairing_snapshot_unpaired_missing_side_revision", "rep-R1", "revision"),
    "declaration_conflict": ("invalid_pairing_snapshot_unpaired_declaration_conflict", "rep-L1", "conflict"),
    "missing_member_roles": ("invalid_pairing_snapshot_unpaired_missing_member_roles", "rep-L1", "roles"),
}


def _batch7_14_mutated_unpaired(old, variant):
    z = copy.deepcopy(old)
    # New evidence id: this is a not-yet-seen malformed snapshot; reusing the
    # already-stored id would only raise EvidenceConflictError before the
    # snapshot semantic validator runs.
    z[0]["id"] = "ev-batch7-14-mutated-" + variant.replace("_", "-")
    p = z[0]["payload"]
    if variant == "renamed_member":
        p["member_ids"] = ["rep-L99"]
        p["member_roles"] = {"rep-L99": "right"}
        p["side"] = "right"
        # keep side_revision=1 so the rejection is the unknown identity,
        # not a revision mismatch
    elif variant == "right_revision":
        p["side_revision"] = 2
    elif variant == "bool_revision":
        p["side_revision"] = True
    elif variant == "string_revision":
        p["side_revision"] = "1"
    elif variant == "wrong_side":
        p["side"] = "left"
    elif variant == "missing_side":
        del p["side"]
    elif variant == "missing_revision":
        del p["side_revision"]
    elif variant == "declaration_conflict":
        p["member_ids"] = ["rep-L1", "rep-R1"]
    elif variant == "missing_member_roles":
        del p["member_roles"]
    return z


@pytest.mark.parametrize("variant", sorted(_BATCH7_14_UNPAIRED_VARIANTS))
@pytest.mark.parametrize("api", ["replan", "replace"])
def test_batch7_14_unpaired_snapshot_identity_side_revision_validation(variant, api):
    expected_reason, _, _ = _BATCH7_14_UNPAIRED_VARIANTS[variant]
    ledger, unpaired = _batch7_14_unpaired_withdraw_base()
    mutated = _batch7_14_mutated_unpaired(unpaired, variant)
    before = _batch7_14_observable_state(ledger)
    rejected = _send_pairing_snapshot(ledger, api, mutated)
    after = _batch7_14_observable_state(ledger)
    assert rejected.changed is False
    assert rejected.accepted_evidence_ids == ()
    assert after == before
    assert any(expected_reason in note for note in rejected.notes)
    assert after["view"]["counts"]["event_units"] == 2


# ---------------------------------------------------------------- batch 7_15
def _batch7_15_xy_flow():
    """Real A15 X7/Y8 flow from reports/codex_review/batch7_15/extra.py."""

    state = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    state.ingest(event("left", 7, 3000.0, prefix="rep-X"), message_id="X")
    state.ingest(event("right", 8, 1000.0, prefix="rep-Y"), message_id="Y")
    ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    ledger.ingest_candidates(
        main=[
            candidate("left", "X7", 3000.0, 4200.0),
            candidate("right", "Y8", 1000.0, 2200.0),
        ]
    )
    state.advance_watermark(9000.0)
    old = copy.deepcopy(list(state.snapshot().finalized_receipts))
    assert len(old) == 2 and all(r["payload"]["pairing_status"] == "unpaired" for r in old)
    assert {tuple(r["payload"]["member_ids"]) for r in old} == {
        ("rep-X7",),
        ("rep-Y8",),
    }

    state.ingest(
        event("right", 8, 3020.0, revision=2, prefix="rep-Y"), message_id="Y2"
    )
    ledger.ingest_candidates(
        main=[candidate("right", "Y8", 3020.0, 4220.0, revision=2)]
    )
    fresh = copy.deepcopy(list(state.snapshot().finalized_receipts))
    assert len(fresh) == 1 and fresh[0]["payload"]["pairing_status"] == "paired"
    assert fresh[0]["payload"]["member_ids"] == ["rep-X7", "rep-Y8"]
    return ledger, old, fresh


def _batch7_15_apply_fresh(api):
    ledger, old, fresh = _batch7_15_xy_flow()
    result = _send_pairing_snapshot(ledger, api, fresh)
    assert result.changed is True and result.counts.event_units == 1
    assert [g.member_ids for g in result.bilateral_groups] == [("rep-X7", "rep-Y8")]
    return ledger, old, fresh


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("revision_variant", ["stale_revision", "matching_revision"])
def test_batch7_15_clear_member_ids_contradiction_rejected_atomically(
    api, reverse, revision_variant
):
    ledger, old, fresh = _batch7_15_apply_fresh(api)
    bad = copy.deepcopy(old)
    right = next(r for r in bad if r["payload"].get("side") == "right")
    right["payload"]["member_ids"] = []
    if revision_variant == "matching_revision":
        right["payload"]["side_revision"] = 2  # coincidentally equals current Y8 rev2
    before = _batch7_14_observable_state(ledger)
    rejected = _send_pairing_snapshot(
        ledger, api, list(reversed(bad)) if reverse else bad
    )
    after = _batch7_14_observable_state(ledger)
    assert rejected.changed is False
    assert rejected.accepted_evidence_ids == ()
    assert after == before
    assert any(
        "empty_member" in note and "conflict" in note for note in rejected.notes
    )
    assert after["view"]["counts"]["event_units"] == 1
    assert [g["member_ids"] for g in after["view"]["bilateral_groups"]] == [
        ["rep-X7", "rep-Y8"]
    ]


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("variant", ["fresh_right_id", "left_matching_rev", "renamed_roles"])
def test_batch7_15_clear_member_ids_fresh_id_rejected_atomically(api, reverse, variant):
    ledger, old, fresh = _batch7_15_apply_fresh(api)
    if variant == "left_matching_rev":
        target = next(r for r in old if r["payload"].get("side") == "left")
    else:
        target = next(r for r in old if r["payload"].get("side") == "right")
    one = copy.deepcopy(target)
    one["id"] = "ev-b7-15-cleared-" + variant.replace("_", "-")
    one["source_ids"] = ["rep-Y8"]  # provenance only; must not decide emptiness
    one["payload"]["member_ids"] = []
    if variant == "renamed_roles":
        one["payload"]["member_roles"] = {"rep-Y8-other": "right"}
    before = _batch7_14_observable_state(ledger)
    rejected = _send_pairing_snapshot(ledger, api, [one])
    after = _batch7_14_observable_state(ledger)
    assert rejected.changed is False
    assert rejected.accepted_evidence_ids == ()
    assert after == before
    assert any(
        "empty_member" in note and "conflict" in note for note in rejected.notes
    )
    assert after["view"]["counts"]["event_units"] == 1


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("reverse", [False, True])
def test_batch7_15_paired_plus_unpaired_member_mutex_rejected_atomically(api, reverse):
    ledger, old, fresh = _batch7_15_apply_fresh(api)
    left_old = next(r for r in old if r["payload"].get("side") == "left")
    mixed = list(fresh) + [copy.deepcopy(left_old)]
    before = _batch7_14_observable_state(ledger)
    rejected = _send_pairing_snapshot(
        ledger, api, list(reversed(mixed)) if reverse else mixed
    )
    after = _batch7_14_observable_state(ledger)
    assert rejected.changed is False
    assert rejected.accepted_evidence_ids == ()
    assert after == before
    assert any(
        "paired" in note and "unpaired" in note and "conflict" in note
        for note in rejected.notes
    )
    assert after["view"]["counts"]["event_units"] == 1
    assert len(after["view"]["receipt_results"]) == 1
