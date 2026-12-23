"""A11 batch7.11: replaying older accepted content must not switch sessions."""

from __future__ import annotations

import copy

import pytest

import test_a11_batch7_10_replay as previous
from a11_helpers import elbow_trajectory
from smartmuscle.phase import PhaseInputError, PhaseLedger


def _extra(turn_ms: float = 800.0):
    return {
        "predicted_class": "curl",
        "vision": elbow_trajectory(turn_ms=turn_ms, end_ms=3000.0),
    }


def _observe(ledger, case, message_id, observed_at_ms, *, extra_turn=None):
    rep, candidates, next_rep = case
    kwargs = _extra(extra_turn) if extra_turn is not None else {}
    return ledger.observe(
        rep,
        candidates,
        next_rep=next_rep,
        message_id=message_id,
        observed_at_ms=observed_at_ms,
        **kwargs,
    )


def _history_state(ledger, mode: str):
    a = previous._session_case("A")
    b = previous._session_case("B")
    first = _observe(ledger, a, "m1", 8000.0)
    assert first.changed and first.accepted and first.revision == 1
    if mode not in ("latest", "fresh"):
        second = _observe(ledger, a, "m2", 8100.0, extra_turn=800.0)
        assert second.changed and second.accepted and second.revision == 2
    switched = _observe(ledger, b, "b", 8500.0)
    assert switched.changed and switched.accepted and switched.session_switched
    assert switched.session_id == "B" and switched.epoch == 1 and switched.watermark_ms == 8500.0
    assert switched.active == ledger.active_phases()
    assert [(item.session_id, item.rep_id, item.revision) for item in switched.active] == [
        ("B", "rep-r", 1)
    ]
    return a, b


@pytest.mark.parametrize(
    ("mode", "arrival"),
    [("old_content_new_id", 8600.0), ("original_time", 8000.0)],
)
def test_old_revision_content_with_new_message_id_never_switches(mode, arrival):
    ledger = PhaseLedger()
    a, b = _history_state(ledger, mode)
    baseline_snapshot = ledger.snapshot()
    baseline_checkpoint = copy.deepcopy(ledger._checkpoint())
    before_index = copy.deepcopy(ledger._message_index)
    before_active = ledger.active_phases()[0]

    result = _observe(ledger, a, "m3", arrival)
    assert result.accepted is False and result.changed is False
    assert result.session_switched is False
    assert result.reason == "duplicate_content"
    assert result.session_id == ledger.session_id == "B"
    assert result.epoch == ledger.epoch == 1
    assert result.watermark_ms == ledger.watermark_ms == 8500.0
    assert result.active == ledger.active_phases()
    assert result.resolution is before_active
    assert result.revision == before_active.revision == 1
    assert ledger.snapshot() == baseline_snapshot
    assert ledger._checkpoint() == baseline_checkpoint
    assert ledger._message_index == before_index
    assert ("A", "m3") not in ledger._message_index
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8500.0
    assert [(item.session_id, item.rep_id, item.revision) for item in ledger.active_phases()] == [
        ("B", "rep-r", 1)
    ]


@pytest.mark.parametrize("mode", ["latest", "original_id", "fresh"])
def test_existing_latest_original_id_and_fresh_controls_remain(mode):
    ledger = PhaseLedger()
    a, b = _history_state(ledger, mode)
    baseline = ledger.snapshot()
    if mode == "latest":
        result = _observe(ledger, a, "m3", 8600.0)
        assert result.accepted is False and result.changed is False
        assert result.reason == "duplicate_content"
        assert ledger.snapshot() == baseline
        assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8500.0
    elif mode == "original_id":
        result = _observe(ledger, a, "m1", 8600.0)
        assert result.accepted is False and result.changed is False
        assert result.reason == "duplicate_message"
        assert ledger.snapshot() == baseline
        assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8500.0
    else:
        result = _observe(ledger, a, "m3", 8600.0, extra_turn=800.0)
        assert result.changed and result.accepted and result.session_switched
        assert result.reason == "session_switch"
        assert result.session_id == ledger.session_id == "A"
        assert ledger.epoch == 2 and ledger.watermark_ms == 8600.0
        assert [(item.session_id, item.rep_id, item.revision) for item in result.active] == [
            ("A", "rep-r", 2)
        ]


