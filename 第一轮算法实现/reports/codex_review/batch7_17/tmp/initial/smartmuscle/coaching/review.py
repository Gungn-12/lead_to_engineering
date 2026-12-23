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
from .conditions import (
    build_checks_from_rows,
    build_context_key,
    evaluate_current_keys,
    normalize_conditions,
)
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
    if rep.get("status") in {
        "superseded",
        "retracted",
        "withdrawn",
        "cancelled",
        "canceled",
        "pending",
        "pending_confirmation",
    }:
        return False
    return True


def _prompt_fact_active(rep: Mapping[str, Any]) -> bool:
    """Whether a record can still carry a group-level prompt fact.

    ``valid=False`` describes measurement eligibility and must not erase the
    fact that the group was prompted.  Explicitly revoked/superseded records
    are excluded (A16 spec 2, batch7_04).
    """

    if rep.get("superseded") is True or rep.get("superseded_by"):
        return False
    if rep.get("status") in {"superseded", "retracted", "withdrawn", "cancelled", "canceled"}:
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


def _nonempty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _missing_condition_keys(
    rows: list[Any], required_keys: tuple[str, ...]
) -> list[str]:
    missing: set[str] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            missing.update(required_keys)
            continue
        row_missing, _ = evaluate_current_keys(row, required_keys)
        missing.update(row_missing)
    return sorted(missing)


def _window_integrity_issues(
    prompt: Mapping[str, Any],
    pre_two: list[Mapping[str, Any]],
    post_two: list[Mapping[str, Any]],
) -> tuple[list[str], list[str]]:
    """Round-7 review hardening: identity, causal time, independence, version.

    Returns ``(missing_reasons, mismatch_reasons)``.  Missing evidence is a
    pending refusal; contradictory evidence is not comparable.  Event time
    (when the repetition happened) and available time (when it became usable)
    are checked separately, never collapsed into one ordering key.
    """

    missing: list[str] = []
    mismatch: list[str] = []
    issued = prompt.get("issued_at_ms")
    if not is_finite_number(issued):
        missing.append("prompt_issued_at_missing")
    prompt_subject = prompt.get("subject_id")
    prompt_session = prompt.get("session_id")
    prompt_set = prompt.get("set_id")
    if not _nonempty_text(prompt_subject):
        missing.append("prompt_subject_missing")
    if not _nonempty_text(prompt_session):
        missing.append("prompt_session_missing")
    if not _nonempty_text(prompt_set):
        missing.append("prompt_set_missing")

    for label, window in (("pre", pre_two), ("post", post_two)):
        seen_versions: set[str] = set()
        for rep in window:
            event = rep.get("event_time_ms")
            available = rep.get("available_at_ms")
            if not is_finite_number(event):
                missing.append(f"{label}_event_time_ms_missing")
            if not is_finite_number(available):
                missing.append(f"{label}_available_at_ms_missing")
            event_version = rep.get("event_version")
            if not _nonempty_text(event_version):
                missing.append(f"{label}_event_version_missing")
            elif event_version in seen_versions:
                missing.append(f"duplicate_event_version_in_{label}_window")
            else:
                seen_versions.add(event_version)
            if "revision" in rep:
                revision = rep.get("revision")
                if (
                    isinstance(revision, bool)
                    or not isinstance(revision, int)
                    or revision < 1
                ):
                    missing.append(f"{label}_revision_invalid")

            subject = rep.get("subject_id")
            if not _nonempty_text(subject):
                missing.append(f"{label}_subject_missing")
            elif _nonempty_text(prompt_subject) and subject != prompt_subject:
                mismatch.append(f"{label}_subject_mismatch")
            session = rep.get("session_id")
            if not _nonempty_text(session):
                missing.append(f"{label}_session_missing")
            elif _nonempty_text(prompt_session) and session != prompt_session:
                mismatch.append(f"{label}_session_mismatch")
            rep_set = rep.get("set_id")
            if prompt_set is not None:
                if not _nonempty_text(rep_set):
                    missing.append(f"{label}_set_missing")
                elif label == "pre" and str(rep_set) != str(prompt_set):
                    mismatch.append("pre_set_mismatch")

            if is_finite_number(event) and is_finite_number(available) and available < event:
                mismatch.append(f"{label}_available_before_event_time")
            if is_finite_number(issued) and is_finite_number(event):
                if label == "pre" and event >= issued:
                    mismatch.append("pre_rep_event_not_before_prompt")
                elif label == "post" and event <= issued:
                    mismatch.append("post_rep_event_not_after_prompt")
            if is_finite_number(issued) and is_finite_number(available):
                if label == "pre" and available > issued:
                    mismatch.append("pre_available_after_prompt")
                elif label == "post" and available < issued:
                    mismatch.append("post_available_before_prompt")

    pre_ids = {_rep_id(rep) for rep in pre_two}
    post_ids = {_rep_id(rep) for rep in post_two}
    if pre_ids & post_ids:
        mismatch.append("pre_post_rep_overlap")

    pre_versions = {
        str(rep.get("event_version")) for rep in pre_two if _nonempty_text(rep.get("event_version"))
    }
    post_versions = {
        str(rep.get("event_version")) for rep in post_two if _nonempty_text(rep.get("event_version"))
    }
    if pre_versions & post_versions:
        mismatch.append("pre_post_event_version_overlap")

    pre_evidence_owner: dict[str, str] = {}
    post_evidence_owner: dict[str, str] = {}
    for rep in pre_two:
        for evidence_id in _rep_evidence_ids(rep):
            if evidence_id in pre_evidence_owner and pre_evidence_owner[evidence_id] != _rep_id(rep):
                mismatch.append("duplicate_evidence_id_in_pre_window")
            pre_evidence_owner[evidence_id] = _rep_id(rep)
    for rep in post_two:
        for evidence_id in _rep_evidence_ids(rep):
            if evidence_id in post_evidence_owner and post_evidence_owner[evidence_id] != _rep_id(rep):
                mismatch.append("duplicate_evidence_id_in_post_window")
            post_evidence_owner[evidence_id] = _rep_id(rep)
    if set(pre_evidence_owner) & set(post_evidence_owner):
        mismatch.append("pre_post_evidence_overlap")
    return missing, mismatch


