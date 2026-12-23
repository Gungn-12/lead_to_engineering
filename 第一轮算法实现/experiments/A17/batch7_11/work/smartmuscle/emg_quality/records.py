"""Optional adapters from A05 result values to contract 1.0.0 records.

The algorithm entries return small immutable A05 dataclasses.  When A00/A01
needs wire records, these adapters construct a schema-valid ``quality_flag`` or
``evidence`` without changing the algorithm result or any count/status.  Record
identity, revision, source ids and actual visibility time remain caller-owned:
A05 must not invent provenance or rewrite historical flags.
"""
from __future__ import annotations

from typing import Any, Sequence

from .assessment import RepAssessment
from .causal import StreamScreenResult
from .constants import FEATURE_VERSION, MODULE_VERSION


def _validate(record: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.core import validate_record

    result = validate_record(record)
    if not result.valid:
        raise ValueError(f"invalid contract v1 record: {result.to_dict()}")
    return record


def _result_metrics(result: StreamScreenResult | RepAssessment) -> tuple[str, ...]:
    return tuple(result.restricted_metric_keys)


def to_quality_flag_record(
    result: StreamScreenResult | RepAssessment,
    *,
    record_id: str,
    revision: int,
    source_ids: Sequence[str],
    affected_ids: Sequence[str] | None = None,
    event_time_ms: float,
    available_at_ms: float,
    revision_time_ms: float | None = None,
) -> dict[str, Any] | None:
    """Return a contract ``quality_flag`` for an active/cleared A05 result.

    Clean and unavailable results return None: absence of a flag is not a
    separate zero-filled observation.  On a hit the caller supplies a stable
    record id/revision and real source/visibility provenance.  The caller must
    append a new revision rather than overwrite an old flag.  ``affected_ids``
    defaults to the rep id only when it is genuinely available; otherwise it
    is required explicitly.  No output of this function deletes an event.
    """

    stream = isinstance(result, StreamScreenResult)
    rep = isinstance(result, RepAssessment)
    if not (stream or rep):
        raise TypeError("result must be StreamScreenResult or RepAssessment")
    active = result.status in {"suspected", "recovery_pending", "contaminated"}
    cleared = result.status == "cleared"
    if not (active or cleared):
        return None

    if affected_ids is None:
        if rep and result.rep_id:
            affected_ids = (result.rep_id,)
        else:
            raise ValueError("affected_ids is required when no stable rep id is available")
    if revision_time_ms is None:
        revision_time_ms = float(available_at_ms)
    code = "emg_contact_artifact_suspected" if stream else "emg_contact_artifact"
    status = "active" if active else "cleared"
    metric_keys = list(_result_metrics(result))
    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "quality_flag",
        "id": record_id,
        "revision": int(revision),
        "source_ids": list(source_ids),
        "event_time_ms": float(event_time_ms),
        "available_at_ms": float(available_at_ms),
        "revision_time_ms": float(revision_time_ms),
        "code": code,
        "severity": "warning" if active else "info",
        "status": status,
        "reason": (str(result.reason) if active else "recovery_observed"),
        "affected_ids": list(affected_ids),
    }
    quality = None
    if stream and result.risk is not None:
        quality = min(1.0, max(0.0, 1.0 - float(result.risk)))
    elif rep and result.probability is not None:
        quality = min(1.0, max(0.0, 1.0 - float(result.probability)))
    if quality is not None:
        record["quality"] = quality
    if metric_keys:
        record["metric_keys"] = metric_keys
    return _validate(record)


def result_to_evidence_record(
    result: StreamScreenResult | RepAssessment,
    *,
    record_id: str,
    revision: int,
    source_ids: Sequence[str],
    event_time_ms: float,
    available_at_ms: float,
    revision_time_ms: float | None = None,
) -> dict[str, Any]:
    """Wrap an A05 result as a schema-valid contract ``evidence`` record."""

    if not isinstance(result, (StreamScreenResult, RepAssessment)):
        raise TypeError("result must be StreamScreenResult or RepAssessment")
    if revision_time_ms is None:
        revision_time_ms = float(available_at_ms)
    stream = isinstance(result, StreamScreenResult)
    kind = "emg_quality_t1_screen" if stream else "emg_quality_rep_assessment"
    status_map = {
        "clean": "available", "suspected": "available", "recovery_pending": "available",
        "cleared": "available", "contaminated": "available", "unavailable": "unavailable",
    }
    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": record_id,
        "revision": int(revision),
        "source_ids": list(source_ids),
        "event_time_ms": float(event_time_ms),
        "available_at_ms": float(available_at_ms),
        "revision_time_ms": float(revision_time_ms),
        "kind": kind,
        "status": status_map.get(result.status, "unavailable"),
        "reason": str(result.reason),
        "payload": {
            "module_version": MODULE_VERSION,
            "feature_version": FEATURE_VERSION,
            "result": result.to_dict(),
        },
    }
    window = result.window if stream else (
        result.affected_metrics.windows[0] if result.affected_metrics.windows else None
    )
    if window is not None:
        record["interval"] = {"start_ms": window.start_ms, "end_ms": window.end_ms}
    if stream and result.risk is not None:
        record["quality"] = min(1.0, max(0.0, 1.0 - float(result.risk)))
    elif isinstance(result, RepAssessment) and result.probability is not None:
        record["quality"] = min(1.0, max(0.0, 1.0 - float(result.probability)))
    return _validate(record)


__all__ = ["result_to_evidence_record", "to_quality_flag_record"]
