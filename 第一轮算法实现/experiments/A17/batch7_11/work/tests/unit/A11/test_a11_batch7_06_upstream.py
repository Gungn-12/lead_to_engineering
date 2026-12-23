"""Batch-7.06 interface regression against current real A09/A10/A13 outputs.

Inputs are deterministic synthetic traces; A09/A10/A13 are the real current
modules.  This suite records A09 revision/tombstone semantics and verifies A11
does not turn an inactive leaf or an unavailable class into phases.
"""

from __future__ import annotations

import dataclasses
import pytest

from a11_helpers import asymmetric_signals, base_rep
from a11_batch7_06_helpers import (
    a09_main_candidate,
    a09_other_helpers,
    a09_revision_ledger,
    a13_qualified_curl,
)
from a11_batch5_helpers import fallback_signals, zero_axis_signals
from smartmuscle.core import CONTRACT_VERSION, validate_record
from smartmuscle.phase import (
    PhaseInputError,
    PhaseLedger,
    resolve_phases,
    turn_candidates,
)
from smartmuscle.repetitions import (
    CandidateRevisionOrderError,
    RepetitionLedger,
)


def test_real_a09_b7_revision_leaf_flows_into_a11_with_time_and_revision_provenance():
    ledger, e1, e2, c1, c2 = a09_revision_ledger()
    assert e1.id == e2.id == "rep-m"
    assert (e1.revision, e1.status, e1.countable) == (1, "confirmed", True)
    assert (e2.revision, e2.status, e2.countable) == (2, "confirmed", True)
    assert [event.revision for event in ledger.active_reps().events] == [2]
    assert [(event.revision, event.status) for event in ledger.history_events("rep-m")] == [
        (1, "confirmed"),
        (2, "confirmed"),
    ]
    assert e2.available_at_ms == 1500.0 and e2.end_ms == 1400.0
    assert e2.to_record()["available_at_ms"] == 1500.0
    assert validate_record(e2.to_record()).valid

    assert c1.revision == 1 and c2.revision == 2
    r1 = resolve_phases(e1, c1)
    r2 = resolve_phases(e2, c2)
    assert (r1.revision, r1.source_revision, r1.available_at_ms) == (1, 1, 1300.0)
    assert (r2.revision, r2.source_revision, r2.available_at_ms) == (2, 2, 1500.0)
    assert r2.end_ms == 1400
    assert r2.source_ids == ("arm-ring",)
    assert r2.source_status == "confirmed" and r2.source_countable is True
    assert r2.four_stage_complete is False
    assert r1.turn_time_ms is not None and r2.turn_time_ms is not None
    assert r2.turn_time_ms != r1.turn_time_ms
    assert all(phase.end_ms <= r2.end_ms for phase in r2.phases)

    records1 = r1.to_a01_records(e1)
    records2 = r2.to_a01_records(e2)
    assert all(validate_record(record).valid for record in records1 + records2)
    assert all(record["revision"] == 1 and record["available_at_ms"] == 1300.0 for record in records1)
    assert all(record["revision"] == 2 and record["available_at_ms"] == 1500.0 for record in records2)
    assert all(record["event_time_ms"] < record["available_at_ms"] for record in records2)
    assert all(record["source_ids"] == ["arm-ring"] for record in records1 + records2)
    # Mixed revision: current rep revision 2 cannot accept candidates from rev1.
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(e2, dataclasses.replace(c2, revision=1))
    assert caught.value.code == "candidate_rep_revision_mismatch"


