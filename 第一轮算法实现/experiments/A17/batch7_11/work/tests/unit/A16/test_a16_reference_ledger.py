"""CoachingLedger: as-of revision freezing, invalidation, dup/order/session/reset."""

from __future__ import annotations

import pytest

from a16_helpers import (
    EMG_QUERY,
    make_conditions,
    make_context,
    make_emg_observation,
)
from smartmuscle.coaching import CoachingInputError, CoachingLedger, update_reference
from smartmuscle.core import validate_record


def _emg_context(**kwargs):
    return make_context([], queries=[EMG_QUERY], session_id="sess-1", **kwargs)


def _ledger_with_four_emg():
    ledger = CoachingLedger("sess-1")
    for index, value in enumerate((100.0, 120.0, 140.0, 160.0), start=1):
        result = ledger.update_reference(
            {"rep_id": f"rep-{index}", "observations": [make_emg_observation(f"rep-{index}", value=value)]}
        )
        assert result.accepted is True
    return ledger


def test_ledger_snapshot_revision_freeze_and_replay():
    ledger = _ledger_with_four_emg()
    context = _emg_context()
    first = ledger.get_reference(context, 5000.0)
    assert first.revision == 1
    assert first.value("emg_rms_concentric_uv") == 120.0
    assert first.metric("emg_rms_concentric_uv").n_valid == 4
    assert ledger.get_reference(context, 5000.0) is first  # idempotent replay object

    later = ledger.get_reference(context, 9000.0)
    assert later.revision == 2
    assert later.snapshot_id == first.snapshot_id
    assert later.value("emg_rms_concentric_uv") == 120.0  # same data, new as-of snapshot
    assert ledger.get_reference(context, 5000.0) is first  # old as-of view still frozen
    assert first.revision == 1 and first.as_of_ms == 5000.0
    assert validate_record(first.to_record()).valid and validate_record(later.to_record()).valid

    # a new valid repetition changes history for later snapshots only
    update = ledger.update_reference(
        {
            "rep_id": "rep-5",
            "observations": [
                make_emg_observation("rep-5", value=200.0, event_time_ms=7000.0, available_at_ms=7100.0)
            ],
        }
    )
    assert update.accepted
    newest = ledger.get_reference(context, 8000.0)
    assert newest.revision == 3
    assert newest.metric("emg_rms_concentric_uv").n_valid == 5
    assert newest.value("emg_rms_concentric_uv") == 120.0  # first three still 100,120,140
    assert first.value("emg_rms_concentric_uv") == 120.0
    assert first.metric("emg_rms_concentric_uv").n_valid == 4


def test_revision_invalidation_changes_later_reference_and_keeps_old_snapshot():
    ledger = _ledger_with_four_emg()
    context = _emg_context()
    old = ledger.get_reference(context, 4500.0)
    old_dict = old.to_dict()
    assert old.revision == 1
    assert old.value("emg_rms_concentric_uv") == 120.0
    assert old.metric("emg_rms_concentric_uv").n_valid == 4

    invalidating = make_emg_observation(
        "rep-2",
        value=120.0,
        status="available",
        valid=True,
        emg_clean=False,
        revision=2,
        event_time_ms=2000.0,
        available_at_ms=5000.0,
        observation_id="obs-rep-2-emg-r2",
        event_version="rep-2@2",
    )
    result = ledger.update_reference(
        {"rep_id": "rep-2", "observations": [invalidating]}
    )
    assert result.accepted is True
    assert result.superseded_observations == ("obs-rep-2-emg_rms_concentric_uv-r1",)

    after = ledger.get_reference(context, 6000.0)
    assert after.revision == 2
    assert after.snapshot_id == old.snapshot_id
    metric = after.metric("emg_rms_concentric_uv")
    assert metric.n_valid == 3
    assert metric.value == 140.0  # 100, 140, 160
    assert all(c["rep_id"] != "rep-2" for c in metric.contributions)
    assert "emg_contaminated" in [item["reason"] for item in metric.excluded]
    assert any(item["event_version"] == "rep-2@1" for item in metric.superseded)
    assert validate_record(after.to_record()).valid

    # the previously returned snapshot is byte-for-byte unchanged and still replayed
    assert old.to_dict() == old_dict
    assert old.value("emg_rms_concentric_uv") == 120.0
    assert ledger.get_reference(context, 4500.0) is old  # revision 2 wasn't visible then


def test_hip_readonly_snapshot_does_not_depend_on_live_ledger_state():
    ledger = _ledger_with_four_emg()
    context = _emg_context()
    snap = ledger.get_reference(context, 5000.0)
    snap_dict = snap.to_dict()
    ledger.update_reference(
        {
            "rep_id": "rep-6",
            "observations": [
                make_emg_observation("rep-6", value=999.0, event_time_ms=8000.0, available_at_ms=8100.0)
            ],
        }
    )
    assert snap.to_dict() == snap_dict
    assert snap.value("emg_rms_concentric_uv") == 120.0


