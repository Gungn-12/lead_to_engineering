"""A16 get_reference: frozen as-of personal reference snapshots.

Design rules implemented here (v0.4 7.1):

* each metric takes the median of the **first three** valid, clean,
  same-phase repetitions visible at ``as_of_ms``;
* contaminated EMG is excluded from EMG references while qualified tempo /
  ROM observations from the same repetition remain independently usable;
* all keys of the chosen condition profile must be present and equal, else
  the metric is unavailable and the visible history is exposed beside it;
* the returned snapshot is deeply read-only and never changes after later
  reference updates or revision invalidations.
"""

from __future__ import annotations

import statistics
from typing import Any, Iterable, Mapping

from .config import (
    ALGORITHM_VERSION,
    SNAPSHOT_VERSION,
    CoachingConfig,
    load_config,
)
from .conditions import (
    build_checks_from_rows,
    build_context_key,
    compare_conditions,
    evaluate_current_keys,
    normalize_conditions,
    normalize_condition_value,
)
from .errors import CoachingInputError
from .types import MetricReference, ReferenceSnapshot
from .util import (
    as_float,
    as_int,
    canonical_json,
    deep_freeze,
    digest_text,
    is_finite_number,
    safe_token,
)

_OBS_INHERIT = (
    "rep_id",
    "set_id",
    "session_id",
    "subject_id",
    "phase",
    "event_version",
    "event_time_ms",
    "available_at_ms",
    "revision",
    "conditions",
    "day_id",
    "valid",
    "emg_clean",
    "status",
    "reason",
    "domain",
    "measurement_definition",
    "exclude_reason",
)

_EXCLUSION_PRIORITY = (
    "emg_contaminated",
    "emg_cleanliness_unknown",
    "quality_below_threshold",
    "quality_missing",
    "not_valid",
    "status_unavailable",
    "status_pending",
    "value_missing",
    "unit_mismatch",
    "definition_mismatch",
    "condition_mismatch",
    "condition_missing",
)


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise CoachingInputError("invalid_input", f"{name} must be a mapping")
    return value


