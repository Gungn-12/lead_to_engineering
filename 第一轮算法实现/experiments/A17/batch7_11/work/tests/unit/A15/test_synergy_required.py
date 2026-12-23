"""Required A15 same-side checks: half-open IoU, empty union and site isolation."""

from __future__ import annotations

import pytest

from a15_helpers import synergy_node
from smartmuscle.coordination import shoulder_arm_metrics


def _pair(shoulder_intervals, arm_intervals, **pair_overrides):
    pair = {
        "shoulder": synergy_node("shoulder", intervals=shoulder_intervals),
        "arm": synergy_node("upper_arm", intervals=arm_intervals),
    }
    pair.update(pair_overrides)
    return pair


def test_required_iou_is_one_third_and_coverage_is_reported_separately():
    metrics = shoulder_arm_metrics(_pair([[0, 100]], [[50, 150]]))
    assert metrics.status == "available"
    assert metrics.valid_intersection == (0.0, 150.0)
    assert metrics.valid_window_source == "activity_hull_default"
    assert metrics.intersection_duration_ms == pytest.approx(50.0)
    assert metrics.union_duration_ms == pytest.approx(150.0)
    assert metrics.iou == pytest.approx(1.0 / 3.0, abs=1e-12)
    assert metrics.iou_reason is None
    assert metrics.empty_union is False and metrics.active_disjoint is False
    assert metrics.coverage_shoulder == pytest.approx(100.0 / 150.0)
    assert metrics.coverage_arm == pytest.approx(100.0 / 150.0)
    # Same-side onset convention is shoulder minus arm; without bounds no order claim.
    assert metrics.onset_difference_ms == pytest.approx(-50.0)
    assert metrics.onset_order == "undetermined"
    assert metrics.onset_uncertainty_ms is None
    assert metrics.peak_order == "unavailable"
    assert metrics.peak_reason == "peak_time_missing"


def test_common_valid_intersection_clips_activity_before_iou_and_coverage():
    metrics = shoulder_arm_metrics(
        _pair([[0, 100]], [[50, 150]], valid_interval_ms=[25, 125])
    )
    assert metrics.valid_intersection == (25.0, 125.0)
    assert metrics.valid_intersection_duration_ms == pytest.approx(100.0)
    assert metrics.shoulder_clipped_ms == ((25.0, 100.0),)
    assert metrics.arm_clipped_ms == ((50.0, 125.0),)
    assert metrics.coverage_shoulder == pytest.approx(0.75)
    assert metrics.coverage_arm == pytest.approx(0.75)
    assert metrics.intersection_duration_ms == pytest.approx(50.0)
    assert metrics.union_duration_ms == pytest.approx(100.0)
    assert metrics.iou == pytest.approx(0.5)


def test_both_empty_activity_gives_null_iou_not_zero_and_union_is_empty():
    metrics = shoulder_arm_metrics(_pair([], [], valid_interval_ms=[0, 150]))
    assert metrics.status == "available"
    assert metrics.iou is None
    assert metrics.iou_reason == "no_active_overlap"
    assert metrics.intersection_duration_ms == pytest.approx(0.0)
    assert metrics.union_duration_ms == pytest.approx(0.0)
    assert metrics.empty_union is True
    assert metrics.active_disjoint is False
    assert metrics.coverage_shoulder == pytest.approx(0.0)
    assert metrics.coverage_arm == pytest.approx(0.0)


def test_two_nonempty_disjoint_windows_give_iou_zero_and_nonempty_union():
    metrics = shoulder_arm_metrics(
        _pair([[0, 50]], [[50, 150]], valid_interval_ms=[0, 150])
    )
    assert metrics.iou == pytest.approx(0.0)
    assert metrics.iou_reason is None
    assert metrics.empty_union is False
    assert metrics.active_disjoint is True
    assert metrics.union_duration_ms == pytest.approx(150.0)
    assert metrics.intersection_duration_ms == pytest.approx(0.0)


def test_empty_union_without_explicit_valid_window_is_still_null_not_exception():
    metrics = shoulder_arm_metrics(_pair([], []))
    assert metrics.status == "unavailable"
    assert metrics.reason == "valid_intersection_empty"
    assert metrics.iou is None
    assert metrics.onset_order == "unavailable"


