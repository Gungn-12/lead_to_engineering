"""Read-only adapter for the A16 frozen ``ReferenceSnapshot``.

A14 never recomputes or updates a reference.  It reads exactly the one
snapshot given by the caller: snapshot id, revision and ``as_of_ms`` are
echoed in every result and used as the only comparability gate
(``comparability.comparable is True``).  The snapshot object/mapping is never
mutated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .errors import PerformanceInputError
from .types import ReferenceTrace
from .util import is_number

REQUIRED_BY_PROFILE = {
    "standard": (
        "action_variant",
        "load_kg",
        "camera_position",
        "side",
        "wear_orientation",
        "strap_tightness",
        "calibration_version",
    ),
    "tempo": (
        "action_variant",
        "load_kg",
        "camera_position",
        "side",
        "wear_orientation",
        "strap_tightness",
        "calibration_version",
        "target_tempo",
        "rom_band",
        "measurement_method",
    ),
}


@dataclass(frozen=True)
class ReferenceView:
    """Plain read-only view built from an A16 snapshot (or a plain mapping)."""

    present: bool = False
    snapshot_id: str | None = None
    revision: int | None = None
    as_of_ms: float | None = None
    subject_id: str | None = None
    context_key: str | None = None
    condition_profile: str | None = None
    comparable: bool | None = None
    comparability_status: str | None = None
    comparability_reason: str | None = None
    missing_keys: tuple[str, ...] = ()
    mismatched_keys: tuple[str, ...] = ()
    matched_keys: tuple[str, ...] = ()
    values: Mapping[str, Any] = field(default_factory=dict)
    statuses: Mapping[str, Any] = field(default_factory=dict)
    reasons: Mapping[str, Any] = field(default_factory=dict)
    units: Mapping[str, Any] = field(default_factory=dict)
    measurement_definitions: Mapping[str, Any] = field(default_factory=dict)
    contributing_event_versions: Mapping[str, Any] = field(default_factory=dict)
    conditions: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def metric_status(self, metric_key: str) -> str | None:
        value = self.statuses.get(metric_key)
        return None if value is None else str(value)

    def metric_value(self, metric_key: str) -> float | None:
        value = self.values.get(metric_key)
        if value is None or not is_number(value):
            return None
        return float(value)

    def metric_unit(self, metric_key: str) -> str | None:
        value = self.units.get(metric_key)
        return None if value is None else str(value)

    def metric_definition(self, metric_key: str) -> str | None:
        value = self.measurement_definitions.get(metric_key)
        return None if value is None else str(value)


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    return {}


def _as_snapshot_mapping(reference: Any) -> Mapping[str, Any] | None:
    if reference is None:
        return None
    if isinstance(reference, Mapping):
        return reference
    to_a00 = getattr(reference, "to_a00_context", None)
    if callable(to_a00):
        got = to_a00()
        if isinstance(got, Mapping):
            return got
    to_dict = getattr(reference, "to_dict", None)
    if callable(to_dict):
        got = to_dict()
        if isinstance(got, Mapping):
            return got
    raise PerformanceInputError(
        "invalid_reference",
        "reference must be an A16 ReferenceSnapshot, its to_a00_context()/to_dict() mapping, or None",
    )


def _values_from_entries(entries: Any) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    values: dict[str, Any] = {}
    statuses: dict[str, Any] = {}
    reasons: dict[str, Any] = {}
    units: dict[str, Any] = {}
    if isinstance(entries, (list, tuple)):
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            key = entry.get("metric_key")
            if not isinstance(key, str) or not key:
                continue
            values[key] = entry.get("value")
            statuses[key] = entry.get("status")
            reasons[key] = entry.get("reason")
            units[key] = entry.get("unit")
    return values, statuses, reasons, units


def read_reference(reference: Any) -> ReferenceView:
    """Normalize the one supplied snapshot without mutating or re-querying it."""

    data = _as_snapshot_mapping(reference)
    if data is None:
        return ReferenceView(
            present=False,
            warnings=("reference_missing",),
        )

    snapshot_id = data.get("reference_snapshot_id", data.get("snapshot_id", data.get("id")))
    revision = data.get("reference_revision", data.get("revision"))
    as_of = data.get("as_of_ms")
    if as_of is not None and not is_number(as_of):
        raise PerformanceInputError("invalid_reference", "reference as_of_ms must be a finite number")
    if revision is not None:
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise PerformanceInputError("invalid_reference", "reference revision must be an integer")

    comparability = _mapping(data.get("comparability"))
    comparable_raw = comparability.get("comparable")
    comparable: bool | None = comparable_raw if isinstance(comparable_raw, bool) else None
    comparability_status = comparability.get("status")
    comparability_reason = comparability.get("reason")

    values = data.get("values")
    statuses = data.get("statuses") or {}
    reasons = data.get("reasons") or {}
    units = data.get("units") or {}
    if not isinstance(values, Mapping):
        values, e_statuses, e_reasons, e_units = _values_from_entries(data.get("entries"))
        statuses = statuses or e_statuses
        reasons = reasons or e_reasons
        units = units or e_units
    nodes = data.get("metrics")
    if isinstance(nodes, Mapping):
        # Richer per-metric maps are authoritative for metric-level fields.
        values = dict(values) if isinstance(values, Mapping) else {}
        statuses = dict(statuses) if isinstance(statuses, Mapping) else {}
        reasons = dict(reasons) if isinstance(reasons, Mapping) else {}
        units = dict(units) if isinstance(units, Mapping) else {}
        for key, node in nodes.items():
            if not isinstance(node, Mapping):
                continue
            if key not in values and node.get("value") is not None:
                values[key] = node.get("value")
            if key not in statuses:
                statuses[key] = node.get("status")
            if key not in reasons:
                reasons[key] = node.get("reason")
            if key not in units:
                units[key] = node.get("unit")

    raw_definitions = data.get("measurement_definitions") or {}
    definitions = dict(raw_definitions) if isinstance(raw_definitions, Mapping) else {}
    if isinstance(nodes, Mapping):
        for key, node in nodes.items():
            if isinstance(node, Mapping) and node.get("measurement_definition"):
                definitions.setdefault(str(key), node.get("measurement_definition"))
    contrib = data.get("contributing_event_versions") or {}
    if isinstance(nodes, Mapping) and not contrib:
        built: dict[str, list[str]] = {}
        for key, node in nodes.items():
            if isinstance(node, Mapping):
                rows = node.get("contributions")
                if isinstance(rows, (list, tuple)):
                    built[str(key)] = [
                        str(row.get("event_version"))
                        for row in rows
                        if isinstance(row, Mapping) and row.get("event_version")
                    ]
        contrib = built

    profile = data.get("condition_profile")
    warnings: list[str] = []
    if profile is None:
        warnings.append("reference_condition_profile_missing")
    elif str(profile) != "tempo":
        warnings.append("tempo_condition_profile_not_checked")
    if comparable is None and not comparability:
        warnings.append("comparability_missing")

    return ReferenceView(
        present=True,
        snapshot_id=None if snapshot_id is None else str(snapshot_id),
        revision=None if revision is None else int(revision),
        as_of_ms=None if as_of is None else float(as_of),
        subject_id=None if data.get("subject_id") is None else str(data.get("subject_id")),
        context_key=None if data.get("context_key") is None else str(data.get("context_key")),
        condition_profile=None if profile is None else str(profile),
        comparable=comparable,
        comparability_status=None if comparability_status is None else str(comparability_status),
        comparability_reason=None if comparability_reason is None else str(comparability_reason),
        missing_keys=tuple(str(x) for x in (comparability.get("missing_keys") or ())),
        mismatched_keys=tuple(str(x) for x in (comparability.get("mismatched_keys") or ())),
        matched_keys=tuple(str(x) for x in (comparability.get("matched_keys") or ())),
        values=dict(values) if isinstance(values, Mapping) else {},
        statuses=dict(statuses) if isinstance(statuses, Mapping) else {},
        reasons=dict(reasons) if isinstance(reasons, Mapping) else {},
        units=dict(units) if isinstance(units, Mapping) else {},
        measurement_definitions=dict(definitions) if isinstance(definitions, Mapping) else {},
        contributing_event_versions={
            str(k): tuple(str(x) for x in (v or ()))
            for k, v in (contrib.items() if isinstance(contrib, Mapping) else ())
        },
        conditions=_mapping(data.get("conditions")),
        warnings=tuple(warnings),
    )


def _comparability_reason(view: ReferenceView) -> str:
    status = (view.comparability_status or "").strip()
    if status == "condition_missing":
        return "condition_key_missing"
    if status == "condition_mismatch":
        return "condition_mismatch"
    if status == "no_reference_history":
        return "no_reference_history"
    if view.comparability_reason:
        return str(view.comparability_reason)
    if status:
        return status
    return "comparability_unknown"


def gate_reference_metric(
    view: ReferenceView,
    metric_key: str,
    *,
    expected_unit: str | None = None,
    expected_measurement_definition: str | None = None,
) -> dict[str, Any]:
    """Apply the comparability + availability gate to one snapshot metric.

    Returns a small dict: ``available``, ``value``, ``status``, ``reason``.
    The returned ``status`` is ``available`` / ``pending`` / ``unavailable``.
    """

    if not view.present:
        return {"available": False, "value": None, "status": "unavailable", "reason": "reference_missing"}

    if view.comparable is not True:
        return {
            "available": False,
            "value": None,
            "status": "unavailable",
            "reason": _comparability_reason(view),
        }

    status = view.statuses.get(metric_key)
    if status is None:
        return {
            "available": False,
            "value": None,
            "status": "unavailable",
            "reason": "reference_metric_missing",
        }
    status_text = str(status)
    if status_text == "pending":
        return {
            "available": False,
            "value": None,
            "status": "pending",
            "reason": str(view.reasons.get(metric_key) or "reference_pending"),
        }
    if status_text != "available":
        return {
            "available": False,
            "value": None,
            "status": "unavailable",
            "reason": str(view.reasons.get(metric_key) or "reference_unavailable"),
        }

    unit = view.units.get(metric_key)
    if expected_unit is not None and unit is not None and str(unit) != expected_unit:
        return {
            "available": False,
            "value": None,
            "status": "unavailable",
            "reason": "reference_unit_mismatch",
        }
    definition = view.measurement_definitions.get(metric_key)
    if expected_measurement_definition is not None:
        if definition is None:
            return {
                "available": False,
                "value": None,
                "status": "unavailable",
                "reason": "reference_measurement_definition_missing",
            }
        if str(definition) != expected_measurement_definition:
            return {
                "available": False,
                "value": None,
                "status": "unavailable",
                "reason": "reference_measurement_definition_mismatch",
            }

    value = view.values.get(metric_key)
    if value is None:
        return {
            "available": False,
            "value": None,
            "status": "unavailable",
            "reason": "reference_value_missing",
        }
    if not is_number(value):
        return {
            "available": False,
            "value": None,
            "status": "unavailable",
            "reason": "reference_value_invalid",
        }
    return {"available": True, "value": float(value), "status": "available", "reason": None}


def base_trace(view: ReferenceView) -> ReferenceTrace:
    """Snapshot-level trace (no metric gate applied)."""

    return ReferenceTrace(
        snapshot_id=view.snapshot_id,
        revision=view.revision,
        as_of_ms=view.as_of_ms,
        condition_profile=view.condition_profile,
        comparable=view.comparable,
        comparability_status=view.comparability_status,
        missing_keys=view.missing_keys,
        mismatched_keys=view.mismatched_keys,
        warnings=view.warnings,
    )


def metric_trace(
    view: ReferenceView,
    metric_key: str,
    evaluation: Mapping[str, Any],
) -> ReferenceTrace:
    """Snapshot-level trace plus the gate outcome for one metric."""

    base = base_trace(view)
    contributing = view.contributing_event_versions.get(metric_key, ())
    return ReferenceTrace(
        snapshot_id=base.snapshot_id,
        revision=base.revision,
        as_of_ms=base.as_of_ms,
        condition_profile=base.condition_profile,
        comparable=base.comparable,
        comparability_status=base.comparability_status,
        missing_keys=base.missing_keys,
        mismatched_keys=base.mismatched_keys,
        warnings=base.warnings,
        metric_key=metric_key,
        metric_status=str(evaluation.get("status")),
        metric_reason=None if evaluation.get("reason") is None else str(evaluation.get("reason")),
        metric_value=None if evaluation.get("value") is None else float(evaluation.get("value")),
        metric_unit=view.metric_unit(metric_key),
        measurement_definition=view.metric_definition(metric_key),
        contributing_event_versions=tuple(str(x) for x in contributing),
    )


__all__ = [
    "REQUIRED_BY_PROFILE",
    "ReferenceView",
    "base_trace",
    "gate_reference_metric",
    "metric_trace",
    "read_reference",
]
