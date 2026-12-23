"""Deterministic synthetic builders for A16 tests (no measured data)."""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

DEFAULT_CONDITIONS: dict[str, Any] = {
    "action_variant": "curl/dumbbell/right_sagittal",
    "load_kg": 8.0,
    "camera_position": "right_sagittal",
    "side": "right",
    "wear_orientation": "band_arrow_proximal_to_distal",
    "strap_tightness": "3",
    "calibration_version": "cal-a04-demo-v1",
}

def make_conditions(**overrides: Any) -> dict[str, Any]:
    out = dict(DEFAULT_CONDITIONS)
    out.update(overrides)
    return out


def make_query(
    metric_key: str = "elbow_rom_deg",
    *,
    phase: str = "concentric",
    unit: str = "deg",
    measurement_definition: str = "elbow_rom.v1",
    domain: str = "kinematics",
) -> dict[str, Any]:
    return {
        "metric_key": metric_key,
        "phase": phase,
        "unit": unit,
        "measurement_definition": measurement_definition,
        "domain": domain,
    }


ROM_QUERY = make_query()
EMG_QUERY = make_query(
    "emg_rms_concentric_uv",
    unit="uV",
    measurement_definition="emg_rms_phase.v1",
    domain="emg",
)
VELOCITY_QUERY = make_query(
    "concentric_mean_velocity_mps",
    unit="m/s",
    measurement_definition="encoder_mean_velocity.v1",
    domain="tempo",
)


def _number_from_rep(rep_id: str) -> int | None:
    match = re.search(r"(\d+)$", rep_id)
    return int(match.group(1)) if match else None


