"""A00 repair16: real A15→A00 ordered snapshot → A09 count-protection tests.

Synthetic, in-memory, single-session context only.  A15 owns suggestions,
A09 owns relations/counts; A00 only assembles and routes the complete snapshot.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "experiments" / "A15") not in sys.path:
    sys.path.insert(0, str(ROOT / "experiments" / "A15"))
import reproduce_a09_integration as g  # noqa: E402

from smartmuscle.pipeline.pairing_order_16 import (  # noqa: E402
    ORDERED_SNAPSHOT_SCHEMA_VERSION,
    ORDER_SCHEMA_VERSION,
    build_pairing_order,
    ordered_pairing_snapshot_envelope,
    submit_pairing_snapshot,
)


def cand(side: str, i: int, t: float, rev: int = 1) -> dict:
    return dict(
        id=side[0].upper() + str(i),
        side=side,
        kind="activity",
        start_ms=t,
        end_ms=t + 1200,
        event_time_ms=t + 1200,
        available_at_ms=t + 1300,
        source_path="arm-ring",
        source_ids=["stream-" + side + "-arm"],
        score=1.0,
        revision=rev,
    )


def init(single: bool = False):
    a = g.CoordinationLedger(
        session_id=g.SESSION,
        set_id=g.SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": g.CLOCK},
    )
    t = 3000.0 if single else 1000.0
    b = g.make_a09(1020.0, t)
    a.ingest(g.event("right", 1, t, prefix="rep-R"), message_id="r1")
    if not single:
        a.ingest(g.event("right", 2, 3000.0, prefix="rep-R"), message_id="r2")
        b.ingest_candidates(main=[cand("right", 2, 3000.0)])
    a.ingest(g.event("left", 1, 1020.0, prefix="rep-L"), message_id="l1")
    return a, b


def change(a):
    return a.ingest(
        g.event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )


def state(b) -> dict:
    v = b.active_reps()
    return {
        "counts": v.counts.to_dict(),
        "groups": [list(x.member_ids) for x in v.bilateral_groups],
        "old_groups": [list(x.member_ids) for x in v.superseded_bilateral_groups],
        "revisions": {x.id: x.revision for x in v.side_leaves},
        "retired": sorted(v.superseded_pairing_receipt_ids),
        "notices": len(b.recompute_notices()),
        # Full view + notices: stronger atomicity comparison than counters alone.
        "view": copy.deepcopy(v.to_dict()),
        "notices_full": [n.to_dict() for n in b.recompute_notices()],
    }


def assert_unchanged(b, before) -> None:
    assert state(b) == before


def test_contract_fields_are_current_and_waiting_does_not_withdraw():
    a, b = init()
    s = a.snapshot()
    assert s.finalized_pairing is None
    assert s.snapshot_seq is None
    assert build_pairing_order(s) is None
    assert ordered_pairing_snapshot_envelope(s) is None
    res = submit_pairing_snapshot(b, s, api="replan")
    assert res.status == "waiting_unsettled"
    assert res.ledger_result is None
    assert state(b)["counts"]["event_units"] == 2

    a.advance_watermark(5000)
    s = a.snapshot()
    assert isinstance(s.snapshot_seq, int) and s.snapshot_seq >= 1
    order = build_pairing_order(s)
    assert order["schema_version"] == ORDER_SCHEMA_VERSION
    assert order["session_id"] == g.SESSION and order["set_id"] == g.SET
    assert order["generation"] == s.generation
    assert order["snapshot_seq"] == s.snapshot_seq
    assert order["snapshot_version"] == s.finalized_pairing.pairing_version
    assert order["pending_count"] == len(s.pending_event_ids)
    assert order["finalized_set"] is s.finalized_set
    assert all(r["payload"]["pairing_order"] == order for r in s.finalized_receipts)
    assert all(
        r["payload"]["pairing_version"] == order["snapshot_version"]
        for r in s.finalized_receipts
    )
    env = ordered_pairing_snapshot_envelope(s)
    assert env["schema_version"] == ORDERED_SNAPSHOT_SCHEMA_VERSION
    assert env["pairing_order"] == order
    assert env["receipts"] == list(s.finalized_receipts)

    seq = s.snapshot_seq
    a.advance_watermark(5000)
    assert a.snapshot().snapshot_seq == seq  # no-op does not manufacture order
    # The old payload is unchanged by later snapshots.
    frozen = copy.deepcopy(s.finalized_receipts)
    a.advance_watermark(9000)
    assert s.finalized_receipts == frozen


@pytest.mark.parametrize("api", ["replan", "replace"])
@pytest.mark.parametrize("seen", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_unseen_late_watermark_subset_is_rejected_atomically(api, seen, reverse):
    """The reviewer pair.py delayed vector: 2700 seen/unseen after 5000."""
    a, b = init()
    a.advance_watermark(2700)
    old = a.snapshot()
    if seen:
        assert submit_pairing_snapshot(b, old, api=api).submitted
    a.advance_watermark(5000)
    fresh = a.snapshot()
    got = submit_pairing_snapshot(b, fresh, api=api)
    assert got.submitted and got.ledger_result.changed
    before = state(b)
    assert before["counts"]["event_units"] == 2
    # Convert to a plain list and reverse: order is in each receipt block.
    old_list = replace(old, finalized_receipts=list(reversed(old.finalized_receipts)))
    late = submit_pairing_snapshot(b, old_list, api=api)
    assert late.submitted
    assert late.ledger_result.changed is False
    assert late.ledger_result.accepted_evidence_ids == ()
    assert any("stale_pairing_snapshot_rejected" in n for n in late.ledger_result.notes)
    assert_unchanged(b, before)


@pytest.mark.parametrize("api", ["replan", "replace"])
def test_same_watermark_revision_reject_before_leaf_sync_then_retry(api):
    a, b = init()
    a.advance_watermark(5000)
    first = a.snapshot()
    initial = submit_pairing_snapshot(b, first, api=api)
    assert initial.submitted and initial.ledger_result.changed
    before_leaf = state(b)

    change(a)
    revised = a.snapshot()
    assert revised.snapshot_seq > first.snapshot_seq
    assert revised.watermark_ms == first.watermark_ms  # same watermark is not stale
    early = submit_pairing_snapshot(b, revised, api=api)
    assert early.submitted
    assert early.ledger_result.changed is False
    assert early.ledger_result.accepted_evidence_ids == ()
    assert_unchanged(b, before_leaf)

    # Failed validation must not consume the sequence; retry the same snapshot.
    b.ingest_candidates(main=[cand("left", 1, 3020.0, 2)])
    retry = submit_pairing_snapshot(b, revised, api=api)
    assert retry.submitted and retry.ledger_result.changed
    after = state(b)
    assert after["counts"]["event_units"] == 2
    assert len(after["groups"]) == 1
    assert after["revisions"] == {x.id: x.revision for x in b.active_reps().side_leaves}
    assert len(retry.ledger_result.new_notices) == 1

    duplicate = submit_pairing_snapshot(b, revised, api=api)
    assert duplicate.submitted
    assert duplicate.ledger_result.changed is False
    assert duplicate.ledger_result.accepted_evidence_ids == ()
    assert duplicate.ledger_result.new_notices == ()
    assert_unchanged(b, after)


@pytest.mark.parametrize("api", ["replan", "replace"])
def test_reset_wait_low_watermark_new_generation_and_old_generation(api):
    a, b = init()
    a.advance_watermark(5000)
    old = a.snapshot()
    assert submit_pairing_snapshot(b, old, api=api).submitted
    old_generation = old.generation

    a.reset_stream("synthetic-gap")
    waiting = a.snapshot()
    assert waiting.finalized_pairing is None and waiting.snapshot_seq is None
    before = state(b)
    assert submit_pairing_snapshot(b, waiting, api=api).status == "waiting_unsettled"
    assert_unchanged(b, before)

    # Lower watermark than before reset is legal in the new generation.
    a.advance_watermark(2700)
    fresh = a.snapshot()
    assert fresh.generation > old_generation
    got = submit_pairing_snapshot(b, fresh, api=api)
    assert got.submitted
    assert not any("stale_pairing_snapshot" in n for n in got.ledger_result.notes)
    after = state(b)
    # An old-generation snapshot remains rejected even though it has a seq.
    late = submit_pairing_snapshot(b, old, api=api)
    assert late.submitted
    assert late.ledger_result.changed is False
    assert late.ledger_result.accepted_evidence_ids == ()
    assert any(
        "stale_pairing_snapshot_generation" in n for n in late.ledger_result.notes
    )
    assert_unchanged(b, after)


def test_scope_mismatch_is_blocked_before_ledger_and_sessions_are_isolated():
    a, b = init()
    a.advance_watermark(5000)
    s = a.snapshot()
    before = state(b)
    other = g.RepetitionLedger(session_id="sess-other", set_id=g.SET)
    blocked = submit_pairing_snapshot(other, s)
    assert blocked.status == "blocked_precondition"
    assert blocked.reason == "pairing_scope_mismatch"
    assert blocked.ledger_result is None
    assert state(b) == before

    # A09 scope reset clears its ordering state; old-scope snapshots cannot
    # leak across a start_set/start_session boundary.
    b.start_set("set-next")
    assert submit_pairing_snapshot(b, s).status == "blocked_precondition"
    assert state(b)["counts"]["event_units"] == 0

    # Same scope identifier but an independent ledger has its own seeded leaf state.
    _, b2 = init()
    got = submit_pairing_snapshot(b2, s)
    assert got.submitted and got.ledger_result.changed
    assert state(b2)["counts"]["event_units"] == 2


def test_true_empty_withdrawal_restored_and_old_after_it_still_rejected():
    a, b = init()
    a.advance_watermark(5000)
    old = a.snapshot()
    assert submit_pairing_snapshot(b, old).submitted
    before_units = state(b)["counts"]["event_units"]
    assert before_units == 2

    # Old explicit [] withdrawal stays legal (legacy complete-replacement API).
    withdrawn = b.replan_pairing_receipts([])
    assert withdrawn.changed is True
    assert state(b)["counts"]["event_units"] == 3
    after_withdraw = state(b)

    # Restore through a genuinely newer finalization (new revision, new seq):
    # an explicit legacy [] must not make old snapshots safe to reuse.
    change(a)
    current = a.snapshot()
    assert current.snapshot_seq > old.snapshot_seq
    b.ingest_candidates(main=[cand("left", 1, 3020.0, 2)])
    restored = submit_pairing_snapshot(b, current, api="replace")
    assert restored.submitted
    assert not any("stale_pairing_snapshot" in n for n in restored.ledger_result.notes)
    revived = state(b)
    assert revived["counts"]["event_units"] == 2

    late = submit_pairing_snapshot(b, old)
    assert late.submitted and late.ledger_result.changed is False
    assert_unchanged(b, revived)


def test_order_metadata_is_not_part_of_evidence_identity_digest():
    a, _ = init()
    a.advance_watermark(5000)
    s = a.snapshot()
    assert s.finalized_receipts
    receipt = copy.deepcopy(s.finalized_receipts[0])
    order = receipt["payload"].pop("pairing_order")
    # The stripped receipt is the exact pre-repair identity form.
    from smartmuscle.repetitions.evidence import evidence_digest

    assert evidence_digest(receipt) == evidence_digest(s.finalized_receipts[0])
    assert order == build_pairing_order(s)


def test_original_pair_py_probe_watermark_vectors_stay_2():
    """Run the reviewer's original pair.py unmodified; watermark must be 2→2."""
    import json
    import os
    import subprocess

    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(
        [sys.executable, "-B", str(ROOT / "reports/codex_review/batch7_14/pair.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    rows = [row for row in data["delayed"] if row["vector"] == "watermark"]
    assert len(rows) == 8  # two APIs × seen/unseen × forward/reversed
    for row in rows:
        assert row["before"]["units"] == 2
        assert row["after"]["units"] == 2
        assert row["unchanged"] is True
        assert row["late_changed"] is False
    # The legal same-watermark revision vectors remain valid.
    for row in data["normal"]:
        assert row["after"]["units"] == 2
        assert row["after"]["groups"] == [["rep-L1", "rep-R2"]]
        assert row["after"]["complete"] == 3


@pytest.mark.parametrize("api", ["replan", "replace"])
def test_a09_rejects_mixed_or_tampered_envelope_order_atomically(api):
    """The A09 guard itself (not only the A00 gate) rejects invalid order."""
    a, b = init()
    a.advance_watermark(5000)
    s = a.snapshot()
    assert submit_pairing_snapshot(b, s, api=api).submitted
    before = state(b)
    assert len(s.finalized_receipts) >= 2
    good = ordered_pairing_snapshot_envelope(s)

    mixed = copy.deepcopy(good)
    mixed["receipts"][0]["payload"].pop("pairing_order")
    bad = (
        b.replan_pairing_receipts(mixed)
        if api == "replan"
        else b.ingest_pairing_receipts(mixed, replace_existing=True)
    )
    assert bad.changed is False and bad.accepted_evidence_ids == ()
    assert any("pairing_order" in n for n in bad.notes)
    assert_unchanged(b, before)

    conflict = copy.deepcopy(good)
    conflict["pairing_order"]["snapshot_seq"] += 1
    bad2 = (
        b.replan_pairing_receipts(conflict)
        if api == "replan"
        else b.ingest_pairing_receipts(conflict, replace_existing=True)
    )
    assert bad2.changed is False and bad2.accepted_evidence_ids == ()
    assert_unchanged(b, before)
