"""A14 ``assess_tempo(rep, goal, reference)`` — target-tempo deviation.

Time-only entry: it never emits m/s.  It reads A11 phase intervals (concentric,
eccentric, optional top_hold / bottom_hold from an A11 rest interval) and the
caller's explicit target-tempo four-tuple.  A bare ``2-1-3-0`` string is never
interpreted by position: the caller must also give ``tempo_order`` and
``unit``.

If a velocity-loss result and a same-phase MDF trend are supplied the result
also carries the gated *fatigue candidate* state (see ``candidate.py``).  It
never outputs a fatigue percentage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from .candidate import decide_fatigue_candidate
from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    PerformanceConfig,
    load_config,
)
from .reference import base_trace, read_reference
from .types import (
    MetricValue,
    TempoAssessment,
    TempoPhaseDeviation,
)
from .util import get_field, is_number
from .windows import (
    TEMPO_ORDER,
    canonical_phase_name,
    extract_phase_map,
)

_UNIT_SUFFIX = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*(ms|s)\s*$", re.IGNORECASE)
_UNSIGNED_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class TempoGoal:
    durations_ms: Mapping[str, float]
    active_slowdown: bool
    unit: str | None
    order: tuple[str, ...] | None
    canonical_text: str


def _container_flags(container: Any) -> tuple[bool, Any, Any]:
    if not isinstance(container, Mapping):
        return False, None, None
    active = False
    raw_active = container.get("active_slowdown")
    if isinstance(raw_active, bool):
        active = raw_active
    raw_instruction = container.get("active_slowdown_instruction")
    if isinstance(raw_instruction, bool):
        active = raw_instruction
    for key in ("user_intent", "intent", "instruction", "goal_mode", "mode"):
        text = container.get(key)
        if isinstance(text, str):
            low = text.strip().lower()
            if "active_slow" in low or low in {"slow_down", "sloweccentric", "slow_eccentric"}:
                active = True
            if "主动慢放" in text or "主动慢速" in text:
                active = True
    order = container.get("tempo_order", container.get("order"))
    unit = container.get("unit", container.get("tempo_unit", container.get("target_tempo_unit")))
    return active, order, unit


def _unit_from_text(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    low = text.strip().lower()
    if low in {"ms", "millisecond", "milliseconds"}:
        return "ms"
    if low in {"s", "sec", "second", "seconds"}:
        return "s"
    return None


def _to_ms(value: float, unit: str | None) -> float:
    if unit == "ms":
        return float(value)
    if unit == "s":
        return float(value) * 1000.0
    raise ValueError("unit")


def _parse_with_unit(raw: Any, default_unit: str | None) -> tuple[float | None, str | None]:
    """Return (milliseconds, reason)."""

    if is_number(raw):
        if default_unit is None:
            return None, "tempo_unit_missing"
        return _to_ms(float(raw), default_unit), None
    if isinstance(raw, str):
        match = _UNIT_SUFFIX.match(raw)
        if match:
            value = float(match.group(1))
            unit = _unit_from_text(match.group(2))
            return _to_ms(value, unit), None
        try:
            number = float(raw.strip())
        except ValueError:
            return None, "invalid_tempo_duration"
        if default_unit is None:
            return None, "tempo_unit_missing"
        return _to_ms(number, default_unit), None
    return None, "invalid_tempo_duration"


def _finish_goal(
    raw_durations: Mapping[str, float],
    *,
    active_slowdown: bool,
    unit: str | None,
    order: tuple[str, ...] | None,
) -> tuple[TempoGoal | None, str | None]:
    durations: dict[str, float] = {}
    for phase in TEMPO_ORDER:
        if phase not in raw_durations:
            return None, "tempo_tuple_incomplete"
        value = raw_durations[phase]
        if not is_number(value) or float(value) < 0.0:
            return None, "invalid_tempo_duration"
        durations[phase] = float(value)
    text = "|".join(
        f"{phase}={durations[phase]:g}ms" for phase in TEMPO_ORDER
    )
    return (
        TempoGoal(
            durations_ms=durations,
            active_slowdown=bool(active_slowdown),
            unit=unit,
            order=order,
            canonical_text=text,
        ),
        None,
    )


def _parse_labeled_text(text: str, default_unit: str | None) -> tuple[dict[str, float] | None, str | None]:
    tokens = [token.strip() for token in re.split(r"[|;]", text) if token.strip()]
    durations: dict[str, float] = {}
    for token in tokens:
        if "=" not in token:
            return None, "invalid_tempo_goal"
        key_text, value_text = token.split("=", 1)
        phase = canonical_phase_name(key_text.strip())
        if phase is None:
            return None, "invalid_tempo_phase"
        if phase in durations:
            return None, "tempo_order_duplicate"
        value_ms, reason = _parse_with_unit(value_text.strip(), default_unit)
        if reason:
            return None, reason
        durations[phase] = value_ms  # type: ignore[assignment]
    return durations, None


def _parse_phase_mapping(spec: Mapping[str, Any], default_unit: str | None) -> tuple[dict[str, float] | None, str | None]:
    durations: dict[str, float] = {}
    explicit_any = False
    for key, value in spec.items():
        if not isinstance(key, str):
            continue
        low = key.strip().lower()
        unit: str | None = None
        if low.endswith("_ms"):
            phase_key, unit = low[:-3], "ms"
        elif low.endswith("_s"):
            phase_key, unit = low[:-2], "s"
        else:
            phase_key = low
        phase = canonical_phase_name(phase_key)
        if phase is None:
            continue
        if not is_number(value):
            if unit is not None:
                return None, "invalid_tempo_duration"
            continue
        explicit_any = True
        chosen_unit = unit or default_unit
        if chosen_unit is None:
            return None, "tempo_unit_missing"
        if phase in durations:
            return None, "tempo_order_duplicate"
        durations[phase] = _to_ms(float(value), chosen_unit)
    if not explicit_any:
        return None, "invalid_tempo_goal"
    return durations, None


def parse_tempo_goal(goal: Any) -> tuple[TempoGoal | None, str | None]:
    """Parse the caller's target tempo goal into ms per canonical phase."""

    if goal is None:
        return None, "goal_missing"

    if isinstance(goal, str):
        container: Mapping[str, Any] = {}
        spec: Any = goal
    elif isinstance(goal, Mapping):
        container = goal
        if "target_tempo" in goal and goal.get("target_tempo") is not None:
            spec = goal.get("target_tempo")
        elif "tempo" in goal and goal.get("tempo") is not None:
            spec = goal.get("tempo")
        else:
            spec = goal
    else:
        return None, "invalid_tempo_goal"

    active, raw_order, raw_unit = _container_flags(container)
    unit = _unit_from_text(raw_unit)

    order: tuple[str, ...] | None = None
    if raw_order is not None:
        if not isinstance(raw_order, (list, tuple)) or len(raw_order) != 4:
            return None, "invalid_tempo_order"
        canon_order = tuple(canonical_phase_name(str(item)) for item in raw_order)
        if any(item is None for item in canon_order):
            return None, "invalid_tempo_phase"
        if len(set(canon_order)) != 4:
            return None, "tempo_order_duplicate"
        order = canon_order  # type: ignore[assignment]

    if isinstance(spec, Mapping):
        if "order" in spec or "values" in spec or "durations" in spec or "seconds" in spec:
            spec_order = spec.get("order", raw_order)
            if spec_order is None:
                return None, "tempo_order_missing"
            if not isinstance(spec_order, (list, tuple)) or len(spec_order) != 4:
                return None, "invalid_tempo_order"
            canon_order = tuple(canonical_phase_name(str(item)) for item in spec_order)
            if any(item is None for item in canon_order):
                return None, "invalid_tempo_phase"
            if len(set(canon_order)) != 4:
                return None, "tempo_order_duplicate"
            order = canon_order  # type: ignore[assignment]
            unit_spec = _unit_from_text(spec.get("unit", raw_unit))
            if unit_spec is None:
                return None, "tempo_unit_missing"
            values = spec.get("values", spec.get("durations", spec.get("seconds")))
            if not isinstance(values, (list, tuple)) or len(values) != 4:
                return None, "tempo_tuple_incomplete"
            durations: dict[str, float] = {}
            for phase, raw_value in zip(order, values):
                if not is_number(raw_value) or float(raw_value) < 0.0:
                    return None, "invalid_tempo_duration"
                durations[phase] = _to_ms(float(raw_value), unit_spec)
            return _finish_goal(
                durations, active_slowdown=active, unit=unit_spec, order=order
            )

        phase_durations, reason = _parse_phase_mapping(spec, unit)
        if reason:
            return None, reason
        return _finish_goal(
            phase_durations or {},
            active_slowdown=active,
            unit=unit,
            order=order,
        )

    if isinstance(spec, str):
        text = spec.strip()
        if not text:
            return None, "invalid_tempo_goal"
        if "=" in text:
            parsed, reason = _parse_labeled_text(text, unit)
            if reason:
                return None, reason
            return _finish_goal(
                parsed or {}, active_slowdown=active, unit=unit, order=order
            )
        numbers = _UNSIGNED_NUMBER.findall(text)
        if len(numbers) != 4:
            return None, "tempo_tuple_incomplete"
        if order is None:
            return None, "tempo_order_missing"
        unit_spec = unit
        if unit_spec is None:
            return None, "tempo_unit_missing"
        values: dict[str, float] = {}
        for phase, token in zip(order, numbers):
            number = float(token)
            if number < 0:
                return None, "invalid_tempo_duration"
            values[phase] = _to_ms(number, unit_spec)
        return _finish_goal(values, active_slowdown=active, unit=unit_spec, order=order)

    return None, "invalid_tempo_goal"


