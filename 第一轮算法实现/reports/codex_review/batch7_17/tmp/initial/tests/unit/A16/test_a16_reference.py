"""A16 get_reference: first-three median, as-of visibility, gates, immutability."""

from __future__ import annotations

import copy
from dataclasses import FrozenInstanceError

import pytest

from a16_helpers import (
    EMG_QUERY,
    ROM_QUERY,
    VELOCITY_QUERY,
    make_conditions,
    make_context,
    make_emg_observation,
    make_observation,
)
from smartmuscle.coaching import ALGORITHM_VERSION, CoachingInputError, get_reference
from smartmuscle.core import validate_record


def _three_rom(rep_ids=("rep-1", "rep-2", "rep-3"), values=(95.0, 100.0, 105.0), **kwargs):
    return [
        make_observation(rep_id, value=value, **kwargs)
        for rep_id, value in zip(rep_ids, values)
    ]


def test_first_three_valid_same_phase_median_ignores_fourth() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0)) + [
        make_observation("rep-4", value=120.0)
    ]
    snap = get_reference(make_context(observations), 5000.0)
    metric = snap.metric("elbow_rom_deg")
    assert metric.status == "available"
    assert metric.value == 100.0
    assert metric.n_valid == 4
    assert metric.n_required == 3
    assert metric.aggregation == "median"
    assert [item["value"] for item in metric.contributions] == [95.0, 100.0, 105.0]
    assert [item["rep_id"] for item in metric.contributions] == ["rep-1", "rep-2", "rep-3"]
    assert metric.quality == 0.9
    assert metric.measurement_definition == "elbow_rom.v1"
    assert ALGORITHM_VERSION in metric.version
    assert validate_record(snap.to_record()).valid


def test_median_uses_event_time_order_not_input_order() -> None:
    observations = [
        make_observation("rep-3", value=105.0, event_time_ms=3000.0),
        make_observation("rep-1", value=95.0, event_time_ms=1000.0),
        make_observation("rep-2", value=100.0, event_time_ms=2000.0),
    ]
    snap = get_reference(make_context(observations), 9000.0)
    assert [c["rep_id"] for c in snap.metric("elbow_rom_deg").contributions] == [
        "rep-1",
        "rep-2",
        "rep-3",
    ]
    assert snap.value("elbow_rom_deg") == 100.0


def test_phases_are_independent_and_phase_filter_is_applied() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0))
    for index, value in enumerate((70.0, 80.0, 90.0), start=1):
        observations.append(
            make_observation(f"rep-{index}", value=value, phase="eccentric", revision=3)
        )
    snap = get_reference(make_context(observations, queries=[ROM_QUERY]), 9000.0)
    assert snap.value("elbow_rom_deg") == 100.0
    eccentric = make_context(
        observations,
        queries=[
            {
                "metric_key": "elbow_rom_deg",
                "phase": "eccentric",
                "unit": "deg",
                "measurement_definition": "elbow_rom.v1",
                "domain": "kinematics",
            }
        ],
    )
    assert get_reference(eccentric, 9000.0).value("elbow_rom_deg") == 80.0


def test_as_of_is_inclusive_visibility_boundary() -> None:
    observations = [
        make_observation("rep-1", value=95.0, event_time_ms=1000.0, available_at_ms=1100.0),
        make_observation("rep-2", value=100.0, event_time_ms=2000.0, available_at_ms=2100.0),
        make_observation("rep-3", value=105.0, event_time_ms=3000.0, available_at_ms=3100.0),
    ]
    context = make_context(observations)
    before = get_reference(context, 3099.0)
    assert before.statuses["elbow_rom_deg"] == "pending"
    assert before.metric("elbow_rom_deg").n_valid == 2
    assert before.value("elbow_rom_deg") is None
    at = get_reference(context, 3100.0)
    assert at.statuses["elbow_rom_deg"] == "available"
    assert at.value("elbow_rom_deg") == 100.0
    assert before.metric("elbow_rom_deg").reason == "insufficient_valid_repetitions"
    assert validate_record(before.to_record()).valid and validate_record(at.to_record()).valid


