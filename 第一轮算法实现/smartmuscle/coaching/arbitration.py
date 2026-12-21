"""A16 decide_feedback: deterministic single-prompt arbitration.

Gates run in a fixed order: causal visibility -> status -> evidence quality ->
condition consistency -> candidate-specific trigger -> cooldown.  Candidates
are then considered by the v0.4 priority order (amplitude 16 > compensation
17 > tempo/speed 11/13/18 > local EMG clue 01/06/08/15) and at most one
prompt is issued.  No language model is called; prompt text comes from the
versioned candidate catalogue.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from .config import CandidateSpec, CoachingConfig, load_config
from .conditions import build_context_key, normalize_conditions
from .errors import CoachingInputError
from .types import FeedbackDecision
from .util import (
    as_float,
    as_int,
    canonical_json,
    digest,
    digest_text,
    is_finite_number,
    jsonable,
)

_EVIDENCE_STATUS = {"available", "unavailable", "pending"}
_ROM_CLASS_AVAILABLE = {"achieved", "below_target"}
_ROM_CLASS_BELOW = {"below_target", "short", "below", "rom_below_target"}
_ROM_CLASS_OK = {"achieved", "within_target", "target", "ok"}

_RELEVANT_KINDS = {
    "rom_short": {"rom_assessment", "amplitude_assessment", "visual_rom_assessment"},
    "compensation_obvious": {
        "compensation_assessment",
        "compensation_review",
        "pose_review",
    },
    "lowering_fast": {"tempo_assessment", "tempo_deviation", "rhythm_assessment"},
    "bilateral_onset_lag": {"bilateral_onset_lag"},
    "emg_local_clue": {"emg_local_clue", "emg_assessment", "emg_quality_clue"},
}

_MISSING_REASON = {
    "rom_short": "amplitude_evidence_missing",
    "compensation_obvious": "compensation_evidence_missing",
    "lowering_fast": "tempo_evidence_missing",
    "bilateral_onset_lag": "bilateral_onset_evidence_missing",
    "emg_local_clue": "emg_evidence_missing",
}


def _history_entries(history: Any) -> list[Mapping[str, Any]]:
    if history is None:
        return []
    if isinstance(history, Mapping):
        for key in ("entries", "decisions", "feedback_log", "items"):
            if key in history:
                history = history[key]
                break
        else:
            history = [history]
    if not isinstance(history, (list, tuple)):
        raise CoachingInputError("invalid_history", "history must be a list or mapping")
    return [entry for entry in history if isinstance(entry, Mapping)]


def _is_decision_entry(entry: Mapping[str, Any]) -> bool:
    return any(key in entry for key in ("feedback", "dedupe_key", "candidates", "selected"))


def _prior_decisions(entries: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    out: list[Mapping[str, Any]] = []
    for entry in entries:
        if _is_decision_entry(entry):
            out.append(entry)
        elif entry.get("record_type") == "feedback":
            out.append(
                {
                    "status": "issued",
                    "reason": None,
                    "feedback": entry,
                    "selected": None,
                    "dedupe_key": None,
                    "message_id": None,
                    "candidates": (),
                    "evaluated_at_ms": entry.get("event_time_ms"),
                    "session_id": None,
                    "set_id": None,
                    "rep_ordinal": None,
                }
            )
    return out


def _evidence_items(evidence: Any) -> list[dict[str, Any]]:
    if evidence is None:
        return []
    if isinstance(evidence, Mapping):
        if isinstance(evidence.get("items"), (list, tuple)):
            raw = list(evidence["items"])
        else:
            raw = [evidence]
    elif isinstance(evidence, (list, tuple)):
        raw = list(evidence)
    else:
        raise CoachingInputError("invalid_evidence", "evidence must be a mapping or list")

    deduped: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    seen_origins: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            raise CoachingInputError("invalid_evidence", "each evidence item must be a mapping")
        evidence_id = item.get("evidence_id") or item.get("id")
        payload = item.get("payload") if isinstance(item.get("payload"), Mapping) else {}
        if not isinstance(evidence_id, str) or not evidence_id:
            seed = canonical_json(
                {
                    "kind": item.get("kind"),
                    "status": item.get("status"),
                    "quality": item.get("quality"),
                    "available_at_ms": item.get("available_at_ms"),
                    "payload": jsonable(payload),
                }
            )
            evidence_id = "ev-" + digest_text(seed, length=16)
        content_digest = digest(
            jsonable(
                {
                    key: value
                    for key, value in item.items()
                    if key not in ("evidence_id", "id")
                }
            )
        )
        origin = item.get("dedupe_key") if isinstance(item.get("dedupe_key"), str) else item.get("origin_id")
        if isinstance(origin, str) and origin:
            if origin in seen_origins and seen_origins[origin] == content_digest:
                continue
            seen_origins[origin] = content_digest
        if evidence_id in seen:
            if seen[evidence_id] == content_digest:
                continue
            # Same id, conflicting content: keep both evaluated but give the
            # second a deterministic disambiguating id for the log/basis.
            evidence_id = evidence_id + ":conflict:" + content_digest[:8]
        seen[evidence_id] = content_digest
        copy = dict(item)
        copy["evidence_id"] = evidence_id
        if "payload" in copy and not isinstance(copy["payload"], Mapping):
            copy["payload"] = {}
        deduped.append(copy)
    return deduped


def _truthy(value: Any) -> bool:
    return value is True


def _number_or_none(value: Any) -> float | None:
    return float(value) if is_finite_number(value) else None


def _payload(item: Mapping[str, Any]) -> Mapping[str, Any]:
    payload = item.get("payload")
    return payload if isinstance(payload, Mapping) else {}


def _evidence_status(item: Mapping[str, Any]) -> str:
    status = item.get("status")
    if status in _EVIDENCE_STATUS:
        return str(status)
    if status in _ROM_CLASS_AVAILABLE:
        return "available"
    if status == "unknown":
        return "pending"
    return "unavailable"


def _gate_evidence(
    item: Mapping[str, Any],
    *,
    rep: Mapping[str, Any],
    rep_conditions: Mapping[str, Any],
    decision_time: float,
    config: CoachingConfig,
    repo_rep_id: str | None,
) -> tuple[bool, str | None]:
    available = item.get("available_at_ms")
    if available is None:
        return False, "evidence_visible_time_missing"
    if not is_finite_number(available):
        return False, "evidence_visible_time_invalid"
    if float(available) > decision_time:
        return False, "evidence_not_yet_available"
    item_rep = item.get("rep_id")
    if item_rep is not None and repo_rep_id is not None and str(item_rep) != str(repo_rep_id):
        return False, "evidence_for_other_rep"
    item_conditions = item.get("conditions")
    if isinstance(item_conditions, Mapping):
        for key, value in item_conditions.items():
            if key in rep_conditions:
                if canonical_json(jsonable(value)) != canonical_json(jsonable(rep_conditions[key])):
                    return False, "evidence_conditions_mismatch"
    if item.get("payload") is not None and not isinstance(item.get("payload"), Mapping):
        return False, "evidence_payload_invalid"
    status = _evidence_status(item)
    if status != "available":
        return False, f"evidence_{status}"
    if _payload(item).get("valid") is False or item.get("valid") is False:
        return False, "evidence_invalid"
    quality = item.get("quality")
    if quality is None:
        return False, "evidence_quality_missing"
    if not is_finite_number(quality) or not 0.0 <= float(quality) <= 1.0:
        raise CoachingInputError("invalid_evidence", "evidence quality must be within [0, 1]")
    if float(quality) < config.feedback_min_evidence_quality:
        return False, "evidence_quality_below_threshold"
    return True, None


def _trigger_rom(item: Mapping[str, Any]) -> tuple[bool, str | None, dict[str, Any]]:
    payload = _payload(item)
    rom_class = (
        payload.get("rom_class")
        or payload.get("rom_status")
        or payload.get("classification")
        or payload.get("status")
        or item.get("rom_class")
        or item.get("rom_status")
    )
    if rom_class is None and item.get("status") in _ROM_CLASS_AVAILABLE | {"unknown"}:
        rom_class = item.get("status")
    if _truthy(payload.get("below_target")):
        return True, None, {"rom_class": "below_target"}
    if rom_class in _ROM_CLASS_BELOW:
        return True, None, {"rom_class": str(rom_class)}
    if rom_class in _ROM_CLASS_OK:
        return False, "amplitude_within_target", {"rom_class": str(rom_class)}
    return False, "amplitude_evidence_missing", {"rom_class": rom_class}


def _trigger_compensation(
    item: Mapping[str, Any], config: CoachingConfig
) -> tuple[bool, str | None, dict[str, Any]]:
    payload = _payload(item)
    obvious = payload.get("compensation_obvious")
    if obvious is None:
        obvious = payload.get("obvious")
    level = payload.get("compensation_level", payload.get("level"))
    trunk = _number_or_none(
        payload.get("trunk_lean_back_deg", payload.get("trunk_lean_deg", item.get("trunk_lean_back_deg")))
    )
    arm = _number_or_none(
        payload.get("upper_arm_forward_deg", payload.get("arm_forward_deg", item.get("upper_arm_forward_deg")))
    )
    details = {"compensation_level": level, "trunk_lean_back_deg": trunk, "upper_arm_forward_deg": arm}
    if _truthy(obvious) or level in {"obvious", "significant"}:
        return True, None, details
    if trunk is not None and trunk >= config.compensation_trunk_lean_deg:
        return True, None, details
    if arm is not None and arm >= config.compensation_arm_forward_deg:
        return True, None, details
    return False, "compensation_not_obvious", details


def _trigger_tempo(item: Mapping[str, Any], config: CoachingConfig) -> tuple[bool, str | None, dict[str, Any]]:
    payload = _payload(item)
    ratio = payload.get("tempo_ratio", payload.get("ratio", item.get("tempo_ratio")))
    flag = payload.get("lowering_fast")
    if flag is None:
        flag = payload.get("too_fast")
    if _truthy(flag):
        return True, None, {"tempo_ratio": ratio, "lowering_fast": True}
    if is_finite_number(ratio):
        value = float(ratio)
        if value < config.fast_lowering_ratio_max:
            return True, None, {"tempo_ratio": value, "threshold": config.fast_lowering_ratio_max}
        return False, "lowering_not_fast", {"tempo_ratio": value}
    return False, "tempo_evidence_missing", {"tempo_ratio": None}


def _trigger_emg(item: Mapping[str, Any]) -> tuple[bool, str | None, dict[str, Any]]:
    payload = _payload(item)
    quality_gate = payload.get("quality_gate_passed", item.get("quality_gate_passed"))
    if quality_gate is None:
        quality_gate = payload.get("a09_quality_passed", item.get("a09_quality_passed"))
    conditions_match = payload.get("conditions_match", item.get("conditions_match"))
    clue = payload.get("clue", payload.get("local_clue", payload.get("abnormal")))
    details = {
        "quality_gate_passed": quality_gate,
        "conditions_match": conditions_match,
        "clue": clue,
    }
    if quality_gate is not True:
        return False, "emg_quality_gate_not_passed", details
    if conditions_match is not True:
        return False, "emg_conditions_inconsistent", details
    if clue is not True:
        return False, "emg_clue_missing", details
    return True, None, details


def _trigger_bilateral(item: Mapping[str, Any]) -> tuple[bool, str | None, dict[str, Any]]:
    """A15 onset evidence only when A15's uncertainty gate confirmed a claim.

    The v0.4 design requires reliable amplitude/view before a start-time
    prompt; the adapter must carry both booleans from the caller's checks.
    """

    payload = _payload(item)
    claim = payload.get("claim")
    difference = _number_or_none(payload.get("onset_difference_ms"))
    details = {
        "claim": claim,
        "onset_difference_ms": difference,
        "view_qualified": payload.get("view_qualified"),
        "amplitude_comparable": payload.get("amplitude_comparable"),
        "group_event_id": payload.get("group_event_id"),
    }
    if claim not in {"left_started_later", "right_started_later"}:
        return False, "bilateral_onset_claim_missing", details
    if difference is None:
        return False, "bilateral_onset_difference_missing", details
    if payload.get("view_qualified") is not True:
        return False, "bilateral_view_not_qualified", details
    if payload.get("amplitude_comparable") is not True:
        return False, "bilateral_amplitude_not_comparable", details
    return True, None, details


def _evaluate_candidate(
    spec: CandidateSpec,
    evidence_items: list[dict[str, Any]],
    *,
    rep: Mapping[str, Any],
    rep_conditions: Mapping[str, Any],
    decision_time: float,
    config: CoachingConfig,
) -> dict[str, Any]:
    kinds = _RELEVANT_KINDS[spec.code]
    repo_rep_id = rep.get("rep_id")
    qualifying: list[dict[str, Any]] = []
    considered: list[dict[str, Any]] = []
    any_relevant = False
    for item in evidence_items:
        if str(item.get("kind", "")) not in kinds:
            continue
        any_relevant = True
        ok, gate_reason = _gate_evidence(
            item,
            rep=rep,
            rep_conditions=rep_conditions,
            decision_time=decision_time,
            config=config,
            repo_rep_id=str(repo_rep_id) if repo_rep_id is not None else None,
        )
        if not ok:
            considered.append(
                {"evidence_id": item["evidence_id"], "kind": item.get("kind"), "reason": gate_reason}
            )
            continue
        if spec.code == "rom_short":
            trigger, reason, details = _trigger_rom(item)
        elif spec.code == "compensation_obvious":
            trigger, reason, details = _trigger_compensation(item, config)
        elif spec.code == "lowering_fast":
            trigger, reason, details = _trigger_tempo(item, config)
        elif spec.code == "bilateral_onset_lag":
            trigger, reason, details = _trigger_bilateral(item)
        else:
            trigger, reason, details = _trigger_emg(item)
        if trigger:
            qualifying.append(
                {
                    "evidence_id": item["evidence_id"],
                    "quality": float(item["quality"]),
                    "details": details,
                }
            )
        else:
            considered.append(
                {
                    "evidence_id": item["evidence_id"],
                    "kind": item.get("kind"),
                    "reason": reason,
                    "details": details,
                }
            )
    eligible = bool(qualifying)
    if eligible:
        suppression = None
    elif not any_relevant:
        suppression = _MISSING_REASON[spec.code]
    elif considered:
        suppression = str(considered[0].get("reason"))
    else:
        suppression = _MISSING_REASON[spec.code]
    evidence_ids = [item["evidence_id"] for item in qualifying]
    quality = min((item["quality"] for item in qualifying), default=None)
    return {
        "code": spec.code,
        "feedback_key": spec.feedback_key,
        "priority": spec.priority,
        "algorithm_refs": list(spec.algorithm_refs),
        "eligible": eligible,
        "suppression_reason": suppression,
        "evidence_ids": evidence_ids,
        "quality": quality,
        "considered": considered,
        "selected": False,
    }


def _cooldown_config(config: CoachingConfig) -> dict[str, Any]:
    return {
        "window_ms": config.feedback_cooldown_ms,
        "min_rep_gap": config.feedback_cooldown_min_rep_gap,
    }


def _prior_issued(decisions: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in decisions:
        feedback = entry.get("feedback")
        if not isinstance(feedback, Mapping):
            continue
        out.append(
            {
                "feedback_id": feedback.get("id"),
                "feedback_key": feedback.get("feedback_key"),
                "event_time_ms": feedback.get("event_time_ms", entry.get("evaluated_at_ms")),
                "session_id": entry.get("session_id"),
                "set_id": entry.get("set_id"),
                "rep_ordinal": entry.get("rep_ordinal"),
                "dedupe_key": entry.get("dedupe_key"),
            }
        )
    return out


def _cooldown_hit(
    *,
    feedback_key: str,
    session_id: str | None,
    rep_ordinal: int | None,
    decision_time: float,
    prior: list[dict[str, Any]],
    config: CoachingConfig,
) -> tuple[bool, dict[str, Any] | None]:
    for item in prior:
        if item.get("feedback_key") != feedback_key:
            continue
        prior_session = item.get("session_id")
        if session_id is not None and prior_session is not None and str(prior_session) != str(session_id):
            continue
        prior_time = item.get("event_time_ms")
        if is_finite_number(prior_time):
            elapsed = decision_time - float(prior_time)
            if 0.0 <= elapsed < config.feedback_cooldown_ms:
                return True, {
                    "rule": "cooldown_ms",
                    "last_feedback_id": item.get("feedback_id"),
                    "last_event_time_ms": float(prior_time),
                    "elapsed_ms": elapsed,
                    "window_ms": config.feedback_cooldown_ms,
                }
        prior_ordinal = item.get("rep_ordinal")
        if rep_ordinal is not None and prior_ordinal is not None:
            gap = int(rep_ordinal) - int(prior_ordinal)
            if 0 <= gap <= config.feedback_cooldown_min_rep_gap:
                return True, {
                    "rule": "cooldown_rep_gap",
                    "last_feedback_id": item.get("feedback_id"),
                    "last_rep_ordinal": prior_ordinal,
                    "rep_gap": gap,
                    "min_rep_gap": config.feedback_cooldown_min_rep_gap,
                }
    return False, None


def _build_review_prompt(
    rep: Mapping[str, Any],
    *,
    feedback_id: str,
    feedback_key: str,
    candidate_code: str,
    decision_time: float,
    config: CoachingConfig,
) -> dict[str, Any] | None:
    window = rep.get("review_window")
    if not isinstance(window, Mapping):
        return None
    target_metric = window.get("target_metric")
    unit = window.get("unit")
    pre = window.get("pre_reps")
    if not isinstance(target_metric, str) or not target_metric or not isinstance(unit, str) or not unit:
        return None
    if not isinstance(pre, (list, tuple)) or not pre:
        return None
    conditions = normalize_conditions(rep.get("conditions") or {})
    profile = str(rep.get("condition_profile", "standard"))
    required_keys = config.required_condition_keys(profile)
    aggregation = window.get("aggregation", config.review_aggregation)
    prompt: dict[str, Any] = {
        "feedback_id": feedback_id,
        "feedback_key": feedback_key,
        "candidate_code": candidate_code,
        "rep_id": rep.get("rep_id"),
        "session_id": rep.get("session_id"),
        "set_id": rep.get("set_id"),
        "subject_id": rep.get("subject_id"),
        "issued_at_ms": decision_time,
        "conditions": jsonable(conditions),
        "condition_profile": profile,
        "condition_key": build_context_key(conditions, required_keys),
        "target_metric": target_metric,
        "unit": unit,
        "phase": window.get("phase"),
        "aggregation": str(aggregation),
        "pre_reps": jsonable(pre),
    }
    if window.get("mdc") is not None:
        prompt["mdc"] = jsonable(window.get("mdc"))
    if window.get("next_set_id") is not None:
        prompt["next_set_id"] = window.get("next_set_id")
    return prompt


def _disambiguation_key(rep: Mapping[str, Any], feedback_key: str) -> str:
    revision = rep.get("revision", 1)
    return "|".join(
        [
            str(rep.get("session_id") or "-"),
            str(rep.get("set_id") or "-"),
            str(rep.get("rep_id") or "-"),
            f"r{revision}",
            feedback_key,
        ]
    )


def _make_feedback_record(
    *,
    rep: Mapping[str, Any],
    spec: CandidateSpec,
    decision_time: float,
    dedupe_key: str,
    evidence_ids: list[str],
    snapshot_id: str | None,
    channel: str,
) -> dict[str, Any]:
    feedback_id = "a16fb-" + digest_text(dedupe_key, length=20)
    sources = list(dict.fromkeys(evidence_ids + ([snapshot_id] if snapshot_id else [])))
    if not sources:
        sources = ["a16evidence-missing"]
    return {
        "schema_version": "1.0.0",
        "record_type": "feedback",
        "id": feedback_id,
        "revision": 1,
        "source_ids": sources,
        "event_time_ms": decision_time,
        "available_at_ms": decision_time,
        "revision_time_ms": decision_time,
        "feedback_key": spec.feedback_key,
        "message": spec.message,
        "channel": channel,
        "status": "issued",
        "priority": spec.priority,
        "rep_id": rep.get("rep_id"),
        "reference_snapshot_id": snapshot_id,
        "basis_evidence_ids": list(dict.fromkeys(evidence_ids)),
        "reason": spec.code,
    }


def _snapshot_id(snapshot: Any) -> str | None:
    if snapshot is None:
        return None
    if isinstance(snapshot, Mapping):
        value = snapshot.get("snapshot_id") or snapshot.get("reference_snapshot_id")
        if isinstance(value, str):
            return value
        record = snapshot.get("record")
        if isinstance(record, Mapping) and isinstance(record.get("id"), str):
            return record["id"]
        return None
    value = getattr(snapshot, "snapshot_id", None)
    return value if isinstance(value, str) else None


def decide_feedback(
    rep: Mapping[str, Any],
    evidence: Any,
    history: Any = None,
    *,
    config: CoachingConfig | None = None,
    snapshot: Any | None = None,
) -> FeedbackDecision:
    """Decide at most one deterministic, evidence-gated prompt for one rep.

    ``rep`` supplies rep identity/revision/session/set/conditions and the
    decision clock (``decision_time_ms`` or ``available_at_ms``).  Evidence
    items can be A16-normalised evidence or A13 ``RomResult``-style mappings.
    ``history`` accepts prior ``FeedbackDecision.to_dict()`` entries, a list
    of A01 feedback records, or a mapping with ``entries``.
    """

    if not isinstance(rep, Mapping):
        raise CoachingInputError("invalid_rep", "rep must be a mapping")
    cfg = config or load_config()
    rep_id = rep.get("rep_id")
    if not isinstance(rep_id, str) or not rep_id:
        raise CoachingInputError("invalid_rep", "rep needs a non-empty rep_id")
    evidence_items = _evidence_items(evidence)
    entries = _history_entries(history)
    decisions = _prior_decisions(entries)

    decision_time_raw = rep.get("decision_time_ms")
    if decision_time_raw is None:
        decision_time_raw = rep.get("available_at_ms")
    if decision_time_raw is None:
        times = [
            float(item["available_at_ms"])
            for item in evidence_items
            if is_finite_number(item.get("available_at_ms"))
        ]
        decision_time_raw = max(times) if times else 0.0
    decision_time = as_float(decision_time_raw, "decision_time_ms")
    if decision_time < 0:
        raise CoachingInputError("invalid_rep", "decision_time_ms must be >= 0")

    conditions = normalize_conditions(rep.get("conditions") or {})
    rep_ordinal_raw = rep.get("ordinal", rep.get("rep_ordinal"))
    rep_ordinal = as_int(rep_ordinal_raw, "rep ordinal") if rep_ordinal_raw is not None else None
    session_id = rep.get("session_id")
    set_id = rep.get("set_id")
    message_id = rep.get("message_id")
    snapshot_id = _snapshot_id(snapshot)

    input_digest = digest({"rep": jsonable(rep), "evidence": jsonable(evidence_items)})

    # 1. Duplicate message id: return the exact prior decision with duplicate flag.
    if isinstance(message_id, str) and message_id:
        for prior in decisions:
            if prior.get("message_id") != message_id or not isinstance(prior.get("feedback"), Mapping):
                continue
            prior_session = prior.get("session_id")
            if (
                prior_session is not None
                and isinstance(session_id, str)
                and str(prior_session) != session_id
            ):
                continue
            if prior.get("feedback") is not None:
                return replace(
                    _decision_from_mapping(prior),
                    duplicate=True,
                    status="duplicate",
                    reason="duplicate_message_id",
                )

    # 2. Evaluate every candidate in fixed priority order.
    evaluations = [
        _evaluate_candidate(
            spec,
            evidence_items,
            rep=rep,
            rep_conditions=conditions,
            decision_time=decision_time,
            config=cfg,
        )
        for spec in cfg.candidates_in_priority_order()
    ]

    def _finish(
        *,
        status: str,
        reason: str | None,
        feedback: Mapping[str, Any] | None = None,
        selected: str | None = None,
        selected_evidence_ids: list[str] | None = None,
        dedupe_key: str | None = None,
        review_prompt: Mapping[str, Any] | None = None,
        cooldown: Mapping[str, Any] | None = None,
        duplicate: bool = False,
        evaluations_list: list[dict[str, Any]] | None = None,
    ) -> FeedbackDecision:
        rows = evaluations_list if evaluations_list is not None else evaluations
        return FeedbackDecision(
            status=status,
            reason=reason,
            feedback=jsonable(feedback) if feedback is not None else None,
            candidates=tuple(jsonable(rows)),
            selected=selected,
            selected_evidence_ids=tuple(selected_evidence_ids or ()),
            cooldown=jsonable(cooldown or {"config": _cooldown_config(cfg), "active": False}),
            evaluated_at_ms=decision_time,
            dedupe_key=dedupe_key,
            review_prompt=jsonable(review_prompt) if review_prompt is not None else None,
            duplicate=duplicate,
            snapshot_id=snapshot_id,
            message_id=message_id if isinstance(message_id, str) else None,
            session_id=session_id if isinstance(session_id, str) else None,
            set_id=set_id if isinstance(set_id, str) else None,
            rep_ordinal=rep_ordinal,
            input_digest=input_digest,
        )

    # 3. Explicit freeze / invalidation states: no prompt, no reference update.
    blocked_reason: str | None = None
    if rep.get("suspected_merge") is True:
        blocked_reason = "suspected_merge_frozen"
    elif rep.get("confirmed") is False or rep.get("status") == "pending_confirmation":
        blocked_reason = "pending_confirmation"
    elif rep.get("valid") is False or rep.get("status") in {"superseded", "retracted"}:
        blocked_reason = "invalid_rep"
    if blocked_reason is not None:
        for row in evaluations:
            if row["eligible"]:
                row["suppression_reason"] = blocked_reason
        status = {
            "suspected_merge_frozen": "frozen_suspected_merge",
            "pending_confirmation": "pending_confirmation",
            "invalid_rep": "not_eligible",
        }[blocked_reason]
        return _finish(status=status, reason=blocked_reason)

    # 4. Dedupe by stable prompt identity before cooldown.
    for prior in decisions:
        prior_key = prior.get("dedupe_key")
        if not prior_key:
            continue
        for row in evaluations:
            maybe_key = _disambiguation_key(rep, row["feedback_key"])
            if prior_key == maybe_key and isinstance(prior.get("feedback"), Mapping):
                return replace(
                    _decision_from_mapping(prior),
                    duplicate=True,
                    status="duplicate",
                    reason="duplicate_dedupe_key",
                )

    # 5. Cooldown gate, then fixed-priority selection.
    prior = _prior_issued(decisions)
    cooldown_rows: list[dict[str, Any]] = []
    selected: dict[str, Any] | None = None
    for row in evaluations:
        if not row["eligible"]:
            continue
        hit, detail = _cooldown_hit(
            feedback_key=row["feedback_key"],
            session_id=session_id if isinstance(session_id, str) else None,
            rep_ordinal=rep_ordinal,
            decision_time=decision_time,
            prior=prior,
            config=cfg,
        )
        if hit:
            row["suppression_reason"] = "cooldown_active"
            row["cooldown_detail"] = detail
            cooldown_rows.append({"code": row["code"], **detail})
            continue
        if selected is None:
            selected = row
        else:
            if row.get("suppression_reason") is None:
                row["suppression_reason"] = "lower_priority_than_selected"

    cooldown_block = {
        "config": _cooldown_config(cfg),
        "active": bool(cooldown_rows),
        "hits": cooldown_rows,
    }

    if selected is None:
        any_eligible = any(row["eligible"] for row in evaluations)
        if any_eligible:
            return _finish(
                status="suppressed_cooldown",
                reason="cooldown_active",
                cooldown=cooldown_block,
            )
        # reason comes from the highest-priority candidate's suppression reason
        first_reason = next(
            (row["suppression_reason"] for row in evaluations if row.get("suppression_reason")),
            "no_actionable_candidate",
        )
        return _finish(
            status="no_actionable_candidate",
            reason=first_reason,
            cooldown=cooldown_block,
        )

    selected["selected"] = True
    spec = cfg.candidate(selected["code"])
    dedupe_key = _disambiguation_key(rep, spec.feedback_key)
    channel_raw = rep.get("channel", "app")
    channel = channel_raw if channel_raw in {"app", "audio", "haptic", "text"} else "app"
    feedback = _make_feedback_record(
        rep=rep,
        spec=spec,
        decision_time=decision_time,
        dedupe_key=dedupe_key,
        evidence_ids=list(selected["evidence_ids"]),
        snapshot_id=snapshot_id,
        channel=channel,
    )
    review_prompt = _build_review_prompt(
        rep,
        feedback_id=feedback["id"],
        feedback_key=spec.feedback_key,
        candidate_code=spec.code,
        decision_time=decision_time,
        config=cfg,
    )
    return _finish(
        status="issued",
        reason=None,
        feedback=feedback,
        selected=selected["code"],
        selected_evidence_ids=list(selected["evidence_ids"]),
        dedupe_key=dedupe_key,
        review_prompt=review_prompt,
        cooldown=cooldown_block,
    )


def _decision_from_mapping(prior: Mapping[str, Any]) -> FeedbackDecision:
    """Rehydrate a historical decision mapping for an idempotent duplicate."""

    return FeedbackDecision(
        status=str(prior.get("status", "issued")),
        reason=prior.get("reason"),
        feedback=jsonable(prior.get("feedback")) if isinstance(prior.get("feedback"), Mapping) else None,
        candidates=tuple(jsonable(prior.get("candidates") or ())),
        selected=prior.get("selected"),
        selected_evidence_ids=tuple(prior.get("selected_evidence_ids") or ()),
        cooldown=jsonable(prior.get("cooldown") or {}),
        evaluated_at_ms=float(prior.get("evaluated_at_ms", 0.0)),
        dedupe_key=prior.get("dedupe_key"),
        review_prompt=jsonable(prior.get("review_prompt"))
        if isinstance(prior.get("review_prompt"), Mapping)
        else None,
        duplicate=bool(prior.get("duplicate", False)),
        snapshot_id=prior.get("snapshot_id"),
        message_id=prior.get("message_id"),
        session_id=prior.get("session_id"),
        set_id=prior.get("set_id"),
        rep_ordinal=prior.get("rep_ordinal"),
        input_digest=prior.get("input_digest"),
    )


__all__ = ["decide_feedback"]