def test_real_a09_b7_duplicate_replay_is_idempotent_and_stale_source_is_rejected():
    ledger, e1, e2, c1, c2 = a09_revision_ledger()
    duplicate = ledger.ingest_candidates(
        main=[a09_main_candidate("m", 1400.0, revision=2)]
    )
    assert duplicate.changed is False
    assert duplicate.duplicate_candidate_ids == ("m",)
    assert duplicate.counts.completed_roundtrip == 1
    assert [e.revision for e in ledger.active_reps().events] == [2]
    assert ledger.active_reps().events[0].to_dict() == e2.to_dict()
    before = ledger.active_reps().to_dict()
    with pytest.raises(CandidateRevisionOrderError):
        ledger.ingest_candidates(main=[a09_main_candidate("m", 1200.0, revision=1)])
    assert ledger.active_reps().to_dict() == before

    phase_ledger = PhaseLedger("sess-a13-synth")
    first = phase_ledger.observe(e1, c1, message_id="rev-1", observed_at_ms=1300.0)
    retry = phase_ledger.observe(e1, c1, message_id="rev-1", observed_at_ms=1320.0)
    assert first.changed and first.revision == 1
    assert retry.changed is False and retry.reason == "duplicate_message"
    assert retry.revision == 1 and retry.accepted is False
    updated = phase_ledger.observe(e2, c2, message_id="rev-2", observed_at_ms=1500.0)
    assert updated.changed and updated.revision == 2
    assert updated.resolution.source_revision == 2
    assert updated.resolution.supersedes_revision == 1
    # Deliver the superseded old snapshot late with a fresh arrival time: A11
    # state must reject it on source revision and keep the active rev2 result.
    stale = phase_ledger.observe(e1, c1, message_id="stale-old", observed_at_ms=2000.0)
    assert stale.changed is False and stale.accepted is False
    assert stale.reason == "stale_source_revision" and stale.revision == 2
    assert len(stale.active) == 1
    assert stale.active[0].source_revision == 2
    assert stale.active[0].end_ms == 1400.0
    old_message = phase_ledger.observe(e1, c1, message_id="rev-1", observed_at_ms=2100.0)
    assert old_message.changed is False and old_message.reason == "duplicate_message"
    assert old_message.revision == 2


def test_real_a09_b7_superseded_and_retracted_leaves_are_rejected_by_a11():
    helpers = a09_other_helpers()
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="a11-b7-06-split")
    first = ledger.ingest_candidates(
        main=[helpers.main_candidate("m", 0, 3000)],
        flex=helpers.flex_for_gap(600, 800),
    )
    old_leaf = first.events[0]
    parent_candidates = turn_candidates(
        old_leaf, fallback_signals(3000), strategy="extended"
    )
    second = ledger.ingest_candidates(
        evidence=[
            helpers.flex_evidence("bottom_release", interval=(600.0, 800.0)),
            helpers.direction_evidence(True, interval=(600.0, 800.0)),
        ]
    )
    assert second.counts.completed_roundtrip == 2
    active = ledger.active_reps().events
    assert [event.id for event in active] == ["rep-m-s1", "rep-m-s2"]
    assert old_leaf.id not in {event.id for event in active}
    history = ledger.history_events("rep-m")
    superseded = history[-1]
    assert superseded.status == "superseded" and superseded.countable is False
    assert validate_record(superseded.to_record()).valid
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(superseded, fallback_signals(3000), strategy="extended")
    assert caught.value.code == "inactive_rep_event"
    with pytest.raises(PhaseInputError) as caught:
        resolve_phases(superseded, parent_candidates)
    assert caught.value.code == "inactive_rep_event"

    # A real pending leaf retracted at set end is also refused, not turned into
    # fake phases. `refused_events` are retained by A09 for audit only.
    pending_ledger = RepetitionLedger(
        session_id="sess-a13-synth", set_id="a11-b7-06-retract"
    )
    pending_ledger.ingest_candidates(
        main=[helpers.main_candidate("p", 0, 3000)],
        flex=helpers.flex_for_gap(600, 800),
    )
    pending_ledger.resolve_pending(None)
    refused = pending_ledger.active_reps().refused_events
    assert len(refused) == 1
    assert refused[0].status == "retracted" and refused[0].countable is False
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(refused[0], fallback_signals(3000), strategy="extended")
    assert caught.value.code == "inactive_rep_event"


def test_real_a10_b5_available_curl_and_unavailable_predictions_gate_a13():
    from smartmuscle.classification import classify_for_a11

    rep = base_rep(end_ms=6000, session_id="sess-a13-synth")
    candidates = turn_candidates(rep, asymmetric_signals())
    plain = resolve_phases(rep, candidates)
    _, qualified, found = a13_qualified_curl()
    assert found.status == "available" and found.a11_elbow["qualified"] is True
    curl_payload = {
        "predicted_class": "curl",
        "status": "available",
        "path": "saved-A10-B5-LOSO",
    }
    with_curl = resolve_phases(rep, candidates, curl_payload["predicted_class"], qualified)
    assert with_curl.diagnostics["vision_used"] is True
    assert with_curl.turn_candidate == "vision_elbow_minimum"
    assert with_curl.turn_time_ms == 600.0

    unavailable = classify_for_a11(
        {"start_ms": rep["start_ms"], "end_ms": rep["end_ms"]},
        {},
        {
            "imu_available": False,
            "mag_valid": False,
            "emg_available": False,
            "flex_available": False,
            "flex_calibrated": False,
            "emg_artifact": False,
        },
        {},
    )
    assert unavailable["status"] == "unavailable"
    assert unavailable["predicted_class"] is None
    assert unavailable["reason"] == "emg_signal_unavailable"
    with_none = resolve_phases(rep, candidates, unavailable["predicted_class"], qualified)
    assert with_none.diagnostics["vision_used"] is False
    assert with_none.turn_time_ms == plain.turn_time_ms
    assert with_none.turn_candidate != "vision_elbow_minimum"
    assert "vision_ignored_predicted_class_not_curl" in with_none.reasons
    assert with_none.source_ids == plain.source_ids == ("sensor-1",)
    assert [(phase.phase_type, phase.start_ms, phase.end_ms) for phase in with_none.phases] == [
        (phase.phase_type, phase.start_ms, phase.end_ms) for phase in plain.phases
    ]