def test_exclude_current_rep_guard_keeps_reference_to_history_only() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0))
    context = make_context(observations, exclude_rep_ids=["rep-3"])
    snap = get_reference(context, 5000.0)
    assert snap.metric("elbow_rom_deg").status == "pending"
    assert snap.metric("elbow_rom_deg").n_valid == 2
    assert all(c["rep_id"] != "rep-3" for c in snap.metric("elbow_rom_deg").contributions)
    guard = make_context(observations, current_rep_id="rep-2")
    assert get_reference(guard, 5000.0).metric("elbow_rom_deg").n_valid == 2


def test_quality_validity_status_and_producer_exclusions_gate_contributions() -> None:
    base = _three_rom(values=(95.0, 100.0, 105.0))
    variants = [
        ({"quality": 0.4}, "quality_below_threshold"),
        ({"quality": None}, "quality_missing"),
        ({"valid": False}, "not_valid"),
        ({"status": "unavailable", "reason": "window_too_short"}, "status_unavailable"),
        ({"status": "pending", "reason": "awaiting_t3"}, "status_pending"),
        ({"exclude_reason": "stage_too_short"}, "stage_too_short"),
        ({"subject_id": "other-subject"}, "subject_mismatch"),
    ]
    for changes, expected in variants:
        observations = copy.deepcopy(base)
        observations[1].update(changes)
        snap = get_reference(make_context(observations), 5000.0)
        metric = snap.metric("elbow_rom_deg")
        assert metric.status == "pending", (changes, metric)
        assert metric.n_valid == 2
        reasons = [item["reason"] for item in metric.excluded]
        assert expected in reasons, (changes, reasons)


def test_unit_and_measurement_definition_must_match_the_query() -> None:
    observations = _three_rom()
    observations[1]["unit"] = "1"
    observations[2]["measurement_definition"] = "other_definition.v2"
    snap = get_reference(make_context(observations), 5000.0)
    reasons = [item["reason"] for item in snap.metric("elbow_rom_deg").excluded]
    assert "unit_mismatch" in reasons
    assert "definition_mismatch" in reasons
    assert snap.metric("elbow_rom_deg").status == "pending"


def test_set_scope_and_all_history_scope() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0), set_id="set-1") + [
        make_observation("rep-4", value=120.0, set_id="set-2")
    ]
    set_scoped = get_reference(make_context(observations), 5000.0)
    assert set_scoped.value("elbow_rom_deg") == 100.0
    assert set_scoped.metric("elbow_rom_deg").n_valid == 3
    all_history = get_reference(
        make_context(observations, set_id=None, scope="all_history"), 5000.0
    )
    assert all_history.metric("elbow_rom_deg").n_valid == 4


def test_only_set_observations_never_enter_set_reference() -> None:
    observations = _three_rom(set_id="set-2")
    snap = get_reference(make_context(observations, set_id="set-1"), 5000.0)
    metric = snap.metric("elbow_rom_deg")
    assert metric.status == "unavailable"
    assert metric.n_valid == 0
    assert "set_mismatch" in [item["reason"] for item in metric.excluded]


def test_emg_contamination_excludes_emg_but_qualified_velocity_stays_usable() -> None:
    observations: list[dict] = []
    emg_values = (100.0, 150.0, 140.0, 160.0)
    for index, value in enumerate(emg_values, start=1):
        observations.append(
            make_emg_observation(
                f"rep-{index}",
                value=value,
                emg_clean=index != 2,
                metric_key="emg_rms_concentric_uv",
                unit="uV",
                measurement_definition="emg_rms_phase.v1",
                domain="emg",
            )
        )
    for index, velocity in enumerate((0.5, 0.45, 0.4, 0.42), start=1):
        observations.append(
            make_observation(
                f"rep-{index}",
                metric_key="concentric_mean_velocity_mps",
                phase="concentric",
                value=velocity,
                unit="m/s",
                measurement_definition="encoder_mean_velocity.v1",
                domain="tempo",
            )
        )
    snap = get_reference(
        make_context(observations, queries=[EMG_QUERY, VELOCITY_QUERY]), 9000.0
    )
    emg = snap.metric("emg_rms_concentric_uv")
    assert emg.status == "available"
    assert emg.n_valid == 3
    assert emg.value == 140.0  # 100, 140, 160
    assert all(c["rep_id"] != "rep-2" for c in emg.contributions)
    assert "emg_contaminated" in [item["reason"] for item in emg.excluded]
    velocity = snap.metric("concentric_mean_velocity_mps")
    assert velocity.status == "available"
    assert velocity.n_valid == 4
    assert velocity.value == 0.45  # sorted 0.42, 0.45, 0.50 -> median 0.45
    assert {c["rep_id"] for c in velocity.contributions} == {"rep-1", "rep-2", "rep-3"}
    assert validate_record(snap.to_record()).valid


