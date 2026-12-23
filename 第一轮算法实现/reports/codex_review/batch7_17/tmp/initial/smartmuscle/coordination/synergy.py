"""Algorithm 15: same-side shoulder / upper-arm activity coordination.

Only a shoulder record paired with an upper-arm record on the same side is
eligible.  The two nodes must carry different calibration and reference ids.
Intervals are half-open session milliseconds.  The activity IoU is computed
inside the same-phase common valid intersection, and coverage for each node
is kept separate from that IoU.  No visual input is accepted here: without a
comparable A13 trajectory the module never claims visual drift.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .errors import CoordinationInputError
from .inputs import as_mapping, canonical_site, finite_number
from .models import ShoulderArmMetrics

_NO_VISUAL_REASON = "no_comparable_visual_trajectory_unavailable"


def _number(value: Any, name: str) -> float | None:
    if value is None:
        return None
    return finite_number(value, name=name, nonnegative=True)


def _first_text(*values: Any) -> str | None:
    for value in values:
        if isinstance(value, str) and value:
            return value
    return None


def _record_id(record: Mapping[str, Any]) -> str | None:
    return _first_text(record.get("id"), record.get("event_id"), record.get("rep_id"))


def _calibration_fields(
    record: Mapping[str, Any],
) -> tuple[str | None, str | None, str | None]:
    calibration = record.get("calibration")
    calibration_map = calibration if isinstance(calibration, Mapping) else {}
    calibration_id = _first_text(
        record.get("calibration_id"),
        calibration_map.get("id"),
        calibration_map.get("calibration_id"),
        calibration if isinstance(calibration, str) else None,
    )
    calibration_version = _first_text(
        record.get("calibration_version"), calibration_map.get("version")
    )
    reference = record.get("reference")
    reference_map = reference if isinstance(reference, Mapping) else {}
    reference_id = _first_text(
        record.get("reference_id"),
        reference_map.get("id"),
        reference_map.get("reference_id"),
        reference if isinstance(reference, str) else None,
    )
    return calibration_id, calibration_version, reference_id


def _interval_from_value(value: Any, *, name: str) -> tuple[float, float]:
    if isinstance(value, Mapping):
        start, end = value.get("start_ms"), value.get("end_ms")
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        start, end = value
    else:
        raise CoordinationInputError(
            f"{name} must be [start_ms,end_ms] or {{start_ms,end_ms}}",
            code="invalid_interval",
        )
    start_ms = finite_number(start, name=f"{name}.start_ms", nonnegative=True)
    end_ms = finite_number(end, name=f"{name}.end_ms", nonnegative=True)
    if not start_ms < end_ms:
        raise CoordinationInputError(
            f"{name} requires a non-empty half-open [start_ms,end_ms) interval",
            code="invalid_interval",
        )
    return start_ms, end_ms


def _single_valid_window(record: Mapping[str, Any]) -> tuple[float, float] | None:
    for key in ("valid_interval_ms", "valid_interval", "valid_window_ms"):
        value = record.get(key)
        if value is not None:
            return _interval_from_value(value, name=key)
    start = record.get("valid_start_ms")
    end = record.get("valid_end_ms")
    if start is not None or end is not None:
        return _interval_from_value(
            {"start_ms": start, "end_ms": end}, name="valid_start_ms/valid_end_ms"
        )
    return None


def _pair_valid_window(
    pair: Mapping[str, Any],
) -> tuple[tuple[float, float] | None, str | None]:
    for key in (
        "valid_interval_ms",
        "common_valid_interval_ms",
        "phase_interval_ms",
        "valid_interval",
    ):
        value = pair.get(key)
        if value is not None:
            return _interval_from_value(value, name=key), key
    return None, None


def _raw_activity(
    record: Mapping[str, Any], *, label: str
) -> tuple[tuple[float, float], ...]:
    value: Any = None
    for key in (
        "activity_intervals_ms",
        "activity_intervals",
        "active_intervals_ms",
        "activity",
    ):
        if key in record:
            value = record[key]
            break
    if value is None:
        if record.get("start_ms") is not None and record.get("end_ms") is not None:
            value = [{"start_ms": record["start_ms"], "end_ms": record["end_ms"]}]
        else:
            value = []
    if isinstance(value, Mapping):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise CoordinationInputError(
            f"{label} activity intervals must be a list or single interval",
            code="invalid_interval",
        )
    intervals: list[tuple[float, float]] = []
    for index, item in enumerate(value):
        interval = _interval_from_value(item, name=f"{label}.activity[{index}]")
        intervals.append(interval)
    intervals.sort()
    return tuple(intervals)


def _merge(intervals: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    if not intervals:
        return ()
    ordered = sorted(intervals)
    merged: list[list[float]] = [[ordered[0][0], ordered[0][1]]]
    for start, end in ordered[1:]:
        if start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    return tuple((item[0], item[1]) for item in merged)


def _measure(intervals: Sequence[tuple[float, float]]) -> float:
    return math.fsum(max(0.0, end - start) for start, end in intervals)


def _clip(
    intervals: Sequence[tuple[float, float]], lo: float, hi: float
) -> tuple[tuple[float, float], ...]:
    clipped = [
        (max(start, lo), min(end, hi))
        for start, end in intervals
        if max(start, lo) < min(end, hi)
    ]
    return _merge(clipped)


def _intersection_measure(
    left: Sequence[tuple[float, float]], right: Sequence[tuple[float, float]]
) -> float:
    total = 0.0
    for a0, a1 in left:
        for b0, b1 in right:
            overlap = min(a1, b1) - max(a0, b0)
            if overlap > 0.0:
                total += overlap
    return total


def _base(
    *,
    status: str,
    reason: str | None,
    side: str | None = None,
    shoulder_id: str | None = None,
    arm_id: str | None = None,
    calibration_independent: bool = False,
    calibration_reason: str | None = None,
    valid_intersection: tuple[float, float] | None = None,
    valid_window_source: str | None = None,
    shoulder_activity: tuple[tuple[float, float], ...] = (),
    arm_activity: tuple[tuple[float, float], ...] = (),
    shoulder_clipped: tuple[tuple[float, float], ...] = (),
    arm_clipped: tuple[tuple[float, float], ...] = (),
    coverage_shoulder: float | None = None,
    coverage_arm: float | None = None,
    intersection_duration_ms: float | None = None,
    union_duration_ms: float | None = None,
    iou: float | None = None,
    iou_reason: str | None = None,
    empty_union: bool | None = None,
    active_disjoint: bool | None = None,
    onset_difference_ms: float | None = None,
    onset_uncertainty_ms: float | None = None,
    onset_interval_ms: tuple[float, float] | None = None,
    onset_includes_zero: bool | None = None,
    onset_order: str = "unavailable",
    onset_reason: str | None = None,
    peak_delta_ms: float | None = None,
    peak_uncertainty_ms: float | None = None,
    peak_interval_ms: tuple[float, float] | None = None,
    peak_order: str = "unavailable",
    peak_reason: str | None = None,
) -> ShoulderArmMetrics:
    valid_duration = (
        valid_intersection[1] - valid_intersection[0]
        if valid_intersection is not None
        else None
    )
    return ShoulderArmMetrics(
        status=status,
        reason=reason,
        side=side,
        shoulder_id=shoulder_id,
        arm_id=arm_id,
        valid_intersection=valid_intersection,
        valid_intersection_duration_ms=valid_duration,
        valid_window_source=valid_window_source,
        shoulder_activity_ms=shoulder_activity,
        arm_activity_ms=arm_activity,
        shoulder_clipped_ms=shoulder_clipped,
        arm_clipped_ms=arm_clipped,
        coverage_shoulder=coverage_shoulder,
        coverage_arm=coverage_arm,
        intersection_duration_ms=intersection_duration_ms,
        union_duration_ms=union_duration_ms,
        iou=iou,
        iou_reason=iou_reason,
        empty_union=empty_union,
        active_disjoint=active_disjoint,
        onset_difference_ms=onset_difference_ms,
        onset_uncertainty_ms=onset_uncertainty_ms,
        onset_interval_ms=onset_interval_ms,
        onset_includes_zero=onset_includes_zero,
        onset_order=onset_order,
        onset_reason=onset_reason,
        peak_delta_ms=peak_delta_ms,
        peak_uncertainty_ms=peak_uncertainty_ms,
        peak_interval_ms=peak_interval_ms,
        peak_order=peak_order,
        peak_reason=peak_reason,
        calibration_independent=calibration_independent,
        calibration_reason=calibration_reason,
        trajectory_status="unavailable",
        trajectory_reason=_NO_VISUAL_REASON,
        trajectory_drift_ms=None,
    )


def _extract_records(pair: Any) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    if isinstance(pair, Mapping):
        shoulder = pair.get("shoulder")
        arm = pair.get("arm", pair.get("upper_arm", pair.get("upperarm")))
        if shoulder is None or arm is None:
            raise CoordinationInputError(
                "pair must provide 'shoulder' and 'arm' records",
                code="invalid_pair_shape",
            )
        return as_mapping(shoulder, what="shoulder"), as_mapping(arm, what="arm")
    if isinstance(pair, (list, tuple)) and len(pair) == 2:
        return as_mapping(pair[0], what="pair[0]"), as_mapping(pair[1], what="pair[1]")
    raise CoordinationInputError(
        "pair must be {'shoulder': record, 'arm': record} or a two-record sequence",
        code="invalid_pair_shape",
    )


def _uncertainty(value: Any, *, name: str) -> float | None:
    if value is None:
        return None
    return finite_number(value, name=name, nonnegative=True)


def _gated_onset_like(
    *,
    diff_ms: float | None,
    uncertainty_ms: float | None,
    positive_order: str,
    negative_order: str,
    missing_value_reason: str,
    first_label: str,
) -> dict[str, Any]:
    if diff_ms is None:
        return {
            "difference_ms": None,
            "uncertainty_ms": None,
            "interval_ms": None,
            "includes_zero": None,
            "order": "unavailable",
            "reason": missing_value_reason,
        }
    if uncertainty_ms is None:
        return {
            "difference_ms": diff_ms,
            "uncertainty_ms": None,
            "interval_ms": None,
            "includes_zero": None,
            "order": "undetermined",
            "reason": "uncertainty_missing",
        }
    interval = (diff_ms - uncertainty_ms, diff_ms + uncertainty_ms)
    includes_zero = interval[0] <= 0.0 <= interval[1]
    order = (
        "uncertain"
        if includes_zero
        else (positive_order if diff_ms > 0.0 else negative_order)
    )
    return {
        "difference_ms": diff_ms,
        "uncertainty_ms": uncertainty_ms,
        "interval_ms": interval,
        "includes_zero": includes_zero,
        "order": order,
        "reason": None if not includes_zero else "uncertainty_interval_includes_zero",
    }


def shoulder_arm_metrics(pair: Any) -> ShoulderArmMetrics:
    """Calculate algorithm-15 metrics for one shoulder + same-side arm pair.

    ``pair`` is ``{"shoulder": record, "arm": record}`` or a two-record
    sequence.  Records use A01-safe ids, canonical ``body_site`` of
    ``"shoulder"`` / ``"upper_arm"``, one common ``side`` and different
    non-empty ``calibration_id``, ``calibration_version`` and ``reference_id``.
    Activity uses ``activity_intervals_ms`` (half-open session ms); if absent,
    a record's ``[start_ms,end_ms)`` is used as its activity interval.
    Optional per-node ``valid_interval_ms`` (or
    ``valid_start_ms/valid_end_ms``) restricts the same-phase window; a pair
    level ``valid_interval_ms`` / ``common_valid_interval_ms`` /
    ``phase_interval_ms`` is also accepted.  Without any explicit valid
    window the hull of both activity lists is used as a labelled fallback.

    Returns a :class:`ShoulderArmMetrics`.  A shoulder pair, two shoulder
    nodes, mismatched sides, missing/shared calibration or an empty common
    valid window return ``status="unavailable"`` with a concrete reason; they
    never invoke bilateral comparison.  ``iou`` is ``None`` only when the
    clipped activity union is empty (``iou_reason="no_active_overlap"``),
    while two non-empty disjoint windows return ``0.0``.  Onset difference is
    ``shoulder_minus_arm``.  Order is reported only when the supplied
    uncertainty interval excludes zero; missing uncertainty leaves only the
    point difference with ``order="undetermined"``.  Visual trajectory drift
    is always ``None`` with an explicit unavailable reason.
    """

    shoulder_raw, arm_raw = _extract_records(pair)
    # Determine which record is which by explicit site label, not by order.
    shoulder_site = canonical_site(
        shoulder_raw.get("body_site")
        or shoulder_raw.get("site")
        or shoulder_raw.get("measurement_point")
    )
    arm_site = canonical_site(
        arm_raw.get("body_site")
        or arm_raw.get("site")
        or arm_raw.get("measurement_point")
    )
    shoulder_id, arm_id = _record_id(shoulder_raw), _record_id(arm_raw)
    side_shoulder, side_arm = shoulder_raw.get("side"), arm_raw.get("side")
    side = (
        side_shoulder
        if side_shoulder == side_arm and side_shoulder in ("left", "right")
        else None
    )
    if side is None:
        return _base(
            status="unavailable",
            reason="side_mismatch_or_missing",
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_reason="not_evaluated_side_invalid",
        )
    if shoulder_site != "shoulder" or arm_site != "upper_arm":
        return _base(
            status="unavailable",
            reason="not_shoulder_arm_pair",
            side=side,
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_reason="not_evaluated_wrong_body_sites",
        )
    if shoulder_id is not None and shoulder_id == arm_id:
        return _base(
            status="unavailable",
            reason="duplicate_pair_member_id",
            side=side,
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_reason="not_evaluated_duplicate_pair_member_id",
        )

    shoulder_cal = _calibration_fields(shoulder_raw)
    arm_cal = _calibration_fields(arm_raw)
    missing_fields: list[str] = []
    for label, values in (("shoulder", shoulder_cal), ("arm", arm_cal)):
        for field_name, value in zip(
            ("calibration_id", "calibration_version", "reference_id"), values
        ):
            if value is None:
                missing_fields.append(f"{label}.{field_name}")
    if missing_fields:
        return _base(
            status="unavailable",
            reason="independent_calibration_unverified",
            side=side,
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_reason="missing:" + ",".join(missing_fields),
        )
    if shoulder_cal[0] == arm_cal[0]:
        return _base(
            status="unavailable",
            reason="independent_calibration_unverified",
            side=side,
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_reason="shared_calibration_id",
        )
    if shoulder_cal[2] == arm_cal[2]:
        return _base(
            status="unavailable",
            reason="independent_calibration_unverified",
            side=side,
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_reason="shared_reference_id",
        )

    shoulder_activity = _raw_activity(shoulder_raw, label="shoulder")
    arm_activity = _raw_activity(arm_raw, label="arm")

    pair_window, pair_window_source = _pair_valid_window(
        pair if isinstance(pair, Mapping) else {}
    )
    shoulder_window = _single_valid_window(shoulder_raw)
    arm_window = _single_valid_window(arm_raw)
    lo, hi = 0.0, 0.0
    source_parts: list[str] = []
    if pair_window is not None:
        lo, hi = pair_window
        source_parts.append(pair_window_source or "pair_valid_window")
    if shoulder_window is not None or arm_window is not None:
        windows = [w for w in (shoulder_window, arm_window) if w is not None]
        node_lo = max(w[0] for w in windows)
        node_hi = min(w[1] for w in windows)
        if pair_window is not None:
            lo, hi = max(lo, node_lo), min(hi, node_hi)
        else:
            lo, hi = node_lo, node_hi
        source_parts.append("node_valid_window_intersection")
    if pair_window is None and shoulder_window is None and arm_window is None:
        if shoulder_activity or arm_activity:
            all_activity = [*shoulder_activity, *arm_activity]
            lo = min(start for start, _ in all_activity)
            hi = max(end for _, end in all_activity)
            source_parts.append("activity_hull_default")
    if not source_parts or not lo < hi:
        return _base(
            status="unavailable",
            reason="valid_intersection_empty",
            side=side,
            shoulder_id=shoulder_id,
            arm_id=arm_id,
            calibration_independent=True,
            valid_window_source="+".join(source_parts) or None,
            shoulder_activity=shoulder_activity,
            arm_activity=arm_activity,
        )

    valid_intersection = (lo, hi)
    valid_duration = hi - lo
    shoulder_clipped = _clip(shoulder_activity, lo, hi)
    arm_clipped = _clip(arm_activity, lo, hi)
    shoulder_duration = _measure(shoulder_clipped)
    arm_duration = _measure(arm_clipped)
    overlap_duration = _intersection_measure(shoulder_clipped, arm_clipped)
    union_duration = _measure(_merge([*shoulder_clipped, *arm_clipped]))
    if union_duration > 0.0:
        iou: float | None = overlap_duration / union_duration
        iou_reason = None
    else:
        iou = None
        iou_reason = "no_active_overlap"
    empty_union = union_duration == 0.0
    active_disjoint = (not empty_union) and overlap_duration == 0.0

    # Onset difference = shoulder onset - arm onset.  Prefer an explicit
    # onset field; otherwise use the first clipped active boundary.  Neither
    # path invents an EMG onset.
    explicit_shoulder_onset = _number(shoulder_raw.get("onset_ms"), "shoulder.onset_ms")
    explicit_arm_onset = _number(arm_raw.get("onset_ms"), "arm.onset_ms")
    shoulder_onset = explicit_shoulder_onset
    if shoulder_onset is None and shoulder_clipped:
        shoulder_onset = shoulder_clipped[0][0]
    arm_onset = explicit_arm_onset
    if arm_onset is None and arm_clipped:
        arm_onset = arm_clipped[0][0]
    diff_ms: float | None = None
    if shoulder_onset is not None and arm_onset is not None:
        diff_ms = shoulder_onset - arm_onset
    pair_onset_eps = _uncertainty(
        (pair if isinstance(pair, Mapping) else {}).get(
            "onset_difference_uncertainty_ms"
        ),
        name="onset_difference_uncertainty_ms",
    )
    if pair_onset_eps is not None:
        onset_eps: float | None = pair_onset_eps
    else:
        sh_eps = _uncertainty(
            shoulder_raw.get("onset_uncertainty_ms"),
            name="shoulder.onset_uncertainty_ms",
        )
        arm_eps = _uncertainty(
            arm_raw.get("onset_uncertainty_ms"), name="arm.onset_uncertainty_ms"
        )
        onset_eps = (
            sh_eps + arm_eps if sh_eps is not None and arm_eps is not None else None
        )
    onset_gate = _gated_onset_like(
        diff_ms=diff_ms,
        uncertainty_ms=onset_eps,
        positive_order="shoulder_later",
        negative_order="arm_later",
        missing_value_reason="no_active_activity_for_onset",
        first_label="shoulder",
    )

    shoulder_peak = _number(
        shoulder_raw.get("peak_ms", shoulder_raw.get("peak_time_ms")),
        "shoulder.peak_ms",
    )
    arm_peak = _number(
        arm_raw.get("peak_ms", arm_raw.get("peak_time_ms")), "arm.peak_ms"
    )
    peak_delta = (
        shoulder_peak - arm_peak
        if shoulder_peak is not None and arm_peak is not None
        else None
    )
    pair_peak_eps = _uncertainty(
        (pair if isinstance(pair, Mapping) else {}).get(
            "peak_difference_uncertainty_ms"
        ),
        name="peak_difference_uncertainty_ms",
    )
    if pair_peak_eps is not None:
        peak_eps: float | None = pair_peak_eps
    else:
        sh_peak_eps = _uncertainty(
            shoulder_raw.get("peak_uncertainty_ms"), name="shoulder.peak_uncertainty_ms"
        )
        arm_peak_eps = _uncertainty(
            arm_raw.get("peak_uncertainty_ms"), name="arm.peak_uncertainty_ms"
        )
        peak_eps = (
            sh_peak_eps + arm_peak_eps
            if sh_peak_eps is not None and arm_peak_eps is not None
            else None
        )
    peak_gate = _gated_onset_like(
        diff_ms=peak_delta,
        uncertainty_ms=peak_eps,
        positive_order="arm_first",
        negative_order="shoulder_first",
        missing_value_reason="peak_time_missing",
        first_label="shoulder",
    )

    return _base(
        status="available",
        reason=None,
        side=side,
        shoulder_id=shoulder_id,
        arm_id=arm_id,
        calibration_independent=True,
        calibration_reason=None,
        valid_intersection=valid_intersection,
        valid_window_source="+".join(source_parts),
        shoulder_activity=shoulder_activity,
        arm_activity=arm_activity,
        shoulder_clipped=shoulder_clipped,
        arm_clipped=arm_clipped,
        coverage_shoulder=shoulder_duration / valid_duration,
        coverage_arm=arm_duration / valid_duration,
        intersection_duration_ms=overlap_duration,
        union_duration_ms=union_duration,
        iou=iou,
        iou_reason=iou_reason,
        empty_union=empty_union,
        active_disjoint=active_disjoint,
        onset_difference_ms=onset_gate["difference_ms"],
        onset_uncertainty_ms=onset_gate["uncertainty_ms"],
        onset_interval_ms=onset_gate["interval_ms"],
        onset_includes_zero=onset_gate["includes_zero"],
        onset_order=onset_gate["order"],
        onset_reason=onset_gate["reason"],
        peak_delta_ms=peak_gate["difference_ms"],
        peak_uncertainty_ms=peak_gate["uncertainty_ms"],
        peak_interval_ms=peak_gate["interval_ms"],
        peak_order=peak_gate["order"],
        peak_reason=peak_gate["reason"],
    )


__all__ = ["shoulder_arm_metrics"]