def test_halo_touching_half_open_boundaries_do_not_overlap():
    # [0,100) and [100,200) touch but their intersection length is zero.
    metrics = shoulder_arm_metrics(_pair([[0, 100]], [[100, 200]]))
    assert metrics.intersection_duration_ms == pytest.approx(0.0)
    assert metrics.union_duration_ms == pytest.approx(200.0)
    assert metrics.iou == pytest.approx(0.0)
    assert metrics.active_disjoint is True


def test_two_upper_arms_do_not_trigger_shoulder_arm_comparison():
    pair = _pair([[0, 100]], [[50, 150]])
    pair["shoulder"] = synergy_node(
        "upper_arm",
        intervals=[[0, 100]],
        calibration_id="cal-other-arm",
        reference_id="ref-other-arm",
    )
    result = shoulder_arm_metrics(pair)
    assert result.status == "unavailable"
    assert result.reason == "not_shoulder_arm_pair"
    assert result.iou is None
    assert result.onset_difference_ms is None
    assert result.valid_intersection is None
    assert result.calibration_independent is False


def test_different_sides_or_missing_calibration_or_shared_reference_are_unavailable():
    pair = _pair([[0, 100]], [[50, 150]])
    pair["arm"]["side"] = "right"
    result = shoulder_arm_metrics(pair)
    assert (
        result.status == "unavailable" and result.reason == "side_mismatch_or_missing"
    )
    assert result.iou is None

    pair = _pair([[0, 100]], [[50, 150]])
    pair["arm"]["calibration_id"] = None
    missing = shoulder_arm_metrics(pair)
    assert missing.status == "unavailable"
    assert missing.reason == "independent_calibration_unverified"
    assert "missing:arm.calibration_id" == missing.calibration_reason

    pair = _pair([[0, 100]], [[50, 150]])
    pair["arm"]["reference_id"] = pair["shoulder"]["reference_id"]
    shared = shoulder_arm_metrics(pair)
    assert shared.status == "unavailable"
    assert shared.calibration_reason == "shared_reference_id"
    assert shared.iou is None


def test_onset_and_peak_orders_require_zero_excluding_uncertainty_bounds():
    pair = _pair([[0, 100]], [[50, 150]], onset_difference_uncertainty_ms=10.0)
    pair["shoulder"]["onset_ms"] = 120.0
    pair["arm"]["onset_ms"] = 0.0
    pair["shoulder"]["peak_ms"] = 220.0
    pair["arm"]["peak_ms"] = 150.0
    pair["peak_difference_uncertainty_ms"] = 30.0
    result = shoulder_arm_metrics(pair)
    assert result.onset_difference_ms == pytest.approx(120.0)
    assert result.onset_interval_ms == (110.0, 130.0)
    assert result.onset_includes_zero is False
    assert result.onset_order == "shoulder_later"
    # Peak difference is +70 with ±30: shoulder peaks later, so arm peaks first.
    assert result.peak_delta_ms == pytest.approx(70.0)
    assert result.peak_interval_ms == (40.0, 100.0)
    assert result.peak_order == "arm_first"

    pair["peak_difference_uncertainty_ms"] = 80.0
    crossing = shoulder_arm_metrics(pair)
    assert crossing.peak_interval_ms == (-10.0, 150.0)
    assert crossing.peak_order == "uncertain"
    assert crossing.peak_reason == "uncertainty_interval_includes_zero"
    # Onset bounds are unaffected by the peak window.
    assert crossing.onset_order == "shoulder_later"


def test_per_node_onset_uncertainties_are_conservatively_summed():
    pair = _pair([[0, 100]], [[50, 150]])
    pair["shoulder"].update(onset_ms=120.0, onset_uncertainty_ms=15.0)
    pair["arm"].update(onset_ms=0.0, onset_uncertainty_ms=25.0)
    result = shoulder_arm_metrics(pair)
    assert result.onset_uncertainty_ms == pytest.approx(40.0)
    assert result.onset_interval_ms == (80.0, 160.0)
    assert result.onset_order == "shoulder_later"


def test_no_comparable_visual_trajectory_never_produces_trajectory_drift():
    pair = _pair([[0, 100]], [[50, 150]], visual_trajectory={"drift_ms": 99.0})
    result = shoulder_arm_metrics(pair)
    assert result.trajectory_status == "unavailable"
    assert result.trajectory_reason == "no_comparable_visual_trajectory_unavailable"
    assert result.trajectory_drift_ms is None
    assert result.to_dict()["trajectory"]["drift_ms"] is None
