"""A12 algorithm 08: pure-kinematic stage-wise linear progress template."""

from __future__ import annotations

import copy

import pytest

from smartmuscle.alignment import AlignmentInputError, fit_progress
from smartmuscle.alignment.types import PROGRESS_INTERPRETATION
from a12_helpers import same_shape_three, two_phase_rep


def test_template_anchors_endpoints_and_median_progress():
    mapping = fit_progress(same_shape_three())
    assert mapping.status == "available"
    assert mapping.reason is None
    assert mapping.template_established is True
    template = mapping.template
    assert template.anchor_names == ("start", "concentric_peak", "concentric_to_eccentric", "end")
    assert template.anchor_progress_pct == pytest.approx((0.0, 12.5, 50.0, 100.0))
    assert template.phase_types == ("concentric", "eccentric")
    assert template.source_rep_ids == ("rep-2s", "rep-4s", "rep-3s")
    assert template.anchor_dispersion_pct == pytest.approx((0.0, 0.0, 0.0, 0.0))
    assert mapping.rep_ids() == ("rep-2s", "rep-4s", "rep-3s")
    assert all(item.role == "template" for item in mapping.reps.values())


def test_check2_two_second_and_four_second_same_shape_peaks_map_to_same_progress():
    mapping = fit_progress(same_shape_three())
    p_2s = mapping.to_progress("rep-2s", 250.0)
    p_4s = mapping.to_progress("rep-4s", 500.0)
    assert p_2s == pytest.approx(12.5)
    assert p_4s == pytest.approx(12.5)
    assert p_2s == p_4s
    # Another corresponding (non-anchor) point on the same shape: 30% and 60%.
    assert mapping.to_progress("rep-2s", 600.0) == pytest.approx(
        mapping.to_progress("rep-4s", 1200.0)
    )
    # Eccentric phase is also aligned by the same relative progress.
    assert mapping.to_progress("rep-2s", 1500.0) == pytest.approx(
        mapping.to_progress("rep-4s", 3000.0)
    )


def test_mapping_is_strictly_increasing_and_inverse_roundtrips():
    mapping = fit_progress(same_shape_three())
    for rep_id in mapping.rep_ids():
        rep = mapping.reps[rep_id]
        assert rep.strictly_increasing is True
        ts = [rep.domain_start_ms + (rep.domain_end_ms - rep.domain_start_ms) * i / 200 for i in range(201)]
        ps = [rep.to_progress(t) for t in ts]
        assert all(p is not None for p in ps)
        assert all(ps[i] < ps[i + 1] for i in range(len(ps) - 1))
        for t, p in zip(ts, ps):
            back = rep.to_time(p)
            assert back == pytest.approx(t, abs=1e-9)
    for p in (0.0, 3.0, 12.5, 33.3, 50.0, 77.7, 100.0):
        t = mapping.to_time("rep-2s", p)
        assert t is not None
        assert mapping.to_progress("rep-2s", t) == pytest.approx(p, abs=1e-9)


def test_out_of_range_is_none_and_reported_no_extrapolation_by_default():
    mapping = fit_progress(same_shape_three())
    assert mapping.to_progress("rep-2s", -1.0) is None
    assert mapping.to_progress("rep-2s", 2000.1) is None
    q_before = mapping.query_time("rep-2s", -1.0)
    assert q_before["status"] == "out_of_range"
    assert q_before["reason"] == "before_domain_start"
    q_after = mapping.query_time("rep-2s", 2000.1)
    assert q_after["reason"] == "after_domain_end"
    assert mapping.to_time("rep-2s", 101.0) is None
    assert mapping.query_progress("rep-2s", -1.0)["reason"] == "progress_below_domain"
    assert mapping.query_progress("rep-2s", 101.0)["reason"] == "progress_above_domain"
    assert mapping.to_progress("unknown-rep", 100.0) is None
    # Extrapolation is opt-in and, when enabled, is the linear extension.
    assert mapping.to_progress("rep-2s", -100.0, allow_extrapolation=True) == pytest.approx(-5.0)
    assert mapping.to_progress("rep-2s", 2100.0, allow_extrapolation=True) == pytest.approx(105.0)
    assert "allow_extrapolation" in mapping.reps["rep-2s"].extrapolation_policy


