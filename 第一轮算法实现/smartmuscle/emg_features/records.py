"""Optional adapters from A07 values to contract-1.0.0 A01 Metric/Evidence records.

The algorithm entries return plain dataclasses first.  These helpers are for
callers that already own record identity/revision/visibility and want to emit
schema-valid A01 records.  They never invent revision or source ids: callers
must supply them (source ids default to the result's recorded source ids only
when that tuple is non-empty).
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from .config import CONTRACT_VERSION, PROFILE_WELCH
from .types import PHASE_METRIC_UNITS, PhaseFeatureResult
from .whole_session import WHOLE_SESSION_FEATURE_SPEC


def safe_token(value: Any, fallback: str = "a07") -> str:
    text = str(value) if value not in (None, "") else fallback
    out = re.sub(r"[^A-Za-z0-9_.:-]+", "-", text).strip("-")
    if not out:
        out = fallback
    if not re.match(r"^[A-Za-z0-9]", out):
        out = f"{fallback}-{out}"
    return out[:120]


def phase_feature_spec(result: PhaseFeatureResult) -> dict[str, Any]:
    """Contract ``FeatureSpec`` mapping for a phase_features result."""

    return {
        "feature_id": "a07_phase_emg_v1",
        "feature_version": result.feature_version,
        "feature_scope": "phase",
        "mdf_profile": PROFILE_WELCH,
        "branch": result.branch,
        "sampling_rate_hz": 500.0,
        "window_type": "hann_periodic",
        "window_samples": 256,
        "overlap_samples": 128,
        "band_hz": [20.0, 210.0],
        "algorithm_version": PROFILE_WELCH,
    }


def whole_session_feature_spec() -> dict[str, Any]:
    return dict(WHOLE_SESSION_FEATURE_SPEC)


def _check_times(event_time_ms: float, available_at_ms: float | None, end_ms: float) -> tuple[float, float]:
    try:
        event = float(event_time_ms)
    except (TypeError, ValueError) as exc:
        raise ValueError("event_time_ms must be numeric") from exc
    available = float(end_ms if available_at_ms is None else available_at_ms)
    return event, available


def phase_evidence_record(
    result: PhaseFeatureResult,
    *,
    record_id: str,
    revision: int = 1,
    source_ids: Sequence[str] | None = None,
    event_time_ms: float | None = None,
    available_at_ms: float | None = None,
    revision_time_ms: float | None = None,
    include_full_result: bool = True,
) -> dict[str, Any]:
    """Build one contract ``evidence`` record for a phase_features result."""

    sources = list(result.source_ids if source_ids is None else source_ids)
    if not sources:
        raise ValueError("a contract evidence record needs at least one source id")
    event = float(result.start_ms if event_time_ms is None else event_time_ms)
    available = float(result.end_ms if available_at_ms is None else available_at_ms)
    rev_time = float(available if revision_time_ms is None else revision_time_ms)
    if available < event:
        raise ValueError("available_at_ms must be >= event_time_ms")
    if rev_time < available:
        raise ValueError("revision_time_ms must be >= available_at_ms")
    payload: dict[str, Any] = {
        "phase_type": result.phase_type,
        "phase_status": result.phase_status,
        "scope": "phase",
        "branch": result.branch,
        "mdf_profile": result.mdf_profile,
        "metrics": {name: metric.to_dict() for name, metric in result.metrics.items()},
        "envelope_point_count": 0 if not result.envelope else len(result.envelope.get("time_ms", [])),
        "n_windows": None if result.spectrum is None else result.spectrum.get("n_windows"),
        "synthetic": False,
    }
    if include_full_result:
        payload["result"] = result.to_dict()
    record: dict[str, Any] = {
        "schema_version": CONTRACT_VERSION,
        "record_type": "evidence",
        "id": record_id,
        "revision": int(revision),
        "source_ids": sources,
        "event_time_ms": event,
        "available_at_ms": available,
        "revision_time_ms": rev_time,
        "kind": "phase_emg_features",
        "quality": float(result.quality),
        "status": result.status,
        "feature_spec": phase_feature_spec(result),
        "payload": payload,
    }
    if result.rep_id is not None:
        record["subject_ids"] = [str(result.rep_id)]
        record["interval"] = {"start_ms": float(result.start_ms), "end_ms": float(result.end_ms)}
    if result.reason:
        record["reason"] = str(result.reason)
    return record


def phase_metric_records(
    result: PhaseFeatureResult,
    *,
    id_prefix: str,
    revision: int = 1,
    source_ids: Sequence[str] | None = None,
    event_time_ms: float | None = None,
    available_at_ms: float | None = None,
    revision_time_ms: float | None = None,
    metric_keys: Sequence[str] | None = None,
    metric_key_prefix: str = "emg.phase",
) -> tuple[dict[str, Any], ...]:
    """One contract ``metric`` record per requested A07 phase metric."""

    sources = list(result.source_ids if source_ids is None else source_ids)
    if not sources:
        raise ValueError("a contract metric record needs at least one source id")
    event = float(result.start_ms if event_time_ms is None else event_time_ms)
    available = float(result.end_ms if available_at_ms is None else available_at_ms)
    rev_time = float(available if revision_time_ms is None else revision_time_ms)
    if available < event:
        raise ValueError("available_at_ms must be >= event_time_ms")
    if rev_time < available:
        raise ValueError("revision_time_ms must be >= available_at_ms")
    keys = list(result.metrics) if metric_keys is None else list(metric_keys)
    scope: dict[str, Any] = {"window": {"start_ms": float(result.start_ms), "end_ms": float(result.end_ms)}}
    for field in ("session_id", "set_id", "rep_id", "phase_id"):
        value = getattr(result, field)
        if value is not None:
            scope[field] = str(value)
    records: list[dict[str, Any]] = []
    for name in keys:
        metric = result.metrics[name]
        unit = PHASE_METRIC_UNITS.get(name, metric.unit)
        record: dict[str, Any] = {
            "schema_version": CONTRACT_VERSION,
            "record_type": "metric",
            "id": safe_token(f"{id_prefix}-{name}"),
            "revision": int(revision),
            "source_ids": sources,
            "event_time_ms": event,
            "available_at_ms": available,
            "revision_time_ms": rev_time,
            "metric_key": f"{metric_key_prefix}.{result.phase_type}.{name}",
            "value": None if metric.value is None else float(metric.value),
            "unit": unit,
            "quality": float(metric.quality),
            "status": metric.status,
            "scope": dict(scope),
            "version": metric.version,
        }
        if metric.reason:
            record["reason"] = str(metric.reason)
        records.append(record)
    return tuple(records)


__all__ = [
    "phase_evidence_record",
    "phase_feature_spec",
    "phase_metric_records",
    "safe_token",
    "whole_session_feature_spec",
]
