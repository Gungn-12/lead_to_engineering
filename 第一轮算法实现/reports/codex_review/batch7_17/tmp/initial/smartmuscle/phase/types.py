"""JSON-safe result types for A11 turn candidates and phase resolutions."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Any, Mapping

from .config import CONFIG_VERSION, MODULE_VERSION
from .errors import PhaseInputError
from .nextrep import validate_next_rep


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if hasattr(value, "to_dict"):
        return _jsonable(value.to_dict())
    if hasattr(value, "item"):
        return value.item()
    return value


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def safe_token(value: str | None, fallback: str = "unknown") -> str:
    """ASCII-only record-id token; never used for labels or decisions."""

    text = str(value) if value not in (None, "") else fallback
    token = re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-")
    return token or fallback


def _next_ref_matches(stored: Mapping[str, Any], current: Mapping[str, Any]) -> bool:
    for key in set(stored) | set(current):
        if key == "session_id":
            continue
        if stored.get(key) != current.get(key):
            return False
    left_session, right_session = stored.get("session_id"), current.get("session_id")
    if left_session is not None and right_session is not None and left_session != right_session:
        return False
    return True


@dataclass(frozen=True)
class GridDiagnostics:
    """The exact historical grid and the actual channels used by A11."""

    rep_start_ms: int
    rep_end_ms: int
    denominator_ms: float
    sample_count: int
    first_t_ms: float | None
    last_t_ms: float | None
    first_phase: float | None
    last_phase: float | None
    imu_first_index: int | None
    imu_last_index: int | None
    imu_sample_count: int
    imu_status: str
    imu_reason: str | None
    flex_anchor_first_ms: float | None
    flex_anchor_last_ms: float | None
    flex_anchor_count: int
    flex_last_source_index: int | None
    flex_status: str
    flex_reason: str | None
    flex_right_clamped_count: int
    flex_interrupts: int
    smoothing_window_samples: int
    normalization_floor: float
    config_version: str = CONFIG_VERSION

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class AxisEstimate:
    """Early-window mean minus late-window mean, in rad/s."""

    vector_rad_s: tuple[float, float, float] | None
    norm_rad_s: float | None
    epsilon_rad_s: float
    early_sample_count: int
    late_sample_count: int
    status: str
    reason: str | None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class TurnCandidate:
    """One single-turn estimate and enough provenance to compare routes."""

    name: str
    method: str
    time_ms: float | None
    phase: float | None
    cost: float | None
    confidence: float | None
    available: bool
    reason: str | None
    search_low_phase: float | None = None
    search_high_phase: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class BoundaryEstimate:
    """One named boundary.  ``time_ms`` is session time, not receipt time."""

    name: str
    time_ms: float | None
    status: str
    reason: str | None
    error_ms: float | None
    confidence: float | None
    method: str | None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class PhaseInterval:
    """A half-open phase interval ``[start_ms, end_ms)``."""

    phase_type: str
    start_ms: float
    end_ms: float
    start_error_ms: float
    end_error_ms: float
    status: str
    reason: str | None
    start_boundary: str | None
    end_boundary: str | None
    confidence: float | None
    method: str | None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class RestIntervalView:
    """Bottom wait between motion end and next onset; deliberately not a Phase."""

    start_ms: float
    end_ms: float | None
    start_error_ms: float
    end_error_ms: float | None
    status: str
    reason: str | None
    after_rep_id: str | None
    before_rep_id: str | None
    confidence: float | None
    method: str | None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class TurnCandidates:
    """Return type of :func:`smartmuscle.phase.turn_candidates`.

    ``status`` describes data/route availability, not a clinical confirmation:
    ``available`` / ``pending`` / ``incomplete`` / ``axis_degenerate`` /
    ``unavailable``.  ``extended`` contains named boundary candidates only in
    the explicit extended strategy.
    """

    strategy: str
    rep_id: str | None
    session_id: str | None
    set_id: str | None
    revision: int | None
    start_ms: int
    end_ms: int
    grid: GridDiagnostics
    axis: AxisEstimate
    candidates: tuple[TurnCandidate, ...]
    preferred: str | None
    status: str
    reason: str | None
    reasons: tuple[str, ...]
    search_low_phase: float | None
    search_high_phase: float | None
    extended: Mapping[str, Any] = field(default_factory=dict)
    module_version: str = MODULE_VERSION
    config_version: str = CONFIG_VERSION

    def candidate(self, name: str) -> TurnCandidate | None:
        for item in self.candidates:
            if item.name == name:
                return item
        return None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True)
class PhaseResolution:
    """Return type of :func:`smartmuscle.phase.resolve_phases`.

    A11 owns the phase values; A09 owns repetition count and identity.  A
    resolution never changes ``rep`` and never emits a rest interval as Phase.
    """

    strategy: str
    rep_id: str | None
    session_id: str | None
    set_id: str | None
    revision: int
    supersedes_revision: int | None
    start_ms: int
    end_ms: int
    status: str
    reason: str | None
    reasons: tuple[str, ...]
    method: str | None
    confidence: float | None
    turn_time_ms: float | None
    turn_candidate: str | None
    boundaries: tuple[BoundaryEstimate, ...]
    phases: tuple[PhaseInterval, ...]
    rest_interval: RestIntervalView | None
    four_stage_complete: bool
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    module_version: str = MODULE_VERSION
    config_version: str = CONFIG_VERSION
    source_ids: tuple[str, ...] = ()
    quality: float | None = None
    source_revision: int | None = None
    source_status: str | None = None
    source_countable: bool | None = None
    available_at_ms: float | None = None
    next_rep_ref: Mapping[str, Any] | None = None

    def boundary(self, name: str) -> BoundaryEstimate | None:
        for item in self.boundaries:
            if item.name == name:
                return item
        return None

    def phase(self, phase_type: str) -> PhaseInterval | None:
        for item in self.phases:
            if item.phase_type == phase_type:
                return item
        return None

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))

    def to_a01_records(
        self,
        rep: Any,
        *,
        revision: int | None = None,
        id_prefix: str = "phase",
        record_status: str = "pending",
        available_at_ms: float | None = None,
        revision_time_ms: float | None = None,
        include_rest: bool = True,
        next_rep: Any = None,
    ) -> tuple[dict[str, Any], ...]:
        """Convert this value into A01 ``phase`` records (and a rest record).

        The default is ``pending``: this batch has no independent phase
        validation that would justify writing ``confirmed``.  Callers may choose
        ``confirmed`` only after their own confirmation workflow.  Full-segment
        evidence is conservatively made visible at the later of rep end,
        captured A09 availability, and an explicit availability override.
        """

        if record_status not in {"pending", "confirmed"}:
            raise PhaseInputError("invalid_record_status", "record_status must be pending or confirmed")
        if available_at_ms is not None:
            available_at_ms = float(available_at_ms)
            if not math.isfinite(available_at_ms):
                raise PhaseInputError("invalid_record_time", "available_at_ms must be finite")
        if revision_time_ms is not None and not math.isfinite(float(revision_time_ms)):
            raise PhaseInputError("invalid_record_time", "revision_time_ms must be finite")
        validated_next = None
        if next_rep is not None:
            context_session = self.session_id
            if context_session is None and self.next_rep_ref is not None:
                context_session = self.next_rep_ref.get("session_id")
            validated_next = validate_next_rep(
                rep, next_rep, current_session=context_session
            )
            if self.next_rep_ref is None:
                raise PhaseInputError(
                    "next_rep_context_mismatch",
                    "to_a01_records received a next_rep that was not part of this resolution",
                )
            if not _next_ref_matches(self.next_rep_ref, validated_next.to_dict()):
                raise PhaseInputError(
                    "next_rep_context_mismatch",
                    "serialization next_rep differs from the validated context used by resolve_phases",
                )
        stored_next = self.next_rep_ref
        next_available = (
            float(stored_next["available_at_ms"]) if stored_next is not None else None
        )
        rid = self.rep_id or _field(rep, "id") or _field(rep, "rep_id")
        if not rid:
            raise PhaseInputError("rep_id_required", "A01 conversion needs a stable rep id")
        source_ids = self.source_ids or (_field(rep, "source_ids", ()) or ())
        source_list = [str(item) for item in source_ids]
        source_list = list(dict.fromkeys(source_list))
        if not source_list:
            raise PhaseInputError("rep_source_ids_required", "A01 phase records need rep.source_ids")
        rec_revision = int(self.revision if revision is None else revision)
        if rec_revision < 1:
            raise PhaseInputError("invalid_revision", "A01 phase revision must be >= 1")
        visible = float(self.end_ms)
        if self.available_at_ms is not None:
            visible = max(visible, float(self.available_at_ms))
        if available_at_ms is not None:
            visible = max(visible, float(available_at_ms))
        if next_available is not None:
            visible = max(visible, next_available)
        committed = float(visible if revision_time_ms is None else revision_time_ms)
        if committed < visible:
            raise PhaseInputError("revision_before_available", "revision_time_ms must be >= available_at_ms")
        token = safe_token(str(rid))
        records: list[dict[str, Any]] = []
        for phase in self.phases:
            event_time = float(phase.start_ms)
            if event_time > visible:
                raise PhaseInputError("available_before_event", "phase availability precedes its start")
            record: dict[str, Any] = {
                "schema_version": "1.0.0",
                "record_type": "phase",
                "id": f"{safe_token(id_prefix)}-{token}-{safe_token(phase.phase_type)}",
                "revision": rec_revision,
                "source_ids": source_list,
                "event_time_ms": event_time,
                "available_at_ms": visible,
                "revision_time_ms": committed,
                "rep_id": str(rid),
                "phase_type": phase.phase_type,
                "start_ms": float(phase.start_ms),
                "end_ms": float(phase.end_ms),
                "start_error_ms": float(phase.start_error_ms),
                "end_error_ms": float(phase.end_error_ms),
                "status": record_status,
            }
            if phase.reason:
                record["reason"] = phase.reason
            elif record_status == "pending":
                record["reason"] = self.reason or "phase_pending_confirmation"
            records.append(record)
        rest = self.rest_interval
        if include_rest and rest is not None and rest.end_ms is not None:
            start = float(rest.start_ms)
            end = float(rest.end_ms)
            if end > start:
                rest_visible = max(end, visible)
                if revision_time_ms is not None and float(revision_time_ms) < rest_visible:
                    raise PhaseInputError(
                        "revision_before_available",
                        "revision_time_ms must also be >= rest_interval.available_at_ms",
                    )
                rest_committed = (
                    rest_visible if revision_time_ms is None else max(float(revision_time_ms), rest_visible)
                )
                rest_sources = source_list
                if stored_next is not None:
                    extra = stored_next.get("source_ids", ()) or ()
                    rest_sources = list(dict.fromkeys([*source_list, *[str(i) for i in extra]]))
                record = {
                    "schema_version": "1.0.0",
                    "record_type": "rest_interval",
                    "id": f"rest-{token}",
                    "revision": rec_revision,
                    "source_ids": rest_sources,
                    "event_time_ms": start,
                    "available_at_ms": rest_visible,
                    "revision_time_ms": rest_committed,
                    "after_rep_id": rest.after_rep_id or str(rid),
                    "start_ms": start,
                    "end_ms": end,
                    "start_error_ms": float(rest.start_error_ms),
                    "end_error_ms": float(rest.end_error_ms or 0.0),
                    "status": record_status,
                }
                before = rest.before_rep_id
                if stored_next is not None:
                    stored_before = stored_next.get("rep_id")
                    if before is not None and before != stored_before:
                        raise PhaseInputError(
                            "next_rep_context_mismatch",
                            "rest_interval.before_rep_id differs from the validated next_rep",
                        )
                    before = stored_before
                if before is not None:
                    record["before_rep_id"] = str(before)
                if rest.reason:
                    record["reason"] = rest.reason
                elif record_status == "pending":
                    record["reason"] = self.reason or "rest_pending_confirmation"
                records.append(record)
        return tuple(records)


__all__ = [
    "AxisEstimate",
    "BoundaryEstimate",
    "GridDiagnostics",
    "PhaseInterval",
    "PhaseResolution",
    "RestIntervalView",
    "TurnCandidate",
    "TurnCandidates",
    "safe_token",
]