def _identity(rep: Any) -> dict[str, Any]:
    rep_id = get_field(rep, "rep_id", None)
    if rep_id is None:
        rep_id = get_field(rep, "id", None)
    session_id = get_field(rep, "session_id", None)
    set_id = get_field(rep, "set_id", None)
    revision = get_field(rep, "revision", None)
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)):
        revision = None
    return {
        "rep_id": None if rep_id is None else str(rep_id),
        "session_id": None if session_id is None else str(session_id),
        "set_id": None if set_id is None else str(set_id),
        "revision": revision,
    }


def _sequence_strings(value: Any) -> tuple[str, ...]:
    if isinstance(value, str) or value is None:
        return ()
    try:
        return tuple(str(x) for x in value)
    except TypeError:
        return ()


def _rom_context(rom: Any) -> dict[str, Any] | None:
    if rom is None:
        return None
    keys = (
        "rep_id",
        "status",
        "count_class",
        "reason",
        "rom",
        "unit",
        "coverage",
        "quality",
        "target_id",
        "n_frames",
        "n_visible",
    )
    out: dict[str, Any] = {}
    for key in keys:
        value = get_field(rom, key, None)
        if value is not None:
            out[key] = value
    measured = get_field(rom, "measured", None)
    if isinstance(measured, Mapping):
        out["measured"] = {str(k): measured[k] for k in measured}
    sources = _sequence_strings(get_field(rom, "source_ids", None))
    if sources:
        out["source_ids"] = list(sources)
    return out