def test_emg_cleanliness_unknown_is_not_silently_treated_as_clean() -> None:
    observations = [
        make_emg_observation("rep-1", value=100.0, emg_clean=True),
        make_emg_observation("rep-2", value=120.0, emg_clean=None),
        make_emg_observation("rep-3", value=140.0, emg_clean=True),
    ]
    snap = get_reference(make_context(observations, queries=[EMG_QUERY]), 5000.0)
    metric = snap.metric("emg_rms_concentric_uv")
    assert metric.status == "pending"
    assert "emg_cleanliness_unknown" in [item["reason"] for item in metric.excluded]


def test_insufficient_valid_reference_is_pending_with_null_value() -> None:
    observations = _three_rom(rep_ids=("rep-1", "rep-2"), values=(95.0, 100.0))
    snap = get_reference(make_context(observations), 5000.0)
    metric = snap.metric("elbow_rom_deg")
    assert metric.status == "pending"
    assert metric.value is None
    assert metric.quality == 0.0
    assert metric.reason == "insufficient_valid_repetitions"
    assert metric.n_valid == 2
    assert metric.contributions == ()
    assert snap.record["entries"][0]["status"] == "pending"
    assert snap.record["entries"][0]["value"] is None
    assert snap.record["entries"][0]["reason"] == "insufficient_valid_repetitions"
    assert validate_record(snap.to_record()).valid


def test_no_observations_is_unavailable_not_zero() -> None:
    snap = get_reference(make_context([]), 5000.0)
    metric = snap.metric("elbow_rom_deg")
    assert metric.status == "unavailable"
    assert metric.value is None and metric.reason == "no_observations_visible"
    assert snap.record["entries"][0]["value"] is None
    assert snap.record["entries"][0]["reason"] == "no_observations_visible"
    assert snap.comparability["status"] == "no_reference_history"
    assert snap.comparability["comparable"] is False
    assert validate_record(snap.to_record()).valid


def test_missing_condition_key_pauses_and_exposes_history_side_by_side() -> None:
    observations = _three_rom()
    conditions = make_conditions()
    conditions.pop("load_kg")
    snap = get_reference(make_context(observations, conditions=conditions), 5000.0)
    assert snap.comparability["comparable"] is False
    assert snap.comparability["status"] == "condition_missing"
    assert "load_kg" in snap.comparability["missing_keys"]
    assert snap.value("elbow_rom_deg") is None
    assert snap.metric("elbow_rom_deg").reason == "condition_key_missing"
    assert snap.statuses["elbow_rom_deg"] == "unavailable"
    # history is still visible side by side, but no trend inference is allowed
    assert len(snap.visible_history) == 3
    assert {row["status"] for row in snap.visible_history} == {"available"}
    assert snap.comparability["visible_history_count"] == 3
    assert validate_record(snap.to_record()).valid


def test_condition_mismatch_pauses_trend_inference() -> None:
    observations = _three_rom()
    snap = get_reference(
        make_context(observations, conditions=make_conditions(load_kg=12.0)), 5000.0
    )
    assert snap.comparability["comparable"] is False
    assert snap.comparability["status"] == "condition_mismatch"
    assert tuple(snap.comparability["mismatched_keys"]) == ("load_kg",)
    assert snap.value("elbow_rom_deg") is None
    assert snap.metric("elbow_rom_deg").reason == "condition_mismatch"


def test_cross_day_requires_the_seven_checks_and_marks_cross_day() -> None:
    observations = _three_rom(day_id="2026-12-20")
    snap = get_reference(make_context(observations, day_id="2026-12-21"), 5000.0)
    assert snap.comparability["comparable"] is True
    assert snap.comparability["cross_day"] is True
    assert snap.comparability["current_day_id"] == "2026-12-21"
    assert tuple(snap.comparability["reference_day_ids"]) == ("2026-12-20",)
    assert snap.value("elbow_rom_deg") == 100.0
    same_day = get_reference(make_context(observations, day_id="2026-12-20"), 5000.0)
    assert same_day.comparability["cross_day"] is False


