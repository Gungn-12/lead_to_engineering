"""A11 batch7.08: PhaseLedger must recognize next-rep revisions before dedupe."""

from __future__ import annotations

import copy
import dataclasses
import json

import pytest

import test_a11_batch7_07_next_rep as next_case
from a11_helpers import hold_next_rep
from smartmuscle.core import validate_record
from smartmuscle.phase import PhaseInputError, PhaseLedger, resolve_phases


def _ingest_next(ledger, helpers, revision, end):
    ledger.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, end, revision=revision)]
    )
    event = ledger.active_reps().events[0]
    record = event.to_record()
    assert validate_record(record).valid
    return event, record


def _observe(ledger, rep, candidates, next_record, message_id, observed_at_ms):
    return ledger.observe(
        rep,
        candidates,
        next_rep=next_record,
        message_id=message_id,
        observed_at_ms=observed_at_ms,
    )


def _all_revisions(ledger, rep):
    return [item.revision for item in ledger.revision_history(rep["id"])]


def test_ledger_accepts_next_rev2_once_and_updates_rest_visibility():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    ledger = PhaseLedger()

    event1, rev1 = _ingest_next(a09, helpers, 1, 7500)
    first = _observe(ledger, rep, candidates, rev1, "m0", rev1["available_at_ms"])
    assert first.changed and first.accepted and first.revision == 1
    assert first.resolution.next_rep_ref["revision"] == 1
    assert first.resolution.source_revision == rep["revision"] == 1
    assert first.resolution.available_at_ms == 7600.0
    assert ledger.watermark_ms == 7600.0
    assert _all_revisions(ledger, rep) == [1]

    duplicate = _observe(ledger, rep, candidates, rev1, "m1", 7600.0)
    assert duplicate.changed is False and duplicate.accepted is False
    assert duplicate.reason == "duplicate_content" and duplicate.revision == 1
    assert duplicate.resolution == first.resolution
    assert _all_revisions(ledger, rep) == [1]
    assert ledger.watermark_ms == 7600.0

    event2, rev2 = _ingest_next(a09, helpers, 2, 8500)
    assert rev2["revision"] == 2 and rev2["available_at_ms"] == 8600.0
    updated = _observe(ledger, rep, candidates, rev2, "m2", rev2["available_at_ms"])
    assert updated.changed and updated.accepted and updated.revision == 2
    assert updated.reason is None
    assert updated.resolution.revision == 2
    assert updated.resolution.supersedes_revision == 1
    assert updated.resolution.source_revision == 1  # only next_rep revision changed
    assert updated.resolution.next_rep_ref["rep_id"] == "rep-x"
    assert updated.resolution.next_rep_ref["revision"] == 2
    assert updated.resolution.next_rep_ref["available_at_ms"] == 8600.0
    assert updated.resolution.available_at_ms == 8600.0
    assert _all_revisions(ledger, rep) == [1, 2]
    assert ledger.watermark_ms == 8600.0
    assert len(ledger.active_phases()) == 1
    assert ledger.active_phases()[0] is updated.resolution

    rest = next_case._rest_record(updated.resolution.to_a01_records(rep))
    assert rest is not None and validate_record(rest).valid
    assert rest["revision"] == 2
    assert rest["before_rep_id"] == "rep-x"
    assert rest["available_at_ms"] == 8600.0
    assert rest["end_ms"] == 4500.0
    assert rest["revision_time_ms"] >= rest["available_at_ms"]
    assert rest["source_ids"] == ["sensor-1", "arm-ring"]
    assert updated.resolution.four_stage_complete is True
    assert (
        updated.resolution.rest_interval
        == resolve_phases(rep, candidates, next_rep=rev2).rest_interval
    )

    same_rev2 = _observe(ledger, rep, candidates, rev2, "m3", 8601.0)
    assert same_rev2.changed is False and same_rev2.accepted is False
    assert same_rev2.reason == "duplicate_content" and same_rev2.revision == 2
    assert same_rev2.resolution is updated.resolution
    assert _all_revisions(ledger, rep) == [1, 2]
    assert ledger.watermark_ms == 8600.0  # duplicate never advances watermark


def test_record_and_event_representation_have_stable_fingerprint_and_serialization_context():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    event1, rev1 = _ingest_next(a09, helpers, 1, 7500)
    ledger = PhaseLedger()
    first = _observe(ledger, rep, candidates, event1, "event", 7600.0)
    assert first.changed
    # Same validated context via A01 wire record, though session_id is omitted,
    # must be duplicate content rather than a spurious revision bump.
    duplicate = _observe(ledger, rep, candidates, rev1, "record", 7601.0)
    assert duplicate.changed is False and duplicate.reason == "duplicate_content"
    assert duplicate.revision == 1 and _all_revisions(ledger, rep) == [1]
    # A record and its event serialize to the same validated next_rep_ref.
    assert first.resolution.next_rep_ref["session_id"] == rep["session_id"]
    assert first.resolution.next_rep_ref["set_id"] == rep["set_id"]
    assert first.resolution.next_rep_ref["side"] == rep["side"]


