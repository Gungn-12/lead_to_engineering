"""Resolve turn candidates into provisional phases and named boundaries."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, Mapping

from .config import CLASS_NAMES, PhaseConfig, config_from_mapping
from .errors import PhaseInputError
from .nextrep import NextRepReference, validate_next_rep
from .signals import rep_identity, rep_interval
from .types import (
    BoundaryEstimate,
    PhaseInterval,
    PhaseResolution,
    RestIntervalView,
    TurnCandidate,
    TurnCandidates,
)
from .vision import evaluate_elbow_minimum


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _boundary_from_any(item: Any) -> BoundaryEstimate:
    if isinstance(item, BoundaryEstimate):
        return item
    if isinstance(item, Mapping):
        return BoundaryEstimate(
            name=str(item["name"]),
            time_ms=item.get("time_ms"),
            status=str(item.get("status", "unavailable")),
            reason=item.get("reason"),
            error_ms=item.get("error_ms"),
            confidence=item.get("confidence"),
            method=item.get("method"),
        )
    raise PhaseInputError("invalid_candidates", "extended boundary candidates are malformed")


def _available_boundary(
    name: str,
    time_ms: float,
    cfg: PhaseConfig,
    confidence: float | None,
    method: str,
) -> BoundaryEstimate:
    return BoundaryEstimate(
        name=name,
        time_ms=float(time_ms),
        status="available",
        reason=None,
        error_ms=float(cfg.boundary_error_ms),
        confidence=confidence,
        method=method,
    )


def _unavailable_boundary(name: str, reason: str) -> BoundaryEstimate:
    return BoundaryEstimate(
        name=name,
        time_ms=None,
        status="unavailable",
        reason=reason,
        error_ms=None,
        confidence=None,
        method=None,
    )


def _rep_boundary_error(rep: Any, name: str, default: float) -> float:
    value = _get(rep, name)
    if value is None or isinstance(value, bool):
        return float(default)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    return number if math.isfinite(number) and number >= 0 else float(default)


def _source_tuple(rep: Any) -> tuple[str, ...]:
    values = _get(rep, "source_ids", ()) or ()
    return tuple(dict.fromkeys(str(item) for item in values))


def _selected_source_ids(
    rep: Any, vision_eval: Any, vision_used: bool
) -> tuple[str, ...]:
    values = list(_source_tuple(rep))
    if vision_used and vision_eval is not None:
        values.extend(str(item) for item in getattr(vision_eval, "source_ids", ()) or ())
    return tuple(dict.fromkeys(values))


def _validate_candidate_identity(rep: Any, candidates: TurnCandidates, a: int, b: int) -> None:
    if candidates.start_ms != a or candidates.end_ms != b:
        raise PhaseInputError("candidate_rep_interval_mismatch", "candidates were computed for a different rep interval")
    identity = rep_identity(rep)
    for key in ("rep_id", "session_id", "set_id"):
        incoming = identity[key]
        stored = getattr(candidates, key)
        if incoming is not None and stored is not None and incoming != stored:
            raise PhaseInputError("candidate_rep_identity_mismatch", f"{key} differs between rep and candidates")
    incoming_revision = identity["revision"]
    if (
        incoming_revision is not None
        and candidates.revision is not None
        and incoming_revision != candidates.revision
    ):
        raise PhaseInputError(
            "candidate_rep_revision_mismatch",
            "candidates and rep carry different A09 source revisions",
        )


def _event_context(rep: Any, end_ms: int, identity: Mapping[str, Any]) -> dict[str, Any]:
    """Preserve A09-owned visibility/status provenance on every resolution."""

    raw_available = _get(rep, "available_at_ms")
    available_at: float | None = None
    if raw_available is not None:
        if isinstance(raw_available, bool):
            raise PhaseInputError("invalid_rep_available_time", "rep.available_at_ms must be numeric")
        try:
            available_at = float(raw_available)
        except (TypeError, ValueError) as exc:
            raise PhaseInputError(
                "invalid_rep_available_time", "rep.available_at_ms must be numeric"
            ) from exc
        if not math.isfinite(available_at):
            raise PhaseInputError("invalid_rep_available_time", "rep.available_at_ms must be finite")
        available_at = max(available_at, float(end_ms))
    status = _get(rep, "status")
    countable = _get(rep, "countable")
    return {
        "source_revision": identity["revision"],
        "source_status": str(status) if status is not None else None,
        "source_countable": countable if isinstance(countable, bool) else None,
        "available_at_ms": available_at,
    }


def _phase(
    phase_type: str,
    start_ms: float,
    end_ms: float,
    start_error_ms: float,
    end_error_ms: float,
    *,
    start_boundary: str | None,
    end_boundary: str | None,
    confidence: float | None,
    method: str | None,
    reason: str | None,
) -> PhaseInterval:
    return PhaseInterval(
        phase_type=phase_type,
        start_ms=float(start_ms),
        end_ms=float(end_ms),
        start_error_ms=float(start_error_ms),
        end_error_ms=float(end_error_ms),
        status="pending",
        reason=reason,
        start_boundary=start_boundary,
        end_boundary=end_boundary,
        confidence=confidence,
        method=method,
    )


def _pending_phase_reasons(
    phases: tuple[PhaseInterval, ...], reason: str
) -> tuple[PhaseInterval, ...]:
    """A01 requires a non-empty reason for every pending phase."""

    return tuple(replace(item, reason=item.reason or reason) for item in phases)


def _next_start(
    rep: Any,
    next_rep: Any,
    next_onset_ms: float | None,
    *,
    current_session: str | None = None,
) -> tuple[float | None, str | None, str | None, float, NextRepReference | None]:
    """Return onset, before_rep_id, reason, uncertainty and validated reference."""

    if next_rep is not None:
        reference = validate_next_rep(rep, next_rep, current_session=current_session)
        if next_onset_ms is not None and not math.isclose(
            reference.start_ms, float(next_onset_ms), abs_tol=1e-9
        ):
            raise PhaseInputError("next_onset_conflict", "next_rep.start_ms and next_onset_ms differ")
        return (
            reference.start_ms,
            reference.rep_id,
            None,
            _rep_boundary_error(next_rep, "start_uncertainty_ms", 0.0),
            reference,
        )
    if next_onset_ms is not None:
        number = _next_onset_value(next_onset_ms)
        return number, None, None, 0.0, None
    return None, None, "next_onset_not_observed", 0.0, None


def _next_onset_value(value: Any) -> float:
    if isinstance(value, bool):
        raise PhaseInputError("invalid_next_onset", "next_onset_ms must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_next_onset", "next_onset_ms must be numeric") from exc
    if not math.isfinite(number):
        raise PhaseInputError("invalid_next_onset", "next_onset_ms must be finite")
    return number


def resolve_phases(
    rep: Any,
    candidates: TurnCandidates,
    predicted_class: str | None = None,
    vision: Any = None,
    *,
    next_rep: Any = None,
    next_onset_ms: float | None = None,
    revision: int | None = None,
    supersedes_revision: int | None = None,
    config: PhaseConfig | Mapping[str, Any] | None = None,
) -> PhaseResolution:
    """Resolve a reviewed candidate result into pending phases and boundaries.

    ``predicted_class`` is the A10 hand-off (one of the five classes or
    ``None``).  Only confirmed ``curl`` may use ``vision``; the A13 elbow
    minimum takes priority over IMU turn candidates when it is qualified.
    ``next_rep``/``next_onset_ms`` optionally supply the A09-owned next onset
    needed to close the bottom wait; without it the wait stays pending.

    The return type is :class:`PhaseResolution`.  A11 owns phases/boundaries
    and revision numbers; A09 owns repetition identity/count.  There is no
    state in this pure function.  Use :class:`PhaseLedger` for dedupe/order.
    """

    cfg = config_from_mapping(config) if not isinstance(config, PhaseConfig) else config
    if predicted_class is not None and predicted_class not in CLASS_NAMES:
        raise PhaseInputError("invalid_predicted_class", f"predicted_class must be one of {CLASS_NAMES} or None")
    if not isinstance(candidates, TurnCandidates):
        raise PhaseInputError("invalid_candidates", "candidates must be the return value of turn_candidates")
    a, b = rep_interval(rep)
    _validate_candidate_identity(rep, candidates, a, b)
    identity = rep_identity(rep)
    event_context = _event_context(rep, b, identity)
    if revision is None:
        phase_revision = max(1, identity["revision"] or 1)
    elif isinstance(revision, bool) or int(revision) != revision or int(revision) < 1:
        raise PhaseInputError("invalid_revision", "phase revision must be an integer >= 1")
    else:
        phase_revision = int(revision)
    if supersedes_revision is not None:
        if isinstance(supersedes_revision, bool) or int(supersedes_revision) < 1:
            raise PhaseInputError("invalid_supersedes_revision", "supersedes_revision must be >= 1")
        supersedes_revision = int(supersedes_revision)
    reasons: list[str] = []
    rep_sources = _source_tuple(rep)
    candidates_by_name = {candidate.name: candidate for candidate in candidates.candidates}

    chosen: TurnCandidate | None = None
    selected_method: str | None = None
    vision_used = False
    vision_eval = None
    if predicted_class == "curl":
        vision_eval = evaluate_elbow_minimum(vision, rep, predicted_class=predicted_class, cfg=cfg)
        if vision_eval.candidate is not None:
            chosen = vision_eval.candidate
            selected_method = chosen.method or "a13_elbow_angle_minimum"
            vision_used = True
        elif vision is not None:
            reasons.append(vision_eval.reason or "vision_unavailable")
        else:
            reasons.append("vision_unavailable")
    elif vision is not None:
        reasons.append("vision_ignored_predicted_class_not_curl")

    if chosen is None and candidates.preferred is not None:
        candidate = candidates_by_name.get(candidates.preferred)
        if candidate is not None and candidate.available and candidate.time_ms is not None:
            chosen = candidate
            selected_method = candidate.method
    if chosen is None:
        for candidate in candidates.candidates:
            if candidate.available and candidate.time_ms is not None and candidate.name == "adaptive_axis_plus_flex":
                chosen = candidate
                selected_method = candidate.method
                break
    if chosen is None:
        reasons.extend(candidates.reasons)
        if candidates.strategy == "extended" and candidates.extended:
            raw = candidates.extended.get("boundaries", ())
            boundaries = tuple(_boundary_from_any(item) for item in raw)
        else:
            boundaries = ()
        if candidates.grid.imu_status == "incomplete":
            status = "incomplete"
        elif candidates.status in {"axis_degenerate", "incomplete", "unavailable"}:
            status = candidates.status
        elif candidates.axis.status == "degenerate":
            status = "axis_degenerate"
        elif candidates.strategy == "extended" and candidates.axis.status == "available":
            status = "unknown"
        else:
            status = "unknown"
        deduped = tuple(dict.fromkeys(reasons or candidates.reasons or ("no_turn_candidate",)))
        return PhaseResolution(
            strategy=candidates.strategy,
            rep_id=identity["rep_id"],
            session_id=identity["session_id"],
            set_id=identity["set_id"],
            revision=phase_revision,
            supersedes_revision=supersedes_revision,
            start_ms=a,
            end_ms=b,
            status=status,
            reason=deduped[0] if deduped else None,
            reasons=deduped,
            method=None,
            confidence=None,
            turn_time_ms=None,
            turn_candidate=None,
            boundaries=boundaries,
            phases=(),
            rest_interval=None,
            four_stage_complete=False,
            diagnostics={
                "candidate_status": candidates.status,
                "candidate_reasons": list(candidates.reasons),
                "selected_candidate": None,
                "vision": None if vision_eval is None else vision_eval.to_dict(),
                "vision_requested": predicted_class == "curl",
                "vision_used": False,
                "selected_turn_method": None,
                "source_ids": list(rep_sources),
                "quality": None,
            },
            source_ids=rep_sources,
            quality=None,
            **event_context,
        )

    assert chosen.time_ms is not None
    turn_time = float(chosen.time_ms)
    if not (float(a) <= turn_time < float(b)):
        raise PhaseInputError("turn_outside_rep", "selected turn must lie inside [start_ms,end_ms)")
    selected_sources = _selected_source_ids(rep, vision_eval, vision_used)
    diagnostics: dict[str, Any] = {
        "candidate_status": candidates.status,
        "candidate_reasons": list(candidates.reasons),
        "selected_candidate": chosen.to_dict(),
        "vision": None if vision_eval is None else vision_eval.to_dict(),
        "vision_requested": predicted_class == "curl",
        "vision_used": vision_used,
        "selected_turn_method": selected_method,
        "revision": phase_revision,
        "supersedes_revision": supersedes_revision,
        "source_ids": list(selected_sources),
        "quality": float(chosen.confidence) if chosen.confidence is not None else None,
    }
    if candidates.strategy == "historical":
        turn_error = (
            cfg.vision_boundary_error_ms if vision_used else cfg.boundary_error_ms
        )
        turn_boundary = BoundaryEstimate(
            name="turn",
            time_ms=turn_time,
            status="available",
            reason=None,
            error_ms=turn_error,
            confidence=chosen.confidence,
            method=selected_method,
        )
        phases: list[PhaseInterval] = []
        start_error = _rep_boundary_error(rep, "start_uncertainty_ms", cfg.boundary_error_ms)
        end_error = _rep_boundary_error(rep, "end_uncertainty_ms", cfg.boundary_error_ms)
        if turn_time > a:
            phases.append(
                _phase(
                    "concentric",
                    a,
                    turn_time,
                    start_error,
                    turn_error,
                    start_boundary="rep_start",
                    end_boundary="turn",
                    confidence=chosen.confidence,
                    method=selected_method,
                    reason=None,
                )
            )
        if turn_time < b:
            phases.append(
                _phase(
                    "eccentric",
                    turn_time,
                    b,
                    turn_error,
                    end_error,
                    start_boundary="turn",
                    end_boundary="rep_end",
                    confidence=chosen.confidence,
                    method=selected_method,
                    reason=None,
                )
            )
        status = "available"
        extra_reasons: list[str] = []
        if vision_used:
            status = "pending"
            extra_reasons.append("vision_elbow_minimum_uncalibrated")
        elif predicted_class == "curl":
            status = "pending"
        if candidates.grid.flex_status != "available":
            status = "pending"
            extra_reasons.extend(r for r in candidates.reasons if r not in reasons)
        if chosen.name == "axis":
            status = "pending"
            extra_reasons.append("flex_unavailable_axis_only")
        if candidates.status in {"incomplete", "unavailable", "axis_degenerate"}:
            if not vision_used:
                status = candidates.status
        if vision_used and vision_eval is not None and not vision_eval.break_metadata_present:
            extra_reasons.append("vision_break_metadata_absent")
        all_reasons = tuple(dict.fromkeys([*reasons, *extra_reasons, *candidates.reasons]))
        return PhaseResolution(
            strategy="historical",
            rep_id=identity["rep_id"],
            session_id=identity["session_id"],
            set_id=identity["set_id"],
            revision=phase_revision,
            supersedes_revision=supersedes_revision,
            start_ms=a,
            end_ms=b,
            status=status,
            reason=all_reasons[0] if all_reasons else None,
            reasons=all_reasons,
            method=selected_method,
            confidence=chosen.confidence,
            turn_time_ms=turn_time,
            turn_candidate=chosen.name,
            boundaries=(turn_boundary,),
            phases=_pending_phase_reasons(
                tuple(phases), all_reasons[0] if all_reasons else "historical_phase_awaiting_confirmation"
            ),
            rest_interval=None,
            four_stage_complete=False,
            diagnostics={**diagnostics, "mode": "historical_single_turn_offline_only"},
            source_ids=selected_sources,
            quality=chosen.confidence,
            **event_context,
        )

    # Extended four-boundary route.
    raw_boundaries = candidates.extended.get("boundaries", ())
    boundary_map = {item.name: item for item in (_boundary_from_any(raw) for raw in raw_boundaries)}
    for name in ("up_end", "top_leave", "down_end", "next_onset"):
        boundary_map.setdefault(name, _unavailable_boundary(name, "extended_boundary_missing"))
    if vision_used:
        up = boundary_map["up_end"].time_ms
        leave = boundary_map["top_leave"].time_ms
        tolerance = float(cfg.boundary_error_ms)
        if up is None or leave is None or not (up - tolerance <= turn_time <= leave + tolerance):
            boundary_map["up_end"] = _available_boundary(
                "up_end", turn_time, cfg, chosen.confidence, "a13_elbow_angle_minimum"
            )
            boundary_map["top_leave"] = _available_boundary(
                "top_leave", turn_time, cfg, chosen.confidence, "a13_elbow_angle_minimum"
            )
            boundary_map["down_end"] = _unavailable_boundary(
                "down_end", "vision_turn_requires_independent_bottom_closure"
            )
            boundary_map["next_onset"] = _unavailable_boundary(
                "next_onset", "vision_turn_requires_independent_bottom_closure"
            )
        else:
            down = boundary_map["down_end"].time_ms
            if down is not None and down <= turn_time:
                boundary_map["down_end"] = _unavailable_boundary("down_end", "down_end_before_vision_turn")
                boundary_map["next_onset"] = _unavailable_boundary("next_onset", "bottom_closure_unavailable")
    # Fill a missing next onset only from explicit A09-owned next event input.
    supplied_next, before_rep_id, next_reason, next_uncertainty, next_reference = _next_start(
        rep,
        next_rep,
        next_onset_ms,
        current_session=identity["session_id"] or candidates.session_id,
    )
    current_next = boundary_map["next_onset"].time_ms
    if supplied_next is not None:
        if supplied_next <= a or supplied_next < b:
            raise PhaseInputError("invalid_next_onset", "next onset must be at or after rep end")
        availability = [float(b), float(supplied_next)]
        if event_context["available_at_ms"] is not None:
            availability.append(float(event_context["available_at_ms"]))
        if next_reference is not None:
            availability.append(float(next_reference.available_at_ms))
        event_context["available_at_ms"] = max(availability)
        if current_next is None or next_rep is not None or next_onset_ms is not None:
            if next_rep is not None or next_onset_ms is not None:
                boundary_map["next_onset"] = BoundaryEstimate(
                    name="next_onset",
                    time_ms=float(supplied_next),
                    status="available",
                    reason=None,
                    error_ms=float(next_uncertainty or cfg.boundary_error_ms),
                    confidence=None,
                    method="a09_next_rep_start" if next_rep is not None else "caller_next_onset_ms",
                )
    elif current_next is None:
        reasons.append(next_reason or "next_onset_not_observed")

    ordered_names = ("up_end", "top_leave", "down_end", "next_onset")
    boundaries = tuple(boundary_map[name] for name in ordered_names)
    values = {item.name: item.time_ms for item in boundaries}
    complete_order = (
        values["up_end"] is not None
        and values["top_leave"] is not None
        and values["down_end"] is not None
        and values["next_onset"] is not None
        and a <= float(values["up_end"]) <= float(values["top_leave"])
        < float(values["down_end"]) <= float(values["next_onset"])
    )
    flex_gate = candidates.grid.flex_status == "available"
    a04_conflict = any(
        "a04_bottom_release_conflict" in str(reason) for reason in candidates.reasons
    )
    four_stage_complete = bool(complete_order and flex_gate and not a04_conflict)
    phases = []
    start_error = _rep_boundary_error(rep, "start_uncertainty_ms", cfg.boundary_error_ms)
    if values["up_end"] is not None and values["up_end"] > a:
        up_boundary = boundary_map["up_end"]
        phases.append(
            _phase(
                "concentric",
                a,
                float(values["up_end"]),
                start_error,
                up_boundary.error_ms or cfg.boundary_error_ms,
                start_boundary="rep_start",
                end_boundary="up_end",
                confidence=up_boundary.confidence,
                method=up_boundary.method or selected_method,
                reason=None,
            )
        )
    plateau = candidates.extended.get("plateau") if isinstance(candidates.extended, Mapping) else None
    plateau_status = plateau.get("status") if isinstance(plateau, Mapping) else None
    if (
        values["up_end"] is not None
        and values["top_leave"] is not None
        and float(values["top_leave"]) > float(values["up_end"])
        and plateau_status in {"signal_heuristic", "supported_by_a04"}
    ):
        up_boundary = boundary_map["up_end"]
        leave_boundary = boundary_map["top_leave"]
        phases.append(
            _phase(
                "top_hold",
                float(values["up_end"]),
                float(values["top_leave"]),
                up_boundary.error_ms or cfg.boundary_error_ms,
                leave_boundary.error_ms or cfg.boundary_error_ms,
                start_boundary="up_end",
                end_boundary="top_leave",
                confidence=leave_boundary.confidence,
                method=leave_boundary.method or selected_method,
                reason=None,
            )
        )
    if (
        values["top_leave"] is not None
        and values["down_end"] is not None
        and float(values["down_end"]) > float(values["top_leave"])
    ):
        leave_boundary = boundary_map["top_leave"]
        down_boundary = boundary_map["down_end"]
        phases.append(
            _phase(
                "eccentric",
                float(values["top_leave"]),
                float(values["down_end"]),
                leave_boundary.error_ms or cfg.boundary_error_ms,
                down_boundary.error_ms or cfg.boundary_error_ms,
                start_boundary="top_leave",
                end_boundary="down_end",
                confidence=down_boundary.confidence,
                method=down_boundary.method or selected_method,
                reason=None,
            )
        )
    # A valid curl-only elbow replacement can still give a coarse two-phase
    # split when the IMU axis is gone and no independent bottom closure exists.
    coarse_vision_fallback = False
    if vision_used and values["down_end"] is None and a < turn_time < b:
        phases = [
            _phase(
                "concentric",
                a,
                turn_time,
                start_error,
                cfg.vision_boundary_error_ms,
                start_boundary="rep_start",
                end_boundary="turn",
                confidence=chosen.confidence,
                method="a13_elbow_angle_minimum",
                reason=None,
            ),
            _phase(
                "eccentric",
                turn_time,
                b,
                cfg.vision_boundary_error_ms,
                _rep_boundary_error(rep, "end_uncertainty_ms", cfg.boundary_error_ms),
                start_boundary="turn",
                end_boundary="rep_end",
                confidence=chosen.confidence,
                method="a13_elbow_angle_minimum",
                reason=None,
            ),
        ]
        coarse_vision_fallback = True
    rest: RestIntervalView | None = None
    if values["down_end"] is None:
        if values["next_onset"] is not None and not coarse_vision_fallback:
            reasons.append("rest_start_unavailable")
    else:
        rest_start = float(values["down_end"])
        down_boundary = boundary_map["down_end"]
        if values["next_onset"] is None:
            rest = RestIntervalView(
                start_ms=rest_start,
                end_ms=None,
                start_error_ms=down_boundary.error_ms or cfg.boundary_error_ms,
                end_error_ms=None,
                status="pending",
                reason="next_onset_not_observed",
                after_rep_id=identity["rep_id"],
                before_rep_id=before_rep_id,
                confidence=None,
                method="pending_bottom_wait",
            )
        elif float(values["next_onset"]) > rest_start:
            next_boundary = boundary_map["next_onset"]
            rest = RestIntervalView(
                start_ms=rest_start,
                end_ms=float(values["next_onset"]),
                start_error_ms=down_boundary.error_ms or cfg.boundary_error_ms,
                end_error_ms=next_boundary.error_ms or cfg.boundary_error_ms,
                status="pending",
                reason=None,
                after_rep_id=identity["rep_id"],
                before_rep_id=before_rep_id,
                confidence=next_boundary.confidence,
                method=next_boundary.method,
            )

    a04 = candidates.extended.get("a04_crosscheck") if isinstance(candidates.extended, Mapping) else None
    if plateau_status == "signal_heuristic":
        if isinstance(a04, Mapping) and a04.get("supports_top_hold"):
            pass
        elif isinstance(a04, Mapping) and a04.get("conflict"):
            reasons.append("a04_bottom_release_conflict")
        else:
            reasons.append("a04_crosscheck_not_available")
    all_reasons = list(dict.fromkeys([*reasons, *candidates.reasons]))
    if candidates.grid.flex_status != "available":
        all_reasons.extend(
            r for r in candidates.reasons if "flex" in str(r) and r not in all_reasons
        )
    if not four_stage_complete:
        for name in ordered_names:
            item = boundary_map[name]
            if item.time_ms is None and item.reason and item.reason not in all_reasons:
                all_reasons.append(item.reason)
    if coarse_vision_fallback:
        all_reasons.append("vision_replacement_coarse_only_bottom_unclosed")
    if vision_used:
        all_reasons.append("vision_elbow_minimum_uncalibrated")
        if vision_eval is not None and not vision_eval.break_metadata_present:
            all_reasons.append("vision_break_metadata_absent")
    if not complete_order and candidates.strategy == "extended" and chosen.name != "vision_elbow_minimum":
        pass
    if candidates.grid.imu_status == "incomplete":
        status = "incomplete"
    elif candidates.axis.status == "degenerate" and not vision_used:
        status = "axis_degenerate"
    elif predicted_class == "curl" and not vision_used and four_stage_complete:
        status = "pending"
    elif four_stage_complete and not any(
        reason in all_reasons
        for reason in ("a04_crosscheck_not_available", "a04_bottom_release_conflict")
    ):
        status = "available"
    elif chosen is None:
        status = "unknown"
    else:
        status = "pending"
    if candidates.axis.status == "degenerate" and vision_used:
        all_reasons.append("vision_replacement_for_axis_degenerate")
    if not all_reasons:
        all_reasons.append("extended_four_stage_candidate_unvalidated")
    # Return the possibly overridden boundaries, not the stale tuple in `boundaries`.
    final_boundaries = tuple(boundary_map[name] for name in ordered_names)
    diagnostics.update(
        {
            "selected_turn_method": selected_method,
            "a04_crosscheck": a04,
            "plateau": plateau,
            "extended": candidates.extended,
            "vision_used": vision_used,
            "vision_replacement_for_axis_degenerate": bool(
                candidates.axis.status == "degenerate" and vision_used
            ),
            "coarse_vision_fallback": coarse_vision_fallback,
            "boundary_order_complete": complete_order,
            "flex_gate": flex_gate,
        }
    )
    return PhaseResolution(
        strategy="extended",
        rep_id=identity["rep_id"],
        session_id=identity["session_id"],
        set_id=identity["set_id"],
        revision=phase_revision,
        supersedes_revision=supersedes_revision,
        start_ms=a,
        end_ms=b,
        status=status,
        reason=all_reasons[0] if all_reasons else None,
        reasons=tuple(all_reasons),
        method=selected_method,
        confidence=chosen.confidence,
        turn_time_ms=turn_time,
        turn_candidate=chosen.name,
        boundaries=final_boundaries,
        phases=_pending_phase_reasons(
            tuple(phases), all_reasons[0] if all_reasons else "phase_awaiting_confirmation"
        ),
        rest_interval=rest,
        four_stage_complete=four_stage_complete,
        diagnostics=diagnostics,
        source_ids=selected_sources,
        quality=chosen.confidence,
        **event_context,
        next_rep_ref=None if next_reference is None else next_reference.to_dict(),
    )


__all__ = ["resolve_phases"]