def test_condition_mismatch_observations_are_excluded_from_a_matching_reference() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0))
    observations.append(make_observation("rep-4", value=500.0, conditions=make_conditions(load_kg=99.0)))
    snap = get_reference(make_context(observations), 5000.0)
    assert snap.value("elbow_rom_deg") == 100.0
    assert snap.comparability["comparable"] is True
    assert "condition_mismatch" in [item["reason"] for item in snap.metric("elbow_rom_deg").excluded]


def test_tempo_profile_requires_extra_conditions_and_emg_remains_independent() -> None:
    observations = _three_rom()
    for index, value in enumerate((0.5, 0.45, 0.4), start=1):
        observations.append(
            make_observation(
                f"rep-{index}",
                metric_key="concentric_mean_velocity_mps",
                value=value,
                unit="m/s",
                measurement_definition="encoder_mean_velocity.v1",
                domain="tempo",
                revision=2,
            )
        )
    tempo_context = make_context(
        observations,
        queries=[VELOCITY_QUERY],
        condition_profile="tempo",
    )
    tempo_snap = get_reference(tempo_context, 5000.0)
    assert tempo_snap.comparability["status"] == "condition_missing"
    assert "target_tempo" in tempo_snap.comparability["missing_keys"]
    assert tempo_snap.value("concentric_mean_velocity_mps") is None
    emg_context = make_context(observations, queries=[ROM_QUERY])
    emg_snap = get_reference(emg_context, 5000.0)
    assert emg_snap.value("elbow_rom_deg") == 100.0


def test_support_profile_missing_data_does_not_affect_emg_or_rom_reference() -> None:
    observations = _three_rom()
    support_context = make_context(
        observations,
        queries=[ROM_QUERY],
        condition_profile="support",
        conditions={},
    )
    support_snap = get_reference(support_context, 5000.0)
    assert support_snap.comparability["status"] == "condition_missing"
    assert "platform_calibration" in support_snap.comparability["missing_keys"]
    assert support_snap.metric("elbow_rom_deg").status == "unavailable"
    rom_snap = get_reference(make_context(observations), 5000.0)
    assert rom_snap.metric("elbow_rom_deg").status == "available"


def test_latest_visible_revision_wins_and_supersedes_listed() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0))
    observations.append(
        make_observation(
            "rep-2",
            value=130.0,
            revision=2,
            event_time_ms=2000.0,
            available_at_ms=6000.0,
            observation_id="obs-rep-2-r2",
            event_version="rep-2@2",
        )
    )
    context = make_context(observations)
    before = get_reference(context, 5000.0)
    assert before.value("elbow_rom_deg") == 100.0
    after = get_reference(context, 9000.0)
    metric = after.metric("elbow_rom_deg")
    assert metric.value == 105.0  # 95, 105, 130 -> median 105
    assert {c["rep_id"]: c["value"] for c in metric.contributions}["rep-2"] == 130.0
    assert any(item["event_version"] == "rep-2@1" for item in metric.superseded)
    assert all(c["event_version"] != "rep-2@1" for c in metric.contributions)


def test_revision_invalidates_previous_value_after_its_available_time_only() -> None:
    observations = _three_rom(values=(95.0, 100.0, 105.0))
    observations.append(
        make_observation(
            "rep-2",
            value=None,
            status="unavailable",
            valid=False,
            reason="artifact_suspected",
            revision=2,
            event_time_ms=2000.0,
            available_at_ms=6000.0,
            observation_id="obs-rep-2-r2",
            event_version="rep-2@2",
        )
    )
    context = make_context(observations)
    before = get_reference(context, 5000.0)
    assert before.value("elbow_rom_deg") == 100.0
    after = get_reference(context, 9000.0)
    assert after.metric("elbow_rom_deg").status == "pending"
    assert after.metric("elbow_rom_deg").n_valid == 2
    assert after.metric("elbow_rom_deg").reason == "insufficient_valid_repetitions"
    assert "not_valid" in [item["reason"] for item in after.metric("elbow_rom_deg").excluded]


def test_conflicting_same_revision_is_excluded_not_arbitrarily_chosen() -> None:
    observations = _three_rom()
    observations.append(
        make_observation(
            "rep-2",
            value=333.0,
            revision=1,
            observation_id="obs-rep-2-r1-conflict",
            event_version="rep-2@1",
        )
    )
    snap = get_reference(make_context(observations), 5000.0)
    metric = snap.metric("elbow_rom_deg")
    assert metric.status == "pending"
    reasons = [item["reason"] for item in metric.excluded]
    assert "revision_conflict" in reasons


