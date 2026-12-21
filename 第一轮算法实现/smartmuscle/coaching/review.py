"""A16 review_response: delayed short-term change review after one prompt.

The review uses the same explicit aggregation on exactly two pre-prompt and
two post-prompt repetitions (mean by default).  It compares three visible
kinematic quantities: target deviation (arm-trunk forward swing), trunk
lean-back from the shoulder-hip axis, and elbow-range-of-motion excursion.
A short-term improvement is only recorded when the target deviation drop is
strictly greater than a same-condition, same-aggregation MDC AND the elbow
ROM did not shrink AND no new lean-back appeared.  With no reliable MDC only
the observed difference is presented.

The result is explicitly an association ("提示后短期变化"), never a causal
effect claim.
"""

from __future__ import annotations

import statistics
from typing import Any, Mapping

from .config import CoachingConfig, load_config
from .conditions import build_checks_from_rows, normalize_conditions
from .errors import CoachingInputError
from .types import ReviewResult
from .util import (
    canonical_json,
    digest_text,
    is_finite_number,
    jsonable,
)

_TARGET_KIND = "target"
_LEAN_KIND = "lean"
_ROM_KIND = "rom"

_LEAN_ALIASES = (
    "trunk_lean_back_deg",
    "trunk_lean_deg",
    "lean_back_deg",
    "trunk_backward_lean_deg",
)
_ROM_ALIASES = (
    "elbow_rom_deg",
    "elbow_rom",
    "rom_deg",
    "elbow_angle_rom_deg",
)

_NOTES = (
    "仅表述为提示后短期变化与保持，不作因果干预结论。",
    "实时提示由异常触发，存在回归均值与自然学习混杂。",
    "髋部不可见时不声称已排除代偿。",
)


def _rep_valid(rep: Mapping[str, Any]) -> bool:
    if rep.get("valid") is False:
        return False
    if rep.get("superseded") is True or rep.get("superseded_by"):
        return False
    if rep.get("status") in {"superseded", "retracted", "pending", "pending_confirmation"}:
        return False
    return True


def _rep_id(rep: Mapping[str, Any]) -> str:
    value = rep.get("rep_id")
    return str(value) if value is not None else "rep-unknown"


def _rep_time(rep: Mapping[str, Any]) -> float:
    for key in ("event_time_ms", "available_at_ms"):
        if is_finite_number(rep.get(key)):
            return float(rep[key])
    return 0.0


def _rep_revision(rep: Mapping[str, Any]) -> int:
    value = rep.get("revision", 1)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) == int(value):
        return int(value)
    return 1


