"""A14 -> A16 hand-off: return this calculation, never update the snapshot."""

from __future__ import annotations

import pytest

from a14_helpers import (
    TEMPO_CONDITIONS,
    VELOCITY_QUERY,
    tempo_snapshot,
    velocity_observation,
    velocity_trajectory,
)
from smartmuscle.coaching import CoachingLedger
from smartmuscle.performance import (
    build_reference_observation,
    estimate_velocity_loss,
)
from smartmuscle.performance.errors import PerformanceInputError


def test_build_reference_observation_from_available_result():
    result = estimate_velocity_loss(velocity_trajectory(0.4), tempo_snapshot())
    obs = build_reference_observation(
        result,
        available_at_ms=3500.0,
        conditions=TEMPO_CONDITIONS,
        day_id="2026-12-21",
        subject_id="subject-1",
    )
    assert obs is not None
    assert obs["rep_id"] == "rep-current"
    assert obs["phase"] == "concentric"
    assert obs["metric_key"] == "concentric_mean_velocity_mps"
    assert obs["domain"] == "tempo"
    assert obs["value"] == pytest.approx(0.4)
    assert obs["unit"] == "m/s"
    assert obs["status"] == "available"
    assert obs["valid"] is True
    assert obs["event_time_ms"] == pytest.approx(2000.0)
    assert obs["available_at_ms"] == pytest.approx(3500.0)
    assert obs["measurement_definition"] == "encoder_mean_velocity.v1"
    assert obs["conditions"] == TEMPO_CONDITIONS
    assert obs["event_version"] == "rep-current@1"
    assert obs["revision"] == 1


def test_build_reference_observation_returns_none_when_velocity_unavailable():
    result = estimate_velocity_loss(velocity_trajectory(0.4), None)
    assert result.status != "available"
    assert build_reference_observation(result, available_at_ms=3500.0) is None


def test_build_reference_observation_rejects_availability_before_event():
    result = estimate_velocity_loss(velocity_trajectory(0.4), tempo_snapshot())
    with pytest.raises(PerformanceInputError) as exc:
        build_reference_observation(result, available_at_ms=100.0)
    assert exc.value.code == "available_before_event"


def test_a14_result_can_be_handed_to_a16_update_which_alone_changes_reference():
    """A14 only reads; a separate A16 ledger update is explicitly performed here."""

    ledger = CoachingLedger("sess-1")
    for number, value in enumerate((0.4, 0.5, 0.6), start=1):
        obs = velocity_observation(f"rep-{number}", number, value)
        update = ledger.update_reference(
            {"rep_id": f"rep-{number}", "session_id": "sess-1", "revision": 1, "observations": [obs]}
        )
        assert update.accepted is True

    context = {
        "subject_id": "subject-1",
        "conditions": dict(TEMPO_CONDITIONS),
        "day_id": "2026-12-21",
        "set_id": "set-1",
        "condition_profile": "tempo",
        "metric_queries": [dict(VELOCITY_QUERY)],
        "observations": [],
    }
    snapshot = ledger.get_reference(context, 10000.0)
    assert snapshot.revision == 1
    assert snapshot.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)

    result = estimate_velocity_loss(velocity_trajectory(0.4), snapshot)
    assert result.velocity_loss_pct == pytest.approx(20.0, abs=1e-9)
    assert result.reference.snapshot_id == snapshot.snapshot_id
    assert result.reference.revision == 1
    # reading/computing updated nothing: the same as-of snapshot is still rev 1
    same = ledger.get_reference(context, 10000.0)
    assert same.revision == 1 and same.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)

    observation = build_reference_observation(
        result,
        available_at_ms=3500.0,
        conditions=TEMPO_CONDITIONS,
        day_id="2026-12-21",
        subject_id="subject-1",
    )
    assert observation is not None
    update = ledger.update_reference(
        {"rep_id": "rep-current", "session_id": "sess-1", "revision": 1, "observations": [observation]}
    )
    assert update.accepted is True
    assert update.status == "accepted"
    assert "a14-rep-current-concentric_mean_velocity_mps-r1" in update.accepted_observations

    # the old snapshot object keeps its frozen revision/value; a new query is rev 2
    assert snapshot.revision == 1
    assert snapshot.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)
    after = ledger.get_reference(context, 10000.0)
    assert after.revision == 2
    assert after.metric("concentric_mean_velocity_mps").n_valid == 4
