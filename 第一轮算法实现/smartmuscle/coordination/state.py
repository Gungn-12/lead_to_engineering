"""Bounded-wait, revision-aware stateful shell around pure A15 pairing.

State ownership is this explicit ``CoordinationLedger`` instance (never a
module global): accepted side-event identities/revisions, message dedupe,
watermark/generation and which receipts were already offered.  A09 still
owns committed counts and group records.

Only finalized receipts should be handed to A09.  Before the T3 wait expires
an event is a draft suggestion; ``advance_watermark`` or ``finalize_set``
returns stable receipt IDs for replay.  ``new_receipts`` is an incremental
delta for that update, never a substitute for the complete current set.
After a T4 revision, first sync the revised leaf into A09 and then hand the
full ``snapshot().finalized_receipts`` to A09's replan/replace-existing
entry; A09 alone owns counts.  ``requires_replay`` is emitted when a newly
settled result replaces or withdraws a previously settled matched pair; it
is not emitted for a pure addition, a version-only change or a no-op, and is
never a count or a fresh-receipt signal.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, replace
from typing import Any, Mapping

from .config import PairingLimits, resolve_limits
from .errors import (
    CoordinationConflictError,
    CoordinationInputError,
    CoordinationSessionError,
    CoordinationWatermarkError,
)
from .inputs import as_mapping, canonical_mode, normalize_side_event, unwrap_event
from .models import PairingResult, SideEvent
from .pairing import pair_bilateral


def _canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CoordinationSnapshot:
    """Read-only view; draft receipts must not be sent before finalization."""

    session_id: str
    set_id: str
    mode: str
    generation: int
    watermark_ms: float | None
    finalized_set: bool
    events: tuple[SideEvent, ...]
    pairing: PairingResult
    finalized_pairing: PairingResult | None
    finalized_receipts: tuple[dict[str, Any], ...]
    pending_event_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "set_id": self.set_id,
            "mode": self.mode,
            "generation": self.generation,
            "watermark_ms": self.watermark_ms,
            "finalized_set": self.finalized_set,
            "events": [event.to_dict() for event in self.events],
            "pairing": self.pairing.to_dict(),
            "finalized_pairing": (
                self.finalized_pairing.to_dict()
                if self.finalized_pairing is not None
                else None
            ),
            "finalized_receipts": [dict(item) for item in self.finalized_receipts],
            "pending_event_ids": list(self.pending_event_ids),
        }


@dataclass(frozen=True)
class CoordinationUpdate:
    """Result of an ingest/watermark/reset operation (suggestions, not counts)."""

    action: str
    changed: bool
    duplicate_message: bool
    out_of_order: bool
    revision_updated: bool
    pairing: PairingResult
    new_receipts: tuple[dict[str, Any], ...]
    new_receipt_ids: tuple[str, ...]
    pending_event_ids: tuple[str, ...]
    generation: int
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "changed": self.changed,
            "duplicate_message": self.duplicate_message,
            "out_of_order": self.out_of_order,
            "revision_updated": self.revision_updated,
            "pairing": self.pairing.to_dict(),
            "new_receipts": [dict(item) for item in self.new_receipts],
            "new_receipt_ids": list(self.new_receipt_ids),
            "pending_event_ids": list(self.pending_event_ids),
            "generation": self.generation,
            "notes": list(self.notes),
        }


class CoordinationLedger:
    """Stateful A15 coordinator; reset boundaries are explicit and deterministic."""

    def __init__(
        self,
        *,
        session_id: str = "sess-a15",
        set_id: str = "set-a15",
        mode: str = "synchronous",
        limits: Mapping[str, Any] | PairingLimits | None = None,
    ) -> None:
        if not isinstance(session_id, str) or not session_id:
            raise CoordinationInputError("session_id must be a non-empty string")
        if not isinstance(set_id, str) or not set_id:
            raise CoordinationInputError("set_id must be a non-empty string")
        canonical = canonical_mode(mode)
        resolved = resolve_limits(limits)
        if resolved.session_id is not None and resolved.session_id != session_id:
            raise CoordinationInputError(
                "limits.session_id does not match ledger session_id"
            )
        if resolved.set_id is not None and resolved.set_id != set_id:
            raise CoordinationInputError("limits.set_id does not match ledger set_id")
        self.session_id = session_id
        self.set_id = set_id
        self.mode = canonical
        self._base_limits = resolved
        self._pair_limits = replace(resolved, session_id=session_id, set_id=set_id)
        self._events: dict[str, SideEvent] = {}
        self._seen_messages: dict[str, str] = {}
        self._seq_high: int | None = None
        self._watermark_ms: float | None = None
        self._finalized_set = False
        self._finalized_pairing: PairingResult | None = None
        self._emitted_ids: set[str] = set()
        # Last settled (finalized) match set, not a cumulative history of every
        # match ever seen.  A replay alert is emitted only when a newly settled
        # result drops/replaces a member pair from this previous baseline.
        self._emitted_matches: set[tuple[str, int, str, int]] = set()
        self._generation = 0

    # ------------------------------------------------------------------ views
    def _events_for_side(self, side: str) -> list[SideEvent]:
        return [event for event in self._events.values() if event.side == side]

    def _mature_events(self) -> list[SideEvent]:
        events = list(self._events.values())
        if self._finalized_set:
            return events
        if self._watermark_ms is None:
            return []
        return [
            event
            for event in events
            if event.end_ms + self._base_limits.t3_wait_ms <= self._watermark_ms
        ]

    def _pending_ids(self) -> tuple[str, ...]:
        mature = {event.id for event in self._mature_events()}
        return tuple(
            sorted(
                event.id for event in self._events.values() if event.id not in mature
            )
        )

    def _current_pairing(self) -> PairingResult:
        return pair_bilateral(
            self._events_for_side("left"),
            self._events_for_side("right"),
            mode=self.mode,
            limits=self._pair_limits,
        )

    def snapshot(self) -> CoordinationSnapshot:
        current = self._current_pairing()
        finalized = self._finalized_pairing
        return CoordinationSnapshot(
            session_id=self.session_id,
            set_id=self.set_id,
            mode=self.mode,
            generation=self._generation,
            watermark_ms=self._watermark_ms,
            finalized_set=self._finalized_set,
            events=tuple(
                sorted(self._events.values(), key=lambda e: (e.side, e.start_ms, e.id))
            ),
            pairing=current,
            finalized_pairing=finalized,
            finalized_receipts=tuple(dict(item) for item in finalized.receipts)
            if finalized is not None
            else (),
            pending_event_ids=self._pending_ids(),
        )

    def _update(
        self,
        *,
        action: str,
        changed: bool,
        duplicate_message: bool = False,
        out_of_order: bool = False,
        revision_updated: bool = False,
        notes: tuple[str, ...] = (),
        new_status: str | None = None,
    ) -> CoordinationUpdate:
        """Compute a new finalized receipt delta if a finalization boundary exists.

        ``requires_replay`` is based on the previously settled match set versus
        the newly settled one: replacing/removing a previously settled member
        pair alerts; a pure addition or a version-only change does not.  The
        baseline is replaced (not accumulated) after each comparison so later
        no-op updates remain silent, while a real next reassignment alerts
        again.  ``reset_stream`` intentionally keeps the baseline because old
        receipts remain offered; session/set/reset boundaries clear it.
        """

        new_receipts: list[dict[str, Any]] = []
        notes_list = list(notes)
        if new_status == "duplicate_message" or new_status in (
            "stale_revision",
            "duplicate_event",
        ):
            self._finalized_pairing = (
                self._finalized_pairing
                if self._watermark_ms is not None or self._finalized_set
                else None
            )
        if self._watermark_ms is not None or self._finalized_set:
            mature = self._mature_events()
            if mature:
                result = pair_bilateral(
                    [e for e in mature if e.side == "left"],
                    [e for e in mature if e.side == "right"],
                    mode=self.mode,
                    limits=self._pair_limits,
                )
            else:
                result = pair_bilateral(
                    [], [], mode=self.mode, limits=self._pair_limits
                )
            self._finalized_pairing = result
            for receipt in result.receipts:
                if receipt["id"] not in self._emitted_ids:
                    new_receipts.append(dict(receipt))
                    self._emitted_ids.add(receipt["id"])
            new_matches = {
                (m.left_id, m.left_revision, m.right_id, m.right_revision)
                for m in result.matches
            }
            previous_settled_matches = self._emitted_matches
            if previous_settled_matches and not previous_settled_matches.issubset(
                new_matches
            ):
                notes_list.append(
                    "requires_replay: prior matched receipt membership changed"
                )
            # Replace, do not union, so later no-op updates compare against the
            # same settled baseline and do not repeat the alert.  Keep this
            # baseline across reset_stream (its old receipts remain offered);
            # _switch_reset clears it for a new session/set/reset.
            self._emitted_matches = new_matches
            if new_receipts and new_status not in ("watermark", "finalize_set"):
                notes_list.append("new_finalized_receipts_available")
            changed = changed or bool(new_receipts)
        return CoordinationUpdate(
            action=action,
            changed=changed,
            duplicate_message=duplicate_message,
            out_of_order=out_of_order,
            revision_updated=revision_updated,
            pairing=self._current_pairing(),
            new_receipts=tuple(new_receipts),
            new_receipt_ids=tuple(item["id"] for item in new_receipts),
            pending_event_ids=self._pending_ids(),
            generation=self._generation,
            notes=tuple(dict.fromkeys(notes_list)),
        )

    # --------------------------------------------------------------- ingestion
    def _switch_reset(self) -> None:
        self._events.clear()
        self._seen_messages.clear()
        self._seq_high = None
        self._watermark_ms = None
        self._finalized_set = False
        self._finalized_pairing = None
        self._emitted_ids.clear()
        self._emitted_matches.clear()

    def start_session(
        self, session_id: str, set_id: str | None = None
    ) -> CoordinationSnapshot:
        if not isinstance(session_id, str) or not session_id:
            raise CoordinationInputError("session_id must be a non-empty string")
        if set_id is not None and (not isinstance(set_id, str) or not set_id):
            raise CoordinationInputError("set_id must be a non-empty string")
        self.session_id = session_id
        if set_id is not None:
            self.set_id = set_id
        self._generation += 1
        self._switch_reset()
        self._pair_limits = replace(
            self._base_limits, session_id=self.session_id, set_id=self.set_id
        )
        return self.snapshot()

    def start_set(self, set_id: str) -> CoordinationSnapshot:
        if not isinstance(set_id, str) or not set_id:
            raise CoordinationInputError("set_id must be a non-empty string")
        self.set_id = set_id
        self._generation += 1
        self._switch_reset()
        self._pair_limits = replace(
            self._base_limits, session_id=self.session_id, set_id=self.set_id
        )
        return self.snapshot()

    def reset(self) -> CoordinationSnapshot:
        self._generation += 1
        self._switch_reset()
        return self.snapshot()

    def ingest(
        self,
        event: Any,
        *,
        message_id: str | None = None,
        seq: int | None = None,
    ) -> CoordinationUpdate:
        """Ingest one side event/message with dedupe, revisions and late arrival.

        ``event`` may be a mapping, A09-style ``to_dict`` object, or a wrapper
        ``{"message_id","seq","event": {...}}``.  Same message id + same
        payload is a no-op duplicate; same id + different payload raises
        ``CoordinationConflictError``.  A newer event ``revision`` replaces
        the older snapshot (T4).  A lower sequence/start than already seen is
        accepted (not dropped) and reported via ``out_of_order=True``; DP
        recomputes after sorting.  Another session/set is rejected until
        explicit ``start_session``/``start_set``.
        """

        envelope = as_mapping(event, what="event message")
        event_payload = unwrap_event(envelope)
        if message_id is None:
            message_id = envelope.get("message_id")
        if seq is None:
            seq = envelope.get(
                "seq", envelope.get("sequence", envelope.get("message_seq"))
            )
        if message_id is not None and (
            not isinstance(message_id, str) or not message_id
        ):
            raise CoordinationInputError("message_id must be a non-empty string")
        if seq is not None and (
            isinstance(seq, bool) or not isinstance(seq, int) or seq < 0
        ):
            raise CoordinationInputError("seq must be a nonnegative integer")
        for envelope_key in ("message_id", "seq", "sequence", "message_seq"):
            event_payload.pop(envelope_key, None)
        payload_digest = _digest(event_payload)
        if message_id is not None:
            previous_digest = self._seen_messages.get(message_id)
            if previous_digest is not None:
                if previous_digest != payload_digest:
                    raise CoordinationConflictError(
                        f"message_id {message_id!r} replayed with different payload",
                        code="message_id_conflict",
                    )
                return self._update(
                    action="duplicate_message",
                    changed=False,
                    duplicate_message=True,
                    new_status="duplicate_message",
                    notes=("duplicate message ignored without state change",),
                )

        event_session = event_payload.get("session_id")
        event_set = event_payload.get("set_id")
        if event_session is not None and event_session != self.session_id:
            raise CoordinationSessionError(
                f"event belongs to session {event_session!r}, ledger owns {self.session_id!r}",
                code="session_mismatch",
            )
        if event_set is not None and event_set != self.set_id:
            raise CoordinationSessionError(
                f"event belongs to set {event_set!r}, ledger owns {self.set_id!r}",
                code="set_mismatch",
            )

        normalized = normalize_side_event(event_payload)
        previous = self._events.get(normalized.id)
        previous_start = max((e.start_ms for e in self._events.values()), default=None)
        out_of_order = bool(
            (seq is not None and self._seq_high is not None and seq < self._seq_high)
            or (previous_start is not None and normalized.start_ms < previous_start)
        )
        notes: list[str] = []
        if out_of_order:
            notes.append(
                "accepted_out_of_order: recomputed from full sorted event history"
            )
        action = "accepted"
        changed = True
        revision_updated = False
        if previous is not None:
            if normalized.revision < previous.revision:
                if message_id is not None:
                    self._seen_messages[message_id] = payload_digest
                if seq is not None:
                    self._seq_high = max(self._seq_high or 0, seq)
                return self._update(
                    action="stale_revision",
                    changed=False,
                    out_of_order=out_of_order,
                    new_status="stale_revision",
                    notes=(
                        "older revision ignored; newer revision remains authoritative",
                    ),
                )
            if normalized.revision == previous.revision:
                if normalized.to_dict() != previous.to_dict():
                    raise CoordinationConflictError(
                        f"event {normalized.id!r} revision {normalized.revision} replayed with different content",
                        code="event_revision_conflict",
                    )
                if message_id is not None:
                    self._seen_messages[message_id] = payload_digest
                if seq is not None:
                    self._seq_high = max(self._seq_high or 0, seq)
                return self._update(
                    action="duplicate_event",
                    changed=False,
                    out_of_order=out_of_order,
                    new_status="duplicate_event",
                    notes=("same event id/revision ignored",),
                )
            action = "revision_updated"
            revision_updated = True
            notes.append(
                "newer revision replaced older event; full history re-evaluated"
            )

        self._events[normalized.id] = normalized
        if message_id is not None:
            self._seen_messages[message_id] = payload_digest
        if seq is not None:
            self._seq_high = max(
                self._seq_high if self._seq_high is not None else seq, seq
            )
        return self._update(
            action=action,
            changed=changed,
            out_of_order=out_of_order,
            revision_updated=revision_updated,
            notes=tuple(notes),
        )

    # --------------------------------------------------------------- watermark
    def advance_watermark(self, watermark_ms: float | None) -> CoordinationUpdate:
        """Finalize events whose ``end_ms + t3_wait_ms <= watermark_ms``.

        ``None`` is the explicit set end and finalizes every currently
        accepted event (no further unknown real-time arrival can be waited
        for).  A numeric watermark may not move backward within a continuity;
        use ``reset_stream`` for a new continuity.

        The returned ``new_receipts`` is only this call's incremental receipt
        delta (it may be empty while a finalized snapshot still exists, and it
        need not contain unchanged groups).  It cannot replace a full A09
        snapshot.  Before any finalized result, empty receipts mean "not
        settled", not "withdraw pairing".  A partially mature snapshot has
        non-empty ``pending_event_ids`` and only covers the mature subset.
        To replace A09 relations after a T4 revision: sync the revised A09
        leaf first, then submit ``snapshot().finalized_receipts`` in full via
        A09's replan / ``replace_existing=True`` entry.  A deliberately
        withdrawn pairing is represented by a settled snapshot whose complete
        set contains no paired receipt, not by an unset/reset finalization.
        After ``reset_stream`` wait for the next settled watermark; never send
        an empty snapshot merely because ``finalized_pairing is None``.  A09
        remains the sole owner of counts; never recount because a replay alert
        appears.
        """

        if watermark_ms is None:
            already_finalized = self._finalized_set
            self._finalized_set = True
            return self._update(
                action="finalize_set",
                changed=not already_finalized,
                new_status="finalize_set",
                notes=("set end: all accepted events finalized",),
            )
        if isinstance(watermark_ms, bool) or not isinstance(watermark_ms, (int, float)):
            raise CoordinationWatermarkError(
                "watermark_ms must be a finite number or None"
            )
        value = float(watermark_ms)
        if not math.isfinite(value) or value < 0.0:
            raise CoordinationWatermarkError("watermark_ms must be finite and >= 0")
        if self._watermark_ms is not None and value < self._watermark_ms:
            raise CoordinationWatermarkError(
                f"watermark rewinds same continuity: {value} < {self._watermark_ms}"
            )
        self._finalized_set = False
        previous = self._watermark_ms
        self._watermark_ms = value
        return self._update(
            action="watermark",
            changed=previous != value,
            new_status="watermark",
            notes=("T3 bounded wait evaluated at supplied session ms watermark",),
        )

    def finalize_set(self) -> CoordinationUpdate:
        """Convenience alias for ``advance_watermark(None)``."""

        return self.advance_watermark(None)

    def reset_stream(
        self,
        reason: str = "stream_lost",
        *,
        stream_ids: list[str] | tuple[str, ...] | None = None,
    ) -> CoordinationUpdate:
        """Interruption boundary: drop watermark, retain identities/history.

        Already offered receipts stay immutable.  The next watermark recomputes
        from the complete retained event set rather than pairing by ordinal.
        ``stream_ids`` is recorded only as a caller label; no event is deleted
        and no missing event is fabricated.

        This leaves ``finalized_pairing=None`` and ``finalized_receipts=()``
        until re-settlement: that is a waiting state, not an active withdrawal
        and not an empty full snapshot to submit to A09.  The last settled
        match baseline is kept so re-settlement with the same members stays
        silent, while re-settlement after a changed revision can still emit
        the required ``requires_replay`` alert.  Emitted receipt IDs remain
        deduplicated across the reset.
        """

        if not isinstance(reason, str) or not reason:
            raise CoordinationInputError(
                "reset_stream reason must be a non-empty string"
            )
        if stream_ids is not None and any(
            not isinstance(item, str) or not item for item in stream_ids
        ):
            raise CoordinationInputError("stream_ids must be non-empty strings")
        self._generation += 1
        self._watermark_ms = None
        self._finalized_set = False
        self._finalized_pairing = None
        self._seq_high = None
        label = ",".join(stream_ids) if stream_ids is not None else "unspecified"
        return self._update(
            action="stream_reset",
            changed=True,
            notes=(
                f"stream_reset:{reason}:{label}",
                "retained complete event history; no ordinal pairing after interruption",
                "prior emitted receipts remain; full replay needed if rematching changes membership",
            ),
        )


__all__ = ["CoordinationLedger", "CoordinationSnapshot", "CoordinationUpdate"]