def _same_version_conflicts(reps: Any) -> bool:
    """True if the same rep/version appears twice with different content."""

    if not isinstance(reps, (list, tuple)):
        return False
    seen: dict[tuple[str, str, int], str] = {}
    for rep in reps:
        if not isinstance(rep, Mapping):
            continue
        event_version = rep.get("event_version")
        if not _nonempty_text(event_version):
            continue
        key = (_rep_id(rep), str(event_version), _rep_revision(rep))
        signature = canonical_json(jsonable(rep))
        if key in seen and seen[key] != signature:
            return True
        seen[key] = signature
    return False


def _normalized_metric_view(rep: Mapping[str, Any]) -> dict[str, Any]:
    """One view over nested ``metrics`` and top-level flat metric fields.

    A16.1: evidence-id collection and metric reading must see the same
    normalized entries.  Nested ``metrics`` wins over a same-named flat field
    (the documented precedence from the previous implementation).
    """

    view: dict[str, Any] = {}
    metrics = rep.get("metrics")
    if isinstance(metrics, Mapping):
        for key, value in metrics.items():
            view[str(key)] = value
    for key, value in rep.items():
        if key == "metrics":
            continue
        if isinstance(value, Mapping) and str(key) not in view:
            view[str(key)] = value
    return view


def _rep_evidence_ids(rep: Mapping[str, Any]) -> set[str]:
    """Collect per-rep evidence ids from the same normalized metric view."""

    ids: set[str] = set()
    top = rep.get("evidence_ids")
    if isinstance(top, (list, tuple)):
        ids.update(str(item) for item in top if _nonempty_text(item))
    if _nonempty_text(rep.get("evidence_id")):
        ids.add(str(rep["evidence_id"]))
    for item in _normalized_metric_view(rep).values():
        if isinstance(item, Mapping) and _nonempty_text(item.get("evidence_id")):
            ids.add(str(item["evidence_id"]))
    return ids


