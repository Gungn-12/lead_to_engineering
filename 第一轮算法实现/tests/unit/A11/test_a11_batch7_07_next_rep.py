"""A11 batch7.07: next-rep lifecycle and rest-interval visibility."""

from __future__ import annotations

import copy

import pytest

from a11_helpers import base_rep, hold_signals, top_hold_evidence
from a11_batch7_06_helpers import a09_other_helpers
from a11_batch5_helpers import zero_axis_signals
from smartmuscle.core import validate_record
from smartmuscle.phase import PhaseInputError, resolve_phases, turn_candidates
from smartmuscle.repetitions import RepetitionLedger


def _current_case():
    rep = base_rep(end_ms=4000)
    candidates = turn_candidates(
        rep,
        hold_signals(rep_end=4000),
        strategy="extended",
        flex_evidence=top_hold_evidence(),
    )
    return rep, candidates


def _next_ledger(rep):
    helpers = a09_other_helpers()
    ledger = RepetitionLedger(session_id=rep["session_id"], set_id=rep["set_id"])
    return helpers, ledger


def _confirmed_next(rep):
    helpers, ledger = _next_ledger(rep)
    result = ledger.ingest_candidates(main=[helpers.main_candidate("x", 4500, 7500)])
    event = result.events[0]
    return ledger, event, event.to_record()


def _retracted_next(rep):
    helpers, ledger = _next_ledger(rep)
    ledger.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7500)],
        flex=helpers.flex_for_gap(5100, 5300, start=4500, end=7500),
    )
    ledger.resolve_pending(None)
    event = ledger.active_reps().refused_events[0]
    return event, event.to_record()


def _provisional_next(rep):
    helpers, ledger = _next_ledger(rep)
    result = ledger.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7500)],
        flex=helpers.flex_for_gap(5100, 5300, start=4500, end=7500),
    )
    event = result.events[0]
    return event, event.to_record()


def _non_countable_next(rep):
    helpers, ledger = _next_ledger(rep)
    result = ledger.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7500, outcome_hint="non_target")]
    )
    event = result.events[0]
    return event, event.to_record()


def _superseded_next(rep):
    helpers, ledger = _next_ledger(rep)
    ledger.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7500)],
        flex=helpers.flex_for_gap(5100, 5300, start=4500, end=7500),
    )
    ledger.ingest_candidates(
        evidence=[
            helpers.flex_evidence("bottom_release", interval=(5100.0, 5300.0)),
            helpers.direction_evidence(True, interval=(5100.0, 5300.0)),
        ]
    )
    event = ledger.history_events("rep-x")[-1]
    return event, event.to_record()


def _rest_record(records):
    rows = [row for row in records if row["record_type"] == "rest_interval"]
    return rows[0] if rows else None


def test_real_a09_retracted_next_rep_cannot_close_rest_or_appear_as_before_rep_id():
    rep, candidates = _current_case()
    event, record = _retracted_next(rep)
    assert event.status == "retracted" and event.countable is False
    assert validate_record(record).valid
    assert record["available_at_ms"] == 7600.0
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, candidates, next_rep=record)
    assert caught.value.code == "next_rep_inactive"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, candidates, next_rep=event.to_dict())
    assert caught.value.code == "next_rep_inactive"


