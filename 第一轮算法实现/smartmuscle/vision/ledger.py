"""Optional stateful A13 ingestion adapter: ``VisionLedger``.

The four frozen A13 entries are pure functions.  ``VisionLedger`` is an extra
instance-owned state owner for callers that receive the same video trajectory
more than once (duplicate messages), switch session, lose the stream, or
receive messages out of order.  It never owns A09 counted events: it only
exposes fresh visual candidates for A09 to deduplicate/count.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping

from .candidates import visual_candidates
from .config import VisionConfig, load_config
from .errors import VisionInputError
from .trajectory import coerce_trajectory
from .types import Trajectory, VisionLedgerResult


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _digest(value: Any) -> str:
    return hashlib.sha1(_canonical(value).encode("utf-8")).hexdigest()


class VisionLedger:
    """Explicit instance state: seen messages, watermark, active candidates.

    Reset boundaries
    ----------------
    * ``start_session(session_id)`` clears every session-scoped structure and
      increments ``epoch``.
    * ``reset_stream(reason)`` clears the active candidates/evidence and the
      watermark, increments ``epoch``; the seen-message set is kept so a
      replayed message after a stream reset is still a duplicate (never
      counted again by A09).
    * There is no module-level default ledger.
    """

    def __init__(self, session_id: str | None = None, *, config: VisionConfig | None = None) -> None:
        self._config = config or load_config()
        self._session_id = session_id
        self._epoch = 0
        self._seen_messages: dict[str, str] = {}
        self._seen_contents: dict[str, str] = {}
        self._candidates: dict[str, dict[str, Any]] = {}
        self._evidence: dict[str, dict[str, Any]] = {}
        self._watermark_ms: float | None = None
        self._n_processed = 0

    # ------------------------------------------------------------------ props
    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def watermark_ms(self) -> float | None:
        return self._watermark_ms

    def active_candidates(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            self._candidates[key]
            for key in sorted(self._candidates, key=lambda k: (self._candidates[k]["start_ms"], k))
        )

    def active_evidence(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._evidence[key] for key in sorted(self._evidence))

    def snapshot(self) -> dict[str, Any]:
        return {
            "session_id": self._session_id,
            "epoch": self._epoch,
            "watermark_ms": self._watermark_ms,
            "n_active_candidates": len(self._candidates),
            "active_candidate_ids": sorted(self._candidates),
            "n_seen_messages": len(self._seen_messages),
            "n_seen_contents": len(self._seen_contents),
            "n_processed": self._n_processed,
        }

    # ----------------------------------------------------------------- helpers
    def _result(
        self,
        *,
        operation: str,
        accepted: bool,
        status: str,
        reason: str | None,
        changed: bool,
        candidates: tuple[dict[str, Any], ...] = (),
        evidence: tuple[dict[str, Any], ...] = (),
        message_id: str | None = None,
        diagnostics: dict[str, Any] | None = None,
    ) -> VisionLedgerResult:
        return VisionLedgerResult(
            operation=operation,
            accepted=accepted,
            status=status,
            reason=reason,
            session_id=self._session_id,
            epoch=self._epoch,
            changed=changed,
            candidates=candidates,
            evidence=evidence,
            message_id=message_id,
            watermark_ms=self._watermark_ms,
            diagnostics=dict(diagnostics or {}),
        )

    # ------------------------------------------------------------------ API
    def start_session(self, session_id: str) -> VisionLedgerResult:
        if not isinstance(session_id, str) or not session_id.strip():
            raise VisionInputError("invalid_session_id", "session_id must be a non-empty string")
        previous = self._session_id
        self._session_id = session_id
        self._epoch += 1
        self._seen_messages.clear()
        self._seen_contents.clear()
        self._candidates.clear()
        self._evidence.clear()
        self._watermark_ms = None
        self._n_processed = 0
        return self._result(
            operation="start_session",
            accepted=True,
            status="session_switched",
            reason=None,
            changed=True,
            diagnostics={"previous_session_id": previous},
        )

    def reset_stream(self, reason: str = "stream_lost") -> VisionLedgerResult:
        removed = len(self._candidates)
        self._candidates.clear()
        self._evidence.clear()
        self._watermark_ms = None
        self._epoch += 1
        return self._result(
            operation="reset_stream",
            accepted=True,
            status="stream_reset",
            reason=str(reason),
            changed=True,
            diagnostics={"removed_active_candidates": removed, "seen_messages_kept": True},
        )

    def observe(self, message: Mapping[str, Any]) -> VisionLedgerResult:
        """Apply one trajectory message.

        ``message`` is a mapping with ``session_id`` (required once), optional
        ``message_id``, ``available_at_ms`` (session ms; defaults to the last
        trajectory frame time), ``trajectory`` (``Trajectory`` or its mapping).
        Duplicate message ids / identical content are idempotent; a message
        before the current watermark is ``out_of_order_arrival`` and changes
        nothing; a different session id is rejected until ``start_session``.
        """

        if not isinstance(message, Mapping):
            raise VisionInputError("invalid_message", "message must be a mapping")
        raw_traj = message.get("trajectory")
        if raw_traj is None and "t_ms" in message:
            raw_traj = message
        if raw_traj is None:
            raise VisionInputError("invalid_message", "message needs a trajectory")
        traj = coerce_trajectory(raw_traj, self._config)
        message_id = message.get("message_id")
        if message_id is not None:
            if not isinstance(message_id, str) or not message_id.strip():
                raise VisionInputError("invalid_message", "message_id must be a non-empty string")

        msg_session = message.get("session_id")
        if msg_session is None:
            msg_session = traj.session_id
        if msg_session is not None:
            msg_session = str(msg_session)
        if self._session_id is None:
            if msg_session is None:
                raise VisionInputError("missing_session_id", "first message needs a session_id")
            self._session_id = msg_session
        elif msg_session is not None and msg_session != self._session_id:
            return self._result(
                operation="observe",
                accepted=False,
                status="rejected",
                reason="session_mismatch",
                changed=False,
                message_id=message_id,
            )

        available = message.get("available_at_ms")
        if available is None:
            available = float(traj.t_ms[-1])
        if isinstance(available, bool) or not isinstance(available, (int, float)):
            raise VisionInputError("invalid_message", "available_at_ms must be a finite number")
        available = float(available)
        if not math.isfinite(available):
            raise VisionInputError("invalid_message", "available_at_ms must be finite")
        if available < float(traj.t_ms[-1]):
            raise VisionInputError(
                "available_before_trajectory_end",
                "available_at_ms must not be earlier than the last trajectory frame",
            )

        digest = _digest(traj.to_dict())
        if message_id is not None and message_id in self._seen_messages:
            if self._seen_messages[message_id] == digest:
                return self._result(
                    operation="observe",
                    accepted=False,
                    status="duplicate_message",
                    reason="same_message_id_and_content",
                    changed=False,
                    message_id=message_id,
                )
            return self._result(
                operation="observe",
                accepted=False,
                status="duplicate_conflict",
                reason="same_message_id_different_content",
                changed=False,
                message_id=message_id,
            )
        if digest in self._seen_contents:
            return self._result(
                operation="observe",
                accepted=False,
                status="duplicate_content",
                reason="same_trajectory_content_already_seen",
                changed=False,
                message_id=message_id,
                diagnostics={"original_message_id": self._seen_contents[digest]},
            )
        if self._watermark_ms is not None and available < self._watermark_ms:
            return self._result(
                operation="observe",
                accepted=False,
                status="out_of_order_arrival",
                reason="available_at_ms_before_watermark",
                changed=False,
                message_id=message_id,
                diagnostics={"message_available_at_ms": available},
            )

        produced = visual_candidates(traj, config=self._config)
        for record in produced.candidates:
            self._candidates[record["id"]] = dict(record)
        for record in produced.evidence:
            self._evidence[record["id"]] = dict(record)
        if message_id is not None:
            self._seen_messages[message_id] = digest
        self._seen_contents[digest] = message_id if message_id is not None else ""
        self._watermark_ms = available if self._watermark_ms is None else max(self._watermark_ms, available)
        self._n_processed += 1
        return self._result(
            operation="observe",
            accepted=True,
            status="accepted",
            reason=produced.reason,
            changed=True,
            candidates=tuple(dict(item) for item in produced.candidates),
            evidence=tuple(dict(item) for item in produced.evidence),
            message_id=message_id,
            diagnostics={
                "visual_status": produced.status,
                "visual_signal": produced.signal,
                "n_new_candidates": len(produced.candidates),
                "trajectory_id": traj.trajectory_id,
            },
        )

    def ingest_trajectory(
        self,
        trajectory: Trajectory | Mapping[str, Any],
        *,
        message_id: str | None = None,
        session_id: str | None = None,
        available_at_ms: float | None = None,
    ) -> VisionLedgerResult:
        message: dict[str, Any] = {"trajectory": trajectory}
        if message_id is not None:
            message["message_id"] = message_id
        if session_id is not None:
            message["session_id"] = session_id
        if available_at_ms is not None:
            message["available_at_ms"] = available_at_ms
        return self.observe(message)


__all__ = ["VisionLedger"]
