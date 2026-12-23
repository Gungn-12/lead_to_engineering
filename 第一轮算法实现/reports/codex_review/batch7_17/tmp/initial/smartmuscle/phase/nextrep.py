"""Validation of an optional next A09 repetition used to close a rest interval."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from .errors import PhaseInputError


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _text(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


def _finite(value: Any, code: str, name: str) -> float:
    if isinstance(value, bool) or value is None:
        raise PhaseInputError(code, f"{name} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError(code, f"{name} must be numeric") from exc
    if not math.isfinite(number):
        raise PhaseInputError(code, f"{name} must be finite")
    return number


@dataclass(frozen=True)
class NextRepReference:
    """Canonical provenance of a validated next repetition.

    The format deliberately accepts an A01 ``repetition.to_record()`` mapping,
    which has no ``session_id``; a missing session id is not treated as a
    mismatch.  Set/side are checked when both sides expose them.  Legacy
    callers without lifecycle fields remain accepted, while an explicit
    non-confirmed, non-countable, replaced or inactive next rep is rejected.
    """

    rep_id: str
    start_ms: float
    available_at_ms: float
    availability_source: str
    source_ids: tuple[str, ...]
    revision: int | None
    revision_time_ms: float | None
    session_id: str | None
    set_id: str | None
    side: str | None
    status: str | None
    countable: bool | None
    replaced_by: tuple[str, ...]
    ordinal: int | None
    event_time_ms: float | None
    end_ms: float | None
    start_uncertainty_ms: float
    supersedes: tuple[str, ...]
    reason: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "rep_id": self.rep_id,
            "start_ms": self.start_ms,
            "available_at_ms": self.available_at_ms,
            "availability_source": self.availability_source,
            "source_ids": list(self.source_ids),
            "revision": self.revision,
            "revision_time_ms": self.revision_time_ms,
            "session_id": self.session_id,
            "set_id": self.set_id,
            "side": self.side,
            "status": self.status,
            "countable": self.countable,
            "replaced_by": list(self.replaced_by),
            "ordinal": self.ordinal,
            "event_time_ms": self.event_time_ms,
            "end_ms": self.end_ms,
            "start_uncertainty_ms": self.start_uncertainty_ms,
            "supersedes": list(self.supersedes),
            "reason": self.reason,
        }


def validate_next_rep(
    current_rep: Any,
    candidate: Any,
    *,
    current_session: str | None = None,
) -> NextRepReference:
    """Validate next-rep lifecycle/identity/time before any rest association.

    The same function is called from the resolver and again from A01
    serialization, so a second argument cannot bypass the first check.
    """

    rid = _text(_get(candidate, "id", _get(candidate, "rep_id")))
    if rid is None:
        raise PhaseInputError("invalid_next_rep_identity", "next_rep needs a stable id")
    current_id = _text(_get(current_rep, "id", _get(current_rep, "rep_id")))
    if current_id is not None and current_id == rid:
        raise PhaseInputError("next_rep_is_same_rep", "next_rep must not be the same rep")

    session = _text(_get(candidate, "session_id"))
    effective_session = _text(current_session) or _text(_get(current_rep, "session_id"))
    if session is not None and effective_session is not None and session != effective_session:
        raise PhaseInputError("next_rep_session_mismatch", "next_rep belongs to another session")
    set_id = _text(_get(candidate, "set_id"))
    current_set = _text(_get(current_rep, "set_id"))
    is_formal_record = _get(candidate, "record_type", None) == "repetition"
    if is_formal_record and current_set is not None and set_id is None:
        raise PhaseInputError("invalid_next_rep_identity", "formal A01 next rep record lacks set_id")
    if set_id is not None and current_set is not None and set_id != current_set:
        raise PhaseInputError("next_rep_set_mismatch", "next_rep belongs to another set")
    side = _text(_get(candidate, "side"))
    current_side = _text(_get(current_rep, "side"))
    if is_formal_record and current_side is not None and side is None:
        raise PhaseInputError("invalid_next_rep_identity", "formal A01 next rep record lacks side")
    if side is not None and current_side is not None and side != current_side:
        raise PhaseInputError("next_rep_side_mismatch", "next_rep belongs to another side")

    replaced_by_raw = _get(candidate, "replaced_by", ()) or ()
    replaced_by = tuple(str(item) for item in replaced_by_raw)
    if replaced_by:
        raise PhaseInputError("next_rep_replaced", "next_rep has been replaced and is not an active leaf")

    status_raw = _get(candidate, "status", None)
    countable_raw = _get(candidate, "countable", None)
    if is_formal_record and (status_raw is None or countable_raw is None):
        raise PhaseInputError(
            "next_rep_lifecycle_incomplete",
            "formal A01 next rep record needs status and countable",
        )
    status = None if status_raw is None else str(status_raw)
    countable = countable_raw if isinstance(countable_raw, bool) else None
    if countable_raw is not None and not isinstance(countable_raw, bool):
        raise PhaseInputError("invalid_next_rep_state", "next_rep.countable must be boolean")
    if status in {"retracted", "superseded"}:
        raise PhaseInputError("next_rep_inactive", f"next_rep status {status!r} is not an active confirmed leaf")
    if status is not None and status != "confirmed":
        raise PhaseInputError("next_rep_not_confirmed", f"next_rep status {status!r} is not confirmed")
    if countable is False:
        raise PhaseInputError("next_rep_not_countable", "next_rep is not countable")
    if (status is None) != (countable_raw is None):
        raise PhaseInputError(
            "next_rep_lifecycle_incomplete",
            "next_rep must provide both confirmed status and countable or omit both for legacy input",
        )
    if (status is not None and status != "confirmed") or (
        countable is not None and countable is not True
    ):
        raise PhaseInputError("next_rep_not_confirmed", "next_rep must be a confirmed countable leaf")

    start_value = _get(candidate, "start_ms")
    if start_value is None:
        raise PhaseInputError("invalid_next_rep", "next_rep needs start_ms")
    start = _finite(start_value, "invalid_next_rep", "next_rep.start_ms")
    end_raw = _get(candidate, "end_ms", None)
    end = None if end_raw is None else _finite(end_raw, "invalid_next_rep", "next_rep.end_ms")
    if end is not None and end < start:
        raise PhaseInputError("invalid_next_rep", "next_rep.end_ms must be >= start_ms")

    revision_raw = _get(candidate, "revision", None)
    revision: int | None = None
    if revision_raw is not None:
        if isinstance(revision_raw, bool) or int(revision_raw) != revision_raw:
            raise PhaseInputError("invalid_next_rep_revision", "next_rep.revision must be an integer >= 1")
        revision = int(revision_raw)
        if revision < 1:
            raise PhaseInputError("invalid_next_rep_revision", "next_rep.revision must be an integer >= 1")

    ordinal_raw = _get(candidate, "ordinal", None)
    ordinal: int | None = None
    if ordinal_raw is not None:
        if isinstance(ordinal_raw, bool) or int(ordinal_raw) != ordinal_raw:
            raise PhaseInputError("invalid_next_rep_identity", "next_rep.ordinal must be an integer")
        ordinal = int(ordinal_raw)
    event_time_raw = _get(candidate, "event_time_ms", None)
    event_time = (
        None
        if event_time_raw is None
        else _finite(event_time_raw, "invalid_next_rep_time", "next_rep.event_time_ms")
    )
    start_uncertainty_raw = _get(candidate, "start_uncertainty_ms", None)
    start_uncertainty = 0.0
    if start_uncertainty_raw is not None and not isinstance(start_uncertainty_raw, bool):
        try:
            candidate_uncertainty = float(start_uncertainty_raw)
        except (TypeError, ValueError):
            candidate_uncertainty = 0.0
        if math.isfinite(candidate_uncertainty) and candidate_uncertainty >= 0:
            start_uncertainty = candidate_uncertainty
    supersedes_raw = _get(candidate, "supersedes", ()) or ()
    supersedes = tuple(str(item) for item in supersedes_raw)
    reason_raw = _get(candidate, "reason", None)
    reason = None if reason_raw is None else str(reason_raw)

    available_raw = _get(candidate, "available_at_ms", None)
    if available_raw is None:
        if status_raw is not None or countable_raw is not None:
            raise PhaseInputError(
                "invalid_next_rep_available_time",
                "a lifecycle-bearing next_rep needs an explicit available_at_ms",
            )
        available = start
        availability_source = "legacy_start_fallback_no_available_at"
    else:
        available = _finite(available_raw, "invalid_next_rep_available_time", "next_rep.available_at_ms")
        availability_source = "provided_available_at_ms"
        if available < start or (end is not None and available < end):
            raise PhaseInputError(
                "invalid_next_rep_available_time",
                "next_rep.available_at_ms must cover its start and end",
            )
    revision_time_raw = _get(candidate, "revision_time_ms", None)
    revision_time: float | None = None
    if revision_time_raw is not None:
        revision_time = _finite(
            revision_time_raw, "invalid_next_rep_time", "next_rep.revision_time_ms"
        )
        if revision_time < available:
            raise PhaseInputError(
                "invalid_next_rep_time",
                "next_rep.revision_time_ms must be >= available_at_ms",
            )

    sources_raw = _get(candidate, "source_ids", ()) or ()
    sources = tuple(dict.fromkeys(str(item) for item in sources_raw))
    return NextRepReference(
        rep_id=rid,
        start_ms=start,
        available_at_ms=available,
        availability_source=availability_source,
        source_ids=sources,
        revision=revision,
        revision_time_ms=revision_time,
        session_id=session if session is not None else effective_session,
        set_id=set_id if set_id is not None else current_set,
        side=side if side is not None else current_side,
        status=status,
        countable=countable,
        replaced_by=replaced_by,
        ordinal=ordinal,
        event_time_ms=event_time,
        end_ms=end,
        start_uncertainty_ms=start_uncertainty,
        supersedes=supersedes,
        reason=reason,
    )


__all__ = ["NextRepReference", "validate_next_rep"]