def test_real_a09_confirmed_late_next_rep_closes_rest_only_when_visible():
    rep, candidates = _current_case()
    ledger, event, record = _confirmed_next(rep)
    assert record["status"] == "confirmed" and record["countable"] is True
    assert "session_id" not in record  # formal A01 record lacks session_id
    assert record["set_id"] == rep["set_id"]
    assert validate_record(record).valid
    assert record["available_at_ms"] == 7600.0

    resolution = resolve_phases(rep, candidates, next_rep=record)
    rest = resolution.rest_interval
    assert rest is not None
    assert (rest.start_ms, rest.end_ms) == (3630.0, 4500.0)
    assert rest.before_rep_id == "rep-x"
    assert rest.status == "pending"
    assert resolution.available_at_ms == 7600.0
    assert resolution.four_stage_complete is True
    assert resolution.next_rep_ref is not None
    assert resolution.next_rep_ref["rep_id"] == "rep-x"
    assert resolution.next_rep_ref["revision"] == 1
    assert resolution.next_rep_ref["status"] == "confirmed"
    assert resolution.next_rep_ref["countable"] is True
    assert resolution.next_rep_ref["available_at_ms"] == 7600.0
    assert resolution.next_rep_ref["availability_source"] == "provided_available_at_ms"
    assert resolution.next_rep_ref["source_ids"] == ["arm-ring"]

    records = resolution.to_a01_records(rep, next_rep=record)
    rest_record = _rest_record(records)
    assert rest_record is not None
    assert validate_record(rest_record).valid
    assert rest_record["start_ms"] == 3630.0
    assert rest_record["end_ms"] == 4500.0
    assert rest_record["before_rep_id"] == "rep-x"
    assert rest_record["available_at_ms"] == 7600.0
    assert rest_record["revision_time_ms"] >= 7600.0
    assert rest_record["source_ids"] == ["sensor-1", "arm-ring"]
    assert rest_record["status"] == "pending" and rest_record["reason"]
    assert all(row["available_at_ms"] >= 7600.0 for row in records)
    # Omission of the second next_rep argument must preserve validated provenance.
    assert resolution.to_a01_records(rep) == records
    # Repeated pure resolution is byte-for-byte the same result.
    assert resolve_phases(rep, candidates, next_rep=record).to_dict() == resolution.to_dict()
    # Duplicate A09 replay is idempotent and does not change the record.
    duplicate = ledger.ingest_candidates(main=[a09_other_helpers().main_candidate("x", 4500, 7500)])
    assert duplicate.changed is False
    assert duplicate.counts.completed_roundtrip == 1
    assert [row.revision for row in ledger.active_reps().events] == [1]


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("retracted", "next_rep_inactive"),
        ("provisional", "next_rep_not_confirmed"),
        ("non_countable", "next_rep_not_countable"),
        ("superseded", "next_rep_replaced"),
        ("same_id", "next_rep_is_same_rep"),
        ("set_mismatch", "next_rep_set_mismatch"),
        ("side_mismatch", "next_rep_side_mismatch"),
        ("session_mismatch", "next_rep_session_mismatch"),
        ("missing_id", "invalid_next_rep_identity"),
        ("superseded_without_replaced_by", "next_rep_inactive"),
        ("replaced_by_only", "next_rep_replaced"),
    ],
)
def test_real_a09_invalid_next_rep_lifecycle_and_identity_are_rejected(case, code):
    rep, candidates = _current_case()
    _, _, confirmed = _confirmed_next(rep)
    if case == "retracted":
        record = _retracted_next(rep)[1]
    elif case == "provisional":
        record = _provisional_next(rep)[1]
    elif case == "non_countable":
        record = _non_countable_next(rep)[1]
    elif case == "superseded":
        record = _superseded_next(rep)[1]
    else:
        record = copy.deepcopy(confirmed)
        if case == "same_id":
            record["id"] = rep["id"]
        elif case == "set_mismatch":
            record["set_id"] = "other-set"
        elif case == "side_mismatch":
            record["side"] = "left"
        elif case == "session_mismatch":
            record["session_id"] = "other-session"
        elif case == "missing_id":
            record.pop("id")
        elif case == "superseded_without_replaced_by":
            record["status"] = "superseded"
            record["countable"] = False
        elif case == "replaced_by_only":
            record["replaced_by"] = ["rep-y"]
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, candidates, next_rep=record)
    assert caught.value.code == code


def test_serialization_revalidates_next_rep_and_blocks_second_argument_bypass():
    rep, candidates = _current_case()
    _, _, confirmed = _confirmed_next(rep)
    _, retracted = _retracted_next(rep)
    resolution = resolve_phases(rep, candidates, next_rep=confirmed)
    assert resolution.to_a01_records(rep)  # valid positive control

    # Second call with an invalid next rep must fail even after a valid resolve.
    with pytest.raises(PhaseInputError) as caught:
        resolution.to_a01_records(rep, next_rep=retracted)
    assert caught.value.code == "next_rep_inactive"

    # A different valid next rep cannot be attached only at serialization.
    other = copy.deepcopy(confirmed)
    other["id"] = "rep-other"
    with pytest.raises(PhaseInputError) as caught:
        resolution.to_a01_records(rep, next_rep=other)
    assert caught.value.code == "next_rep_context_mismatch"

    # A resolution that never used next_rep cannot gain one in serialization.
    no_next = resolve_phases(rep, candidates)
    with pytest.raises(PhaseInputError) as caught:
        no_next.to_a01_records(rep, next_rep=confirmed)
    assert caught.value.code == "next_rep_context_mismatch"
    with pytest.raises(PhaseInputError) as caught:
        no_next.to_a01_records(rep, next_rep=retracted)
    assert caught.value.code == "next_rep_inactive"

    # The separate next_onset_ms path is allowed, but it cannot later gain next-rep provenance.
    onset_only = resolve_phases(rep, candidates, next_onset_ms=4500.0)
    assert onset_only.rest_interval is not None
    assert onset_only.rest_interval.before_rep_id is None
    onset_records = onset_only.to_a01_records(rep)
    onset_rest = _rest_record(onset_records)
    assert onset_rest is not None and "before_rep_id" not in onset_rest
    assert validate_record(onset_rest).valid
    with pytest.raises(PhaseInputError) as caught:
        onset_only.to_a01_records(rep, next_rep=confirmed)
    assert caught.value.code == "next_rep_context_mismatch"

    # The explicit revision time must cover all used evidence, including next-rep availability.
    with pytest.raises(PhaseInputError) as caught:
        resolution.to_a01_records(rep, next_rep=confirmed, revision_time_ms=7599.0)
    assert caught.value.code == "revision_before_available"
    at_7600 = resolution.to_a01_records(rep, next_rep=confirmed, revision_time_ms=7600.0)
    assert all(row["revision_time_ms"] >= 7600.0 for row in at_7600)