def _parse_query(raw: Mapping[str, Any], observations: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise CoachingInputError("invalid_metric_query", "each metric query must be a mapping")
    metric_key = raw.get("metric_key")
    phase = raw.get("phase")
    if not isinstance(metric_key, str) or not metric_key:
        raise CoachingInputError("invalid_metric_query", "metric_key must be a non-empty string")
    if not isinstance(phase, str) or not phase:
        raise CoachingInputError("invalid_metric_query", "phase must be a non-empty string")
    unit = raw.get("unit")
    definition = raw.get("measurement_definition")
    inferred_defs = {
        item.get("measurement_definition", "")
        for item in observations
        if item.get("metric_key") == metric_key and item.get("phase") == phase
    }
    if unit in (None, ""):
        units = {
            item.get("unit", "")
            for item in observations
            if item.get("metric_key") == metric_key and item.get("phase") == phase
        }
        units.discard("")
        if len(units) == 1:
            unit = next(iter(units))
        else:
            raise CoachingInputError(
                "invalid_metric_query", "every metric query needs an explicit unit"
            )
    if definition in (None, ""):
        inferred_defs.discard("")
        if len(inferred_defs) == 1:
            definition = next(iter(inferred_defs))
        else:
            raise CoachingInputError(
                "invalid_metric_query",
                "every metric query needs an explicit measurement_definition",
            )
    if not isinstance(unit, str) or not unit:
        raise CoachingInputError("invalid_metric_query", "unit must be a non-empty string")
    if not isinstance(definition, str) or not definition:
        raise CoachingInputError("invalid_metric_query", "measurement_definition must be a string")
    domain = raw.get("domain")
    if domain is None:
        domain = "emg" if metric_key.lower().startswith("emg") else "generic"
    return {
        "metric_key": metric_key,
        "phase": phase,
        "unit": unit,
        "measurement_definition": definition,
        "domain": str(domain),
    }


def _parse_queries(
    context: Mapping[str, Any], observations: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    raw_queries = context.get("metric_queries")
    if raw_queries is None:
        if "metric_key" in context:
            raw_queries = [
                {
                    "metric_key": context.get("metric_key"),
                    "phase": context.get("phase"),
                    "unit": context.get("unit"),
                    "measurement_definition": context.get("measurement_definition"),
                    "domain": context.get("domain"),
                }
            ]
        else:
            raise CoachingInputError(
                "missing_metric_queries",
                "context needs metric_queries (or one metric_key/phase/unit query)",
            )
    if isinstance(raw_queries, Mapping):
        raw_queries = [raw_queries]
    if not isinstance(raw_queries, (list, tuple)) or not raw_queries:
        raise CoachingInputError("invalid_metric_queries", "metric_queries must be a non-empty list")
    queries = [_parse_query(item, observations) for item in raw_queries]
    keys = [item["metric_key"] for item in queries]
    if len(set(keys)) != len(keys):
        raise CoachingInputError(
            "duplicate_metric_query",
            "metric_key must be unique within one snapshot; use distinct keys for distinct phases",
        )
    return queries


def normalize_observation(
    raw: Mapping[str, Any],
    defaults: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalise one observation mapping without judging its eligibility."""

    if not isinstance(raw, Mapping):
        raise CoachingInputError("invalid_observation", "observation must be a mapping")
    data: dict[str, Any] = {}
    if defaults:
        for key in _OBS_INHERIT:
            if key in defaults and defaults[key] is not None:
                data[key] = defaults[key]
    data.update(raw)

    for required in ("metric_key", "phase", "rep_id"):
        if not isinstance(data.get(required), str) or not data.get(required):
            raise CoachingInputError(
                "invalid_observation", f"observation needs a non-empty {required}"
            )

    metric_key = str(data["metric_key"])
    phase = str(data["phase"])
    rep_id = str(data["rep_id"])
    revision = as_int(data.get("revision", 1), "observation revision")
    if revision < 1:
        raise CoachingInputError("invalid_observation", "revision must be >= 1")

    event_time = as_float(data.get("event_time_ms"), "event_time_ms")
    available = as_float(data.get("available_at_ms"), "available_at_ms")
    if event_time < 0 or available < 0:
        raise CoachingInputError("invalid_observation", "times must be >= 0")
    if available < event_time:
        raise CoachingInputError(
            "available_before_event", "available_at_ms must not be earlier than event_time_ms"
        )

    status = data.get("status", "available")
    if not isinstance(status, str) or not status:
        raise CoachingInputError("invalid_observation", "status must be a non-empty string")
    valid = data.get("valid")
    if valid is None:
        valid = status == "available"
    if not isinstance(valid, bool):
        raise CoachingInputError("invalid_observation", "valid must be boolean")

    quality = data.get("quality")
    if quality is not None:
        if not is_finite_number(quality) or not 0.0 <= float(quality) <= 1.0:
            raise CoachingInputError("invalid_observation", "quality must be within [0, 1]")
        quality = float(quality)

    value = data.get("value")
    if value is not None:
        if not is_finite_number(value):
            raise CoachingInputError("invalid_observation", "value must be a finite number or null")
        value = float(value)

    emg_clean = data.get("emg_clean")
    if emg_clean is not None and not isinstance(emg_clean, bool):
        raise CoachingInputError("invalid_observation", "emg_clean must be boolean or null")
    if emg_clean is None and raw.get("artifact") is True:
        emg_clean = False

    conditions = normalize_conditions(data.get("conditions"))
    definition = data.get("measurement_definition", "")
    if definition is None:
        definition = ""
    unit = data.get("unit", "")
    if unit is None:
        unit = ""
    event_version = data.get("event_version")
    if not isinstance(event_version, str) or not event_version:
        event_version = f"{rep_id}@{revision}"

    observation_id = data.get("observation_id")
    if not isinstance(observation_id, str) or not observation_id:
        observation_id = safe_token(
            f"{rep_id}:{metric_key}:{phase}:r{revision}", prefix="obs"
        )
    exclude_reason = data.get("exclude_reason")
    if exclude_reason is not None and not isinstance(exclude_reason, str):
        exclude_reason = str(exclude_reason)

    domain = data.get("domain") or (
        "emg" if metric_key.lower().startswith("emg") else "generic"
    )

    return {
        "observation_id": observation_id,
        "revision": revision,
        "rep_id": rep_id,
        "set_id": data.get("set_id"),
        "session_id": data.get("session_id"),
        "subject_id": data.get("subject_id"),
        "phase": phase,
        "metric_key": metric_key,
        "domain": str(domain),
        "value": value,
        "unit": str(unit) if unit is not None else "",
        "quality": quality,
        "status": status,
        "reason": data.get("reason"),
        "valid": bool(valid),
        "emg_clean": emg_clean,
        "event_time_ms": event_time,
        "available_at_ms": available,
        "event_version": event_version,
        "measurement_definition": str(definition),
        "day_id": data.get("day_id"),
        "conditions": conditions,
        "exclude_reason": exclude_reason,
    }


def _normalise_context_observations(
    context: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw = context.get("observations")
    if raw is None:
        raw = context.get("history", [])
    if isinstance(raw, Mapping):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise CoachingInputError("invalid_observations", "observations must be a list")
    defaults: dict[str, Any] = {"conditions": context.get("conditions")}
    for key in ("subject_id", "session_id", "set_id", "day_id"):
        if context.get(key) is not None:
            defaults[key] = context[key]
    return [normalize_observation(item, defaults) for item in raw]


def _latest_visible(
    observations: Iterable[dict[str, Any]], as_of: float
) -> tuple[list[dict[str, Any]], dict[tuple[str, str, str], list[dict[str, Any]]]]:
    """Pick the highest visible revision per (rep, metric, phase) lineage."""

    visible = [item for item in observations if item["available_at_ms"] <= as_of]
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for item in visible:
        key = (item["rep_id"], item["metric_key"], item["phase"])
        groups.setdefault(key, []).append(item)

    selected: list[dict[str, Any]] = []
    for key in sorted(groups, key=lambda k: (k[1], k[2], k[0])):
        versions = groups[key]
        top_revision = max(item["revision"] for item in versions)
        latest = [item for item in versions if item["revision"] == top_revision]
        by_digest: dict[str, dict[str, Any]] = {}
        for item in latest:
            by_digest.setdefault(canonical_json(item), item)
        if len(by_digest) == 1:
            chosen = dict(next(iter(by_digest.values())))
            chosen["_revision_conflict"] = False
            selected.append(chosen)
        else:
            conflict = dict(latest[0])
            conflict["_revision_conflict"] = True
            conflict["_conflict_count"] = len(latest)
            selected.append(conflict)
    return visible, groups, selected


def _gate_observation(
    item: dict[str, Any],
    *,
    query: dict[str, Any],
    current_conditions: Mapping[str, Any],
    required_keys: tuple[str, ...],
    scope_set_id: str | None,
    exclude_rep_ids: set[str],
    subject_id: str,
    config: CoachingConfig,
) -> str | None:
    """Return None for eligible, otherwise a stable machine-readable reason."""

    def cond_compare() -> str | None:
        obs_conditions = item.get("conditions") or {}
        missing = False
        mismatched = False
        for key in required_keys:
            cur = current_conditions.get(key)
            ref = obs_conditions.get(key)
            if cur is None or ref is None:
                missing = True
                continue
            if canonical_json(normalize_condition_value(cur)) != canonical_json(
                normalize_condition_value(ref)
            ):
                mismatched = True
        if missing:
            return "condition_missing"
        if mismatched:
            return "condition_mismatch"
        return None

    if item.get("_revision_conflict"):
        return "revision_conflict"
    if item.get("exclude_reason"):
        return str(item["exclude_reason"])
    if item["rep_id"] in exclude_rep_ids:
        return "current_rep_excluded"
    if item.get("subject_id") not in (None, "") and item["subject_id"] != subject_id:
        return "subject_mismatch"
    if scope_set_id is not None and item.get("set_id") != scope_set_id:
        return "set_mismatch"
    if not item["valid"]:
        return "not_valid"
    if item["status"] != "available":
        return "status_pending" if item["status"] == "pending" else "status_unavailable"
    if item["quality"] is None:
        return "quality_missing"
    if item["quality"] < config.reference_min_quality:
        return "quality_below_threshold"
    domain = str(query.get("domain") or item.get("domain") or "").lower()
    is_emg = "emg" in domain or query["metric_key"].lower().startswith("emg")
    if is_emg:
        if item.get("emg_clean") is None:
            return "emg_cleanliness_unknown"
        if item.get("emg_clean") is False:
            return "emg_contaminated"
    condition_reason = cond_compare()
    if condition_reason:
        return condition_reason
    if item.get("unit") != query["unit"]:
        return "unit_mismatch"
    if item.get("measurement_definition") != query["measurement_definition"]:
        return "definition_mismatch"
    if item["value"] is None:
        return "value_missing"
    return None


def _summarise_exclusion(excluded: list[dict[str, Any]]) -> tuple[str, list[str]]:
    reasons = sorted({str(item["reason"]) for item in excluded})
    if not reasons:
        return "no_observations_visible", reasons
    for reason in _EXCLUSION_PRIORITY:
        if reason in reasons:
            return reason, reasons
    return reasons[0], reasons


def _observation_summary(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "observation_id": item["observation_id"],
        "rep_id": item["rep_id"],
        "set_id": item.get("set_id"),
        "event_version": item["event_version"],
        "revision": item["revision"],
        "metric_key": item["metric_key"],
        "phase": item["phase"],
        "value": item["value"],
        "unit": item["unit"],
        "quality": item["quality"],
        "status": item["status"],
        "event_time_ms": item["event_time_ms"],
        "available_at_ms": item["available_at_ms"],
        "day_id": item.get("day_id"),
        "conditions": item.get("conditions", {}),
    }


def _contribution(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "observation_id": item["observation_id"],
        "rep_id": item["rep_id"],
        "set_id": item.get("set_id"),
        "session_id": item.get("session_id"),
        "event_version": item["event_version"],
        "value": item["value"],
        "unit": item["unit"],
        "quality": item["quality"],
        "event_time_ms": item["event_time_ms"],
        "available_at_ms": item["available_at_ms"],
        "day_id": item.get("day_id"),
        "revision": item["revision"],
    }


def _query_anchor(subject_id: str, query: Mapping[str, Any]) -> str:
    signature = canonical_json(
        {
            "subject_id": subject_id,
            "metric_key": query["metric_key"],
            "phase": query["phase"],
            "unit": query["unit"],
            "measurement_definition": query["measurement_definition"],
        }
    )
    return "a16query-" + digest_text(signature, length=16)


def evaluate_reference_draft(
    context: Mapping[str, Any],
    as_of: float,
    observations: Iterable[dict[str, Any]],
    config: CoachingConfig | None = None,
) -> dict[str, Any]:
    """Evaluate a snapshot draft (deterministic; no ids/revision assigned)."""

    cfg = config or load_config()
    if not isinstance(context, Mapping):
        raise CoachingInputError("invalid_context", "context must be a mapping")
    as_of_ms = as_float(as_of, "as_of")
    if as_of_ms < 0:
        raise CoachingInputError("invalid_as_of", "as_of must be >= 0")
    subject_id = context.get("subject_id")
    if not isinstance(subject_id, str) or not subject_id:
        raise CoachingInputError("invalid_context", "context needs a non-empty subject_id")
    conditions = normalize_conditions(context.get("conditions") or {})
    profile = str(context.get("condition_profile", "standard"))
    required_keys = cfg.required_condition_keys(profile)
    queries = _parse_queries(context, list(observations))
    context_key = build_context_key(conditions, required_keys)

    scope = context.get("scope")
    scope_set_id = context.get("set_id")
    if scope is None:
        scope = "set" if scope_set_id else "all_history"
    if scope not in {"set", "all_history"}:
        raise CoachingInputError("invalid_scope", "scope must be 'set' or 'all_history'")
    if scope == "set" and not scope_set_id:
        raise CoachingInputError("invalid_scope", "scope='set' needs context.set_id")
    if scope == "all_history":
        scope_set_id = None
    exclude_rep_ids = {str(item) for item in (context.get("exclude_rep_ids") or [])}
    if context.get("current_rep_id") is not None:
        exclude_rep_ids.add(str(context["current_rep_id"]))

    visible, groups, latest_dedupe = _latest_visible(observations, as_of_ms)

    current_missing, _ = evaluate_current_keys(conditions, required_keys)
    if current_missing:
        comparability = compare_conditions(conditions, conditions, required_keys)
        comparability["status"] = "condition_missing"
        comparability["comparable"] = False
        comparability["reason"] = "condition_key_missing"
    else:
        # rows that pass all non-condition gates establish the condition pool
        condition_pool: list[dict[str, Any]] = []
        for item in latest_dedupe:
            query = next(
                (q for q in queries if q["metric_key"] == item["metric_key"] and q["phase"] == item["phase"]),
                None,
            )
            if query is None:
                continue
            gate_without_condition = _gate_observation(
                item,
                query=query,
                current_conditions={**conditions, **{k: None for k in required_keys}},
                required_keys=(),
                scope_set_id=scope_set_id,
                exclude_rep_ids=exclude_rep_ids,
                subject_id=subject_id,
                config=cfg,
            )
            if gate_without_condition is None:
                condition_pool.append(item)
        matched_rows = []
        for item in condition_pool:
            mismatch = False
            missing = False
            for key in required_keys:
                cur = conditions.get(key)
                ref = item.get("conditions", {}).get(key)
                if cur is None or ref is None:
                    missing = True
                elif canonical_json(normalize_condition_value(cur)) != canonical_json(
                    normalize_condition_value(ref)
                ):
                    mismatch = True
            if not missing and not mismatch:
                matched_rows.append(item)
        if matched_rows:
            comparability = build_checks_from_rows(
                conditions, [item.get("conditions", {}) for item in matched_rows], required_keys
            )
        elif condition_pool:
            comparability = build_checks_from_rows(
                conditions, [item.get("conditions", {}) for item in condition_pool], required_keys
            )
        elif latest_dedupe:
            comparability = build_checks_from_rows(
                conditions, [item.get("conditions", {}) for item in latest_dedupe], required_keys
            )
            if comparability["comparable"]:
                comparability = {
                    **comparability,
                    "comparable": False,
                    "status": "no_reference_history",
                    "reason": "no_observations_visible",
                }
        else:
            comparability = build_checks_from_rows(conditions, [], required_keys)
            comparability = {
                **comparability,
                "comparable": False,
                "status": "no_reference_history",
                "reason": "no_observations_visible",
            }

    day_id = context.get("day_id", context.get("current_day_id"))
    reference_day_ids = sorted(
        {str(item.get("day_id")) for item in latest_dedupe if item.get("day_id") is not None}
    )
    cross_day: bool | None
    if day_id is None or not reference_day_ids:
        cross_day = None
    else:
        cross_day = any(day != str(day_id) for day in reference_day_ids)
    comparability = {
        **comparability,
        "profile": profile,
        "required_keys": list(required_keys),
        "cross_day": cross_day,
        "current_day_id": None if day_id is None else str(day_id),
        "reference_day_ids": reference_day_ids,
    }

    metric_dicts: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    history_rows: list[dict[str, Any]] = []

    for query in queries:
        metric_rows = [
            item
            for item in latest_dedupe
            if item["metric_key"] == query["metric_key"] and item["phase"] == query["phase"]
        ]
        # Exclude one query's metric from other-phase records (same lineage key
        # includes phase so they are separated above already).
        this_all_versions = [
            item
            for item in visible
            if item["metric_key"] == query["metric_key"] and item["phase"] == query["phase"]
        ]
        superseded = [
            item
            for item in this_all_versions
            if (item["rep_id"], item["revision"]) not in {
                (row["rep_id"], row["revision"]) for row in metric_rows
            }
        ]
        eligible: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []
        for item in metric_rows:
            reason = _gate_observation(
                item,
                query=query,
                current_conditions=conditions,
                required_keys=required_keys,
                scope_set_id=scope_set_id,
                exclude_rep_ids=exclude_rep_ids,
                subject_id=subject_id,
                config=cfg,
            )
            if reason is None:
                eligible.append(item)
            else:
                excluded.append(
                    {
                        "observation_id": item["observation_id"],
                        "event_version": item["event_version"],
                        "revision": item["revision"],
                        "reason": reason,
                    }
                )
        eligible.sort(key=lambda item: (item["event_time_ms"], item["observation_id"]))
        for item in metric_rows:
            history_rows.append(
                {
                    **_observation_summary(item),
                    "eligible": item in eligible,
                }
            )

        n_required = cfg.reference_take_first_n
        contribution_rows = eligible[:n_required]
        unit = query["unit"]
        definition = query["measurement_definition"]
        version = f"{definition}|median{n_required}|{ALGORITHM_VERSION}"

        if not comparability["comparable"]:
            status = "unavailable"
            primary = {
                "condition_missing": "condition_key_missing",
                "condition_mismatch": "condition_mismatch",
                "no_reference_history": "no_observations_visible",
            }.get(comparability["status"], "condition_not_comparable")
            metric_reason = primary
            value = None
            quality = 0.0
            contributions: list[dict[str, Any]] = []
            eligible_ids: list[str] = []
        elif len(eligible) >= n_required:
            values = [float(item["value"]) for item in contribution_rows]
            value = float(statistics.median(values))
            quality = min(float(item["quality"]) for item in contribution_rows)
            status = "available"
            metric_reason = None
            contributions = [_contribution(item) for item in contribution_rows]
            eligible_ids = [item["observation_id"] for item in eligible]
        elif eligible:
            value = None
            quality = 0.0
            status = "pending"
            metric_reason = "insufficient_valid_repetitions"
            contributions = []
            eligible_ids = [item["observation_id"] for item in eligible]
        else:
            value = None
            quality = 0.0
            if metric_rows:
                status = "unavailable"
                metric_reason, _ = _summarise_exclusion(excluded)
            else:
                status = "unavailable"
                metric_reason = "no_observations_visible"
            contributions = []
            eligible_ids = []

        source_pool: list[str] = []
        for item in contributions:
            if item["observation_id"] not in source_pool:
                source_pool.append(item["observation_id"])
        if status != "available":
            for obs_id in eligible_ids:
                if obs_id not in source_pool:
                    source_pool.append(obs_id)
        if not source_pool and metric_rows:
            source_pool = [item["observation_id"] for item in metric_rows]
        if not source_pool:
            source_pool = [_query_anchor(subject_id, query)]

        metric_dict = {
            "metric_key": query["metric_key"],
            "phase": query["phase"],
            "value": value,
            "unit": unit,
            "quality": quality,
            "status": status,
            "reason": metric_reason,
            "n_required": n_required,
            "n_valid": len(eligible),
            "aggregation": "median",
            "measurement_definition": definition,
            "version": version,
            "contributions": contributions,
            "eligible_observation_ids": eligible_ids,
            "excluded": excluded,
            "superseded": [
                {
                    "observation_id": item["observation_id"],
                    "event_version": item["event_version"],
                    "revision": item["revision"],
                    "reason": "superseded_by_revision",
                }
                for item in superseded
            ],
        }
        entry: dict[str, Any] = {
            "metric_key": query["metric_key"],
            "value": value,
            "unit": unit,
            "quality": quality,
            "status": status,
            "source_ids": list(dict.fromkeys(source_pool)),
            "version": version,
        }
        if status != "available":
            entry["reason"] = metric_reason or "unavailable"
        metric_dicts.append(metric_dict)
        entries.append(entry)

    family_signature = canonical_json(
        {
            "subject_id": subject_id,
            "context_key": context_key,
            "condition_profile": profile,
            "queries": queries,
            "scope": scope,
            "scope_set_id": scope_set_id,
            "exclude_rep_ids": sorted(exclude_rep_ids),
        }
    )
    query_signature = canonical_json(queries)
    return {
        "as_of_ms": as_of_ms,
        "subject_id": subject_id,
        "context_key": context_key,
        "condition_profile": profile,
        "conditions": conditions,
        "comparability": comparability,
        "metrics": metric_dicts,
        "entries": entries,
        "visible_history": history_rows,
        "family_signature": family_signature,
        "query_signature": query_signature,
        "scope": scope,
        "scope_set_id": scope_set_id,
        "exclude_rep_ids": sorted(exclude_rep_ids),
        "required_condition_keys": list(required_keys),
    }


def build_snapshot_from_draft(
    draft: Mapping[str, Any], snapshot_id: str, revision: int, config: CoachingConfig
) -> ReferenceSnapshot:
    """Attach id/revision and freeze a draft into ``ReferenceSnapshot``."""

    if not isinstance(revision, int) or revision < 1:
        raise ValueError("snapshot revision must be a positive integer")
    metrics: dict[str, MetricReference] = {}
    frozen_metrics: dict[str, MetricReference] = {}
    for raw in draft["metrics"]:
        item = MetricReference(
            metric_key=raw["metric_key"],
            phase=raw["phase"],
            value=raw["value"],
            unit=raw["unit"],
            quality=raw["quality"],
            status=raw["status"],
            reason=raw["reason"],
            n_required=raw["n_required"],
            n_valid=raw["n_valid"],
            aggregation=raw["aggregation"],
            measurement_definition=raw["measurement_definition"],
            version=raw["version"],
            contributions=deep_freeze(raw["contributions"]),
            eligible_observation_ids=tuple(raw["eligible_observation_ids"]),
            excluded=deep_freeze(raw["excluded"]),
            superseded=deep_freeze(raw.get("superseded", [])),
        )
        metrics[raw["metric_key"]] = item
        frozen_metrics[raw["metric_key"]] = item

    entries = [dict(item) for item in draft["entries"]]
    source_ids: list[str] = []
    for entry in entries:
        for source in entry["source_ids"]:
            if source not in source_ids:
                source_ids.append(source)
    if not source_ids:
        source_ids = ["a16ref-empty-query"]

    record = {
        "schema_version": "1.0.0",
        "record_type": "reference_snapshot",
        "id": snapshot_id,
        "revision": revision,
        "source_ids": source_ids,
        "event_time_ms": draft["as_of_ms"],
        "available_at_ms": draft["as_of_ms"],
        "revision_time_ms": draft["as_of_ms"],
        "subject_id": draft["subject_id"],
        "context_key": draft["context_key"],
        "as_of_ms": draft["as_of_ms"],
        "snapshot_version": SNAPSHOT_VERSION,
        "entries": entries,
    }

    comparability = {
        **draft["comparability"],
        "visible_history_count": len(draft["visible_history"]),
    }

    context_view = {
        "reference_snapshot_id": snapshot_id,
        "reference_revision": revision,
        "snapshot_version": SNAPSHOT_VERSION,
        "algorithm_version": ALGORITHM_VERSION,
        "as_of_ms": draft["as_of_ms"],
        "subject_id": draft["subject_id"],
        "context_key": draft["context_key"],
        "condition_profile": draft["condition_profile"],
        "conditions": draft["conditions"],
        "comparability": comparability,
        "values": {key: item.value for key, item in metrics.items()},
        "statuses": {key: item.status for key, item in metrics.items()},
        "units": {key: item.unit for key, item in metrics.items()},
        "reasons": {key: item.reason for key, item in metrics.items()},
        "measurement_definitions": {
            key: item.measurement_definition for key, item in metrics.items()
        },
        "contributing_event_versions": {
            key: [row["event_version"] for row in item.contributions]
            for key, item in metrics.items()
        },
        "metrics": {key: item.to_dict() for key, item in metrics.items()},
        "entries": entries,
        "record": record,
    }

    return ReferenceSnapshot(
        snapshot_id=snapshot_id,
        revision=revision,
        snapshot_version=SNAPSHOT_VERSION,
        algorithm_version=ALGORITHM_VERSION,
        as_of_ms=draft["as_of_ms"],
        subject_id=draft["subject_id"],
        context_key=draft["context_key"],
        condition_profile=draft["condition_profile"],
        conditions=deep_freeze(draft["conditions"]),
        comparability=deep_freeze(comparability),
        metrics=deep_freeze(frozen_metrics),
        entries=deep_freeze(entries),
        record=deep_freeze(record),
        visible_history=deep_freeze(draft["visible_history"]),
        context_view=deep_freeze(context_view),
    )


def get_reference(
    context: Mapping[str, Any],
    as_of: float,
    *,
    ledger: Any | None = None,
    config: CoachingConfig | None = None,
) -> ReferenceSnapshot:
    """Return an immutable personal-reference snapshot visible at ``as_of``.

    Parameters
    ----------
    context:
        Mapping with ``subject_id``, ``conditions``, ``metric_queries`` and
        optionally ``day_id``, ``scope`` (``set`` or ``all_history``),
        ``set_id``, ``exclude_rep_ids`` and ``observations``.  The stateful
        ``ledger`` path reads observation history from the ledger instead.
    as_of:
        Session-time milliseconds, inclusive visibility boundary
        (``available_at_ms <= as_of``).  It is not a device timestamp.
    ledger:
        Optional explicit A16 state owner (see ``CoachingLedger``).  Without
        it the call is pure and returns revision 1 of a fresh snapshot id.
    """

    if ledger is not None:
        return ledger.get_reference(context, as_of)
    cfg = config or load_config()
    context = _require_mapping(context, "context")
    observations = _normalise_context_observations(context)
    draft = evaluate_reference_draft(context, as_of, observations, cfg)
    pure_id = "a16refp-" + digest_text(
        draft["family_signature"] + "|as_of=" + canonical_json(draft["as_of_ms"]),
        length=20,
    )
    return build_snapshot_from_draft(draft, pure_id, 1, cfg)


__all__ = [
    "evaluate_reference_draft",
    "get_reference",
    "normalize_observation",
]