def test_same_message_reused_for_new_next_context_is_conflict_then_new_message_accepts():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    _, rev1 = _ingest_next(a09, helpers, 1, 7500)
    ledger = PhaseLedger()
    first = _observe(ledger, rep, candidates, rev1, "m0", 7600.0)
    assert first.changed and first.revision == 1
    _, rev2 = _ingest_next(a09, helpers, 2, 8500)
    before = ledger.snapshot()
    conflict = ledger.observe(
        rep,
        candidates,
        next_rep=rev2,
        message_id="m0",
        observed_at_ms=8600.0,
    )
    assert conflict.changed is False and conflict.accepted is False
    assert conflict.reason == "duplicate_message_conflict"
    assert conflict.revision == 1 and conflict.resolution is first.resolution
    assert ledger.snapshot() == before
    assert ledger.watermark_ms == 7600.0
    accepted = _observe(ledger, rep, candidates, rev2, "m1", 8600.0)
    assert accepted.changed and accepted.revision == 2
    assert _all_revisions(ledger, rep) == [1, 2]


def test_same_next_revision_conflict_old_revision_and_late_arrival_leave_state_unchanged():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    _, rev1 = _ingest_next(a09, helpers, 1, 7500)
    ledger = PhaseLedger()
    first = _observe(ledger, rep, candidates, rev1, "m0", 7600.0)
    assert first.changed and first.revision == 1
    _, rev2 = _ingest_next(a09, helpers, 2, 8500)
    second = _observe(ledger, rep, candidates, rev2, "m1", 8600.0)
    assert second.changed and second.revision == 2
    baseline = ledger.snapshot()
    history = _all_revisions(ledger, rep)

    # Same next revision number, different validated context: conflict, no revision.
    alt_rev2 = copy.deepcopy(rev2)
    alt_rev2["available_at_ms"] = 8700.0
    alt_rev2["revision_time_ms"] = 8700.0
    assert validate_record(alt_rev2).valid
    same_rev = _observe(ledger, rep, candidates, alt_rev2, "conflict", 8700.0)
    assert same_rev.changed is False and same_rev.accepted is False
    assert same_rev.reason == "next_revision_conflict" and same_rev.revision == 2
    assert ledger.snapshot() == baseline
    assert _all_revisions(ledger, rep) == history
    assert ledger.watermark_ms == 8600.0

    # Old next revision 1 after accepted revision 2: stale, no rollback or increment.
    stale = _observe(ledger, rep, candidates, rev1, "old-rev", 8700.0)
    assert stale.changed is False and stale.accepted is False
    assert stale.reason == "stale_next_revision" and stale.revision == 2
    assert stale.resolution is second.resolution
    assert ledger.snapshot() == baseline
    assert ledger.watermark_ms == 8600.0

    # A new message arriving before the watermark is rejected as late, not
    # silently applied or applied to a new revision.
    late = _observe(ledger, rep, candidates, rev2, "late", 8500.0)
    assert late.changed is False and late.accepted is False
    assert late.reason == "out_of_order_arrival"
    assert ledger.snapshot() == baseline

    # A replay of the original message id remains an idempotent duplicate and
    # reports the current active revision rather than the old one.
    replay = _observe(ledger, rep, candidates, rev1, "m0", 0.0)
    assert replay.changed is False and replay.reason == "duplicate_message"
    assert replay.revision == 2 and replay.resolution is second.resolution
    assert ledger.snapshot() == baseline


def test_invalid_next_rep_is_validated_before_message_dedupe_and_rolls_back():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    _, rev1 = _ingest_next(a09, helpers, 1, 7500)
    ledger = PhaseLedger()
    _observe(ledger, rep, candidates, rev1, "m0", 7600.0)
    baseline = ledger.snapshot()
    invalid_cases = [
        ("retracted", next_case._retracted_next(rep)[1], "next_rep_inactive"),
        ("superseded", next_case._superseded_next(rep)[1], "next_rep_replaced"),
        ("noncountable", next_case._non_countable_next(rep)[1], "next_rep_not_countable"),
    ]
    for label, invalid, code in invalid_cases:
        # Reuse the already-seen message id: validation must happen before
        # duplicate_message and must not mutate the message index or watermark.
        with pytest.raises(PhaseInputError) as caught:
            _observe(ledger, rep, candidates, invalid, "m0", 8600.0)
        assert caught.value.code == code, label
        assert ledger.snapshot() == baseline, label

    identity_cases = []
    for field, value, code in [
        ("session_id", "other-session", "next_rep_session_mismatch"),
        ("set_id", "other-set", "next_rep_set_mismatch"),
        ("side", "left", "next_rep_side_mismatch"),
    ]:
        bad = copy.deepcopy(rev1)
        bad[field] = value
        identity_cases.append((field, bad, code))
    for label, bad, code in identity_cases:
        with pytest.raises(PhaseInputError) as caught:
            _observe(ledger, rep, candidates, bad, "m0", 8600.0)
        assert caught.value.code == code, label
        assert ledger.snapshot() == baseline, label