def test_real_a13_b5_qualified_vision_and_missing_vision_on_real_a09_revised_leaf():
    ledger, _, active_leaf, _, _ = a09_revision_ledger()
    assert active_leaf.revision == 2 and ledger.active_reps().events[0] == active_leaf
    _, trajectory, found = a13_qualified_curl()
    assert found.status == "available" and found.a11_elbow["qualified"] is True
    assert [t["time_ms"] for t in found.turns] == [600.0]

    zero = turn_candidates(active_leaf, zero_axis_signals(1400), strategy="extended")
    assert zero.status == "axis_degenerate" and zero.preferred is None
    with_vision = resolve_phases(active_leaf, zero, "curl", trajectory)
    assert with_vision.status == "pending"
    assert with_vision.turn_time_ms == 600.0
    assert with_vision.turn_candidate == "vision_elbow_minimum"
    assert with_vision.four_stage_complete is False
    assert [(p.phase_type, p.start_ms, p.end_ms) for p in with_vision.phases] == [
        ("concentric", 0.0, 600.0),
        ("eccentric", 600.0, 1400.0),
    ]
    assert with_vision.source_ids == ("arm-ring", "video-cam-1")
    assert with_vision.quality == pytest.approx(0.95)
    assert with_vision.available_at_ms == 1500.0
    assert with_vision.source_revision == 2
    assert with_vision.diagnostics["vision"]["coverage"] == pytest.approx(1.0)
    assert with_vision.diagnostics["vision"]["median_confidence"] == pytest.approx(0.95)
    assert all(validate_record(record).valid for record in with_vision.to_a01_records(active_leaf))

    missing = resolve_phases(active_leaf, zero, "curl", None)
    assert missing.status == "axis_degenerate" and missing.phases == ()
    assert missing.turn_time_ms is None
    assert "vision_unavailable" in missing.reasons
    assert "vision_replacement_for_axis_degenerate" not in missing.reasons

    _, occluded, _ = a13_qualified_curl(occlude_cycle=True)
    occluded_result = resolve_phases(active_leaf, zero, "curl", occluded)
    assert occluded_result.status == "axis_degenerate" and occluded_result.phases == ()
    assert "vision_no_usable_elbow_minimum" in occluded_result.reasons
    assert occluded_result.diagnostics["vision"]["coverage"] == 0.0

    fallback_candidates = turn_candidates(
        active_leaf, fallback_signals(1400), strategy="extended"
    )
    fallback = resolve_phases(active_leaf, fallback_candidates, "curl", None)
    assert fallback.status == "pending"
    assert fallback.turn_candidate == "adaptive_axis_plus_flex"
    assert fallback.four_stage_complete is False
    assert fallback.source_ids == ("arm-ring",)
    assert fallback.turn_time_ms is not None


def test_a11_b7_06_reads_contract_and_no_plan_labels_with_unreliable_signal():
    from smartmuscle.repetitions import SCHEMA_VERSION as A09_SCHEMA_VERSION
    from smartmuscle.vision import SCHEMA_VERSION as A13_SCHEMA_VERSION

    ledger, _, active_leaf, c1, c2 = a09_revision_ledger()
    assert A09_SCHEMA_VERSION == A13_SCHEMA_VERSION == CONTRACT_VERSION == "1.0.0"
    assert validate_record(active_leaf.to_record()).valid
    assert c2.revision == active_leaf.revision == 2
    # No usable direction and no class/vision evidence: no fabricated phases.
    no_direction = turn_candidates(active_leaf, zero_axis_signals(1400), strategy="extended")
    result = resolve_phases(active_leaf, no_direction, None, None)
    assert result.status == "axis_degenerate"
    assert result.turn_time_ms is None and result.phases == ()
    assert result.four_stage_complete is False
    # The A09 event carries no plan-label field, and the A11 result remains
    # derived from its active interval / real signals only.
    assert "exercise" not in active_leaf.to_record()
    assert "eccentric_ms" not in active_leaf.to_record()