def assess_tempo(
    rep: Any,
    goal: Any,
    reference: Any,
    *,
    velocity: Any = None,
    mdf_trend: Any = None,
    emg_clean: bool | None = None,
    confounders: Any = None,
    rom: Any = None,
    config: PerformanceConfig | None = None,
) -> TempoAssessment:
    """Assess per-phase duration deviation from an explicit target tempo.

    Parameters
    ----------
    rep:
        A11 ``PhaseResolution``/``to_dict`` or a mapping carrying ``phases``
        (``phase_type,start_ms,end_ms``; optional ``rest_interval`` for
        ``bottom_hold``).  Phase times are session milliseconds and windows
        are [start, end).  Optional identity: ``rep_id/session_id/set_id/
        revision``.
    goal:
        Explicit target-tempo four-tuple.  Accepted: labelled A16 string
        (``concentric=2000ms|eccentric=3000ms|top=0ms|bottom=0ms``), a
        mapping with ``_ms``/``_s`` phase keys, an ordered
        ``order``+``values``+``unit`` mapping, or a bare fourth-tuple string
        only with an explicit ``tempo_order`` and ``unit``.  Optional
        ``active_slowdown`` (bool) switches the goal to active slow-down mode.
    reference:
        The one A16 frozen ``ReferenceSnapshot`` (or its
        ``to_a00_context()`` / ``to_dict()`` mapping).  Read only.
    velocity, mdf_trend, emg_clean, confounders:
        Optional evidence for the fatigue-candidate gate.  They never alter
        the per-phase tempo deviation.
    rom:
        Optional A13 ``RomResult`` context (echoed, never recomputed).

    Returns
    -------
    TempoAssessment
        ``phase_deviations`` for all four canonical phases with
        ``deviation_ms = observed_ms - target_ms`` and signed
        ``deviation_pct`` (null for a zero target duration).  No m/s field.
    """

    cfg = config or load_config()
    view = read_reference(reference)
    goal_obj, goal_reason = parse_tempo_goal(goal)
    identity = _identity(rep)

    source_ids = _sequence_strings(get_field(rep, "source_ids", None))

    phase_map = extract_phase_map(rep) if rep is not None else {}

    deviations: list[TempoPhaseDeviation] = []
    available_count = 0
    first_reason: str | None = None
    confidences: list[float] = []

    if goal_obj is not None:
        for phase in TEMPO_ORDER:
            target_ms = float(goal_obj.durations_ms[phase])
            obs = phase_map.get(phase)
            if obs is None:
                deviations.append(
                    TempoPhaseDeviation(
                        phase=phase,
                        target_ms=target_ms,
                        observed_ms=None,
                        deviation_ms=None,
                        deviation_pct=None,
                        deviation_pct_reason=None,
                        status="unavailable",
                        reason="phase_missing",
                    )
                )
                if first_reason is None:
                    first_reason = "phase_missing"
                continue
            phase_status = obs.get("status")
            if phase_status in {"unavailable", "invalid", "rejected", "superseded"}:
                deviations.append(
                    TempoPhaseDeviation(
                        phase=phase,
                        target_ms=target_ms,
                        observed_ms=None,
                        deviation_ms=None,
                        deviation_pct=None,
                        deviation_pct_reason=None,
                        status="unavailable",
                        reason="phase_unavailable",
                        phase_status=phase_status,
                        phase_start_ms=obs["start_ms"],
                        phase_end_ms=obs["end_ms"],
                    )
                )
                if first_reason is None:
                    first_reason = "phase_unavailable"
                continue
            start = float(obs["start_ms"])
            end = float(obs["end_ms"])
            if end < start:
                deviations.append(
                    TempoPhaseDeviation(
                        phase=phase,
                        target_ms=target_ms,
                        observed_ms=None,
                        deviation_ms=None,
                        deviation_pct=None,
                        deviation_pct_reason=None,
                        status="unavailable",
                        reason="invalid_phase_interval",
                        phase_status=phase_status,
                        phase_start_ms=start,
                        phase_end_ms=end,
                    )
                )
                if first_reason is None:
                    first_reason = "invalid_phase_interval"
                continue
            observed = float(end - start)
            deviation = observed - target_ms
            if target_ms > cfg.zero_duration_epsilon_ms:
                pct = deviation / target_ms * 100.0
                pct_reason = None
            else:
                pct = None
                pct_reason = "zero_target_duration"
            deviations.append(
                TempoPhaseDeviation(
                    phase=phase,
                    target_ms=target_ms,
                    observed_ms=observed,
                    deviation_ms=deviation,
                    deviation_pct=pct,
                    deviation_pct_reason=pct_reason,
                    status="available",
                    reason=None,
                    phase_status=phase_status,
                    phase_start_ms=start,
                    phase_end_ms=end,
                )
            )
            available_count += 1
            if obs.get("confidence") is not None:
                confidences.append(float(obs["confidence"]))

    reasons: list[str] = []
    if goal_reason:
        reasons.append(goal_reason)

    if goal_obj is None:
        status = "unavailable"
        reason = goal_reason
    elif not phase_map:
        status = "unavailable"
        reason = "phases_missing"
        if "phases_missing" not in reasons:
            reasons.append("phases_missing")
    elif available_count == 4:
        status = "available"
        reason = None
        if goal_reason:
            reasons.append(goal_reason)
    elif available_count > 0:
        status = "partial"
        reason = first_reason
        if first_reason:
            reasons.append(first_reason)
    else:
        status = "unavailable"
        reason = first_reason or "phases_unavailable"
        reasons.append(reason)

    total_target_ms: float | None = None
    total_observed_ms: float | None = None
    total_deviation_ms: float | None = None
    total_deviation_pct: float | None = None
    total_deviation_pct_reason: str | None = None
    if goal_obj is not None:
        total_target_ms = float(sum(goal_obj.durations_ms.values()))
        if available_count == 4:
            total_observed_ms = float(sum(d.observed_ms or 0.0 for d in deviations))
            total_deviation_ms = total_observed_ms - total_target_ms
            if total_target_ms > cfg.zero_duration_epsilon_ms:
                total_deviation_pct = total_deviation_ms / total_target_ms * 100.0
            else:
                total_deviation_pct_reason = "zero_target_duration"

    base_quality = float(get_field(rep, "quality", None)) if is_number(get_field(rep, "quality", None)) else None
    if base_quality is None and confidences:
        base_quality = sum(confidences) / len(confidences)
    if base_quality is None:
        base_quality = 1.0
    base_quality = max(0.0, min(1.0, base_quality))

    metrics: list[MetricValue] = []
    for dev in deviations:
        metrics.append(
            MetricValue(
                value=dev.deviation_ms,
                unit="ms",
                quality=base_quality if dev.status == "available" else 0.0,
                status=dev.status,
                reason=dev.reason,
                source_ids=source_ids,
                version=ALGORITHM_VERSION,
            )
        )
        if dev.deviation_pct is not None:
            metrics.append(
                MetricValue(
                    value=dev.deviation_pct,
                    unit="%",
                    quality=base_quality,
                    status="available",
                    reason=None,
                    source_ids=source_ids,
                    version=ALGORITHM_VERSION,
                )
            )
    if total_deviation_ms is not None:
        metrics.append(
            MetricValue(
                value=total_deviation_ms,
                unit="ms",
                quality=base_quality,
                status="available",
                reason=None,
                source_ids=source_ids,
                version=ALGORITHM_VERSION,
            )
        )

    resolved_emg_clean = emg_clean
    if resolved_emg_clean is None:
        rep_emg_clean = get_field(rep, "emg_clean", None)
        if isinstance(rep_emg_clean, bool):
            resolved_emg_clean = rep_emg_clean
    if resolved_emg_clean is None and isinstance(mdf_trend, Mapping):
        if isinstance(mdf_trend.get("emg_clean"), bool):
            resolved_emg_clean = mdf_trend.get("emg_clean")

    if resolved_emg_clean is False:
        emg_joint = "paused_emg_contaminated"
    elif mdf_trend is not None:
        emg_joint = "available" if resolved_emg_clean is True else "emg_cleanliness_unknown"
    else:
        emg_joint = "not_requested"

    active_slowdown = bool(goal_obj.active_slowdown) if goal_obj is not None else False
    candidate = decide_fatigue_candidate(
        velocity,
        mdf_trend,
        emg_clean=resolved_emg_clean,
        confounders=confounders,
        comparable=view.comparable,
        comparable_reason=(
            view.comparability_status or view.comparability_reason or "not_comparable"
        ),
        active_slowdown=active_slowdown,
        config=cfg,
    )

    velocity_loss_pct = None
    if velocity is not None:
        raw_vl = get_field(velocity, "velocity_loss_pct", None)
        if is_number(raw_vl):
            velocity_loss_pct = float(raw_vl)

    warnings = list(view.warnings)
    if goal_obj is not None and goal_obj.active_slowdown:
        warnings.append("active_slowdown_goal_uses_target_tempo_reference")
    if active_slowdown:
        warnings.append("cycle_duration_alone_is_not_fatigue_evidence")

    trace = base_trace(view)

    return TempoAssessment(
        status=status,
        reason=reason,
        reasons=tuple(dict.fromkeys(reasons)),
        rep_id=identity["rep_id"],
        session_id=identity["session_id"],
        set_id=identity["set_id"],
        revision=identity["revision"],
        target_tempo=goal_obj.canonical_text if goal_obj is not None else None,
        target_tempo_ms=dict(goal_obj.durations_ms) if goal_obj is not None else None,
        active_slowdown=active_slowdown,
        phase_deviations=tuple(deviations),
        total_target_ms=total_target_ms,
        total_observed_ms=total_observed_ms,
        total_deviation_ms=total_deviation_ms,
        total_deviation_pct=total_deviation_pct,
        total_deviation_pct_reason=total_deviation_pct_reason,
        comparable=view.comparable,
        comparability_status=view.comparability_status,
        reference=trace,
        velocity_loss_pct=velocity_loss_pct,
        fatigue_candidate=candidate,
        rom_context=_rom_context(rom),
        emg_clean=resolved_emg_clean,
        emg_joint=emg_joint,
        warnings=tuple(dict.fromkeys(warnings)),
        source_ids=source_ids,
        metrics=tuple(metrics),
        version=ALGORITHM_VERSION,
        config_version=CONFIG_VERSION,
    )


__all__ = ["TempoGoal", "assess_tempo", "parse_tempo_goal"]
