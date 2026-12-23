"""Acceptance-3 scenario checks: the four statistics are distinguishable."""

from __future__ import annotations

def _repetitions(records):
    return [r for r in records if r["record_type"] == "repetition"]


def _countable_reps(records):
    return {r["id"] for r in _repetitions(records) if r["status"] == "confirmed" and r["countable"]}


def _confirmed_bilateral_groups(records):
    return [
        r
        for r in records
        if r["record_type"] == "bilateral_group"
        and r["status"] == "confirmed"
        and r["counts_as_single_event"]
    ]


def _event_level_count(records):
    """A small view-only calculation for the acceptance fixture, not A09 logic."""

    reps = _countable_reps(records)
    groups = _confirmed_bilateral_groups(records)
    used = set()
    units = 0
    for group in groups:
        members = set(group["member_ids"])
        assert members <= reps
        assert not (members & used)
        used |= members
        units += 1
    units += len(reps - used)
    return units


def test_long_segment_split_counts_two_children_and_not_the_invalid_parent(valid_records, valid_by_id):
    parent = valid_by_id["rep-long-1"]
    children = [valid_by_id["rep-split-a"], valid_by_id["rep-split-b"]]
    assert parent["status"] == "superseded"
    assert parent["countable"] is False
    assert parent["replaced_by"] == [child["id"] for child in children]
    assert all(child["supersedes"] == [parent["id"]] for child in children)
    assert all(child["status"] == "confirmed" and child["countable"] for child in children)
    assert sum(valid_by_id[i]["countable"] for i in parent["replaced_by"]) == 2

    reps = _repetitions(valid_records)
    historical_parent = [r for r in reps if r["id"] == parent["id"]]
    assert len(historical_parent) == 1
    assert _countable_reps(valid_records) >= {"rep-split-a", "rep-split-b"}
    assert "rep-long-1" not in _countable_reps(valid_records)
    # Naive materialized-row count sees 3 rows; active count is 2.
    assert len([parent] + children) == 3
    assert sum(1 for r in [parent] + children if r["status"] == "confirmed" and r["countable"]) == 2


def test_bilateral_parent_has_two_members_but_is_one_event_unit(valid_records, valid_by_id):
    group = valid_by_id["bil-group-1"]
    left = valid_by_id["rep-bil-left"]
    right = valid_by_id["rep-bil-right"]
    assert group["member_ids"] == ["rep-bil-left", "rep-bil-right"]
    assert group["member_roles"] == {"rep-bil-left": "left", "rep-bil-right": "right"}
    assert group["counts_as_single_event"] is True
    # Side boundaries stay on the members and are not overwritten by the envelope.
    assert (left["start_ms"], left["end_ms"]) == (18000.0, 19500.0)
    assert (right["start_ms"], right["end_ms"]) == (18050.0, 19600.0)
    assert (group["start_ms"], group["end_ms"]) == (18000.0, 19600.0)
    assert len(group["member_ids"]) == 2
    assert sum(valid_by_id[member]["countable"] for member in group["member_ids"]) == 2
    # Aggregate count is one (not the sum of two member rows).
    assert group["counts_as_single_event"] is True
    assert len(_countable_reps(valid_records)) == 6
    assert _event_level_count(valid_records) == 5


def test_visual_occlusion_contributes_no_visual_candidate_or_count(valid_records, valid_by_id):
    evidence = valid_by_id["ev-visual-occluded-1"]
    assert evidence["kind"] == "visual_candidate"
    assert evidence["status"] == "unavailable"
    assert evidence["reason"] == "visual_occluded"
    assert evidence["quality"] == 0.0
    # No candidate cites the unavailable evidence, so occlusion is not silently
    # converted to a confident no-rep event.
    assert not [
        record
        for record in valid_records
        if record.get("record_type") == "candidate"
        and "ev-visual-occluded-1" in record.get("evidence_ids", [])
    ]
    # It is an explicit missing evidence value, not a zero-valued metric.
    assert evidence["status"] != "available"
    assert evidence["payload"]["visible_frames"] == 0


def test_independent_measurement_has_no_repetition_and_does_not_change_rep_count(valid_records, valid_by_id):
    measurement = valid_by_id["meas-weight-1"]
    metric = valid_by_id["metric-weight-1"]
    assert measurement["measurement_type"] == "body_weight"
    assert measurement["value"] == 72.5
    assert "rep_id" not in measurement
    assert metric["scope"] == {"measurement_id": "meas-weight-1"}
    assert "rep_id" not in metric["scope"]
    assert metric["value"] == 72.5 and metric["status"] == "available"
    assert metric["metric_key"] == "body_mass"

    # A support-window placeholder also has no rep_id; the ref is reserved only.
    support = valid_by_id["metric-support-load-placeholder-1"]
    assert "rep_id" not in support["scope"]
    assert support["scope"]["support_window_id"] == "support-window-placeholder-1"
    assert support["status"] == "unavailable" and support["value"] is None
    assert support["reason"] == "scale_algorithm_not_in_a01_batch"


def test_the_four_statistics_are_all_different(valid_records):
    reps = _repetitions(valid_records)
    countable = _countable_reps(valid_records)
    event_units = _event_level_count(valid_records)
    # Four distinct views: all rows, active countable reps, bilateral-unit
    # events, and independent measurements.
    measurements = [r for r in valid_records if r["record_type"] == "measurement"]
    evidence = [r for r in valid_records if r["record_type"] == "evidence"]
    assert len(reps) == 7
    assert len(countable) == 6
    assert event_units == 5
    assert len(measurements) == 2
    assert len(evidence) == 6
    assert event_units < len(countable) < len(reps)
    # A bilateral group cannot double count: subtract its two members and add
    # exactly one unit.
    assert event_units == len(countable) - 2 + 1


def test_four_scenarios_are_marked_by_distinct_evidence_shapes(valid_records):
    # This records the artificial fixture-level distinctions without inventing
    # a service API that A01 does not own.
    by_id = {r["id"]: r for r in valid_records}
    assert by_id["rep-long-1"]["replaced_by"] == ["rep-split-a", "rep-split-b"]
    assert by_id["rep-split-a"]["supersedes"] == ["rep-long-1"]
    assert by_id["bil-group-1"]["counts_as_single_event"] is True
    assert by_id["ev-visual-occluded-1"]["reason"] == "visual_occluded"
    assert "rep_id" not in by_id["metric-weight-1"]["scope"]


def test_amplitude_classification_is_separate_from_counting_state(valid_by_id):
    rep = valid_by_id["rep-1"]
    rom = valid_by_id["ev-rom-short-1"]
    # "below_target" is an amplitude classification, not a count transition.
    assert rom["kind"] == "rom_assessment"
    assert rom["payload"]["rom_class"] == "below_target"
    assert rom["payload"]["classification_scope"] == "amplitude_only"
    assert rep["status"] == "confirmed" and rep["countable"] is True
    assert "rom_class" not in rep
