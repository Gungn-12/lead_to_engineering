"""A16 round-2 upstream adapters: real A14 / A13 / A15 results -> A16 views.

The adapters are read-only.  They never call ``update_reference`` and never
mutate an upstream result or the frozen reference snapshot.  They make the
existing A16 evidence gate / review response consume the actual dataclass or
``to_dict()`` shapes produced by the local modules, rather than only
hand-written A16 evidence dictionaries.

Adapter defaults are project proposals (``example_not_frozen``):
* A13 ``RomResult`` -> A16 ``rom_assessment`` (``below_target`` triggers the
  amplitude prompt; ``unknown`` stays pending, never "short ROM").
* A14 ``TempoAssessment`` -> A16 ``tempo_assessment`` with the measured
  eccentric observed/target ratio (lowering_fast when ratio < threshold).
* A13 ``Trajectory`` -> A16 ``pose_review`` (peak arm-trunk / trunk-from-
  vertical angle inside the supplied rep window) and A16 review metrics.
* A15 ``DelayDecomposition`` -> A16 ``bilateral_onset_lag`` evidence only
  when A15's uncertainty gate made a ``left/right_started_later`` claim and
  the caller confirms reliable view + comparable amplitude.
"""

from __future__ import annotations

from typing import Any, Mapping

from .config import CoachingConfig, load_config
from .errors import CoachingInputError
from .util import canonical_json, digest_text, is_finite_number

_ROM_STATUSES = {"achieved", "below_target", "unknown"}


def _plain(value: Any) -> Any:
    """Return a JSON-like view of a dataclass result or mapping (copy only)."""

    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        value = to_dict()
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _as_dict(value: Any, name: str) -> dict[str, Any]:
    data = _plain(value)
    if not isinstance(data, dict):
        raise CoachingInputError("invalid_upstream_result", f"{name} must be a result object or mapping")
    return data


def _time(value: Any, name: str) -> float:
    if not is_finite_number(value):
        raise CoachingInputError("invalid_time", f"{name} must be a finite session-ms number")
    out = float(value)
    if out < 0:
        raise CoachingInputError("invalid_time", f"{name} must be >= 0")
    return out