def test_only_two_valid_reps_cannot_establish_three_rep_template():
    mapping = fit_progress(same_shape_three()[:2])
    assert mapping.status == "unavailable"
    assert mapping.reason == "insufficient_qualified_reps"
    assert mapping.template is None
    assert mapping.template_established is False
    assert mapping.mapping_digest is None
    assert mapping.reps == {}
    assert mapping.diagnostics["provided_rep_count"] == 2
    assert mapping.diagnostics["eligible_rep_count"] == 2
    assert mapping.diagnostics["template_rep_count_required"] == 3


def test_contaminated_window_is_diagnosed_and_skipped_when_three_others_remain():
    reps = same_shape_three() + [two_phase_rep("rep-5s", 2500.0, 2500.0, start_ms=50000.0)]
    reps[1]["qualified"] = False
    reps[1]["exclusion_reason"] = "contaminated_window"
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    assert mapping.template.source_rep_ids == ("rep-2s", "rep-3s", "rep-5s")
    assert {"rep_id": "rep-4s", "reasons": ["contaminated_window"]} in mapping.diagnostics["excluded"]


def test_quality_status_contaminated_also_excludes_a_qualified_rep():
    reps = same_shape_three()
    reps[0]["quality_status"] = "contaminated"
    mapping = fit_progress(reps)
    assert mapping.status == "unavailable"
    assert "contaminated_window" in mapping.diagnostics["excluded"][0]["reasons"]


def test_missing_sync_is_diagnosed_not_silently_accepted():
    reps = same_shape_three()
    reps[0]["sync_ok"] = False
    mapping = fit_progress(reps)
    assert mapping.status == "unavailable"
    assert mapping.diagnostics["eligible_rep_count"] == 2
    assert "sync_missing" in mapping.diagnostics["excluded"][0]["reasons"]

    reps = same_shape_three()
    del reps[0]["sync_ok"]
    mapping = fit_progress(reps)
    assert mapping.status == "unavailable"
    assert "sync_not_confirmed" in mapping.diagnostics["excluded"][0]["reasons"]


def test_monotonicity_violation_is_diagnosed_with_first_bad_anchor():
    reps = same_shape_three()
    reps[0]["kinematic_anchors"][0]["time_ms"] = 1200.0  # after the turn boundary
    mapping = fit_progress(reps)
    assert mapping.status == "unavailable"
    assert mapping.reason == "non_monotonic_anchors"
    detail = mapping.diagnostics["non_monotonic_anchors"]
    assert detail["rep_id"] == "rep-4s"
    assert detail["time_before_ms"] > detail["time_after_ms"]


def test_zero_duration_phase_is_merged_and_recorded():
    reps = same_shape_three()
    for rep in reps:
        con = rep["phases"][0]["end_ms"]
        rep["phases"].insert(1, {"phase_type": "top_hold", "start_ms": con, "end_ms": con})
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    assert mapping.template.phase_types == ("concentric", "eccentric")
    assert "top_hold" in mapping.template.removed_zero_duration_phases
    assert "top_hold" not in mapping.template.anchor_names


def test_zero_duration_anchor_conflict_is_rejected():
    reps = same_shape_three()
    reps[0]["kinematic_anchors"] += [
        {"name": "k1", "phase_type": "concentric", "time_ms": 250.0},
        {"name": "k2", "phase_type": "concentric", "time_ms": 250.0},
    ]
    reps[1]["kinematic_anchors"] += [
        {"name": "k1", "phase_type": "concentric", "time_ms": 500.0},
        {"name": "k2", "phase_type": "concentric", "time_ms": 600.0},
    ]
    reps[2]["kinematic_anchors"] += [
        {"name": "k1", "phase_type": "concentric", "time_ms": 375.0},
        {"name": "k2", "phase_type": "concentric", "time_ms": 450.0},
    ]
    mapping = fit_progress(reps)
    assert mapping.status == "unavailable"
    assert mapping.reason == "zero_duration_anchor_conflict"