def test_next_rep_revision_update_uses_new_active_leaf_availability():
    rep, candidates = _current_case()
    helpers, ledger = _next_ledger(rep)
    first = ledger.ingest_candidates(main=[helpers.main_candidate("x", 4500, 7500)])
    rev1 = first.events[0].to_record()
    old_resolution = resolve_phases(rep, candidates, next_rep=rev1)
    assert old_resolution.rest_interval.end_ms == 4500.0
    assert old_resolution.next_rep_ref["revision"] == 1

    ledger.ingest_candidates(
        main=[helpers.main_candidate("x", 4500, 7600, revision=2, available_at=7900.0)]
    )
    active = ledger.active_reps().events
    assert len(active) == 1 and active[0].revision == 2
    rev2 = active[0].to_record()
    assert rev2["available_at_ms"] == 7900.0 and rev2["revision"] == 2
    assert validate_record(rev2).valid
    new_resolution = resolve_phases(rep, candidates, next_rep=rev2)
    assert new_resolution.next_rep_ref["revision"] == 2
    assert new_resolution.next_rep_ref["available_at_ms"] == 7900.0
    assert new_resolution.rest_interval.before_rep_id == "rep-x"
    record = _rest_record(new_resolution.to_a01_records(rep, next_rep=rev2))
    assert record["available_at_ms"] == 7900.0
    assert validate_record(record).valid


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"available_at_ms": 7400.0}, "invalid_next_rep_available_time"),
        ({"available_at_ms": float("nan")}, "invalid_next_rep_available_time"),
        ({"start_ms": 3999.0}, "invalid_next_onset"),
        ({"revision_time_ms": 7500.0}, "invalid_next_rep_time"),
        ({"revision": 0}, "invalid_next_rep_revision"),
        ({"start_ms": None}, "invalid_next_rep"),
        ({"available_at_ms": None}, "invalid_next_rep_available_time"),
        ({"set_id": None}, "invalid_next_rep_identity"),
    ],
)
def test_next_rep_invalid_times_and_revision_are_rejected(change, code):
    rep, candidates = _current_case()
    _, _, confirmed = _confirmed_next(rep)
    record = copy.deepcopy(confirmed)
    record.update(change)
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, candidates, next_rep=record)
    assert caught.value.code == code


def test_no_next_onset_and_no_reliable_signal_do_not_invent_rest_or_phases():
    rep, candidates = _current_case()
    no_next = resolve_phases(rep, candidates)
    assert no_next.rest_interval is not None
    assert no_next.rest_interval.end_ms is None
    assert no_next.rest_interval.before_rep_id is None
    assert no_next.next_rep_ref is None
    assert _rest_record(no_next.to_a01_records(rep)) is None
    assert all(validate_record(row).valid for row in no_next.to_a01_records(rep))

    zero_candidates = turn_candidates(rep, zero_axis_signals(4000), strategy="extended")
    assert zero_candidates.status == "axis_degenerate"
    _, _, confirmed = _confirmed_next(rep)
    no_signal = resolve_phases(rep, zero_candidates, next_rep=confirmed)
    assert no_signal.phases == () and no_signal.rest_interval is None
    assert no_signal.turn_time_ms is None
    assert no_signal.next_rep_ref is None
    assert no_signal.to_a01_records(rep) == ()


def test_legacy_minimal_next_rep_still_works_with_start_fallback_visibility():
    rep, candidates = _current_case()
    legacy = {"id": "rep-legacy", "session_id": rep["session_id"], "set_id": rep["set_id"],
              "side": "right", "start_ms": 4500.0, "end_ms": 7500.0}
    resolution = resolve_phases(rep, candidates, next_rep=legacy)
    assert resolution.rest_interval.before_rep_id == "rep-legacy"
    assert resolution.next_rep_ref["availability_source"] == "legacy_start_fallback_no_available_at"
    assert resolution.available_at_ms == 4500.0
    record = _rest_record(resolution.to_a01_records(rep, next_rep=legacy))
    assert record is not None and validate_record(record).valid
    assert record["available_at_ms"] == 4500.0
    # The old shape without status/countable is accepted only as explicit legacy;
    # adding a partial lifecycle is rejected rather than silently trusted.
    partial = copy.deepcopy(legacy)
    partial["status"] = "confirmed"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(rep, candidates, next_rep=partial)
    assert caught.value.code == "next_rep_lifecycle_incomplete"
