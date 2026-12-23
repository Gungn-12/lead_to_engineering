"""Optional explicit stateful owner for onset messages: ``OnsetLedger``.

The three frozen A12 entries are pure functions.  ``OnsetLedger`` is an
*additional* instance-owned state for callers that receive the same onset
message twice, switch session/set, lose the stream (gap) or get messages out
of order.  It does not own repetitions, phases or the replacement tree.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping

from .config import AlignmentConfig, load_config
from .errors import AlignmentInputError
from .onsets import estimate_onsets
from .types import OnsetLedgerResult, OnsetResult


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


class OnsetLedger:
    """Instance state: seen message IDs, watermark, last sequence, results.

    Reset boundaries
    ----------------
    * a message from a different ``session_id`` (or ``set_id``) starts a new
      scope: generation increments, per-scope watermarks/results/message ids are
      cleared;
    * ``push({... 'stream_reset': True})`` (or ``gap_before``/``reset``) clears
      the watermark/last seq and increments generation, but keeps the seen
      messages so a replay after a gap is still a duplicate;
    * ``start_session`` / ``reset_stream`` do the same explicitly.

    Duplicate message ids with identical content are idempotent (no state
    change); the same id with different content is a conflict; a seq or event
    time before the watermark is ``out_of_order_arrival`` and changes nothing.
    """

    def __init__(
        self,
        session_id: str | None = None,
        *,
        set_id: str | None = None,
        config: AlignmentConfig | None = None,
    ) -> None:
        self._config = config or load_config()
        self._session_id = session_id
        self._set_id = set_id
        self._generation = 0
        self._last_seq: int | None = None
        self._watermark_ms: float | None = None
        self._seen_messages: dict[str, str] = {}
        self._seen_contents: dict[str, str] = {}
        self._results: dict[str, OnsetResult] = {}
        self._n_processed = 0
        self._n_duplicates = 0
        self._n_out_of_order = 0

    # ----------------------------------------------------------------- props
    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def set_id(self) -> str | None:
        return self._set_id

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def watermark_ms(self) -> float | None:
        return self._watermark_ms

    def results_by_rep(self) -> dict[str, OnsetResult]:
        return dict(self._results)

    def snapshot(self) -> dict[str, Any]:
        return {
            "session_id": self._session_id,
            "set_id": self._set_id,
            "generation": self._generation,
            "last_seq": self._last_seq,
            "watermark_ms": self._watermark_ms,
            "n_seen_messages": len(self._seen_messages),
            "n_results": len(self._results),
            "result_rep_ids": sorted(self._results),
            "n_processed": self._n_processed,
            "n_duplicates": self._n_duplicates,
            "n_out_of_order": self._n_out_of_order,
        }

    # ---------------------------------------------------------------- helpers
    def _result(
        self,
        *,
        operation: str,
        accepted: bool,
        status: str,
        reason: str | None,
        changed: bool,
        message_id: str | None = None,
        seq: int | None = None,
        result: OnsetResult | None = None,
        diagnostics: Mapping[str, Any] | None = None,
    ) -> OnsetLedgerResult:
        return OnsetLedgerResult(
            operation=operation,
            accepted=accepted,
            status=status,
            reason=reason,
            session_id=self._session_id,
            set_id=self._set_id,
            generation=self._generation,
            message_id=message_id,
            seq=seq,
            changed=changed,
            result=result,
            diagnostics=dict(diagnostics or {}),
        )

    def _clear_scope(self) -> None:
        self._last_seq = None
        self._watermark_ms = None
        self._results.clear()
        self._n_processed = 0

    def start_session(self, session_id: str, set_id: str | None = None) -> OnsetLedgerResult:
        if not isinstance(session_id, str) or not session_id.strip():
            raise AlignmentInputError("invalid_session_id", "session_id must be a non-empty string")
        previous = self._session_id
        self._session_id = session_id
        self._set_id = set_id
        self._generation += 1
        self._clear_scope()
        self._seen_messages.clear()
        self._seen_contents.clear()
        return self._result(
            operation="start_session",
            accepted=True,
            status="session_switched",
            reason=None,
            changed=True,
            diagnostics={"previous_session_id": previous},
        )

    def reset_stream(self, reason: str = "stream_lost") -> OnsetLedgerResult:
        self._last_seq = None
        self._watermark_ms = None
        self._generation += 1
        return self._result(
            operation="reset_stream",
            accepted=True,
            status="stream_reset",
            reason=str(reason),
            changed=True,
            diagnostics={"seen_messages_kept": True, "results_kept": True},
        )

    # ------------------------------------------------------------------ push
    def push(self, message: Mapping[str, Any]) -> OnsetLedgerResult:
        """Ingest one onset message.

        Required: ``native`` plus optional ``quality``, ``delays``.  Optional
        envelope: ``message_id``, ``session_id``, ``set_id``, ``seq``,
        ``event_time_ms``, ``revision``, ``stream_reset`` / ``gap_before`` /
        ``reset``.  A message before the watermark (seq or event time) is
        rejected as out-of-order and changes nothing.
        """

        if not isinstance(message, Mapping):
            raise AlignmentInputError("invalid_message", "message must be a mapping")
        native = message.get("native")
        if not isinstance(native, Mapping):
            raise AlignmentInputError("invalid_message", "message.native must be a mapping")
        message_id = message.get("message_id")
        if message_id is not None and (not isinstance(message_id, str) or not message_id.strip()):
            raise AlignmentInputError(
                "invalid_message", "message_id must be a non-empty string when given"
            )
        seq = message.get("seq")
        if seq is not None and (
            isinstance(seq, bool) or not isinstance(seq, int) or seq < 0
        ):
            raise AlignmentInputError("invalid_message", "seq must be a non-negative integer")
        event_time = message.get("event_time_ms")
        if event_time is None:
            event_time = native.get("rep_start_ms")
        if event_time is not None:
            if isinstance(event_time, bool) or not isinstance(event_time, (int, float)):
                raise AlignmentInputError("invalid_message", "event_time_ms must be a number")
            event_time = float(event_time)
            if not math.isfinite(event_time):
                raise AlignmentInputError("invalid_message", "event_time_ms must be finite")

        msg_session = message.get("session_id", native.get("session_id"))
        msg_set = message.get("set_id", native.get("set_id"))
        if msg_session is not None:
            msg_session = str(msg_session)
        if msg_set is not None:
            msg_set = str(msg_set)
        scope_switch = False
        if self._session_id is None and msg_session is not None:
            self._session_id = msg_session
        elif msg_session is not None and msg_session != self._session_id:
            scope_switch = True
        if self._set_id is None and msg_set is not None:
            self._set_id = msg_set
        elif msg_set is not None and msg_set != self._set_id:
            scope_switch = True
        if scope_switch:
            previous_session, previous_set = self._session_id, self._set_id
            self._session_id = msg_session if msg_session is not None else self._session_id
            self._set_id = msg_set if msg_set is not None else self._set_id
            self._generation += 1
            self._clear_scope()
            self._seen_messages.clear()
            self._seen_contents.clear()

        diagnostics: dict[str, Any] = {}
        if scope_switch:
            diagnostics["scope_switch_from"] = {
                "session_id": previous_session,
                "set_id": previous_set,
            }

        stream_reset = bool(
            message.get("stream_reset", message.get("gap_before", message.get("reset", False)))
        )
        if stream_reset:
            self._last_seq = None
            self._watermark_ms = None
            self._generation += 1
            diagnostics["stream_reset"] = True

        content = {
            "native": message.get("native"),
            "quality": message.get("quality"),
            "delays": message.get("delays"),
        }
        content_digest = _digest(content)

        if message_id is not None and message_id in self._seen_messages:
            self._n_duplicates += 1
            if self._seen_messages[message_id] == content_digest:
                return self._result(
                    operation="push",
                    accepted=False,
                    status="duplicate_message",
                    reason="same_message_id_and_content",
                    changed=False,
                    message_id=message_id,
                    seq=seq,
                    diagnostics=diagnostics,
                )
            return self._result(
                operation="push",
                accepted=False,
                status="duplicate_conflict",
                reason="same_message_id_different_content",
                changed=False,
                message_id=message_id,
                seq=seq,
                diagnostics=diagnostics,
            )
        if content_digest in self._seen_contents:
            self._n_duplicates += 1
            return self._result(
                operation="push",
                accepted=False,
                status="duplicate_content",
                reason="same_native_quality_delays_already_seen",
                changed=False,
                message_id=message_id,
                seq=seq,
                diagnostics={
                    **diagnostics,
                    "original_message_id": self._seen_contents[content_digest],
                },
            )

        if seq is not None and self._last_seq is not None and seq <= self._last_seq:
            self._n_out_of_order += 1
            return self._result(
                operation="push",
                accepted=False,
                status="out_of_order_arrival",
                reason="seq_not_greater_than_last_seq",
                changed=False,
                message_id=message_id,
                seq=seq,
                diagnostics={**diagnostics, "last_seq": self._last_seq},
            )
        if (
            event_time is not None
            and self._watermark_ms is not None
            and event_time < self._watermark_ms
        ):
            self._n_out_of_order += 1
            return self._result(
                operation="push",
                accepted=False,
                status="out_of_order_arrival",
                reason="event_time_before_watermark",
                changed=False,
                message_id=message_id,
                seq=seq,
                diagnostics={**diagnostics, "watermark_ms": self._watermark_ms},
            )

        result = estimate_onsets(
            native,
            message.get("quality"),
            message.get("delays"),
            config=self._config,
        )

        if message_id is not None:
            self._seen_messages[message_id] = content_digest
        self._seen_contents[content_digest] = message_id or ""
        if seq is not None:
            self._last_seq = seq
        if event_time is not None:
            self._watermark_ms = (
                event_time if self._watermark_ms is None else max(event_time, self._watermark_ms)
            )
        key = result.rep_id if result.rep_id is not None else (message_id or str(len(self._results)))
        self._results[key] = result
        self._n_processed += 1

        return self._result(
            operation="push",
            accepted=True,
            status="accepted",
            reason=result.reason,
            changed=True,
            message_id=message_id,
            seq=seq,
            result=result,
            diagnostics={
                **diagnostics,
                "onset_status": result.status,
                "rep_key": key,
            },
        )


__all__ = ["OnsetLedger"]