def test_non_common_phase_interleaved_is_rejected_with_reason():
    reps = same_shape_three()
    con = reps[0]["phases"][0]["end_ms"]
    ecc_end = reps[0]["phases"][1]["end_ms"]
    reps[0]["phases"] = [
        {"phase_type": "concentric", "start_ms": 0.0, "end_ms": con},
        {"phase_type": "top_hold", "start_ms": con, "end_ms": con + 100.0},
        {
            "phase_type": "eccentric",
            "start_ms": con + 100.0,
            "end_ms": con + 100.0 + (ecc_end - con),
        },
    ]
    mapping = fit_progress(reps)
    assert mapping.status == "unavailable"
    assert mapping.reason == "common_phase_not_contiguous"


def test_a_missing_template_anchor_excludes_only_that_rep():
    reps = same_shape_three() + [two_phase_rep("rep-5s", 2500.0, 2500.0)]
    reps[3]["kinematic_anchors"] = []
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    assert "rep-5s" not in mapping.reps
    assert any(
        item["rep_id"] == "rep-5s"
        and any(reason.startswith("missing_template_anchor") for reason in item["reasons"])
        for item in mapping.diagnostics["excluded"]
    )


def test_four_eligible_reps_use_first_three_as_template_and_map_the_fourth():
    reps = same_shape_three() + [two_phase_rep("rep-5s", 2500.0, 2500.0)]
    mapping = fit_progress(reps)
    assert mapping.template.source_rep_ids == ("rep-2s", "rep-4s", "rep-3s")
    assert mapping.reps["rep-5s"].role == "mapped"
    # the mapped rep's interior anchor maps to the same template progress
    assert mapping.to_progress("rep-5s", 625.0) == pytest.approx(12.5)


def test_emg_keys_do_not_participate_in_fit_and_digest_is_unchanged():
    reps = same_shape_three()
    clean = fit_progress(copy.deepcopy(reps))
    for index, rep in enumerate(reps):
        rep["envelope"] = {"time_ms": [1.0, 2.0], "value_uv": [10.0 + index, 20.0 + index]}
        rep["emg_features"] = {"mdf_hz": 80.0 + index}
        rep["spectrum"] = {"mdf_hz": 90.0 - index}
    dirty = fit_progress(copy.deepcopy(reps))
    assert clean.status == dirty.status == "available"
    assert clean.mapping_digest == dirty.mapping_digest
    assert clean.template.anchor_progress_pct == dirty.template.anchor_progress_pct
    assert dirty.diagnostics["emg_participated_in_fit"] is False
    assert "rep-2s" in dirty.diagnostics["emg_keys_ignored"]
    assert "envelope" in dirty.diagnostics["emg_keys_ignored"]["rep-2s"]


def test_result_carries_not_joint_angle_interpretation():
    mapping = fit_progress(same_shape_three())
    assert mapping.interpretation == PROGRESS_INTERPRETATION
    assert "not a joint angle" in mapping.interpretation
    assert "not a joint angle" in mapping.template.interpretation
    assert "not a joint angle" in mapping.reps["rep-2s"].interpretation


def test_phase_resolution_mapping_is_accepted_as_phase_source():
    reps = same_shape_three()
    for rep in reps:
        rep["phase_resolution"] = {"phases": rep.pop("phases")}
    mapping = fit_progress(reps)
    assert mapping.status == "available"
    assert mapping.template.phase_types == ("concentric", "eccentric")


def test_duplicate_rep_id_and_unsupported_input_raise():
    reps = same_shape_three()
    reps[1]["rep_id"] = reps[0]["rep_id"]
    with pytest.raises(AlignmentInputError) as exc:
        fit_progress(reps)
    assert exc.value.code == "duplicate_rep_id"
    with pytest.raises(AlignmentInputError):
        fit_progress("not-a-list")
    reps = same_shape_three()
    del reps[0]["rep_id"]
    with pytest.raises(AlignmentInputError) as exc:
        fit_progress(reps)
    assert exc.value.code == "missing_rep_id"


def test_empty_input_is_insufficient_not_a_crash():
    mapping = fit_progress([])
    assert mapping.status == "unavailable"
    assert mapping.reason == "insufficient_qualified_reps"
    assert mapping.diagnostics["provided_rep_count"] == 0