def test_duplicate_message_id_content_and_conflict_are_idempotent():
    ledger = CoachingLedger("sess-1")
    rep = {"rep_id": "rep-1", "observations": [make_emg_observation("rep-1", value=100.0)]}
    first = ledger.update_reference(rep, message_id="m-1")
    assert first.accepted and first.status == "accepted"
    before = ledger.snapshot()
    again = ledger.update_reference(rep, message_id="m-1")
    assert again.accepted is False
    assert again.status == "duplicate_message"
    assert again.reason == "same_message_id_and_content"
    assert ledger.snapshot() == before

    conflict_rep = {
        "rep_id": "rep-1",
        "observations": [make_emg_observation("rep-1", value=777.0)],
    }
    conflict = ledger.update_reference(conflict_rep, message_id="m-1")
    assert conflict.accepted is False and conflict.status == "duplicate_conflict"
    assert conflict.reason == "same_message_id_different_content"
    assert ledger.snapshot() == before

    same_content_new_id = ledger.update_reference(rep, message_id="m-2")
    assert same_content_new_id.accepted is False
    assert same_content_new_id.status == "duplicate_content"
    assert ledger.snapshot() == before


def test_revision_order_stale_conflict_out_of_order_and_reset_stream():
    ledger = CoachingLedger("sess-1")
    r1 = ledger.update_reference(
        {
            "rep_id": "rep-1",
            "observations": [
                make_emg_observation("rep-1", value=100.0, available_at_ms=1100.0)
            ],
        }
    )
    assert r1.accepted
    r2 = ledger.update_reference(
        {
            "rep_id": "rep-2",
            "observations": [
                make_emg_observation("rep-2", value=120.0, event_time_ms=2000.0, available_at_ms=2100.0)
            ],
        }
    )
    assert r2.accepted
    assert ledger.watermark_ms == 2100.0

    late = make_emg_observation(
        "rep-1",
        value=111.0,
        revision=2,
        event_time_ms=1000.0,
        available_at_ms=1500.0,
        observation_id="obs-rep-1-emg-r2",
        event_version="rep-1@2",
    )
    out_of_order = ledger.update_reference({"rep_id": "rep-1", "observations": [late]})
    assert out_of_order.accepted is False
    assert out_of_order.reason == "out_of_order_arrival"

    accepted_rev2 = make_emg_observation(
        "rep-1",
        value=111.0,
        revision=2,
        event_time_ms=1000.0,
        available_at_ms=2200.0,
        observation_id="obs-rep-1-emg-r2",
        event_version="rep-1@2",
    )
    second = ledger.update_reference({"rep_id": "rep-1", "observations": [accepted_rev2]})
    assert second.accepted is True
    assert second.superseded_observations == ("obs-rep-1-emg_rms_concentric_uv-r1",)

    conflicting = make_emg_observation(
        "rep-1",
        value=222.0,
        revision=2,
        event_time_ms=1000.0,
        available_at_ms=2300.0,
        observation_id="obs-rep-1-emg-r2-conflict",
        event_version="rep-1@2",
    )
    conflict = ledger.update_reference({"rep_id": "rep-1", "observations": [conflicting]})
    assert conflict.accepted is False
    assert conflict.reason == "revision_conflict"

    fresh_rev2 = make_emg_observation(
        "rep-4",
        value=140.0,
        revision=2,
        event_time_ms=2000.0,
        available_at_ms=2400.0,
        observation_id="obs-rep-4-emg-r2",
        event_version="rep-4@2",
    )
    assert ledger.update_reference({"rep_id": "rep-4", "observations": [fresh_rev2]}).accepted is True
    stale = make_emg_observation(
        "rep-4",
        value=140.0,
        revision=1,
        event_time_ms=2000.0,
        available_at_ms=2500.0,
        observation_id="obs-rep-4-emg-r1",
        event_version="rep-4@1",
    )
    stale_result = ledger.update_reference({"rep_id": "rep-4", "observations": [stale]})
    assert stale_result.accepted is False
    assert stale_result.reason == "stale_revision"

    backwards = make_emg_observation(
        "rep-1",
        value=333.0,
        revision=3,
        event_time_ms=1000.0,
        available_at_ms=2150.0,
        observation_id="obs-rep-1-emg-r3",
        event_version="rep-1@3",
    )
    backward = ledger.update_reference({"rep_id": "rep-1", "observations": [backwards]})
    assert backward.accepted is False
    assert backward.reason == "revision_available_before_previous"

    epoch_before = ledger.epoch
    reset = ledger.reset_stream("gap_confirmed")
    assert reset.status == "stream_reset" and reset.changed is True
    assert ledger.epoch == epoch_before + 1
    assert ledger.watermark_ms is None
    assert ledger.snapshot()["n_observations"] == 4  # reference history retained

    new_segment = ledger.update_reference(
        {
            "rep_id": "rep-3",
            "observations": [
                make_emg_observation(
                    "rep-3",
                    value=130.0,
                    event_time_ms=100.0,
                    available_at_ms=300.0,  # new continuity may restart the watermark
                )
            ],
        }
    )
    assert new_segment.accepted is True
    assert ledger.watermark_ms == 300.0