def _dedupe_reps(reps: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_id: dict[str, Mapping[str, Any]] = {}
    for rep in reps:
        key = _rep_id(rep)
        existing = by_id.get(key)
        if existing is None or _rep_revision(rep) >= _rep_revision(existing):
            by_id[key] = rep
    return sorted(by_id.values(), key=lambda rep: (_rep_time(rep), _rep_id(rep)))


def _visibility_blocked(rep: Mapping[str, Any], kind: str) -> str | None:
    visibility = rep.get("visibility")
    if isinstance(visibility, Mapping):
        if kind == _LEAN_KIND and visibility.get("hip") is False:
            return "hip_landmark_occluded"
        if kind == _LEAN_KIND and visibility.get("shoulder") is False:
            return "shoulder_landmark_occluded"
        if kind == _ROM_KIND and visibility.get("elbow") is False:
            return "elbow_landmark_occluded"
        if kind == _TARGET_KIND and visibility.get("arm") is False:
            return "arm_landmark_occluded"
    if kind == _LEAN_KIND and (
        rep.get("hip_occluded") is True or rep.get("hip_visible") is False
    ):
        return "hip_landmark_occluded"
    if kind == _ROM_KIND and (
        rep.get("elbow_occluded") is True or rep.get("elbow_visible") is False
    ):
        return "elbow_landmark_occluded"
    return None


def _read_metric(
    rep: Mapping[str, Any],
    names: tuple[str, ...],
    *,
    kind: str,
    config: CoachingConfig,
    expected_unit: str | None = None,
) -> dict[str, Any]:
    blocked = _visibility_blocked(rep, kind)
    if blocked:
        return {"value": None, "quality": None, "reason": blocked, "evidence_id": None}

    metrics = rep.get("metrics")
    raw: Any = None
    for name in names:
        if isinstance(metrics, Mapping) and name in metrics:
            raw = metrics[name]
            break
        if name in rep:
            raw = rep[name]
            break
    if raw is None:
        return {"value": None, "quality": None, "reason": "metric_missing", "evidence_id": None}

    if isinstance(raw, Mapping):
        status = raw.get("status", "available")
        if status != "available":
            return {
                "value": None,
                "quality": raw.get("quality"),
                "reason": raw.get("reason") or f"metric_{status}",
                "evidence_id": raw.get("evidence_id"),
            }
        value = raw.get("value")
        quality = raw.get("quality")
        unit = raw.get("unit")
        evidence_id = raw.get("evidence_id")
    else:
        value = raw
        quality = rep.get("quality", 1.0)
        unit = rep.get("unit")
        evidence_id = rep.get("evidence_id")

    if not is_finite_number(value):
        return {"value": None, "quality": quality, "reason": "metric_value_missing", "evidence_id": evidence_id}
    if quality is None:
        return {"value": None, "quality": None, "reason": "metric_quality_missing", "evidence_id": evidence_id}
    if not is_finite_number(quality) or not 0.0 <= float(quality) <= 1.0:
        raise CoachingInputError("invalid_review_rep", "metric quality must be within [0, 1]")
    if float(quality) < config.review_min_metric_quality:
        return {
            "value": None,
            "quality": float(quality),
            "reason": "metric_quality_below_threshold",
            "evidence_id": evidence_id,
        }
    if expected_unit is not None and unit is not None and str(unit) != expected_unit:
        return {"value": None, "quality": float(quality), "reason": "metric_unit_mismatch", "evidence_id": evidence_id}
    return {
        "value": float(value),
        "quality": float(quality),
        "reason": None,
        "evidence_id": evidence_id,
    }


def _evaluate_rep(
    rep: Mapping[str, Any],
    prompt: Mapping[str, Any],
    config: CoachingConfig,
) -> dict[str, Any]:
    target_name = str(prompt["target_metric"])
    target = _read_metric(
        rep, (target_name,), kind=_TARGET_KIND, config=config, expected_unit=str(prompt.get("unit"))
    )
    lean = _read_metric(rep, _LEAN_ALIASES, kind=_LEAN_KIND, config=config)
    rom = _read_metric(rep, _ROM_ALIASES, kind=_ROM_KIND, config=config)
    values = {"target": target.get("value"), "lean_back": lean.get("value"), "elbow_rom": rom.get("value")}
    reasons = {
        "target": target.get("reason"),
        "lean_back": lean.get("reason"),
        "elbow_rom": rom.get("reason"),
    }
    evidence = {
        "target": target.get("evidence_id"),
        "lean_back": lean.get("evidence_id"),
        "elbow_rom": rom.get("evidence_id"),
    }
    return {
        "rep_id": _rep_id(rep),
        "set_id": rep.get("set_id"),
        "event_version": rep.get("event_version"),
        "available_at_ms": rep.get("available_at_ms"),
        "values": values,
        "reasons": reasons,
        "evidence_ids": evidence,
        "complete": all(value is not None for value in values.values()),
    }


def _aggregate(values: list[float], aggregation: str) -> float:
    if aggregation == "mean":
        return float(sum(values) / len(values))
    if aggregation == "median":
        return float(statistics.median(values))
    raise CoachingInputError("invalid_aggregation", "aggregation must be 'mean' or 'median'")


def _window(reps: list[dict[str, Any]], aggregation: str) -> dict[str, Any]:
    return {
        "rep_ids": [item["rep_id"] for item in reps],
        "n_valid": len(reps),
        "values": {key: [item["values"][key] for item in reps] for key in ("target", "lean_back", "elbow_rom")},
        "aggregate": {
            key: _aggregate([item["values"][key] for item in reps], aggregation)
            for key in ("target", "lean_back", "elbow_rom")
        },
        "aggregation": aggregation,
        "evidence_ids": {
            key: [item["evidence_ids"].get(key) for item in reps]
            for key in ("target", "lean_back", "elbow_rom")
        },
    }


def _empty_window(aggregation: str) -> dict[str, Any]:
    return {
        "rep_ids": [],
        "n_valid": 0,
        "values": {"target": [], "lean_back": [], "elbow_rom": []},
        "aggregate": {"target": None, "lean_back": None, "elbow_rom": None},
        "aggregation": aggregation,
        "evidence_ids": {"target": [], "lean_back": [], "elbow_rom": []},
    }


def _validate_mdc(
    mdc: Any,
    *,
    prompt: Mapping[str, Any],
    condition_key: str,
    config: CoachingConfig,
) -> tuple[dict[str, Any] | None, bool, list[str]]:
    issues: list[str] = []
    if mdc is None:
        return None, False, ["mdc_missing"]
    if not isinstance(mdc, Mapping):
        return None, False, ["mdc_not_mapping"]
    value = mdc.get("value")
    if not is_finite_number(value) or float(value) <= 0.0:
        issues.append("mdc_value_invalid")
    if mdc.get("unit") != prompt.get("unit"):
        issues.append("mdc_unit_mismatch")
    if mdc.get("aggregation") != prompt.get("aggregation"):
        issues.append("mdc_aggregation_mismatch")
    source = mdc.get("source")
    if not isinstance(source, str) or not source.strip():
        issues.append("mdc_source_missing")
    condition_ok = False
    if "condition_key" in mdc and mdc.get("condition_key") is not None:
        condition_ok = str(mdc.get("condition_key")) == condition_key
        if not condition_ok:
            issues.append("mdc_condition_mismatch")
    elif isinstance(mdc.get("conditions"), Mapping):
        try:
            current = normalize_conditions(prompt.get("conditions") or {})
            supplied = normalize_conditions(mdc["conditions"])
            required = config.required_condition_keys(str(prompt.get("condition_profile", "standard")))
            condition_ok = all(
                canonical_json(jsonable(current.get(key))) == canonical_json(jsonable(supplied.get(key)))
                for key in required
                if current.get(key) is not None
            ) and all(current.get(key) is not None for key in required)
            if not condition_ok:
                issues.append("mdc_condition_mismatch")
        except Exception:
            issues.append("mdc_conditions_invalid")
            condition_ok = False
    else:
        issues.append("mdc_condition_missing")
    if mdc.get("same_condition") is False:
        issues.append("mdc_not_same_condition")
    return dict(mdc), not issues, issues


def review_response(
    prompt: Mapping[str, Any],
    subsequent_reps: Any,
    *,
    config: CoachingConfig | None = None,
) -> ReviewResult:
    """Review two pre-prompt and two post-prompt repetitions.

    ``prompt`` is normally ``FeedbackDecision.review_prompt`` produced by
    ``decide_feedback`` (or a mapping with the same documented fields).
    ``subsequent_reps`` is a list of repetition mappings, each with
    ``rep_id``/``event_version``/``available_at_ms``/``valid``/``conditions``
    and ``metrics`` (or flat metric fields) for target, lean-back and elbow
    ROM.  Values are degrees; the target metric uses ``prompt['unit']``.
    """

    if not isinstance(prompt, Mapping):
        raise CoachingInputError("invalid_prompt", "prompt must be a mapping")
    cfg = config or load_config()
    for required in ("feedback_id", "target_metric", "unit", "aggregation"):
        if not isinstance(prompt.get(required), str) or not prompt.get(required):
            raise CoachingInputError("invalid_prompt", f"prompt needs a non-empty {required}")
    aggregation = str(prompt["aggregation"])
    if aggregation not in {"mean", "median"}:
        raise CoachingInputError("invalid_aggregation", "aggregation must be 'mean' or 'median'")
    target_metric = str(prompt["target_metric"])
    unit = str(prompt["unit"])
    feedback_id = str(prompt["feedback_id"])
    prompt_set_id = prompt.get("set_id")
    prompt_set_id = str(prompt_set_id) if prompt_set_id is not None else None

    if subsequent_reps is None:
        subsequent_reps = []
    if isinstance(subsequent_reps, Mapping):
        subsequent_reps = [subsequent_reps]
    if not isinstance(subsequent_reps, (list, tuple)):
        raise CoachingInputError("invalid_subsequent_reps", "subsequent_reps must be a list")

    prompt_conditions = normalize_conditions(prompt.get("conditions") or {})
    profile = str(prompt.get("condition_profile", "standard"))
    required_keys = cfg.required_condition_keys(profile)
    condition_key = prompt.get("condition_key")
    if not isinstance(condition_key, str) or not condition_key:
        from .conditions import build_context_key

        condition_key = build_context_key(prompt_conditions, required_keys)

    deduped = _dedupe_reps(list(subsequent_reps))
    valid = [rep for rep in deduped if _rep_valid(rep)]
    source_set_ids = sorted(
        {str(rep.get("set_id")) for rep in valid if rep.get("set_id") is not None}
        | ({prompt_set_id} if prompt_set_id else set())
    )

    def _result(
        *,
        status: str,
        reasons: list[str],
        scope: str,
        pre_window: Mapping[str, Any],
        post_window: Mapping[str, Any],
        changes: Mapping[str, Any],
        mdc: Mapping[str, Any] | None,
        mdc_valid: bool,
        mdc_issues: list[str],
        comparability: Mapping[str, Any],
        assessed_at_ms: float | None,
    ) -> ReviewResult:
        post_ids = [str(item.get("rep_id", "")) for item in valid]
        review_id = "a16rv-" + digest_text(
            canonical_json(
                {
                    "feedback_id": feedback_id,
                    "post_ids": post_ids,
                    "post_event_versions": [item.get("event_version") for item in valid],
                    "aggregation": aggregation,
                    "mdc": jsonable(mdc),
                    "scope": scope,
                }
            ),
            length=20,
        )
        return ReviewResult(
            review_id=review_id,
            feedback_id=feedback_id,
            status=status,
            reasons=tuple(dict.fromkeys(reasons)),
            scope=scope,
            target_metric=target_metric,
            unit=unit,
            aggregation=aggregation,
            pre_window=jsonable(pre_window),
            post_window=jsonable(post_window),
            changes=jsonable(changes),
            mdc=jsonable(mdc) if mdc is not None else None,
            mdc_valid=mdc_valid,
            mdc_issues=tuple(mdc_issues),
            comparability=jsonable(comparability),
            source_set_ids=tuple(source_set_ids),
            prompt_set_id=prompt_set_id,
            causal_claim=False,
            notes=_NOTES,
            assessed_at_ms=assessed_at_ms,
        )

    base_comp = {
        "comparable": False,
        "status": "not_evaluated",
        "required_keys": list(required_keys),
        "checks": [],
        "missing_keys": [],
        "mismatched_keys": [],
        "source_set_ids": list(source_set_ids),
        "prompt_set_id": prompt_set_id,
    }

    empty_changes = {
        "target_metric": target_metric,
        "unit": unit,
        "target_deviation_delta": None,
        "trunk_lean_back_delta_deg": None,
        "elbow_rom_delta_deg": None,
    }

    if not valid:
        reasons = ["insufficient_followup_valid_reps"]
        if not deduped:
            reasons = ["no_subsequent_reps"]
        return _result(
            status="pending",
            reasons=reasons,
            scope="same_set_short_term",
            pre_window=_empty_window(aggregation),
            post_window=_empty_window(aggregation),
            changes=empty_changes,
            mdc=None,
            mdc_valid=False,
            mdc_issues=[],
            comparability=base_comp,
            assessed_at_ms=None,
        )

    set_ids = {str(rep.get("set_id")) for rep in valid if rep.get("set_id") is not None}
    if len(set_ids) > 1:
        return _result(
            status="not_comparable",
            reasons=["mixed_set_sources"],
            scope="mixed_set_sources",
            pre_window=_empty_window(aggregation),
            post_window=_empty_window(aggregation),
            changes=empty_changes,
            mdc=None,
            mdc_valid=False,
            mdc_issues=[],
            comparability={**base_comp, "status": "mixed_set_sources"},
            assessed_at_ms=None,
        )
    if set_ids and prompt_set_id is not None and next(iter(set_ids)) != prompt_set_id:
        scope = "next_set_unprompted"
    else:
        scope = "same_set_short_term"
        if prompt_set_id is not None and set_ids and next(iter(set_ids)) != prompt_set_id:
            scope = "next_set_unprompted"

    # Cross-set: require conditions to match and an explicitly unprompted next set.
    if scope == "next_set_unprompted":
        rows = [rep.get("conditions") or {} for rep in valid]
        comp = build_checks_from_rows(prompt_conditions, rows, required_keys)
        comp = {
            **comp,
            "source_set_ids": list(source_set_ids),
            "prompt_set_id": prompt_set_id,
        }
        if not comp["comparable"]:
            return _result(
                status="not_comparable",
                reasons=[comp["status"], "cross_set_condition_check_failed"],
                scope=scope,
                pre_window=_empty_window(aggregation),
                post_window=_empty_window(aggregation),
                changes=empty_changes,
                mdc=None,
                mdc_valid=False,
                mdc_issues=[],
                comparability=comp,
                assessed_at_ms=None,
            )
        for rep in valid:
            prompted = rep.get("prompted")
            if prompted is True or rep.get("set_had_prompt") is True:
                return _result(
                    status="not_eligible_next_set_prompted",
                    reasons=["next_set_had_prompt"],
                    scope=scope,
                    pre_window=_empty_window(aggregation),
                    post_window=_empty_window(aggregation),
                    changes=empty_changes,
                    mdc=None,
                    mdc_valid=False,
                    mdc_issues=[],
                    comparability=comp,
                    assessed_at_ms=None,
                )
        unknown = [rep for rep in valid if rep.get("prompted") is None and rep.get("set_had_prompt") is None]
        if unknown:
            return _result(
                status="pending",
                reasons=["next_set_prompt_status_unknown"],
                scope=scope,
                pre_window=_empty_window(aggregation),
                post_window=_empty_window(aggregation),
                changes=empty_changes,
                mdc=None,
                mdc_valid=False,
                mdc_issues=[],
                comparability=comp,
                assessed_at_ms=None,
            )
    else:
        rows = [rep.get("conditions") for rep in valid if isinstance(rep.get("conditions"), Mapping)]
        if len(rows) != len(valid):
            comp = {
                **base_comp,
                "status": "condition_missing",
                "missing_keys": list(required_keys),
            }
            return _result(
                status="not_comparable",
                reasons=["condition_missing"],
                scope=scope,
                pre_window=_empty_window(aggregation),
                post_window=_empty_window(aggregation),
                changes=empty_changes,
                mdc=None,
                mdc_valid=False,
                mdc_issues=[],
                comparability=comp,
                assessed_at_ms=None,
            )
        comp = build_checks_from_rows(prompt_conditions, rows, required_keys)
        comp = {**comp, "source_set_ids": list(source_set_ids), "prompt_set_id": prompt_set_id}
        if not comp["comparable"]:
            return _result(
                status="not_comparable",
                reasons=[comp["status"], "same_set_condition_check_failed"],
                scope=scope,
                pre_window=_empty_window(aggregation),
                post_window=_empty_window(aggregation),
                changes=empty_changes,
                mdc=None,
                mdc_valid=False,
                mdc_issues=[],
                comparability=comp,
                assessed_at_ms=None,
            )

    pre_raw = prompt.get("pre_reps")
    if not isinstance(pre_raw, (list, tuple)):
        pre_raw = []
    pre_deduped = _dedupe_reps([rep for rep in pre_raw if isinstance(rep, Mapping)])
    pre_valid = [rep for rep in pre_deduped if _rep_valid(rep)]
    pre_two = pre_valid[-2:]
    post_two = valid[:2]

    if len(post_two) < 2:
        return _result(
            status="pending",
            reasons=["insufficient_followup_valid_reps"],
            scope=scope,
            pre_window=_empty_window(aggregation),
            post_window=_empty_window(aggregation),
            changes=empty_changes,
            mdc=None,
            mdc_valid=False,
            mdc_issues=[],
            comparability={**comp, "comparable": True},
            assessed_at_ms=None,
        )

    if len(pre_two) < 2:
        return _result(
            status="pending",
            reasons=["insufficient_pre_window"],
            scope=scope,
            pre_window=_empty_window(aggregation),
            post_window=_empty_window(aggregation),
            changes=empty_changes,
            mdc=None,
            mdc_valid=False,
            mdc_issues=[],
            comparability={**comp, "comparable": True},
            assessed_at_ms=None,
        )

    pre_eval = [_evaluate_rep(rep, prompt, cfg) for rep in pre_two]
    post_eval = [_evaluate_rep(rep, prompt, cfg) for rep in post_two]

    def _first_missing(evaluated: list[dict[str, Any]], key: str) -> str | None:
        for item in evaluated:
            if item["values"].get(key) is None:
                return item["reasons"].get(key) or f"{key}_missing"
        return None

    for key, prefix in (("target", "target_metric"), ("lean_back", "compensation"), ("elbow_rom", "rom")):
        missing_pre = _first_missing(pre_eval, key)
        missing_post = _first_missing(post_eval, key)
        if missing_pre is not None or missing_post is not None:
            if key == "lean_back":
                reason = "compensation_evidence_unavailable"
            elif key == "target":
                reason = "target_metric_evidence_unavailable"
            else:
                reason = "rom_evidence_unavailable"
            detail = missing_post or missing_pre
            return _result(
                status="pending",
                reasons=[reason, f"{prefix}:{detail}"],
                scope=scope,
                pre_window=_empty_window(aggregation),
                post_window=_empty_window(aggregation),
                changes=empty_changes,
                mdc=None,
                mdc_valid=False,
                mdc_issues=[],
                comparability={**comp, "comparable": True},
                assessed_at_ms=None,
            )

    pre_window = _window(pre_eval, aggregation)
    post_window = _window(post_eval, aggregation)
    pre_target = pre_window["aggregate"]["target"]
    post_target = post_window["aggregate"]["target"]
    pre_lean = pre_window["aggregate"]["lean_back"]
    post_lean = post_window["aggregate"]["lean_back"]
    pre_rom = pre_window["aggregate"]["elbow_rom"]
    post_rom = post_window["aggregate"]["elbow_rom"]

    changes = {
        "target_metric": target_metric,
        "unit": unit,
        "target_deviation_delta": pre_target - post_target,
        "trunk_lean_back_delta_deg": post_lean - pre_lean,
        "elbow_rom_delta_deg": post_rom - pre_rom,
    }

    mdc_clean, mdc_valid, mdc_issues = _validate_mdc(
        prompt.get("mdc"), prompt=prompt, condition_key=condition_key, config=cfg
    )
    assessed_at_ms = None
    times = [rep.get("available_at_ms") for rep in valid if is_finite_number(rep.get("available_at_ms"))]
    if times:
        assessed_at_ms = float(max(times))

    if not mdc_valid:
        return _result(
            status="observed_change_only",
            reasons=["mdc_invalid", *mdc_issues],
            scope=scope,
            pre_window=pre_window,
            post_window=post_window,
            changes=changes,
            mdc=mdc_clean,
            mdc_valid=False,
            mdc_issues=mdc_issues,
            comparability={**comp, "comparable": True},
            assessed_at_ms=assessed_at_ms,
        )

    mdc_value = float(mdc_clean["value"])
    exceeds = changes["target_deviation_delta"] > mdc_value
    rom_shrunk = changes["elbow_rom_delta_deg"] < -cfg.review_rom_shrink_tolerance_deg
    lean_increased = (
        changes["trunk_lean_back_delta_deg"] > cfg.review_lean_increase_tolerance_deg
    )
    reasons: list[str] = []
    if not exceeds:
        reasons.append("delta_not_above_mdc")
    if rom_shrunk:
        reasons.append("rom_shrunk")
    if lean_increased:
        reasons.append("lean_back_increased")

    if reasons:
        status = "not_confirmed"
    elif scope == "next_set_unprompted":
        status = "next_set_maintenance_observed"
    else:
        status = "short_term_improvement_observed"

    return _result(
        status=status,
        reasons=reasons,
        scope=scope,
        pre_window=pre_window,
        post_window=post_window,
        changes=changes,
        mdc=mdc_clean,
        mdc_valid=True,
        mdc_issues=[],
        comparability={**comp, "comparable": True},
        assessed_at_ms=assessed_at_ms,
    )


__all__ = ["review_response"]