def make_observation(
    rep_id: str = "rep-1",
    *,
    metric_key: str = "elbow_rom_deg",
    phase: str = "concentric",
    value: float | None = 100.0,
    unit: str = "deg",
    measurement_definition: str = "elbow_rom.v1",
    domain: str = "kinematics",
    quality: float | None = 0.9,
    status: str = "available",
    valid: bool = True,
    emg_clean: bool | None = None,
    event_time_ms: float | None = None,
    available_at_ms: float | None = None,
    revision: int = 1,
    set_id: str = "set-1",
    session_id: str = "sess-1",
    subject_id: str = "subject-1",
    day_id: str = "2026-12-21",
    conditions: Mapping[str, Any] | None = None,
    observation_id: str | None = None,
    event_version: str | None = None,
    exclude_reason: str | None = None,
    reason: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    number = _number_from_rep(rep_id)
    if event_time_ms is None:
        event_time_ms = float((number or 1) * 1000)
    if available_at_ms is None:
        available_at_ms = float(event_time_ms) + 100.0
    if observation_id is None:
        observation_id = f"obs-{rep_id}-{metric_key}-r{revision}"
    if event_version is None:
        event_version = f"{rep_id}@{revision}"
    data = {
        "observation_id": observation_id,
        "rep_id": rep_id,
        "phase": phase,
        "metric_key": metric_key,
        "domain": domain,
        "value": value,
        "unit": unit,
        "quality": quality,
        "status": status,
        "valid": valid,
        "emg_clean": emg_clean,
        "event_time_ms": float(event_time_ms),
        "available_at_ms": float(available_at_ms),
        "event_version": event_version,
        "measurement_definition": measurement_definition,
        "revision": int(revision),
        "set_id": set_id,
        "session_id": session_id,
        "subject_id": subject_id,
        "day_id": day_id,
        "conditions": make_conditions() if conditions is None else dict(conditions),
        "exclude_reason": exclude_reason,
        "reason": reason,
    }
    data.update(extra)
    return data


def make_emg_observation(
    rep_id: str,
    *,
    value: float | None = 100.0,
    emg_clean: bool | None = True,
    **kwargs: Any,
) -> dict[str, Any]:
    kwargs.setdefault("metric_key", "emg_rms_concentric_uv")
    kwargs.setdefault("unit", "uV")
    kwargs.setdefault("measurement_definition", "emg_rms_phase.v1")
    kwargs.setdefault("domain", "emg")
    return make_observation(
        rep_id,
        value=value,
        emg_clean=emg_clean,
        **kwargs,
    )


def make_context(
    observations: Iterable[Mapping[str, Any]] = (),
    *,
    queries: Iterable[Mapping[str, Any]] = (ROM_QUERY,),
    subject_id: str = "subject-1",
    conditions: Mapping[str, Any] | None = None,
    day_id: str = "2026-12-21",
    set_id: str | None = "set-1",
    scope: str | None = None,
    condition_profile: str | None = None,
    exclude_rep_ids: Iterable[str] | None = None,
    current_rep_id: str | None = None,
    session_id: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    context: dict[str, Any] = {
        "subject_id": subject_id,
        "conditions": make_conditions() if conditions is None else dict(conditions),
        "day_id": day_id,
        "metric_queries": [dict(item) for item in queries],
        "observations": [dict(item) for item in observations],
    }
    if set_id is not None:
        context["set_id"] = set_id
    if scope is not None:
        context["scope"] = scope
    if condition_profile is not None:
        context["condition_profile"] = condition_profile
    if exclude_rep_ids is not None:
        context["exclude_rep_ids"] = list(exclude_rep_ids)
    if current_rep_id is not None:
        context["current_rep_id"] = current_rep_id
    if session_id is not None:
        context["session_id"] = session_id
    context.update(extra)
    return context


def make_evidence(
    kind: str,
    evidence_id: str,
    *,
    status: str = "available",
    quality: float | None = 0.9,
    available_at_ms: float = 8900.0,
    payload: Mapping[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "evidence_id": evidence_id,
        "kind": kind,
        "status": status,
        "quality": quality,
        "available_at_ms": float(available_at_ms),
        "event_time_ms": float(available_at_ms),
        "payload": dict(payload or {}),
    }
    item.update(extra)
    return item


def make_rep(
    rep_id: str = "rep-9",
    *,
    revision: int = 1,
    session_id: str = "sess-1",
    set_id: str = "set-1",
    ordinal: int | None = None,
    decision_time_ms: float = 9000.0,
    conditions: Mapping[str, Any] | None = None,
    suspected_merge: bool = False,
    valid: bool = True,
    message_id: str | None = None,
    message_context: Mapping[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    rep: dict[str, Any] = {
        "rep_id": rep_id,
        "revision": revision,
        "session_id": session_id,
        "set_id": set_id,
        "subject_id": "subject-1",
        "decision_time_ms": float(decision_time_ms),
        "available_at_ms": float(decision_time_ms),
        "conditions": make_conditions() if conditions is None else dict(conditions),
        "suspected_merge": suspected_merge,
        "valid": valid,
    }
    if ordinal is not None:
        rep["ordinal"] = ordinal
    if message_id is not None:
        rep["message_id"] = message_id
    if message_context is not None:
        for key, value in message_context.items():
            rep.setdefault(key, value)
    rep.update(extra)
    return rep


# --------------------------------------------------------------------- review


def _metric(value: float | None, *, quality: float | None = 0.9, unit: str = "deg",
            status: str = "available", reason: str | None = None,
            evidence_id: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "value": value,
        "unit": unit,
        "quality": quality,
        "status": status,
    }
    if reason is not None:
        item["reason"] = reason
    if evidence_id is not None:
        item["evidence_id"] = evidence_id
    return item


def make_review_rep(
    rep_id: str = "rep-5",
    *,
    forward: float | None = 30.0,
    lean: float | None = 8.0,
    rom: float | None = 100.0,
    set_id: str = "set-1",
    session_id: str = "sess-1",
    conditions: Mapping[str, Any] | None = None,
    valid: bool = True,
    prompted: bool = False,
    available_at_ms: float | None = None,
    event_time_ms: float | None = None,
    event_version: str | None = None,
    superseded: bool = False,
    metrics: Mapping[str, Any] | None = None,
    visibility: Mapping[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    number = _number_from_rep(rep_id) or 1
    if available_at_ms is None:
        available_at_ms = number * 1000.0 + 500.0
    if event_time_ms is None:
        event_time_ms = float(available_at_ms) - 500.0
    if event_version is None:
        event_version = f"{rep_id}@1"
    if metrics is None:
        metrics = {
            "upper_arm_forward_deg": _metric(forward, evidence_id=f"ev-arm-{rep_id}"),
            "trunk_lean_back_deg": _metric(lean, evidence_id=f"ev-lean-{rep_id}"),
            "elbow_rom_deg": _metric(rom, evidence_id=f"ev-rom-{rep_id}"),
        }
    rep: dict[str, Any] = {
        "rep_id": rep_id,
        "set_id": set_id,
        "session_id": session_id,
        "subject_id": "subject-1",
        "event_version": event_version,
        "event_time_ms": float(event_time_ms),
        "available_at_ms": float(available_at_ms),
        "valid": valid,
        "prompted": prompted,
        "superseded": superseded,
        "conditions": make_conditions() if conditions is None else dict(conditions),
        "metrics": {key: dict(value) if isinstance(value, Mapping) else value for key, value in metrics.items()},
    }
    if visibility is not None:
        rep["visibility"] = dict(visibility)
    rep.update(extra)
    return rep


def make_mdc(
    value: float = 4.0,
    *,
    unit: str = "deg",
    aggregation: str = "mean",
    source: str = "same-condition-retest-v1",
    condition_key: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "value": float(value),
        "unit": unit,
        "aggregation": aggregation,
        "source": source,
    }
    if condition_key is not None:
        item["condition_key"] = condition_key
    item.update(extra)
    return item


def make_review_prompt(
    pre_reps: Iterable[Mapping[str, Any]],
    *,
    feedback_id: str = "a16fb-test",
    target_metric: str = "upper_arm_forward_deg",
    unit: str = "deg",
    aggregation: str = "mean",
    set_id: str = "set-1",
    conditions: Mapping[str, Any] | None = None,
    mdc: Mapping[str, Any] | None | str = "default",
    condition_profile: str = "standard",
    issued_at_ms: float = 10500.0,
) -> dict[str, Any]:
    from smartmuscle.coaching import build_context_key

    current_conditions = make_conditions() if conditions is None else dict(conditions)
    condition_key = build_context_key(current_conditions, tuple(make_conditions().keys()))
    prompt: dict[str, Any] = {
        "feedback_id": feedback_id,
        "feedback_key": "a16.arm_by_side.v1",
        "candidate_code": "compensation_obvious",
        "rep_id": "rep-10",
        "session_id": "sess-1",
        "set_id": set_id,
        "subject_id": "subject-1",
        "issued_at_ms": float(issued_at_ms),
        "conditions": current_conditions,
        "condition_profile": condition_profile,
        "condition_key": condition_key,
        "target_metric": target_metric,
        "unit": unit,
        "phase": "concentric",
        "aggregation": aggregation,
        "pre_reps": [dict(item) for item in pre_reps],
    }
    if mdc == "default":
        prompt["mdc"] = make_mdc(condition_key=condition_key, aggregation=aggregation, unit=unit)
    elif mdc is not None:
        prompt["mdc"] = dict(mdc)
    return prompt