def test_all_accepted_revision_content_is_retained_for_no_id_multirev_and_reset():
    ledger = PhaseLedger()
    a = previous._session_case("A")
    b = previous._session_case("B")
    first = _observe(ledger, a, "m1", 8000.0)
    second = _observe(ledger, a, "m2", 8100.0, extra_turn=800.0)
    assert first.revision == 1 and second.revision == 2
    before_old = copy.deepcopy(ledger._checkpoint())
    before_old_snapshot = ledger.snapshot()
    # An older fingerprint with a new message id is rejected even within A.
    old_in_session = _observe(ledger, a, "a-old-id", 8200.0)
    assert old_in_session.accepted is False and old_in_session.changed is False
    assert old_in_session.reason == "duplicate_content"
    assert old_in_session.revision == 2
    assert ledger._checkpoint() == before_old
    assert ledger.snapshot() == before_old_snapshot
    # A genuinely new third revision changes accepted history (not just time).
    third = _observe(ledger, a, "a-new-evidence", 8200.0, extra_turn=750.0)
    assert third.changed and third.accepted and third.revision == 3
    switched = _observe(ledger, b, "b", 8500.0)
    assert switched.accepted and switched.session_switched and ledger.session_id == "B"
    a_key = (a[0].session_id, a[0].id)
    b_key = (b[0].session_id, b[0].id)
    assert len(ledger._content_fingerprints[a_key]) == 3
    assert len(ledger._content_fingerprints[b_key]) == 1
    baseline = copy.deepcopy(ledger._checkpoint())
    # No message id still must use the accepted-content history.
    no_id = _observe(ledger, a, None, 8600.0)
    assert no_id.accepted is False and no_id.changed is False
    assert no_id.reason == "duplicate_content"
    assert ledger._checkpoint() == baseline
    # Every earlier revision, not only the latest, is rejected by content.
    old_second = _observe(ledger, a, "old-v2", 8700.0, extra_turn=800.0)
    assert old_second.accepted is False and old_second.reason == "duplicate_content"
    assert ledger._checkpoint() == baseline
    latest = _observe(ledger, a, "latest-v3-new-id", 8700.0, extra_turn=750.0)
    assert latest.accepted is False and latest.reason == "duplicate_content"
    assert ledger._checkpoint() == baseline

    reset = ledger.reset_stream("test_gap", observed_at_ms=9000.0)
    assert reset.changed and reset.accepted and ledger.active_phases() == ()
    after_reset = copy.deepcopy(ledger._checkpoint())
    old_after_reset = _observe(ledger, a, "old-after-reset", 9000.0)
    assert old_after_reset.accepted is False and old_after_reset.reason == "duplicate_content"
    assert ledger._checkpoint() == after_reset
    assert ledger.watermark_ms is None and ledger.active_phases() == ()
    # After reset, a truly new fingerprint can still switch back and advance.
    fresh = _observe(ledger, a, "fresh-after-reset", 9000.0, extra_turn=700.0)
    assert fresh.changed and fresh.accepted and fresh.session_switched
    assert ledger.session_id == "A" and fresh.revision == 4


def test_same_message_conflict_exception_rollback_and_cross_session_history_are_safe():
    ledger = PhaseLedger()
    a, b = _history_state(ledger, "old_content_new_id")
    baseline = copy.deepcopy(ledger._checkpoint())
    # Same message id with different content is still a message conflict.
    conflict = _observe(ledger, a, "m1", 8600.0, extra_turn=750.0)
    assert conflict.accepted is False and conflict.changed is False
    assert conflict.reason == "duplicate_message_conflict"
    assert ledger.session_id == "B" and ledger.epoch == 1 and ledger.watermark_ms == 8500.0
    assert ledger._checkpoint() == baseline

    # An exception after fingerprinting must roll back any tentative history/id.
    with pytest.raises(PhaseInputError) as caught:
        ledger.observe(
            a[0],
            a[1],
            next_rep=a[2],
            predicted_class="bogus-class",
            message_id="throw",
            observed_at_ms=8600.0,
        )
    assert caught.value.code == "invalid_predicted_class"
    assert ledger._checkpoint() == baseline

    # The same message id was not consumed and the failed fingerprint was not
    # remembered: a proven new evidence envelope can switch back to A.
    fresh = _observe(ledger, a, "throw", 8600.0, extra_turn=700.0)
    assert fresh.changed and fresh.accepted and fresh.session_switched
    assert ledger.session_id == "A" and ledger.epoch == 2 and ledger.watermark_ms == 8600.0
    assert fresh.revision == 3

    # B has its own same-name rep-r history and was independently accepted.
    assert (b[0].session_id, b[0].id) in ledger._content_fingerprints
    assert (a[0].session_id, a[0].id) in ledger._content_fingerprints