def _quality(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if not is_finite_number(value) or not 0.0 <= float(value) <= 1.0:
        raise CoachingInputError("invalid_quality", f"{name} must be within [0, 1]")
    return float(value)


def _available_and_event(available_at_ms: Any, event_time_ms: Any) -> tuple[float, float]:
    available = _time(available_at_ms, "available_at_ms")
    event = _time(event_time_ms, "event_time_ms")
    if available < event:
        raise CoachingInputError(
            "available_before_event", "available_at_ms must not precede event_time_ms"
        )
    return available, event


def _evidence_id(prefix: str, payload: Mapping[str, Any]) -> str:
    digest = digest_text(canonical_json(payload), length=14)
    return f"{prefix}-{digest}"


def rom_evidence(
    result: Any,
    *,
    available_at_ms: float,
    rep_id: str | None = None,
    evidence_id: str | None = None,
    conditions: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Adapt one real A13 ``RomResult`` (or its to_dict) to A16 evidence."""

    data = _as_dict(result, "A13 RomResult")
    status_text = data.get("status")
    if status_text not in _ROM_STATUSES:
        raise CoachingInputError(
            "invalid_rom_result", "A13 RomResult.status must be achieved/below_target/unknown"
        )
    event_time = data.get("end_ms")
    if not is_finite_number(event_time):
        event_time = data.get("start_ms")
    if not is_finite_number(event_time):
        event_time = available_at_ms
    available, event = _available_and_event(available_at_ms, event_time)
    quality = _quality(data.get("quality"), "RomResult.quality")
    if quality is None:
        quality = 0.0
    target_rep = rep_id if rep_id is not None else data.get("rep_id")
    status_a16 = "available" if status_text in {"achieved", "below_target"} else "pending"
    payload: dict[str, Any] = {
        "rom_class": status_text,
        "rom": data.get("rom"),
        "unit": data.get("unit"),
        "reason": data.get("reason"),
        "coverage": data.get("coverage"),
        "n_frames": data.get("n_frames"),
        "n_visible": data.get("n_visible"),
        "target_id": data.get("target_id"),
        "source_ids": list(data.get("source_ids") or ()),
        "measured": data.get("measured") or {},
        "checks": data.get("checks") or [],
        "classification_scope": "amplitude_only",
        "version": data.get("version"),
    }
    evidence: dict[str, Any] = {
        "evidence_id": evidence_id
        or _evidence_id("a16ev-rom", {"rep": target_rep, "payload": payload}),
        "kind": "rom_assessment",
        "status": status_a16,
        "quality": quality,
        "available_at_ms": available,
        "event_time_ms": event,
        "payload": payload,
    }
    if target_rep is not None:
        evidence["rep_id"] = str(target_rep)
    if conditions is not None:
        evidence["conditions"] = dict(conditions)
    return evidence


def tempo_evidence(
    result: Any,
    *,
    available_at_ms: float,
    evidence_id: str | None = None,
    conditions: Mapping[str, Any] | None = None,
    quality: float | None = None,
) -> dict[str, Any]:
    """Adapt a real A14 ``TempoAssessment`` to a lowering-fast evidence view.

    The measured ratio is the A14 ``eccentric`` phase deviation:
    ``observed_ms / target_ms``.  A target of zero is never turned into a
    ratio; missing/short phases stay unavailable instead of being backfilled.
    """

    data = _as_dict(result, "A14 TempoAssessment")
    deviations = data.get("phase_deviations") or []
    if not isinstance(deviations, list):
        raise CoachingInputError("invalid_tempo_result", "phase_deviations must be a list")
    eccentric: Mapping[str, Any] | None = None
    for item in deviations:
        if isinstance(item, Mapping) and item.get("phase") == "eccentric":
            eccentric = item
            break

    status_text = data.get("status")
    target_ms = observed_ms = ratio = None
    dev_status = None
    if eccentric is not None:
        target_ms = eccentric.get("target_ms")
        observed_ms = eccentric.get("observed_ms")
        dev_status = eccentric.get("status")
        if (
            dev_status == "available"
            and is_finite_number(target_ms)
            and float(target_ms) > 0.0
            and is_finite_number(observed_ms)
        ):
            ratio = float(observed_ms) / float(target_ms)

    reason: str | None = None
    if status_text == "unavailable":
        reason = data.get("reason") or "tempo_assessment_unavailable"
    elif eccentric is None:
        reason = "eccentric_phase_missing"
    elif ratio is None:
        reason = (
            "eccentric_phase_unavailable"
            if dev_status != "available"
            else "eccentric_target_invalid"
        )
    status_a16 = "available" if ratio is not None else "unavailable"

    event_time: Any = None
    if eccentric is not None:
        event_time = eccentric.get("phase_end_ms")
    if not is_finite_number(event_time):
        event_time = available_at_ms
    available, event = _available_and_event(available_at_ms, event_time)

    resolved_quality = _quality(quality, "tempo evidence quality") if quality is not None else None
    if resolved_quality is None:
        resolved_quality = _quality(data.get("quality"), "TempoAssessment.quality")
    if resolved_quality is None:
        qualities: list[float] = []
        for metric in data.get("metrics") or []:
            if not isinstance(metric, Mapping):
                continue
            if metric.get("status") != "available":
                continue
            candidate = metric.get("quality")
            if is_finite_number(candidate) and float(candidate) > 0.0:
                qualities.append(float(candidate))
        resolved_quality = min(qualities) if qualities else 0.0

    payload: dict[str, Any] = {
        "tempo_ratio": ratio,
        "phase": "eccentric",
        "target_ms": target_ms,
        "observed_ms": observed_ms,
        "deviation_ms": eccentric.get("deviation_ms") if eccentric else None,
        "deviation_pct": eccentric.get("deviation_pct") if eccentric else None,
        "deviation_pct_reason": eccentric.get("deviation_pct_reason") if eccentric else None,
        "phase_status": dev_status,
        "rep_reason": eccentric.get("reason") if eccentric else None,
        "assessment_status": status_text,
        "assessment_reason": data.get("reason"),
        "total_deviation_ms": data.get("total_deviation_ms"),
        "active_slowdown": data.get("active_slowdown"),
        "warnings": list(data.get("warnings") or ()),
        "source_ids": list(data.get("source_ids") or ()),
        "version": data.get("version"),
        "evidence_reason": reason,
    }
    evidence: dict[str, Any] = {
        "evidence_id": evidence_id
        or _evidence_id(
            "a16ev-tempo",
            {"rep": data.get("rep_id"), "ratio": ratio, "observed": observed_ms, "target": target_ms},
        ),
        "kind": "tempo_assessment",
        "status": status_a16,
        "quality": resolved_quality,
        "available_at_ms": available,
        "event_time_ms": event,
        "payload": payload,
    }
    if data.get("rep_id") is not None:
        evidence["rep_id"] = str(data.get("rep_id"))
    if conditions is not None:
        evidence["conditions"] = dict(conditions)
    return evidence


def _selected_indices(
    t_ms: list[Any], start_ms: float | None, end_ms: float | None
) -> tuple[list[int], float, float]:
    times = [float(value) for value in t_ms]
    indices = [
        index
        for index, value in enumerate(times)
        if (start_ms is None or value >= float(start_ms))
        and (end_ms is None or value <= float(end_ms))
    ]
    if not indices:
        raise CoachingInputError("empty_trajectory_window", "no trajectory frame in [start_ms, end_ms]")
    return indices, min(times[index] for index in indices), max(times[index] for index in indices)


def _max_metric(
    values: list[Any], confidences: list[Any], indices: list[int]
) -> tuple[float | None, float | None, float | None]:
    best: tuple[float, float, float] | None = None
    for index in indices:
        if index >= len(values):
            continue
        value = values[index]
        if not is_finite_number(value):
            continue
        confidence = confidences[index] if index < len(confidences) else None
        conf = float(confidence) if is_finite_number(confidence) else 0.0
        candidate = (float(value), conf, float(index))
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None:
        return None, None, None
    return best[0], best[1], best[2]


def compensation_evidence(
    trajectory: Any,
    *,
    available_at_ms: float,
    rep_id: str | None = None,
    evidence_id: str | None = None,
    start_ms: float | None = None,
    end_ms: float | None = None,
    conditions: Mapping[str, Any] | None = None,
    config: CoachingConfig | None = None,
) -> dict[str, Any]:
    """Adapt a real A13 ``Trajectory`` (or to_dict) to a pose-review evidence.

    Peak ``upper_arm_trunk_deg`` and peak ``trunk_from_vertical_deg`` inside
    the given rep window are passed in degrees.  If the hip is not visible,
    A13 returns ``None`` for both, and this adapter stays unavailable with
    ``hip_landmark_occluded`` - it never claims 'no compensation'.
    """

    data = _as_dict(trajectory, "A13 Trajectory")
    t_ms = data.get("t_ms")
    if not isinstance(t_ms, list):
        raise CoachingInputError("invalid_trajectory", "Trajectory.t_ms must be a list")
    indices, window_start, window_end = _selected_indices(t_ms, start_ms, end_ms)
    arm_values = data.get("upper_arm_trunk_deg") or [None] * len(t_ms)
    arm_conf = data.get("upper_arm_trunk_confidence") or data.get("confidence") or [0.0] * len(t_ms)
    trunk_values = data.get("trunk_from_vertical_deg") or [None] * len(t_ms)
    trunk_conf = data.get("trunk_confidence") or [0.0] * len(t_ms)
    arm_max, arm_quality, _ = _max_metric(list(arm_values), list(arm_conf), indices)
    trunk_max, trunk_quality, _ = _max_metric(list(trunk_values), list(trunk_conf), indices)

    available, event = _available_and_event(available_at_ms, window_end)
    cfg = config or load_config()
    visible_hip = trunk_max is not None
    visible_arm = arm_max is not None
    if not visible_arm and not visible_hip:
        status_a16 = "unavailable"
        reason = "hip_landmark_occluded"
        quality = 0.0
    elif data.get("qualified") is False:
        status_a16 = "unavailable"
        reason = "trajectory_not_qualified"
        quality = 0.0
    else:
        status_a16 = "available"
        reason = None
        qualities = [value for value in (arm_quality, trunk_quality) if value is not None]
        quality = min(qualities) if qualities else 0.0
        if arm_quality is None and trunk_quality is not None:
            quality = trunk_quality
        if trunk_quality is None and arm_quality is not None:
            quality = arm_quality

    obvious = bool(
        (arm_max is not None and arm_max >= cfg.compensation_arm_forward_deg)
        or (trunk_max is not None and trunk_max >= cfg.compensation_trunk_lean_deg)
    )
    payload: dict[str, Any] = {
        "trunk_lean_back_deg": trunk_max,
        "upper_arm_forward_deg": arm_max,
        "compensation_obvious": obvious,
        "hip_visible": visible_hip,
        "arm_visible": visible_arm,
        "visibility": {"hip": visible_hip, "arm": visible_arm},
        "window_start_ms": window_start,
        "window_end_ms": window_end,
        "n_frames_used": len(indices),
        "trajectory_id": data.get("trajectory_id"),
        "projection": data.get("projection"),
        "view": data.get("view"),
        "side": data.get("side"),
        "source_ids": list(data.get("source_ids") or ()),
        "version": data.get("version"),
    }
    evidence: dict[str, Any] = {
        "evidence_id": evidence_id
        or _evidence_id(
            "a16ev-pose",
            {
                "trajectory": data.get("trajectory_id"),
                "window": [window_start, window_end],
                "arm": arm_max,
                "trunk": trunk_max,
            },
        ),
        "kind": "pose_review",
        "status": status_a16,
        "quality": quality,
        "available_at_ms": available,
        "event_time_ms": event,
        "payload": payload,
    }
    if rep_id is not None:
        evidence["rep_id"] = str(rep_id)
    if conditions is not None:
        evidence["conditions"] = dict(conditions)
    if reason is not None:
        evidence["reason"] = reason
    return evidence


def _review_metric(value: float | None, quality: float | None, *, reason: str | None = None,
                   evidence_id: str | None = None, unit: str = "deg") -> dict[str, Any]:
    if value is None:
        metric: dict[str, Any] = {
            "value": None,
            "unit": unit,
            "quality": 0.0,
            "status": "unavailable",
            "reason": reason or "metric_unavailable",
        }
    else:
        metric = {
            "value": float(value),
            "unit": unit,
            "quality": float(quality if quality is not None else 0.0),
            "status": "available",
        }
    if evidence_id is not None:
        metric["evidence_id"] = evidence_id
    return metric


def review_rep_from_vision(
    rep_id: str,
    trajectory: Any,
    *,
    rom_result: Any | None = None,
    set_id: str | None = None,
    session_id: str | None = None,
    subject_id: str | None = None,
    conditions: Mapping[str, Any] | None = None,
    event_version: str | None = None,
    available_at_ms: float | None = None,
    start_ms: float | None = None,
    end_ms: float | None = None,
    valid: bool = True,
    prompted: bool = False,
    revision: int = 1,
    target_metric: str = "upper_arm_trunk_deg",
) -> dict[str, Any]:
    """Build an A16 review repetition from a real A13 ``Trajectory``.

    Rep-level adapter definitions (proposal, not frozen):
    * target deviation = peak ``upper_arm_trunk_deg`` in the rep window;
    * lean-back guard = peak ``trunk_from_vertical_deg`` (hip must be visible);
    * elbow ROM = real ``RomResult.rom`` when supplied, else max-min visible
      ``elbow_angle_deg``.
    """

    data = _as_dict(trajectory, "A13 Trajectory")
    t_ms = data.get("t_ms")
    if not isinstance(t_ms, list):
        raise CoachingInputError("invalid_trajectory", "Trajectory.t_ms must be a list")
    indices, window_start, window_end = _selected_indices(t_ms, start_ms, end_ms)

    arm_name = target_metric
    if arm_name in {"upper_arm_forward_deg", "upper_arm_trunk_deg"}:
        arm_values = data.get("upper_arm_trunk_deg") or [None] * len(t_ms)
        arm_conf = data.get("upper_arm_trunk_confidence") or data.get("confidence") or [0.0] * len(t_ms)
        arm_max, arm_quality, _ = _max_metric(list(arm_values), list(arm_conf), indices)
        target_metric_obj = _review_metric(
            arm_max,
            arm_quality,
            reason="arm_trunk_landmark_unavailable",
            evidence_id=f"a13-{data.get('trajectory_id', 'traj')}-arm",
        )
    else:
        raise CoachingInputError(
            "unsupported_review_target",
            "review_rep_from_vision supports upper_arm_trunk_deg/upper_arm_forward_deg",
        )

    trunk_values = data.get("trunk_from_vertical_deg") or [None] * len(t_ms)
    trunk_conf = data.get("trunk_confidence") or [0.0] * len(t_ms)
    trunk_max, trunk_quality, _ = _max_metric(list(trunk_values), list(trunk_conf), indices)
    visible_hip = trunk_max is not None
    if trunk_max is None and arm_max is None:
        target_metric_obj = _review_metric(
            None,
            0.0,
            reason="hip_landmark_occluded",
            evidence_id=f"a13-{data.get('trajectory_id', 'traj')}-arm",
        )
    lean_metric = _review_metric(
        trunk_max,
        trunk_quality,
        reason="hip_landmark_occluded",
        evidence_id=f"a13-{data.get('trajectory_id', 'traj')}-trunk",
    )

    if rom_result is not None:
        rom_data = _as_dict(rom_result, "A13 RomResult")
        rom_status = rom_data.get("status")
        rom_value = rom_data.get("rom")
        if rom_status in {"achieved", "below_target"} and is_finite_number(rom_value):
            rom_quality = _quality(rom_data.get("quality"), "RomResult.quality") or 0.0
            rom_metric = _review_metric(
                float(rom_value),
                rom_quality,
                evidence_id=f"a13rom-{rep_id}",
                unit=str(rom_data.get("unit") or "deg"),
            )
        else:
            rom_metric = _review_metric(
                None,
                0.0,
                reason=str(rom_data.get("reason") or "rom_result_unavailable"),
                evidence_id=f"a13rom-{rep_id}",
            )
    else:
        elbow_values = data.get("elbow_angle_deg") or [None] * len(t_ms)
        elbow_conf = data.get("elbow_confidence") or data.get("confidence") or [0.0] * len(t_ms)
        visible = [
            (float(elbow_values[i]), float(elbow_conf[i]) if is_finite_number(elbow_conf[i]) else 0.0)
            for i in indices
            if i < len(elbow_values) and is_finite_number(elbow_values[i])
        ]
        if len(visible) >= 2:
            values = [value for value, _ in visible]
            confs = [conf for _, conf in visible]
            rom_value = max(values) - min(values)
            rom_quality = float(min(confs)) if confs else 0.0
            rom_metric = _review_metric(
                rom_value,
                rom_quality,
                evidence_id=f"a13-{data.get('trajectory_id', 'traj')}-elbow",
            )
        else:
            rom_metric = _review_metric(
                None, 0.0, reason="elbow_landmark_occluded",
                evidence_id=f"a13-{data.get('trajectory_id', 'traj')}-elbow",
            )

    metrics = {
        target_metric: target_metric_obj,
        "trunk_lean_back_deg": lean_metric,
        "elbow_rom_deg": rom_metric,
    }
    if available_at_ms is None:
        available_at_ms = window_end
    available = _time(available_at_ms, "available_at_ms")
    event = _time(window_end, "window_end")
    if available < event:
        raise CoachingInputError("available_before_event", "available_at_ms must not precede the window end")
    rep: dict[str, Any] = {
        "rep_id": str(rep_id),
        "session_id": session_id if session_id is not None else data.get("session_id"),
        "subject_id": subject_id,
        "set_id": set_id,
        "event_version": event_version or f"{rep_id}@{revision}",
        "revision": int(revision),
        "event_time_ms": float(window_end),
        "available_at_ms": available,
        "valid": bool(valid),
        "prompted": bool(prompted),
        "visibility": {
            "hip": visible_hip,
            "elbow": rom_metric.get("status") == "available",
            **({"arm": True} if arm_max is not None else {}),
        },
        "metrics": metrics,
    }
    if conditions is not None:
        rep["conditions"] = dict(conditions)
    return rep


def bilateral_onset_evidence(
    result: Any,
    *,
    available_at_ms: float,
    evidence_id: str | None = None,
    conditions: Mapping[str, Any] | None = None,
    rep_id: str | None = None,
    quality: float | None = None,
    view_qualified: bool = False,
    amplitude_comparable: bool = False,
    event_time_ms: float | None = None,
) -> dict[str, Any]:
    """Adapt a real A15 ``DelayDecomposition`` to A16 onset-lag evidence.

    A15 supplies an uncertainty-gated claim but no 0..1 ``quality`` field;
    the caller must provide a quality value or the evidence stays gated.
    ``view_qualified`` / ``amplitude_comparable`` are explicit caller checks,
    required before the v0.4 'onset lag' prompt is actionable.
    """

    data = _as_dict(result, "A15 DelayDecomposition")
    differences = data.get("differences")
    onset: Mapping[str, Any] | None = None
    if isinstance(differences, Mapping) and isinstance(differences.get("onset"), Mapping):
        onset = differences["onset"]
    elif isinstance(data.get("onset"), Mapping):
        onset = data["onset"]
    claims = data.get("confirmed_claims") or []
    claim = onset.get("claim") if onset else None
    if claim not in {"left_started_later", "right_started_later"}:
        claim = next(
            (item for item in claims if item in {"left_started_later", "right_started_later"}),
            None,
        )
    difference = None
    if onset:
        raw_difference = onset.get("difference", onset.get("value"))
        if is_finite_number(raw_difference):
            difference = float(raw_difference)

    status_a16 = "available" if claim in {"left_started_later", "right_started_later"} and difference is not None else "unavailable"
    reason = None if status_a16 == "available" else "bilateral_onset_claim_missing"
    event = _time(event_time_ms if event_time_ms is not None else available_at_ms, "event_time_ms")
    available = _time(available_at_ms, "available_at_ms")
    if available < event:
        raise CoachingInputError("available_before_event", "available_at_ms must not precede event_time_ms")
    resolved_quality = _quality(quality, "bilateral evidence quality") if quality is not None else None

    payload: dict[str, Any] = {
        "claim": claim,
        "lagging_side": (
            "left" if claim == "left_started_later" else "right"
            if claim == "right_started_later"
            else None
        ),
        "onset_difference_ms": difference,
        "absolute_difference_ms": abs(difference) if difference is not None else None,
        "uncertainty_ms": onset.get("uncertainty") if onset else None,
        "interval": onset.get("interval") if onset else None,
        "left_id": data.get("left_id"),
        "right_id": data.get("right_id"),
        "group_event_id": data.get("group_event_id"),
        "pairing_version": data.get("pairing_version"),
        "view_qualified": bool(view_qualified),
        "amplitude_comparable": bool(amplitude_comparable),
        "interpretation_boundary": data.get("interpretation_boundary"),
        "evidence_reason": reason,
    }
    evidence: dict[str, Any] = {
        "evidence_id": evidence_id
        or _evidence_id(
            "a16ev-onset",
            {"claim": claim, "difference": difference, "group": data.get("group_event_id")},
        ),
        "kind": "bilateral_onset_lag",
        "status": status_a16,
        "quality": resolved_quality,
        "available_at_ms": available,
        "event_time_ms": event,
        "payload": payload,
    }
    if rep_id is not None:
        evidence["rep_id"] = str(rep_id)
    if conditions is not None:
        evidence["conditions"] = dict(conditions)
    return evidence


__all__ = [
    "bilateral_onset_evidence",
    "compensation_evidence",
    "review_rep_from_vision",
    "rom_evidence",
    "tempo_evidence",
]