def test_snapshot_is_deeply_read_only_and_input_mutation_does_not_leak() -> None:
    observations = _three_rom()
    context = make_context(observations)
    snap = get_reference(context, 5000.0)
    before = snap.to_dict()

    with pytest.raises(TypeError):
        snap.conditions["side"] = "left"
    with pytest.raises(TypeError):
        snap.metrics["elbow_rom_deg"].contributions[0]["value"] = 0.0
    with pytest.raises(FrozenInstanceError):
        snap.metrics["elbow_rom_deg"].value = 0.0
    with pytest.raises(TypeError):
        snap["values"]["elbow_rom_deg"] = 0.0
    with pytest.raises(TypeError):
        snap.record["as_of_ms"] = 1.0
    with pytest.raises(FrozenInstanceError):
        snap.revision = 99

    observations[0]["value"] = 999.0
    context["conditions"]["load_kg"] = 999.0
    assert snap.to_dict() == before
    assert snap.value("elbow_rom_deg") == 100.0


def test_a00_context_view_exposes_values_revision_and_contributing_versions() -> None:
    snap = get_reference(make_context(_three_rom()), 5000.0)
    view = snap.to_a00_context()
    assert view["reference_snapshot_id"] == snap.snapshot_id
    assert view["reference_revision"] == snap.revision == 1
    assert view["as_of_ms"] == 5000.0
    assert view["values"]["elbow_rom_deg"] == 100.0
    assert view["statuses"]["elbow_rom_deg"] == "available"
    assert view["measurement_definitions"]["elbow_rom_deg"] == "elbow_rom.v1"
    assert view["contributing_event_versions"]["elbow_rom_deg"] == [
        "rep-1@1",
        "rep-2@1",
        "rep-3@1",
    ]
    assert view["comparability"]["comparable"] is True
    assert snap["as_of_ms"] == 5000.0
    assert validate_record(view["record"]).valid


def test_stateless_get_reference_is_deterministic_and_revision_one() -> None:
    context = make_context(_three_rom())
    first = get_reference(context, 5000.0)
    second = get_reference(context, 5000.0)
    assert first.snapshot_id == second.snapshot_id
    assert first.revision == second.revision == 1
    assert first.to_dict() == second.to_dict()
    other_as_of = get_reference(context, 6000.0)
    assert other_as_of.snapshot_id != first.snapshot_id
    assert other_as_of.revision == 1


def test_two_queries_share_one_snapshot_with_per_metric_entries() -> None:
    observations = _three_rom()
    for index, value in enumerate((0.5, 0.45, 0.4), start=1):
        observations.append(
            make_observation(
                f"rep-{index}",
                metric_key="concentric_mean_velocity_mps",
                value=value,
                unit="m/s",
                measurement_definition="encoder_mean_velocity.v1",
                domain="tempo",
                revision=2,
            )
        )
    snap = get_reference(make_context(observations, queries=[ROM_QUERY, VELOCITY_QUERY]), 5000.0)
    assert set(snap.metrics) == {"elbow_rom_deg", "concentric_mean_velocity_mps"}
    assert len(snap.record["entries"]) == 2
    assert snap.value("concentric_mean_velocity_mps") == 0.45
    assert validate_record(snap.to_record()).valid


def test_malformed_inputs_raise_clear_value_errors() -> None:
    with pytest.raises(ValueError):
        get_reference(make_context(_three_rom()), -1.0)
    with pytest.raises(CoachingInputError):
        get_reference({"subject_id": "subject-1", "conditions": make_conditions()}, 5000.0)
    bad = _three_rom()
    bad[0]["available_at_ms"] = 1.0
    bad[0]["event_time_ms"] = 2000.0
    with pytest.raises(CoachingInputError):
        get_reference(make_context(bad), 5000.0)
    duplicated = make_context(
        _three_rom(), queries=[ROM_QUERY, ROM_QUERY]
    )
    with pytest.raises(CoachingInputError):
        get_reference(duplicated, 5000.0)
    with pytest.raises(ValueError):
        get_reference(
            make_context(_three_rom(), condition_profile="no_such_profile"), 5000.0
        )
