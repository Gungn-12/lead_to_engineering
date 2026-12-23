"""Explicit state ownership for A11 phase revisions, dedupe and reset.

The two public pure entries are deterministic.  A caller that accepts messages
from A00/A09 needs the small ledger below to make duplicate delivery,
stale/out-of-order arrival, session switching and stream reset explicit.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Mapping

from .config import CONFIG_VERSION, MODULE_VERSION, PhaseConfig, config_from_mapping
from .errors import PhaseInputError, PhaseStateError
from .nextrep import validate_next_rep
from .resolver import resolve_phases
from .signals import rep_identity
from .types import PhaseResolution, TurnCandidates
from .vision import coerce_elbow_trajectory


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _finite_time(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise PhaseInputError("invalid_message_time", f"{name} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_message_time", f"{name} must be numeric") from exc
    if not math.isfinite(number):
        raise PhaseInputError("invalid_message_time", f"{name} must be finite")
    return number


def _with_effective_session(value: Any, session_id: str | None) -> Any:
    """Fill an omitted session id from the ledger/candidate context, without mutating input."""

    if session_id is None or _get(value, "session_id") not in (None, ""):
        return value
    if isinstance(value, Mapping):
        return {**value, "session_id": session_id}
    if dataclasses.is_dataclass(value):
        try:
            return dataclasses.replace(value, session_id=session_id)
        except (TypeError, ValueError):
            return value
    return value


def _input_fingerprint(
    candidates: TurnCandidates,
    predicted_class: str | None,
    vision: Any,
    next_context: Mapping[str, Any] | None,
    next_onset_ms: float | None,
) -> str:
    try:
        vision_payload = None if vision is None else coerce_elbow_trajectory(vision).to_dict()
    except PhaseInputError:
        raise
    payload = {
        "candidates": candidates.to_dict(),
        "predicted_class": predicted_class,
        "vision": vision_payload,
        "next_rep": next_context,
        "next_onset_ms": None if next_onset_ms is None else float(next_onset_ms),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _next_context_digest(context: Mapping[str, Any] | None) -> str | None:
    if context is None:
        return None
    raw = json.dumps(context, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PhaseLedgerResult:
    """Result of :meth:`PhaseLedger.observe` or ``reset_stream``."""

    operation: str
    changed: bool
    accepted: bool
    reason: str | None
    session_switched: bool
    epoch: int
    session_id: str | None
    rep_id: str | None
    revision: int | None
    watermark_ms: float | None
    resolution: PhaseResolution | None
    active: tuple[PhaseResolution, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "changed": self.changed,
            "accepted": self.accepted,
            "reason": self.reason,
            "session_switched": self.session_switched,
            "epoch": self.epoch,
            "session_id": self.session_id,
            "rep_id": self.rep_id,
            "revision": self.revision,
            "watermark_ms": self.watermark_ms,
            "resolution": None if self.resolution is None else self.resolution.to_dict(),
            "active": [item.to_dict() for item in self.active],
        }


class PhaseLedger:
    """Per-owner phase state, not a global singleton.

    - Stable identity is ``(session_id, rep_id)``; a different session switches
      the active view (old active phases are cleared, epoch advances).
    - The same ``message_id`` or same content for an unchanged rep never
      increments a revision.
    - A changed payload for a rep increments the phase revision and records
      ``supersedes_revision``.
    - Optional arrival times form a same-session monotonic watermark; an
      earlier arrival is rejected as out-of-order without changing state.
    - ``reset_stream`` clears the active view, epoch and watermark but keeps
      message ids so a delayed replay does not recreate old phases.

    Every accepted phase is pending by default.  A11 does not convert a phase
    to ``confirmed``; that requires the caller's independent confirmation.
    """

    def __init__(
        self,
        session_id: str | None = None,
        *,
        config: PhaseConfig | Mapping[str, Any] | None = None,
    ) -> None:
        self.config = config_from_mapping(config) if not isinstance(config, PhaseConfig) else config
        self.session_id = None if session_id is None else str(session_id)
        self.epoch = 0
        self.watermark_ms: float | None = None
        self._active: dict[str, PhaseResolution] = {}
        self._last: dict[tuple[str | None, str], PhaseResolution] = {}
        self._fingerprints: dict[tuple[str | None, str], str] = {}
        self._content_fingerprints: dict[tuple[str | None, str], set[str]] = {}
        self._message_index: dict[tuple[str | None, str], tuple[str, str, int]] = {}
        self._history: dict[tuple[str | None, str], list[PhaseResolution]] = {}
        self._reset_log: list[dict[str, Any]] = []
        self._source_revisions: dict[tuple[str | None, str], int] = {}
        self._next_source_revisions: dict[tuple[str | None, str], int] = {}
        self._next_rep_revisions: dict[tuple[str | None, str], int] = {}
        self._next_rep_fingerprints: dict[tuple[str | None, str], str] = {}
        self._superseded_next_ids: dict[tuple[str | None, str], set[str]] = {}

    def _active_tuple(self) -> tuple[PhaseResolution, ...]:
        return tuple(
            sorted(self._active.values(), key=lambda item: (item.start_ms, item.rep_id or ""))
        )

    def active_phases(self) -> tuple[PhaseResolution, ...]:
        """Current-session leaves, ordered by start time; never old epochs."""

        return self._active_tuple()

    def revision_history(self, rep_id: str) -> tuple[PhaseResolution, ...]:
        """Return all revisions kept in memory for a rep in the current session."""

        key = (self.session_id, str(rep_id))
        return tuple(self._history.get(key, ()))

    def snapshot(self) -> dict[str, Any]:
        return {
            "module_version": MODULE_VERSION,
            "config_version": CONFIG_VERSION,
            "session_id": self.session_id,
            "epoch": self.epoch,
            "watermark_ms": self.watermark_ms,
            "active": [item.to_dict() for item in self._active_tuple()],
            "reset_log": list(self._reset_log),
            "source_revisions": [
                {"session_id": session, "rep_id": rep_id, "revision": revision}
                for (session, rep_id), revision in sorted(self._source_revisions.items())
            ],
            "next_source_revisions": [
                {"session_id": session, "rep_id": rep_id, "revision": revision}
                for (session, rep_id), revision in sorted(self._next_source_revisions.items())
            ],
            "next_rep_revisions": [
                {"session_id": session, "next_rep_id": next_rep_id, "revision": revision}
                for (session, next_rep_id), revision in sorted(self._next_rep_revisions.items())
            ],
            "content_fingerprints": [
                {
                    "session_id": session,
                    "rep_id": rep_id,
                    "fingerprints": sorted(fingerprints),
                }
                for (session, rep_id), fingerprints in sorted(self._content_fingerprints.items())
            ],
            "superseded_next_ids": [
                {"session_id": session, "rep_id": rep_id, "next_rep_id": next_id}
                for (session, rep_id), ids in sorted(self._superseded_next_ids.items())
                for next_id in sorted(ids)
            ],
        }

    def _checkpoint(self) -> tuple[Any, ...]:
        """Capture mutable bookkeeping so a rejected input cannot switch state."""

        return (
            self.session_id,
            self.epoch,
            self.watermark_ms,
            dict(self._active),
            dict(self._last),
            dict(self._fingerprints),
            {key: set(value) for key, value in self._content_fingerprints.items()},
            dict(self._message_index),
            {key: list(value) for key, value in self._history.items()},
            [dict(item) for item in self._reset_log],
            dict(self._source_revisions),
            dict(self._next_source_revisions),
            dict(self._next_rep_revisions),
            dict(self._next_rep_fingerprints),
            {key: set(value) for key, value in self._superseded_next_ids.items()},
        )

    def _restore(self, checkpoint: tuple[Any, ...]) -> None:
        (
            self.session_id,
            self.epoch,
            self.watermark_ms,
            self._active,
            self._last,
            self._fingerprints,
            self._content_fingerprints,
            self._message_index,
            self._history,
            self._reset_log,
            self._source_revisions,
            self._next_source_revisions,
            self._next_rep_revisions,
            self._next_rep_fingerprints,
            self._superseded_next_ids,
        ) = checkpoint

    def _result(
        self,
        *,
        changed: bool,
        accepted: bool,
        reason: str | None,
        session_switched: bool,
        rep_id: str | None = None,
        revision: int | None = None,
        resolution: PhaseResolution | None = None,
        operation: str = "observe",
    ) -> PhaseLedgerResult:
        return PhaseLedgerResult(
            operation=operation,
            changed=changed,
            accepted=accepted,
            reason=reason,
            session_switched=session_switched,
            epoch=self.epoch,
            session_id=self.session_id,
            rep_id=rep_id,
            revision=revision,
            watermark_ms=self.watermark_ms,
            resolution=resolution,
            active=self._active_tuple(),
        )

    def observe(
        self,
        rep: Any,
        candidates: TurnCandidates,
        predicted_class: str | None = None,
        vision: Any = None,
        *,
        message_id: str | None = None,
        observed_at_ms: float | None = None,
        revision: int | None = None,
        next_rep: Any = None,
        next_onset_ms: float | None = None,
    ) -> PhaseLedgerResult:
        """Transactional observation; bad input never commits a session switch."""

        checkpoint = self._checkpoint()
        try:
            return self._observe(
                rep,
                candidates,
                predicted_class,
                vision,
                message_id=message_id,
                observed_at_ms=observed_at_ms,
                revision=revision,
                next_rep=next_rep,
                next_onset_ms=next_onset_ms,
            )
        except Exception:
            self._restore(checkpoint)
            raise

    def _observe(
        self,
        rep: Any,
        candidates: TurnCandidates,
        predicted_class: str | None = None,
        vision: Any = None,
        *,
        message_id: str | None = None,
        observed_at_ms: float | None = None,
        revision: int | None = None,
        next_rep: Any = None,
        next_onset_ms: float | None = None,
    ) -> PhaseLedgerResult:
        """Ingest one candidate result through explicit state/revision rules.

        ``observed_at_ms`` is the earliest session time the caller could use
        this message (watermark); it is not a measurement timestamp.  If it is
        omitted, ``rep.available_at_ms`` is used when present.  With neither,
        arrival ordering is not guessed.  ``revision`` is the optional forced
        A11 phase revision; otherwise revisions auto-increment per rep.
        """

        if not isinstance(candidates, TurnCandidates):
            raise PhaseInputError("invalid_candidates", "candidates must be the return value of turn_candidates")
        identity = rep_identity(rep)
        rep_id = identity["rep_id"]
        if rep_id is None:
            raise PhaseStateError("rep_id_required_for_ledger", "PhaseLedger needs a stable rep id")
        if candidates.rep_id is not None and candidates.rep_id != rep_id:
            raise PhaseInputError("candidate_rep_identity_mismatch", "rep id differs between rep and candidates")
        incoming_session = identity["session_id"] or candidates.session_id or self.session_id
        session_switched = False
        session_key = incoming_session
        would_switch = (
            self.session_id is not None
            and session_key is not None
            and session_key != self.session_id
        )
        switch_reason: str | None = "session_switch" if would_switch else None
        # Do not mutate session/active/epoch/watermark until an observation is
        # actually accepted.  Lookups still use the incoming session's keys so
        # duplicate/conflict rejection can be decided without switching.
        key = (session_key, rep_id)
        # Formal A01 current records may omit session_id.  Carry the ledger's
        # effective session through validation, fingerprinting and resolution
        # so a known session cannot be bypassed by a session-less record.
        effective_rep = _with_effective_session(rep, session_key)
        effective_candidates = _with_effective_session(candidates, session_key)
        if revision is not None:
            if isinstance(revision, bool) or int(revision) != revision or int(revision) < 1:
                raise PhaseInputError("invalid_revision", "phase revision must be integer >= 1")
            revision = int(revision)
        arrival = _finite_time(observed_at_ms, "observed_at_ms")
        if arrival is None:
            arrival = _finite_time(_get(rep, "available_at_ms"), "rep.available_at_ms")
        next_reference = None
        if next_rep is not None:
            # Validate before message/content dedupe so an inactive or replaced
            # next rep is never hidden as a duplicate conflict.
            next_reference = validate_next_rep(
                effective_rep, next_rep, current_session=session_key
            )
        next_context = None if next_reference is None else next_reference.to_dict()
        next_context_digest = _next_context_digest(next_context)
        next_onset_value: float | None = None
        if next_onset_ms is not None:
            if isinstance(next_onset_ms, bool):
                raise PhaseInputError("invalid_next_onset", "next_onset_ms must be numeric")
            try:
                next_onset_value = float(next_onset_ms)
            except (TypeError, ValueError) as exc:
                raise PhaseInputError("invalid_next_onset", "next_onset_ms must be numeric") from exc
            if not math.isfinite(next_onset_value):
                raise PhaseInputError("invalid_next_onset", "next_onset_ms must be finite")
            if (
                next_reference is not None
                and not math.isclose(next_reference.start_ms, next_onset_value, abs_tol=1e-9)
            ):
                raise PhaseInputError("next_onset_conflict", "next_rep.start_ms and next_onset_ms differ")
        fingerprint = _input_fingerprint(
            effective_candidates, predicted_class, vision, next_context, next_onset_value
        )
        message_key: tuple[str | None, str] | None = None
        if message_id is not None:
            message_id_str = str(message_id)
            if not message_id_str:
                raise PhaseStateError("empty_message_id", "message_id must be non-empty when supplied")
            message_key = (session_key, message_id_str)
            existing_message = self._message_index.get(message_key)
            if existing_message is not None:
                old_fp, old_rep, old_revision = existing_message
                if old_fp != fingerprint:
                    active = self._active.get(rep_id) if old_rep == rep_id else None
                    return self._result(
                        changed=False,
                        accepted=False,
                        reason="duplicate_message_conflict",
                        session_switched=session_switched,
                        rep_id=rep_id,
                        revision=active.revision if active is not None else old_revision,
                        resolution=active,
                    )
                # A duplicate of a previously accepted message is a no-op even
                # if its arrival timestamp is older than the current watermark.
                resolution = self._active.get(rep_id) if old_rep == rep_id else None
                reported_revision = (
                    resolution.revision if resolution is not None else old_revision
                )
                reason = "duplicate_message" if not session_switched else switch_reason
                return self._result(
                    changed=False,
                    accepted=False,
                    reason=reason,
                    session_switched=session_switched,
                    rep_id=rep_id,
                    revision=reported_revision,
                    resolution=resolution,
                )
        target_watermark = None if would_switch else self.watermark_ms
        if arrival is not None and target_watermark is not None and arrival < target_watermark:
            return self._result(
                changed=False,
                accepted=False,
                reason="out_of_order_arrival",
                session_switched=session_switched,
                rep_id=rep_id,
            )
        stored_fp = self._fingerprints.get(key)
        stored_resolution = self._last.get(key)
        previous_revision = None if stored_resolution is None else stored_resolution.revision
        current_active = self._active.get(rep_id)
        incoming_source_revision = (
            identity["revision"]
            if identity["revision"] is not None
            else candidates.revision
        )
        previous_source_revision = self._source_revisions.get(key)
        if (
            previous_source_revision is not None
            and incoming_source_revision is not None
            and incoming_source_revision < previous_source_revision
        ):
            active = self._active.get(rep_id)
            return self._result(
                changed=False,
                accepted=False,
                reason="stale_source_revision",
                session_switched=session_switched,
                rep_id=rep_id,
                revision=active.revision if active is not None else previous_revision,
                resolution=active,
            )
        if stored_resolution is not None and stored_fp == fingerprint:
            return self._result(
                changed=False,
                accepted=False,
                reason="duplicate_content" if not session_switched else (switch_reason or "duplicate_content"),
                session_switched=session_switched,
                rep_id=rep_id,
                revision=(
                    current_active.revision
                    if current_active is not None
                    else stored_resolution.revision
                ),
                resolution=current_active,
            )
        if (
            next_reference is not None
            and next_reference.rep_id in self._superseded_next_ids.get(key, set())
        ):
            return self._result(
                changed=False,
                accepted=False,
                reason="next_rep_superseded",
                session_switched=session_switched,
                rep_id=rep_id,
                revision=(
                    current_active.revision
                    if current_active is not None
                    else (stored_resolution.revision if stored_resolution is not None else None)
                ),
                resolution=current_active,
            )
        incoming_next_revision = (
            None if next_reference is None else next_reference.revision
        )
        next_identity_key = (
            None if next_reference is None else (session_key, next_reference.rep_id)
        )
        previous_identity_revision = (
            None
            if next_identity_key is None
            else self._next_rep_revisions.get(next_identity_key)
        )
        if incoming_next_revision is not None and previous_identity_revision is not None:
            if incoming_next_revision < previous_identity_revision:
                return self._result(
                    changed=False,
                    accepted=False,
                    reason="stale_next_revision",
                    session_switched=session_switched,
                    rep_id=rep_id,
                    revision=(
                        current_active.revision
                        if current_active is not None
                        else (
                            stored_resolution.revision
                            if stored_resolution is not None
                            else None
                        )
                    ),
                    resolution=current_active,
                )
            if (
                incoming_next_revision == previous_identity_revision
                and self._next_rep_fingerprints.get(next_identity_key) != next_context_digest
            ):
                return self._result(
                    changed=False,
                    accepted=False,
                    reason="next_revision_conflict",
                    session_switched=session_switched,
                    rep_id=rep_id,
                    revision=(
                        current_active.revision
                        if current_active is not None
                        else (
                            stored_resolution.revision
                            if stored_resolution is not None
                            else None
                        )
                    ),
                    resolution=current_active,
                )
        if next_reference is not None:
            previous_next = (
                None if stored_resolution is None else stored_resolution.next_rep_ref
            )
            previous_next_id = None if previous_next is None else previous_next.get("rep_id")
            if previous_next_id is not None and previous_next_id != next_reference.rep_id:
                # A different next id is not a new revision series: it is an
                # association change.  Accept only a proven earlier insertion
                # or an explicit A09 replacement relation (child.supersedes).
                previous_start = previous_next.get("start_ms")
                replacement = previous_next_id in set(next_reference.supersedes)
                earlier = (
                    previous_start is not None
                    and next_reference.start_ms < float(previous_start)
                )
                if not (replacement or earlier):
                    return self._result(
                        changed=False,
                        accepted=False,
                        reason="next_association_conflict",
                        session_switched=session_switched,
                        rep_id=rep_id,
                        revision=(
                            current_active.revision
                            if current_active is not None
                            else (
                                stored_resolution.revision
                                if stored_resolution is not None
                                else None
                            )
                        ),
                        resolution=current_active,
                    )
        if revision is None:
            # A new message id must not make an older accepted fingerprint look
            # like new evidence.  This check runs after next-level reasons and
            # only for auto revision; an explicit revision retains its
            # stale/conflict/future-revision contract.
            if fingerprint in self._content_fingerprints.get(key, set()):
                return self._result(
                    changed=False,
                    accepted=False,
                    reason="duplicate_content",
                    session_switched=session_switched,
                    rep_id=rep_id,
                    revision=(
                        current_active.revision
                        if current_active is not None
                        else stored_resolution.revision
                    ),
                    resolution=current_active,
                )
            next_revision = 1 if previous_revision is None else previous_revision + 1
        else:
            if previous_revision is not None and revision < previous_revision:
                return self._result(
                    changed=False,
                    accepted=False,
                    reason="stale_revision",
                    session_switched=session_switched,
                    rep_id=rep_id,
                    revision=(
                        current_active.revision
                        if current_active is not None
                        else previous_revision
                    ),
                    resolution=current_active,
                )
            if previous_revision is not None and revision == previous_revision:
                return self._result(
                    changed=False,
                    accepted=False,
                    reason="revision_conflict",
                    session_switched=session_switched,
                    rep_id=rep_id,
                    revision=(
                        current_active.revision
                        if current_active is not None
                        else previous_revision
                    ),
                    resolution=current_active,
                )
            next_revision = revision
        # Resolve before mutating; invalid new input leaves old revision intact.
        resolution = resolve_phases(
            effective_rep,
            effective_candidates,
            predicted_class,
            vision,
            next_rep=next_rep,
            next_onset_ms=next_onset_ms,
            revision=next_revision,
            supersedes_revision=previous_revision,
            config=self.config,
        )
        if would_switch:
            self.session_id = session_key
            self._active.clear()
            self.watermark_ms = None
            self.epoch += 1
            session_switched = True
            self._reset_log.append(
                {"epoch": self.epoch, "reason": "session_switch", "session_id": self.session_id}
            )
        elif self.session_id is None:
            self.session_id = session_key
        # Empty/invalid evidence does not erase an already committed phase
        # silently.  It is still a new pending revision, preserving history.
        self._active[rep_id] = resolution
        self._last[key] = resolution
        self._fingerprints[key] = fingerprint
        self._content_fingerprints.setdefault(key, set()).add(fingerprint)
        self._history.setdefault(key, []).append(resolution)
        if incoming_source_revision is not None:
            self._source_revisions[key] = incoming_source_revision
        if incoming_next_revision is not None:
            previous_scalar = self._next_source_revisions.get(key)
            self._next_source_revisions[key] = (
                incoming_next_revision
                if previous_scalar is None
                else max(previous_scalar, incoming_next_revision)
            )
            self._next_rep_revisions[next_identity_key] = incoming_next_revision
            self._next_rep_fingerprints[next_identity_key] = next_context_digest
        if next_reference is not None and next_reference.supersedes:
            self._superseded_next_ids.setdefault(key, set()).update(
                item for item in next_reference.supersedes if item != next_reference.rep_id
            )
        if message_key is not None:
            self._message_index[message_key] = (fingerprint, rep_id, next_revision)
        if arrival is not None:
            self.watermark_ms = arrival if self.watermark_ms is None else max(self.watermark_ms, arrival)
        return self._result(
            changed=True,
            accepted=True,
            reason=switch_reason,
            session_switched=session_switched,
            rep_id=rep_id,
            revision=next_revision,
            resolution=resolution,
        )

    def reset_stream(
        self,
        reason: str = "stream_lost",
        *,
        observed_at_ms: float | None = None,
    ) -> PhaseLedgerResult:
        """Clear current active phases after a stream discontinuity/reset.

        ``observed_at_ms`` is optional metadata for the reset event; the new
        continuity starts with no watermark.  Message ids and revision history
        are retained, so a delayed replay cannot resurrect stale phases.
        """

        if not isinstance(reason, str) or not reason:
            raise PhaseStateError("invalid_reset_reason", "reset reason must be a non-empty string")
        observed = _finite_time(observed_at_ms, "observed_at_ms")
        self._active.clear()
        self.watermark_ms = None
        self.epoch += 1
        entry = {"epoch": self.epoch, "reason": reason, "session_id": self.session_id, "observed_at_ms": observed}
        self._reset_log.append(entry)
        return self._result(
            changed=True,
            accepted=True,
            reason=reason,
            session_switched=False,
            operation="reset_stream",
        )


__all__ = ["PhaseLedger", "PhaseLedgerResult"]