def _ambiguous_revision_order(reps: Any) -> bool:
    """A16.2: refuse to guess revision order without explicit revision numbers.

    A group of distinct records for the same rep is only ordered when every
    distinct record has an explicit positive integer ``revision`` and those
    revisions are unique.  Version strings are never parsed for ordering.
    """

    if not isinstance(reps, (list, tuple)):
        return False
    groups: dict[str, dict[str, Mapping[str, Any]]] = {}
    for rep in reps:
        if not isinstance(rep, Mapping):
            continue
        signature = canonical_json(jsonable(rep))
        groups.setdefault(_rep_id(rep), {})[signature] = rep
    for group in groups.values():
        if len(group) <= 1:
            continue
        explicit: list[int] = []
        for rep in group.values():
            revision = rep.get("revision")
            if (
                isinstance(revision, bool)
                or not isinstance(revision, int)
                or revision < 1
            ):
                return True
            explicit.append(revision)
        if len(set(explicit)) != len(explicit):
            return True
    return False


def _dedupe_reps(reps: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    # Identity must be scoped by session + set BEFORE picking the latest
    # revision.  A same rep_id in another session/group must not shadow the
    # target group's prompt fact (batch7_06 spec 2).
    by_id: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for rep in reps:
        key = (
            str(rep.get("session_id")),
            str(rep.get("set_id")),
            _rep_id(rep),
        )
        existing = by_id.get(key)
        if existing is None or _rep_revision(rep) >= _rep_revision(existing):
            by_id[key] = rep
    return sorted(
        by_id.values(),
        key=lambda rep: (
            _rep_time(rep),
            _rep_id(rep),
            str(rep.get("session_id")),
            str(rep.get("set_id")),
        ),
    )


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

    metrics = _normalized_metric_view(rep)
    raw: Any = None
    for name in names:
        if name in metrics:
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
    if expected_unit is not None:
        if unit is None or str(unit) == "":
            return {
                "value": None,
                "quality": float(quality),
                "reason": "metric_unit_missing",
                "evidence_id": evidence_id,
            }
        if str(unit) != expected_unit:
            return {
                "value": None,
                "quality": float(quality),
                "reason": "metric_unit_mismatch",
                "evidence_id": evidence_id,
            }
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
    lean = _read_metric(
        rep, _LEAN_ALIASES, kind=_LEAN_KIND, config=config, expected_unit="deg"
    )
    rom = _read_metric(
        rep, _ROM_ALIASES, kind=_ROM_KIND, config=config, expected_unit="deg"
    )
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
        "subject_id": rep.get("subject_id"),
        "session_id": rep.get("session_id"),
        "revision": rep.get("revision", 1),
        "event_version": rep.get("event_version"),
        "event_time_ms": rep.get("event_time_ms"),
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
        "event_versions": [item.get("event_version") for item in reps],
        "event_time_ms": [item.get("event_time_ms") for item in reps],
        "available_at_ms": [item.get("available_at_ms") for item in reps],
        "subject_ids": [item.get("subject_id") for item in reps],
        "session_ids": [item.get("session_id") for item in reps],
        "set_ids": [item.get("set_id") for item in reps],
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
        "event_versions": [],
        "event_time_ms": [],
        "available_at_ms": [],
        "subject_ids": [],
        "session_ids": [],
        "set_ids": [],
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
    condition_checks = 0
    if "condition_key" in mdc and mdc.get("condition_key") is not None:
        condition_checks += 1
        if str(mdc.get("condition_key")) != condition_key:
            issues.append("mdc_condition_mismatch")
    # A16.3: when both condition_key and conditions details are supplied, both
    # must agree with the actual conditions.  Never skip the details merely
    # because a matching key exists.
    has_conditions_detail = "conditions" in mdc and mdc.get("conditions") is not None
    if has_conditions_detail:
        condition_checks += 1
        # batch7_04: an explicitly present but non-mapping details field is
        # malformed and must not be silently treated as an omitted detail.
        # A missing (or None) details field remains the legal key-only form.
        if not isinstance(mdc.get("conditions"), Mapping):
            issues.append("mdc_conditions_invalid")
        else:
            try:
                current = normalize_conditions(prompt.get("conditions") or {})
                supplied = normalize_conditions(mdc["conditions"])
                required = config.required_condition_keys(str(prompt.get("condition_profile", "standard")))
                conditions_equal = all(current.get(key) is not None for key in required) and all(
                    canonical_json(jsonable(current.get(key))) == canonical_json(jsonable(supplied.get(key)))
                    for key in required
                )
                if not conditions_equal:
                    issues.append("mdc_condition_mismatch")
            except Exception:
                issues.append("mdc_conditions_invalid")
    if condition_checks == 0:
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
    # P2c: always rebuild the condition key from the *actual* conditions; a
    # caller-supplied old condition_key (and old MDC) must not stay valid
    # after the load/variant conditions change.
    condition_key = build_context_key(prompt_conditions, required_keys)
    supplied_condition_key = prompt.get("condition_key")
    prompt_condition_key_mismatch = bool(
        isinstance(supplied_condition_key, str)
        and supplied_condition_key
        and supplied_condition_key != condition_key
    )

    raw_pre_for_conflict = prompt.get("pre_reps")
    if not isinstance(raw_pre_for_conflict, (list, tuple)):
        raw_pre_for_conflict = []
    pre_version_conflict = _same_version_conflicts(raw_pre_for_conflict)
    post_version_conflict = _same_version_conflicts(list(subsequent_reps))
    pre_revision_ambiguous = _ambiguous_revision_order(raw_pre_for_conflict)
    post_revision_ambiguous = _ambiguous_revision_order(list(subsequent_reps))
    review_input_digest = digest_text(
        canonical_json(
            {"prompt": jsonable(prompt), "subsequent_reps": jsonable(subsequent_reps)}
        ),
        length=20,
    )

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
        clean_reasons = tuple(dict.fromkeys(reasons))
        review_id = "a16rv-" + digest_text(
            canonical_json(
                {
                    "input_digest": review_input_digest,
                    "feedback_id": feedback_id,
                    "status": status,
                    "reasons": list(clean_reasons),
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
            reasons=clean_reasons,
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

    if pre_version_conflict or post_version_conflict:
        conflict_reasons = []
        if pre_version_conflict:
            conflict_reasons.append("conflicting_same_version_records_in_pre_window")
        if post_version_conflict:
            conflict_reasons.append("conflicting_same_version_records_in_post_window")
        conflict_reasons.append("conflicting_same_version_records")
        return _result(
            status="not_comparable",
            reasons=conflict_reasons,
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

    if pre_revision_ambiguous or post_revision_ambiguous:
        return _result(
            status="not_comparable",
            reasons=["ambiguous_rep_version_order"],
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
        missing_keys = _missing_condition_keys(rows, required_keys)
        if missing_keys:
            comp = {
                **base_comp,
                "status": "condition_missing",
                "missing_keys": missing_keys,
            }
            return _result(
                status="not_comparable",
                reasons=["condition_missing", "cross_set_condition_check_failed"],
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
        # A16 group-level prompt facts: use the effective (deduped) records of
        # the target session/set BEFORE filtering by measurement eligibility.
        # An invalid action therefore cannot hide "this group was prompted".
        # Old revisions were already deduped away; revoked records are
        # filtered here; records of other sessions/groups are not consulted.
        target_set = next(iter(set_ids)) if set_ids else None
        prompt_session = prompt.get("session_id")
        # batch7_06: an active record of the target group with no session
        # identity cannot be treated as evidence of "not prompted".
        if _nonempty_text(prompt_session) and any(
            _prompt_fact_active(rep)
            and (target_set is None or str(rep.get("set_id")) == target_set)
            and not _nonempty_text(rep.get("session_id"))
            for rep in deduped
        ):
            return _result(
                status="pending",
                reasons=["source_session_missing"],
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
        prompt_fact_records = [
            rep
            for rep in deduped
            if _prompt_fact_active(rep)
            and (target_set is None or str(rep.get("set_id")) == target_set)
            and (not _nonempty_text(prompt_session) or rep.get("session_id") == prompt_session)
        ]
        unknown_prompt_state: list[Mapping[str, Any]] = []
        invalid_prompt_state: list[Mapping[str, Any]] = []
        for rep in prompt_fact_records:
            flags: list[Any] = []
            for field in ("prompted", "set_had_prompt"):
                if field in rep and rep.get(field) is not None:
                    flags.append(rep.get(field))
            if any(flag is True for flag in flags):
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
            if any(not isinstance(flag, bool) for flag in flags):
                invalid_prompt_state.append(rep)
                continue
            if any(flag is False for flag in flags):
                continue
            unknown_prompt_state.append(rep)
        if invalid_prompt_state:
            return _result(
                status="pending",
                reasons=[
                    "next_set_prompt_status_invalid",
                    "next_set_prompt_status_not_boolean",
                ],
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
        if unknown_prompt_state:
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
        missing_keys = _missing_condition_keys(rows, required_keys)
        if missing_keys:
            comp = {
                **base_comp,
                "status": "condition_missing",
                "missing_keys": missing_keys,
            }
            return _result(
                status="not_comparable",
                reasons=["condition_missing", "same_set_condition_check_failed"],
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

    # Round-7 hardening: causal time, identity, independence and version.
    # All four checks are done for both windows before any improvement math.
    missing_issues, mismatch_issues = _window_integrity_issues(prompt, pre_two, post_two)
    if missing_issues:
        return _result(
            status="pending",
            reasons=[*missing_issues, "review_window_evidence_missing"],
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
    if mismatch_issues:
        return _result(
            status="not_comparable",
            reasons=mismatch_issues,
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

    pre_rows_raw = [rep.get("conditions") for rep in pre_two]
    if any(not isinstance(row, Mapping) for row in pre_rows_raw):
        return _result(
            status="not_comparable",
            reasons=["pre_condition_missing"],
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
    missing_keys = _missing_condition_keys(pre_rows_raw, required_keys)
    if missing_keys:
        return _result(
            status="not_comparable",
            reasons=["condition_missing", "pre_window_condition_check_failed"],
            scope=scope,
            pre_window=_empty_window(aggregation),
            post_window=_empty_window(aggregation),
            changes=empty_changes,
            mdc=None,
            mdc_valid=False,
            mdc_issues=[],
            comparability={
                **base_comp,
                "status": "condition_missing",
                "missing_keys": missing_keys,
                "source_set_ids": list(source_set_ids),
                "prompt_set_id": prompt_set_id,
            },
            assessed_at_ms=None,
        )
    pre_comp = build_checks_from_rows(prompt_conditions, pre_rows_raw, required_keys)
    if not pre_comp["comparable"]:
        return _result(
            status="not_comparable",
            reasons=[pre_comp["status"], "pre_window_condition_check_failed"],
            scope=scope,
            pre_window=_empty_window(aggregation),
            post_window=_empty_window(aggregation),
            changes=empty_changes,
            mdc=None,
            mdc_valid=False,
            mdc_issues=[],
            comparability={
                **pre_comp,
                "source_set_ids": list(source_set_ids),
                "prompt_set_id": prompt_set_id,
            },
            assessed_at_ms=None,
        )
    comp = {
        **comp,
        "pre_window_checks": pre_comp["checks"],
        "pre_window_comparable": pre_comp["comparable"],
    }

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
    if prompt_condition_key_mismatch:
        mdc_issues = [*mdc_issues, "prompt_condition_key_mismatch"]
        mdc_valid = False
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