def test_session_switch_clears_working_state_and_keeps_audit_logs():
    ledger = _ledger_with_four_emg()
    context = _emg_context()
    old_snapshot = ledger.get_reference(context, 5000.0)
    old_dict = old_snapshot.to_dict()
    old_before = ledger.snapshot()
    old_log_before = ledger.feedback_log()

    transition = ledger.start_session("sess-2")
    assert transition.status == "session_switched"
    assert ledger.session_id == "sess-2"
    assert ledger.epoch == 1
    assert ledger.watermark_ms is None
    after = ledger.snapshot()
    assert after["n_observations"] == 0
    assert after["snapshot_families"] == []
    assert after["epoch"] == old_before["epoch"] + 1
    assert after["n_feedback_entries"] == old_before["n_feedback_entries"]

    with pytest.raises(CoachingInputError) as exc_info:
        ledger.get_reference(context, 5000.0)
    assert exc_info.value.code == "session_mismatch"

    new_context = make_context(
        [], queries=[EMG_QUERY], session_id="sess-2", subject_id="subject-1"
    )
    snap = ledger.get_reference(new_context, 5000.0)
    assert snap.metric("emg_rms_concentric_uv").status == "unavailable"
    assert snap.metric("emg_rms_concentric_uv").reason == "no_observations_visible"
    assert snap.revision == 1

    old_rep = {"rep_id": "rep-old", "session_id": "sess-1", "observations": [make_emg_observation("rep-old")]}
    rejected = ledger.update_reference(old_rep)
    assert rejected.accepted is False and rejected.reason == "session_mismatch"

    new_rep = {
        "rep_id": "rep-new",
        "session_id": "sess-2",
        "observations": [
            make_emg_observation("rep-new", value=50.0, session_id="sess-2", event_time_ms=500.0, available_at_ms=600.0)
        ],
    }
    assert ledger.update_reference(new_rep).accepted is True
    assert old_snapshot.to_dict() == old_dict
    assert old_snapshot.value("emg_rms_concentric_uv") == 120.0
    assert ledger.feedback_log() == old_log_before


def test_suspected_merge_freezes_reference_update_and_decide():
    ledger = _ledger_with_four_emg()
    context = _emg_context()
    before = ledger.get_reference(context, 5000.0)
    before_dict = before.to_dict()

    rep = {
        "rep_id": "rep-9",
        "session_id": "sess-1",
        "suspected_merge": True,
        "observations": [
            make_emg_observation(
                "rep-9", value=999.0, event_time_ms=9000.0, available_at_ms=9100.0
            )
        ],
    }
    update = ledger.update_reference(rep)
    assert update.accepted is False
    assert update.status == "frozen"
    assert update.reason == "suspected_merge_frozen"
    assert ledger.snapshot()["n_observations"] == 4
    assert ledger.get_reference(context, 5000.0) is before
    assert before.to_dict() == before_dict

    decision = ledger.decide_feedback(
        {
            "rep_id": "rep-9",
            "session_id": "sess-1",
            "set_id": "set-1",
            "decision_time_ms": 9000.0,
            "conditions": make_conditions(),
            "suspected_merge": True,
        },
        [
            {
                "evidence_id": "ev-rom",
                "kind": "rom_assessment",
                "status": "available",
                "quality": 0.9,
                "available_at_ms": 8900.0,
                "payload": {"rom_class": "below_target"},
            }
        ],
        [],
    )
    assert decision.status == "frozen_suspected_merge"
    assert decision.reason == "suspected_merge_frozen"
    assert decision.feedback is None
    assert decision.selected is None
    assert ledger.feedback_log() == ()


def test_stateless_update_reference_validates_but_does_not_persist():
    rep = {"rep_id": "rep-1", "observations": [make_emg_observation("rep-1")]}
    first = update_reference(rep)
    second = update_reference(rep)
    assert first.accepted is True and second.accepted is True
    assert first.status == "accepted" and second.status == "accepted"
    bad = update_reference(
        {"rep_id": "rep-1", "suspected_merge": True, "observations": rep["observations"]}
    )
    assert bad.accepted is False and bad.reason == "suspected_merge_frozen"