def test_reset_clears_visible_state_but_preserves_history_and_next_revision_watermark():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    _, rev1 = _ingest_next(a09, helpers, 1, 7500)
    ledger = PhaseLedger()
    first = _observe(ledger, rep, candidates, rev1, "m0", 7600.0)
    assert first.changed
    reset = ledger.reset_stream("test_gap", observed_at_ms=9000.0)
    assert reset.operation == "reset_stream" and reset.changed and reset.accepted
    assert reset.active == () and ledger.active_phases() == ()
    assert ledger.watermark_ms is None and ledger.epoch == 1
    assert _all_revisions(ledger, rep) == [1]
    assert ledger.snapshot()["next_source_revisions"] == [
        {"session_id": rep["session_id"], "rep_id": rep["id"], "revision": 1}
    ]

    replay = _observe(ledger, rep, candidates, rev1, "m0", 0.0)
    assert replay.changed is False and replay.reason == "duplicate_message"
    assert replay.active == () and ledger.watermark_ms is None
    same_content = _observe(ledger, rep, candidates, rev1, "after-reset-same", 0.0)
    assert same_content.changed is False and same_content.reason == "duplicate_content"
    assert same_content.active == () and ledger.watermark_ms is None

    _, rev2 = _ingest_next(a09, helpers, 2, 8500)
    after = _observe(ledger, rep, candidates, rev2, "after-reset-new", 8600.0)
    assert after.changed and after.accepted and after.revision == 2
    assert after.resolution.supersedes_revision == 1
    assert after.resolution.next_rep_ref["revision"] == 2
    assert after.resolution.next_rep_ref["available_at_ms"] == 8600.0
    assert len(after.active) == 1 and ledger.watermark_ms == 8600.0
    assert _all_revisions(ledger, rep) == [1, 2]
    rest = next_case._rest_record(after.resolution.to_a01_records(rep))
    assert rest is not None and rest["available_at_ms"] == 8600.0
    assert validate_record(rest).valid


def test_legacy_minimal_next_rep_still_works_through_ledger():
    rep, candidates = next_case._current_case()
    legacy = hold_next_rep(rep_end=4500)
    ledger = PhaseLedger("session-1")
    first = ledger.observe(
        rep,
        candidates,
        next_rep=legacy,
        message_id="legacy-1",
        observed_at_ms=4500.0,
    )
    assert first.changed and first.resolution.next_rep_ref["rep_id"] == "rep-2"
    assert (
        first.resolution.next_rep_ref["availability_source"]
        == "legacy_start_fallback_no_available_at"
    )
    again = ledger.observe(
        rep,
        candidates,
        next_rep=legacy,
        message_id="legacy-2",
        observed_at_ms=4501.0,
    )
    assert again.changed is False and again.reason == "duplicate_content"
    assert again.revision == 1


def test_next_actual_boundary_uncertainty_is_in_validated_fingerprint():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    _ingest_next(a09, helpers, 1, 7500)
    event2, rev2 = _ingest_next(a09, helpers, 2, 8500)
    ledger = PhaseLedger()
    first = _observe(ledger, rep, candidates, rev2, "base", 8600.0)
    assert first.changed and first.revision == 1 and first.resolution.next_rep_ref["revision"] == 2
    changed_uncertainty = dataclasses.replace(event2, start_uncertainty_ms=123.0)
    same_rev = ledger.observe(
        rep,
        candidates,
        next_rep=changed_uncertainty,
        message_id="same-rev-changed-uncertainty",
        observed_at_ms=8700.0,
    )
    assert same_rev.changed is False and same_rev.accepted is False
    assert same_rev.reason == "next_revision_conflict"
    assert ledger.active_phases()[0] is first.resolution
    assert ledger.watermark_ms == 8600.0
    # The direct serializer also rejects using this same-rev event as context.
    with pytest.raises(PhaseInputError) as caught:
        first.resolution.to_a01_records(rep, next_rep=changed_uncertainty)
    assert caught.value.code == "next_rep_context_mismatch"


def test_snapshot_exposes_next_source_revision_watermark_and_is_restorable():
    rep, candidates = next_case._current_case()
    helpers, a09 = next_case._next_ledger(rep)
    _, rev1 = _ingest_next(a09, helpers, 1, 7500)
    ledger = PhaseLedger()
    _observe(ledger, rep, candidates, rev1, "m0", 7600.0)
    before = ledger.snapshot()
    assert before["source_revisions"] == [
        {"session_id": rep["session_id"], "rep_id": rep["id"], "revision": 1}
    ]
    assert before["next_source_revisions"] == [
        {"session_id": rep["session_id"], "rep_id": rep["id"], "revision": 1}
    ]
    # Failed next validation rolls back both dedupe and next-revision bookkeeping.
    _, bad = next_case._retracted_next(rep)
    with pytest.raises(PhaseInputError):
        _observe(ledger, rep, candidates, bad, "bad", 8600.0)
    assert ledger.snapshot() == before
    # JSON serialization is a stable public snapshot (no internal digest maps).
    assert json.loads(json.dumps(before)) == before
    assert "next_source_fingerprints" not in before
