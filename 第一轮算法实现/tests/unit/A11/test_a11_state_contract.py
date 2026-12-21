"""A11 public contract plus explicit duplicate/order/session/reset state tests."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from a11_helpers import (
    asymmetric_signals,
    base_rep,
    elbow_trajectory,
    hold_next_rep,
    hold_signals,
    top_hold_evidence,
)
from smartmuscle.core import validate_record
from smartmuscle.phase import (
    DEFAULT_CONFIG,
    MODULE_VERSION,
    PhaseConfig,
    PhaseInputError,
    PhaseLedger,
    config_from_mapping,
    load_config,
    resolve_phases,
    turn_candidates,
)


def test_frozen_public_names_signatures_and_module_version():
    import smartmuscle.phase as phase

    assert {"turn_candidates", "resolve_phases"}.issubset(set(phase.__all__))
    turn_sig = inspect.signature(turn_candidates)
    assert list(turn_sig.parameters)[:2] == ["rep", "signals"]
    resolve_sig = inspect.signature(resolve_phases)
    assert list(resolve_sig.parameters)[:4] == [
        "rep",
        "candidates",
        "predicted_class",
        "vision",
    ]
    assert resolve_sig.parameters["predicted_class"].default is None
    assert resolve_sig.parameters["vision"].default is None
    assert MODULE_VERSION == "A11-B5-R1"
    assert phase.__contract_version__ == "1.0.0"


def test_versioned_config_roundtrip_and_exact_historical_constants():
    cfg = load_config()
    assert isinstance(cfg, PhaseConfig)
    assert cfg == DEFAULT_CONFIG
    assert cfg.config_version == "A11-CFG-B5-R1"
    assert cfg.baseline_low_phase == 0.2 and cfg.baseline_high_phase == 0.8
    assert cfg.early_low_phase == 0.1 and cfg.early_high_phase == 0.3
    assert cfg.late_low_phase == 0.7 and cfg.late_high_phase == 0.9
    assert cfg.smoothing_window_samples == 7 and cfg.normalization_floor == 1e-9
    payload = json.loads(
        (Path(__file__).resolve().parents[3] / "configs/A11/phase.v2.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["config_version"] == cfg.config_version
    assert payload["values"] == {
        key: getattr(cfg, key) for key in PhaseConfig.__dataclass_fields__
    }
    assert all(
        "source" in item and "validation_status" in item
        for item in payload["parameter_registry"].values()
    )
    # Unknown parameters are not silently ignored.
    with pytest.raises(PhaseInputError) as caught:
        config_from_mapping({"baseline_low_phase": 0.3, "not_a_parameter": 1})
    assert caught.value.code == "invalid_config_parameter"


def test_extended_a01_phase_and_rest_records_validate_and_stay_half_open():
    rep = base_rep(end_ms=4200)
    next_rep = hold_next_rep()
    candidates = turn_candidates(
        rep,
        hold_signals(),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    resolution = resolve_phases(rep, candidates, next_rep=next_rep)
    records = resolution.to_a01_records(rep, next_rep=next_rep)
    assert [record["record_type"] for record in records] == [
        "phase",
        "phase",
        "phase",
        "rest_interval",
    ]
    for record in records:
        check = validate_record(record)
        assert check.valid, check.to_dict()
        assert record["status"] == "pending"
        assert record["reason"]
        assert record["source_ids"] == ["sensor-1"]
    phases = records[:3]
    assert [record["phase_type"] for record in phases] == ["concentric", "top_hold", "eccentric"]
    assert phases[0]["end_ms"] == phases[1]["start_ms"]
    assert phases[1]["end_ms"] == phases[2]["start_ms"]
    # Rest starts exactly at eccentric end; half-open endpoints are adjacent,
    # not overlapping, and remain separate record types.
    assert phases[2]["end_ms"] == records[3]["start_ms"] == 3630.0
    assert records[3]["end_ms"] == 4200.0 and records[3]["before_rep_id"] == "rep-2"
    # All phases lie in [rep.start,rep.end); rest is a separate record/type.
    assert all(rec["start_ms"] < rec["end_ms"] for rec in phases)
    assert all(rep["start_ms"] <= rec["start_ms"] < rec["end_ms"] <= rep["end_ms"] for rec in phases)
    # The conversion uses explicit caller-supplied revision and may validate a new one.
    explicit = resolution.to_a01_records(rep, next_rep=next_rep, revision=4)
    assert all(record["revision"] == 4 for record in explicit)
    # Final source ids are captured on the resolution (rep + vision where used),
    # so conversion does not depend on a caller re-supplying them.
    assert resolution.source_ids == ("sensor-1",)
    captured = resolution.to_a01_records({**rep, "source_ids": []})
    assert all(record["source_ids"] == ["sensor-1"] for record in captured)


def test_a01_rest_after_rep_end_uses_its_own_availability_time_and_validates():
    rep = base_rep(end_ms=4000)
    next_rep = hold_next_rep(rep_end=4500)
    candidates = turn_candidates(
        rep,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    resolution = resolve_phases(rep, candidates, next_rep=next_rep)
    records = resolution.to_a01_records(rep, next_rep=next_rep)
    rest = records[-1]
    assert rest["record_type"] == "rest_interval"
    assert rest["start_ms"] == 3630.0 and rest["end_ms"] == 4500.0
    assert rest["available_at_ms"] == 4500.0
    assert rest["revision_time_ms"] >= rest["available_at_ms"]
    assert validate_record(rest).valid
    # An explicit revision timestamp before rest availability is rejected.
    with pytest.raises(PhaseInputError) as caught:
        resolution.to_a01_records(rep, next_rep=next_rep, revision_time_ms=4200.0)
    assert caught.value.code == "revision_before_available"


def _first_observation(ledger=None, rep=None, signals=None, **kwargs):
    ledger = ledger or PhaseLedger("session-1")
    rep = rep or base_rep()
    signals = signals or asymmetric_signals()
    candidates = turn_candidates(rep, signals)
    return ledger, rep, candidates, ledger.observe(rep, candidates, **kwargs)


def test_duplicate_message_and_duplicate_content_do_not_bump_revision_or_count():
    ledger, rep, candidates, first = _first_observation(message_id="msg-1", observed_at_ms=6000.0)
    assert first.changed and first.accepted and first.revision == 1
    assert len(first.active) == 1 and len(first.resolution.phases) == 2
    again = ledger.observe(rep, candidates, message_id="msg-1", observed_at_ms=6001.0)
    assert again.changed is False and again.accepted is False
    assert again.reason == "duplicate_message"
    assert again.revision == 1
    assert again.resolution == first.resolution
    assert len(ledger.active_phases()) == 1
    # A new envelope id with exactly the same content is still a no-op.
    same = ledger.observe(rep, candidates, message_id="msg-2", observed_at_ms=6002.0)
    assert same.changed is False and same.reason == "duplicate_content"
    assert same.revision == 1
    assert len(ledger.active_phases()) == 1
    assert len(ledger.revision_history("rep-1")) == 1
    # Reusing a message id for different payload is a conflict, not a revision.
    conflict = ledger.observe(
        rep,
        candidates,
        predicted_class="curl",
        vision=elbow_trajectory(turn_ms=800.0, end_ms=3000.0),
        message_id="msg-1",
        observed_at_ms=6003.0,
    )
    assert conflict.changed is False and conflict.reason == "duplicate_message_conflict"
    assert conflict.revision == 1
    assert ledger.active_phases()[0] == first.resolution


def test_changed_evidence_increments_revision_and_stale_or_conflicting_revisions_are_rejected():
    ledger, rep, candidates, first = _first_observation(message_id="base", observed_at_ms=6000.0)
    changed = ledger.observe(
        rep,
        candidates,
        predicted_class="curl",
        vision=elbow_trajectory(turn_ms=800.0, end_ms=3000.0),
        message_id="curl-prior",
        observed_at_ms=6001.0,
    )
    assert changed.changed and changed.accepted and changed.revision == 2
    assert changed.resolution.supersedes_revision == 1
    assert changed.resolution.turn_time_ms == 800.0
    assert [item.revision for item in ledger.revision_history("rep-1")] == [1, 2]
    assert ledger.watermark_ms == 6001.0
    # Replaying the old message yields the active latest revision, no rollback.
    old = ledger.observe(rep, candidates, message_id="base", observed_at_ms=6002.0)
    assert old.changed is False and old.reason == "duplicate_message"
    assert old.revision == 2 and old.resolution.revision == 2
    # A changed payload with explicit stale/equal revision is a conflict, not a commit.
    stale = ledger.observe(
        rep,
        candidates,
        message_id="stale",
        revision=1,
        observed_at_ms=6003.0,
    )
    assert stale.changed is False and stale.reason == "stale_revision"
    equal = ledger.observe(
        rep,
        candidates,
        message_id="equal",
        revision=2,
        observed_at_ms=6004.0,
    )
    assert equal.changed is False and equal.reason == "revision_conflict"
    assert len(ledger.active_phases()) == 1
    assert ledger.active_phases()[0].revision == 2
    # Explicit future revision is accepted with the previous revision recorded.
    future = ledger.observe(
        rep,
        candidates,
        message_id="future",
        revision=5,
        observed_at_ms=6005.0,
    )
    assert future.changed and future.revision == 5
    assert future.resolution.supersedes_revision == 2


def test_out_of_order_arrival_rejected_while_duplicate_old_message_is_idempotent():
    ledger = PhaseLedger("session-1")
    rep1 = base_rep(rep_id="rep-1")
    cand1 = turn_candidates(rep1, asymmetric_signals())
    first = ledger.observe(rep1, cand1, message_id="m1", observed_at_ms=1000.0)
    assert first.changed and ledger.watermark_ms == 1000.0
    rep2 = base_rep(rep_id="rep-2")
    cand2 = turn_candidates(rep2, asymmetric_signals())
    late = ledger.observe(rep2, cand2, message_id="m2", observed_at_ms=999.0)
    assert late.changed is False and late.reason == "out_of_order_arrival"
    assert len(late.active) == 1 and late.watermark_ms == 1000.0
    # An identical duplicate delivered after the watermark is still a duplicate,
    # not an out-of-order new message.
    duplicate = ledger.observe(rep1, cand1, message_id="m1", observed_at_ms=500.0)
    assert duplicate.changed is False and duplicate.reason == "duplicate_message"
    assert duplicate.revision == 1
    # A later arrival commits and advances the watermark.
    rep3 = base_rep(rep_id="rep-3")
    cand3 = turn_candidates(rep3, asymmetric_signals())
    third = ledger.observe(rep3, cand3, message_id="m3", observed_at_ms=1000.0)
    assert third.changed and ledger.watermark_ms == 1000.0
    assert {item.rep_id for item in third.active} == {"rep-1", "rep-3"}


def test_session_switch_clears_active_view_and_epoch_but_preserves_history_audit():
    ledger = PhaseLedger()
    rep1 = base_rep(rep_id="rep-1", session_id="session-A")
    cand1 = turn_candidates(rep1, asymmetric_signals())
    first = ledger.observe(rep1, cand1, message_id="a1", observed_at_ms=2000.0)
    assert first.session_switched is False and ledger.session_id == "session-A"
    rep2 = base_rep(rep_id="rep-2", session_id="session-B")
    cand2 = turn_candidates(rep2, asymmetric_signals())
    switched = ledger.observe(rep2, cand2, message_id="b1", observed_at_ms=10.0)
    assert switched.changed and switched.session_switched is True
    assert switched.epoch == 1 and ledger.epoch == 1
    assert ledger.session_id == "session-B"
    assert [item.rep_id for item in switched.active] == ["rep-2"]
    assert ledger.watermark_ms == 10.0  # ordering is per switched continuity
    # Switching back does not resurrect the old active rep.
    rep3 = base_rep(rep_id="rep-3", session_id="session-A")
    cand3 = turn_candidates(rep3, asymmetric_signals())
    back = ledger.observe(rep3, cand3, message_id="a2", observed_at_ms=3000.0)
    assert back.session_switched is True and back.epoch == 2
    assert [item.rep_id for item in back.active] == ["rep-3"]
    # Audit history remains addressable after returning to the session, but old
    # revisions are not active leaves and cannot be consumed as current phases.
    assert [item.revision for item in ledger.revision_history("rep-1")] == [1]


def test_stream_reset_clears_active_and_watermark_but_replay_cannot_resurrect_old():
    ledger, rep, candidates, first = _first_observation(message_id="before-gap", observed_at_ms=6000.0)
    reset = ledger.reset_stream("gap_or_continuity_reset", observed_at_ms=6001.0)
    assert reset.operation == "reset_stream" and reset.changed and reset.accepted
    assert reset.reason == "gap_or_continuity_reset"
    assert reset.active == () and ledger.active_phases() == ()
    assert ledger.watermark_ms is None and reset.epoch == 1
    replay = ledger.observe(rep, candidates, message_id="before-gap", observed_at_ms=0.0)
    assert replay.changed is False and replay.reason == "duplicate_message"
    assert replay.active == () and replay.resolution is None
    # New evidence after reset is accepted even with a lower arrival time.
    changed = ledger.observe(
        rep,
        candidates,
        predicted_class="curl",
        vision=elbow_trajectory(turn_ms=800.0, end_ms=3000.0),
        message_id="after-gap",
        observed_at_ms=0.0,
    )
    assert changed.changed and changed.revision == 2 and changed.accepted
    assert len(changed.active) == 1 and changed.active[0].revision == 2
    # reset is not a silent deletion of revision history.
    assert [item.revision for item in ledger.revision_history("rep-1")] == [1, 2]


def test_failed_resolution_does_not_mutate_state_or_dedupe_index():
    ledger, rep, candidates, first = _first_observation(message_id="ok", observed_at_ms=6000.0)
    before = ledger.snapshot()
    # A bad predicted class is rejected inside resolve after fingerprinting but
    # before any state mutation.  The same message id may then be retried validly.
    with pytest.raises(PhaseInputError) as caught:
        ledger.observe(
            rep,
            candidates,
            predicted_class="bogus-class",
            message_id="bad",
            observed_at_ms=6001.0,
        )
    assert caught.value.code == "invalid_predicted_class"
    assert ledger.snapshot() == before
    retry = ledger.observe(
        rep,
        candidates,
        predicted_class="curl",
        vision=elbow_trajectory(turn_ms=800.0, end_ms=3000.0),
        message_id="bad",
        observed_at_ms=6001.0,
    )
    assert retry.changed and retry.revision == 2


def test_separate_ledgers_are_isolated_there_is_no_module_global_phase_state():
    import smartmuscle.phase as phase

    assert not hasattr(phase, "active_phases")
    ledger_a = PhaseLedger("session-1")
    ledger_b = PhaseLedger("session-1")
    rep = base_rep()
    candidates = turn_candidates(rep, asymmetric_signals())
    a = ledger_a.observe(rep, candidates, message_id="same-id", observed_at_ms=6000.0)
    b = ledger_b.observe(rep, candidates, message_id="same-id", observed_at_ms=6000.0)
    assert a.changed and b.changed and a.revision == b.revision == 1
    assert len(ledger_a.active_phases()) == len(ledger_b.active_phases()) == 1


def test_invalid_new_session_message_rolls_back_session_switch_and_dedupe_mutation():
    ledger_arg = PhaseLedger("session-1")
    ledger_arg, _, _, first = _first_observation(
        ledger=ledger_arg, message_id="good", observed_at_ms=6000.0
    )
    before = ledger_arg.snapshot()
    other = base_rep(rep_id="other-rep", session_id="session-2")
    other_candidates = turn_candidates(other, asymmetric_signals())
    with pytest.raises(PhaseInputError) as caught:
        ledger_arg.observe(
            other,
            other_candidates,
            predicted_class="bogus-class",
            message_id="bad-new-session",
            observed_at_ms=1.0,
        )
    assert caught.value.code == "invalid_predicted_class"
    assert ledger_arg.snapshot() == before
    assert ledger_arg.session_id == "session-1"
    # The rejected message id was not recorded, so a valid retry may switch.
    retry = ledger_arg.observe(
        other,
        other_candidates,
        predicted_class=None,
        message_id="bad-new-session",
        observed_at_ms=1.0,
    )
    assert retry.changed and retry.session_switched and retry.epoch == 1
