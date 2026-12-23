"""Optional instance-owned state adapter for A14 (``PerformanceLedger``).

The three frozen A14 entries are pure functions with no module-level state.
``PerformanceLedger`` is an extra explicit state owner for callers that
receive the same message more than once, switch session, lose the stream or
receive messages out of order.  It never owns A09 counted events and never
updates an A16 reference: it only stores the A14 result computed for a
message.
"""

from __future__ import annotations

from typing import Any, Mapping

from .config import PerformanceConfig
from .errors import PerformanceInputError, PerformanceStateError
from .moment import review_moment
from .tempo import assess_tempo
from .types import LedgerResult
from .util import digest_hex, is_number
from .velocity import estimate_velocity_loss

_KINDS = {
    "tempo": "tempo",
    "assess_tempo": "tempo",
    "velocity_loss": "velocity_loss",
    "velocity": "velocity_loss",
    "estimate_velocity_loss": "velocity_loss",
    "moment_review": "moment_review",
    "moment": "moment_review",
    "review_moment": "moment_review",
}


class PerformanceLedger:
    """Explicit state: seen messages, watermark, last results.

    Reset boundaries
    ----------------
    ``start_session(session_id)`` clears every session-scoped structure and
    increments ``epoch``.  ``reset_stream(reason)`` clears results and the
    watermark and increments ``epoch`` but keeps the seen-message set, so a
    replayed message after a stream reset is still a duplicate.  There is no
    module-level default ledger.
    """

    def __init__(
        self, session_id: str | None = None, *, config: PerformanceConfig | None = None
    ) -> None:
        self._config = config
        self._session_id = session_id
        self._epoch = 0
        self._seen_messages: dict[str, str] = {}
        self._seen_contents: dict[str, str] = {}
        self._results: list[dict[str, Any]] = []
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

    def results(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(item) for item in self._results)

    def latest_result(self, kind: str | None = None) -> dict[str, Any] | None:
        for item in reversed(self._results):
            if kind is None or item.get("kind") == kind:
                return item
        return None

    def snapshot(self) -> dict[str, Any]:
        return {
            "session_id": self._session_id,
            "epoch": self._epoch,
            "watermark_ms": self._watermark_ms,
            "n_seen_messages": len(self._seen_messages),
            "n_seen_contents": len(self._seen_contents),
            "n_results": len(self._results),
            "n_processed": self._n_processed,
            "result_kinds": [item.get("kind") for item in self._results],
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
        message_id: str | None = None,
        result: Mapping[str, Any] | None = None,
        diagnostics: Mapping[str, Any] | None = None,
    ) -> LedgerResult:
        return LedgerResult(
            operation=operation,
            accepted=accepted,
            status=status,
            reason=reason,
            session_id=self._session_id,
            epoch=self._epoch,
            changed=changed,
            message_id=message_id,
            watermark_ms=self._watermark_ms,
            result=None if result is None else dict(result),
            diagnostics=dict(diagnostics or {}),
        )

    # ------------------------------------------------------------------- reset
    def start_session(self, session_id: str) -> LedgerResult:
        if not isinstance(session_id, str) or not session_id.strip():
            raise PerformanceStateError("invalid_session_id", "session_id must be a non-empty string")
        previous = self._session_id
        self._session_id = session_id
        self._epoch += 1
        self._seen_messages.clear()
        self._seen_contents.clear()
        self._results.clear()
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

    def reset_stream(self, reason: str | None = None) -> LedgerResult:
        self._epoch += 1
        self._results.clear()
        self._watermark_ms = None
        return self._result(
            operation="reset_stream",
            accepted=True,
            status="stream_reset",
            reason=reason,
            changed=True,
            diagnostics={
                "note": "seen messages kept so replayed messages remain duplicates"
            },
        )

    # ------------------------------------------------------------------ ingest
    def _compute(self, kind: str, message: Mapping[str, Any]) -> dict[str, Any]:
        cfg = self._config
        if kind == "tempo":
            result = assess_tempo(
                message.get("rep"),
                message.get("goal"),
                message.get("reference"),
                velocity=message.get("velocity"),
                mdf_trend=message.get("mdf_trend"),
                emg_clean=message.get("emg_clean"),
                confounders=message.get("confounders"),
                rom=message.get("rom"),
                config=cfg,
            )
            return result.to_dict()
        if kind == "velocity_loss":
            result = estimate_velocity_loss(
                message.get("trajectory"),
                message.get("reference"),
                config=cfg,
            )
            return result.to_dict()
        if kind == "moment_review":
            result = review_moment(
                message.get("load"),
                message.get("geometry"),
                message.get("phases"),
                emg_activity=message.get("emg_activity"),
                emg_clean=message.get("emg_clean"),
                config=cfg,
            )
            return result.to_dict()
        raise PerformanceInputError("unknown_kind", f"unknown A14 message kind {kind!r}")

    def ingest(self, message: Any) -> LedgerResult:
        if not isinstance(message, Mapping):
            raise PerformanceStateError("invalid_message", "message must be a mapping")

        raw_kind = message.get("kind")
        if not isinstance(raw_kind, str) or raw_kind not in _KINDS:
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_message",
                reason="unknown_kind",
                changed=False,
                message_id=None if message.get("message_id") is None else str(message.get("message_id")),
            )
        kind = _KINDS[raw_kind]

        message_id = message.get("message_id")
        if message_id is not None and (not isinstance(message_id, str) or not message_id):
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_message",
                reason="invalid_message_id",
                changed=False,
                message_id=None,
            )

        message_session = message.get("session_id")
        if message_session is not None:
            message_session = str(message_session)
            if self._session_id is None:
                self._session_id = message_session
            elif message_session != self._session_id:
                return self._result(
                    operation="ingest",
                    accepted=False,
                    status="session_mismatch",
                    reason="session_id_mismatch",
                    changed=False,
                    message_id=None if message_id is None else str(message_id),
                )

        available = message.get("available_at_ms", message.get("event_time_ms"))
        if available is None:
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_message",
                reason="available_at_ms_missing",
                changed=False,
                message_id=None if message_id is None else str(message_id),
            )
        if not is_number(available):
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_message",
                reason="invalid_available_at_ms",
                changed=False,
                message_id=None if message_id is None else str(message_id),
            )
        available_f = float(available)
        event = message.get("event_time_ms", available_f)
        if not is_number(event):
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_message",
                reason="invalid_event_time_ms",
                changed=False,
                message_id=None if message_id is None else str(message_id),
            )
        if float(event) > available_f:
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_message",
                reason="available_before_event",
                changed=False,
                message_id=None if message_id is None else str(message_id),
            )

        content = {key: value for key, value in message.items() if key != "message_id"}
        digest = digest_hex(content)
        if message_id is not None:
            prior = self._seen_messages.get(str(message_id))
            if prior is not None:
                if prior == digest:
                    return self._result(
                        operation="ingest",
                        accepted=False,
                        status="duplicate_message",
                        reason="same_message_id_and_content",
                        changed=False,
                        message_id=str(message_id),
                    )
                return self._result(
                    operation="ingest",
                    accepted=False,
                    status="duplicate_conflict",
                    reason="same_message_id_different_content",
                    changed=False,
                    message_id=str(message_id),
                )
        if digest in self._seen_contents:
            return self._result(
                operation="ingest",
                accepted=False,
                status="duplicate_content",
                reason="same_message_content_already_accepted",
                changed=False,
                message_id=None if message_id is None else str(message_id),
                diagnostics={"original_message_id": self._seen_contents.get(digest)},
            )

        if self._watermark_ms is not None and available_f < self._watermark_ms:
            return self._result(
                operation="ingest",
                accepted=False,
                status="out_of_order",
                reason="available_at_ms_before_watermark",
                changed=False,
                message_id=None if message_id is None else str(message_id),
            )

        try:
            result = self._compute(kind, message)
        except PerformanceInputError as exc:
            return self._result(
                operation="ingest",
                accepted=False,
                status="invalid_input",
                reason=exc.code,
                changed=False,
                message_id=None if message_id is None else str(message_id),
            )

        self._n_processed += 1
        track = {
            "kind": kind,
            "message_id": None if message_id is None else str(message_id),
            "rep_id": result.get("rep_id"),
            "revision": result.get("revision"),
            "available_at_ms": available_f,
            "result": result,
        }
        self._results.append(track)
        if message_id is not None:
            self._seen_messages[str(message_id)] = digest
        self._seen_contents[digest] = None if message_id is None else str(message_id)
        self._watermark_ms = (
            available_f if self._watermark_ms is None else max(self._watermark_ms, available_f)
        )
        return self._result(
            operation="ingest",
            accepted=True,
            status="accepted",
            reason=None,
            changed=True,
            message_id=None if message_id is None else str(message_id),
            result=result,
        )

    # convenience wrappers ------------------------------------------------
    def ingest_tempo(self, message: Mapping[str, Any]) -> LedgerResult:
        return self.ingest({**message, "kind": "tempo"})

    def ingest_velocity_loss(self, message: Mapping[str, Any]) -> LedgerResult:
        return self.ingest({**message, "kind": "velocity_loss"})

    def ingest_moment_review(self, message: Mapping[str, Any]) -> LedgerResult:
        return self.ingest({**message, "kind": "moment_review"})


__all__ = ["PerformanceLedger"]
