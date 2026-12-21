"""A small causal ledger that enforces watermark visibility invariants.

This is a contract-level helper, not an activity detector.  A02/A08 may reuse
its state semantics; the authoritative runtime state remains with the owning
module.  The ledger never accepts a backward watermark inside one continuity
signature, never revives a closed signature, and is idempotent for an exact
duplicate message.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .errors import ContractViolation, ValidationResult, Violation
from .validation import validate_record


@dataclass(frozen=True)
class LedgerResult:
    """Outcome of one ``WatermarkLedger.observe`` call."""

    status: str
    accepted: bool
    state_changed: bool
    effective_watermark_ms: float | None = None
    effective_signature: tuple[tuple[str, str, str], ...] | None = None
    message: str = ""
    violations: tuple[Violation, ...] = ()

    def __bool__(self) -> bool:
        return self.accepted

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "accepted": self.accepted,
            "state_changed": self.state_changed,
            "effective_watermark_ms": self.effective_watermark_ms,
            "effective_signature": [list(item) for item in self.effective_signature]
            if self.effective_signature
            else None,
            "message": self.message,
            "violations": [item.to_dict() for item in self.violations],
        }


@dataclass
class _PathState:
    active_signature: tuple[tuple[str, str, str], ...]
    watermark_ms: float
    available_at_ms: float
    revision_time_ms: float
    last_record_id: str
    closed_signatures: set[tuple[tuple[str, str, str], ...]] = field(default_factory=set)


def _fingerprint(record: Mapping[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class WatermarkLedger:
    """Track causal per-``(session_id,path_id)`` watermark state.

    State is keyed by session, so switching sessions cannot leak a watermark
    into another one.  Within a session/path, a *signature* is the sorted set of
    ``(stream_id,clock_segment_id,continuity_id)`` triples from its coverage
    components.  A changed signature (new clock segment or a discontinuity/
    continuity reset) starts a new epoch and may legitimately begin at a lower
    value.  The previous signature is closed forever.  Within one signature,
    a lower value is rejected as a rewind.  Exact duplicate messages are
    idempotent.

    Call ``register_coverage`` before observing a watermark (or pass coverage
    records to the constructor).  The ledger returns ``LedgerResult`` rather
    than raising for rejected/duplicate messages; it raises only for malformed
    coverage registration.  It owns only its in-memory bookkeeping; reset by
    discarding the ledger, and callers must not reuse it across independent
    sessions without keeping separate instances.
    """

    def __init__(self, records: Iterable[Mapping[str, Any]] = ()) -> None:
        self._coverages: dict[str, Mapping[str, Any]] = {}
        self._revisions: dict[str, int] = {}
        self._states: dict[tuple[str, str], _PathState] = {}
        self._seen_ids: dict[str, tuple[int, str]] = {}
        for record in records:
            if isinstance(record, Mapping) and record.get("record_type") == "coverage_boundary":
                self.register_coverage(record)

    def register_coverage(self, coverage: Mapping[str, Any]) -> ValidationResult:
        """Register/update one CoverageBoundary record; invalid input raises.

        Coverage records are keyed by stable id; a higher revision replaces the
        lookup target.  This method owns only the lookup copy, not A02 state.
        """

        result = validate_record(coverage, record_type="coverage_boundary", raise_on_error=True)
        identifier = str(coverage["id"])
        revision = int(coverage["revision"])
        previous = self._revisions.get(identifier)
        if previous is not None and revision < previous:
            raise ContractViolation(
                Violation(
                    "REVISION_ORDER",
                    "$.revision",
                    f"coverage {identifier!r} revision {revision} is older than registered revision {previous}",
                )
            )
        self._coverages[identifier] = dict(coverage)
        self._revisions[identifier] = revision
        return result

    def _resolve_signature(
        self, watermark: Mapping[str, Any]
    ) -> tuple[tuple[tuple[str, str, str], ...] | None, str | None]:
        coverage_ids = watermark.get("coverage_ids")
        required = watermark.get("required_stream_ids")
        if not isinstance(coverage_ids, list) or not isinstance(required, list):
            return None, "watermark has malformed coverage_ids/required_stream_ids"
        coverages: list[Mapping[str, Any]] = []
        for identifier in coverage_ids:
            coverage = self._coverages.get(identifier)
            if coverage is None:
                return None, f"coverage {identifier!r} is not registered"
            coverages.append(coverage)
        streams = [coverage.get("stream_id") for coverage in coverages]
        if sorted(streams) != sorted(required) or len(set(streams)) != len(streams):
            return None, "coverage_ids must map exactly one coverage boundary to each required stream"
        rights = [coverage.get("coverage_right_ms") for coverage in coverages]
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in rights):
            return None, "coverage_right_ms is not numeric"
        wm = watermark.get("watermark_ms")
        if not isinstance(wm, (int, float)) or isinstance(wm, bool) or abs(float(wm) - min(rights)) > 1e-6:
            return None, "watermark_ms must equal min(coverage_right_ms) over the covered streams"
        signature = tuple(
            sorted(
                (
                    str(coverage.get("stream_id")),
                    str(coverage.get("clock_segment_id")),
                    str(coverage.get("continuity_id")),
                )
                for coverage in coverages
            )
        )
        return signature, None

    def observe(self, watermark: Mapping[str, Any]) -> LedgerResult:
        """Ingest one watermark snapshot and return the causal ledger outcome."""

        validation = validate_record(watermark, record_type="watermark")
        if not validation.valid:
            return LedgerResult(
                status="invalid",
                accepted=False,
                state_changed=False,
                message="watermark failed contract validation",
                violations=validation.errors,
            )

        session_id = str(watermark["session_id"])
        path_id = str(watermark["path_id"])
        key = (session_id, path_id)
        state = self._states.get(key)
        identifier = str(watermark["id"])
        revision = int(watermark["revision"])
        fingerprint = _fingerprint(watermark)

        previous_id = self._seen_ids.get(identifier)
        if previous_id is not None:
            previous_revision, previous_fingerprint = previous_id
            if revision < previous_revision:
                return self._result(state, "stale_revision", False, False, "record revision is older than already observed")
            if revision == previous_revision:
                if fingerprint == previous_fingerprint:
                    return self._result(state, "duplicate", True, False, "exact duplicate message ignored")
                return self._result(
                    state,
                    "duplicate_conflict",
                    False,
                    False,
                    "same id/revision with different payload is a conflict",
                )
            previous_state = self._states.get(key)
            if previous_state is not None and float(watermark["revision_time_ms"]) < previous_state.revision_time_ms - 1e-9:
                return self._result(state, "stale_revision_time", False, False, "higher revision has an earlier revision_time_ms")

        signature, reason = self._resolve_signature(watermark)
        if signature is None:
            return self._result(state, "unknown_coverage", False, False, reason or "coverage resolution failed")

        wm = float(watermark["watermark_ms"])
        available = float(watermark["available_at_ms"])
        revision_time = float(watermark["revision_time_ms"])

        if state is None:
            new_state = _PathState(signature, wm, available, revision_time, identifier)
            self._states[key] = new_state
            self._seen_ids[identifier] = (revision, fingerprint)
            return self._result(new_state, "initial", True, True, "first watermark for this session/path")

        if available < state.available_at_ms - 1e-9:
            return self._result(state, "stale_visibility", False, False, "new message becomes visible earlier than the accepted state")
        if revision_time < state.revision_time_ms - 1e-9:
            return self._result(state, "stale_revision_time", False, False, "new watermark has an earlier revision_time_ms")

        if signature == state.active_signature:
            if wm < state.watermark_ms - 1e-9:
                return self._result(
                    state,
                    "rewound",
                    False,
                    False,
                    f"same continuity segment watermark cannot go backwards ({state.watermark_ms} -> {wm})",
                )
            if abs(wm - state.watermark_ms) <= 1e-9:
                state.available_at_ms = max(state.available_at_ms, available)
                state.revision_time_ms = max(state.revision_time_ms, revision_time)
                self._seen_ids[identifier] = (revision, fingerprint)
                return self._result(state, "unchanged", True, False, "watermark unchanged inside the same segment")
            state.watermark_ms = wm
            state.available_at_ms = max(state.available_at_ms, available)
            state.revision_time_ms = max(state.revision_time_ms, revision_time)
            state.last_record_id = identifier
            self._seen_ids[identifier] = (revision, fingerprint)
            return self._result(state, "advance", True, True, "watermark advanced inside the same segment")

        if signature in state.closed_signatures:
            return self._result(state, "stale_segment", False, False, "an earlier, closed continuity/clock signature was replayed")

        state.closed_signatures.add(state.active_signature)
        state.active_signature = signature
        state.watermark_ms = wm
        state.available_at_ms = max(state.available_at_ms, available)
        state.revision_time_ms = max(state.revision_time_ms, revision_time)
        state.last_record_id = identifier
        self._seen_ids[identifier] = (revision, fingerprint)
        return self._result(state, "new_segment", True, True, "new continuity/clock segment begins a new monotone epoch")

    def _result(
        self,
        state: _PathState | None,
        status: str,
        accepted: bool,
        changed: bool,
        message: str,
    ) -> LedgerResult:
        return LedgerResult(
            status=status,
            accepted=accepted,
            state_changed=changed,
            effective_watermark_ms=state.watermark_ms if state else None,
            effective_signature=state.active_signature if state else None,
            message=message,
        )

    def current(self, session_id: str, path_id: str) -> dict[str, Any] | None:
        """Return a detached snapshot of one path's effective watermark."""

        state = self._states.get((session_id, path_id))
        if state is None:
            return None
        return {
            "watermark_ms": state.watermark_ms,
            "available_at_ms": state.available_at_ms,
            "revision_time_ms": state.revision_time_ms,
            "last_record_id": state.last_record_id,
            "signature": [list(item) for item in state.active_signature],
            "closed_signatures": [list(item) for item in sorted(state.closed_signatures)],
        }

    def snapshot(self) -> dict[str, Any]:
        """Return all ledger states in deterministic JSON-compatible form."""

        sessions: dict[str, dict[str, Any]] = {}
        for (session_id, path_id) in sorted(self._states):
            sessions.setdefault(session_id, {})[path_id] = self.current(session_id, path_id)
        return {"sessions": sessions}


__all__ = ["LedgerResult", "WatermarkLedger"]
