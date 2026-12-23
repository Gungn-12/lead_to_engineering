"""A00-only assembly of ordered A15 finalized pairing snapshots for A09.

The business decision remains with A09 (the sole relation/count owner) and the
pairing suggestion remains with A15.  This module only:
  * validates the A00 snapshot envelope / ordering metadata,
  * refuses to send an unsettled snapshot as an empty withdrawal,
  * calls either A09 complete-replacement entry with the same ordered envelope.

No process-global state, wall clock or fallback ordering guess is used here.
The durable ordering state belongs to the consuming A09 ledger.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping

ORDER_SCHEMA_VERSION = "a00.pairing_order.v1"
ORDERED_SNAPSHOT_SCHEMA_VERSION = "a00.ordered_pairing_snapshot.v1"


class PairingOrderPreconditionError(ValueError):
    """The source snapshot cannot provide a valid ordered A00 envelope."""


@dataclass(frozen=True)
class PairingSubmission:
    """Outcome of one A00 A15-snapshot -> A09 complete-replacement submission."""

    status: str  # submitted | waiting_unsettled | blocked_precondition
    api: str
    order: Mapping[str, Any] | None = None
    ledger_result: Any = None
    reason: str | None = None

    @property
    def submitted(self) -> bool:
        return self.status == "submitted"


def _valid_int(value: Any, *, minimum: int) -> bool:
    return type(value) is int and value >= minimum


def build_pairing_order(snapshot: Any) -> dict[str, Any] | None:
    """Return the canonical ``a00.pairing_order.v1`` block for a snapshot.

    ``None`` means the snapshot is not settled (``finalized_pairing is None``);
    it has no ordered receipt set and must not be sent to A09 as a withdrawal.
    A malformed new A15 snapshot raises so the A00 gate blocks it explicitly.
    """

    if getattr(snapshot, "finalized_pairing", None) is None:
        return None
    seq = getattr(snapshot, "snapshot_seq", None)
    if not _valid_int(seq, minimum=1):
        raise PairingOrderPreconditionError("pairing_snapshot_unordered")
    generation = getattr(snapshot, "generation", None)
    if not _valid_int(generation, minimum=0):
        raise PairingOrderPreconditionError("pairing_order_invalid_generation")
    session_id = getattr(snapshot, "session_id", None)
    set_id = getattr(snapshot, "set_id", None)
    if not isinstance(session_id, str) or not session_id:
        raise PairingOrderPreconditionError("pairing_order_invalid_session_id")
    if not isinstance(set_id, str) or not set_id:
        raise PairingOrderPreconditionError("pairing_order_invalid_set_id")
    version = getattr(snapshot.finalized_pairing, "pairing_version", None)
    if not isinstance(version, str) or not version:
        raise PairingOrderPreconditionError("pairing_order_invalid_snapshot_version")
    watermark = getattr(snapshot, "watermark_ms", None)
    if watermark is not None:
        if isinstance(watermark, bool) or not isinstance(watermark, (int, float)):
            raise PairingOrderPreconditionError("pairing_order_invalid_watermark")
        try:
            import math
            ok = math.isfinite(float(watermark)) and float(watermark) >= 0.0
        except (TypeError, ValueError, OverflowError):
            ok = False
        if not ok:
            raise PairingOrderPreconditionError("pairing_order_invalid_watermark")
    finalized_set = getattr(snapshot, "finalized_set", None)
    if not isinstance(finalized_set, bool):
        raise PairingOrderPreconditionError("pairing_order_invalid_finalized_set")
    pending_event_ids = getattr(snapshot, "pending_event_ids", None)
    if not isinstance(pending_event_ids, (list, tuple)):
        raise PairingOrderPreconditionError("pairing_order_invalid_pending_events")
    return {
        "schema_version": ORDER_SCHEMA_VERSION,
        "session_id": session_id,
        "set_id": set_id,
        "generation": generation,
        "snapshot_seq": seq,
        "snapshot_version": version,
        "watermark_ms": None if watermark is None else float(watermark),
        "finalized_set": finalized_set,
        "pending_count": len(pending_event_ids),
    }


def ordered_pairing_snapshot_envelope(snapshot: Any) -> dict[str, Any] | None:
    """Build the A00 ordered envelope; ``None`` means unsettled/waiting.

    The envelope is also the only safe representation for a settled empty
    receipt set (a genuine withdrawal).  Receipts must already carry the
    same ``payload.pairing_order`` block (the A15 contract); a partial or
    mismatched block is refused rather than guessed.
    """

    order = build_pairing_order(snapshot)
    if order is None:
        return None
    receipts = getattr(snapshot, "finalized_receipts", None)
    if not isinstance(receipts, (list, tuple)):
        raise PairingOrderPreconditionError("pairing_order_invalid_receipts")
    for index, receipt in enumerate(receipts):
        if not isinstance(receipt, Mapping):
            raise PairingOrderPreconditionError(f"pairing_order_invalid_receipt[{index}]")
        payload = receipt.get("payload")
        if not isinstance(payload, Mapping) or "pairing_order" not in payload:
            raise PairingOrderPreconditionError("pairing_order_missing")
        if payload.get("pairing_order") != order:
            raise PairingOrderPreconditionError("pairing_order_conflict")
        if payload.get("pairing_version") != order["snapshot_version"]:
            raise PairingOrderPreconditionError("pairing_order_conflict")
    return {
        "schema_version": ORDERED_SNAPSHOT_SCHEMA_VERSION,
        "pairing_order": deepcopy(order),
        "receipts": deepcopy(list(receipts)),
    }


def submit_pairing_snapshot(
    ledger: Any, snapshot: Any, *, api: str = "replan"
) -> PairingSubmission:
    """Recommended A15 snapshot -> A09 full-replacement assembly call.

    ``api`` is one of ``"replan"`` (default; calls ``replan_pairing_receipts``)
    or ``"replace"`` (calls ``ingest_pairing_receipts(..., replace_existing=True)``).
    The call is made only when the A15 snapshot is settled, its session/set
    match the ledger and its complete ordering metadata is valid.  An unsettled
    snapshot is never turned into the legacy empty ``replan([])`` withdrawal.
    """

    if api not in ("replan", "replace"):
        raise ValueError("api must be 'replan' or 'replace'")
    if getattr(snapshot, "finalized_pairing", None) is None:
        return PairingSubmission(status="waiting_unsettled", api=api,
                                 reason="finalized_pairing_none")
    if (getattr(snapshot, "session_id", None) != getattr(ledger, "session_id", None)
            or getattr(snapshot, "set_id", None) != getattr(ledger, "set_id", None)):
        return PairingSubmission(status="blocked_precondition", api=api,
                                 reason="pairing_scope_mismatch")
    try:
        envelope = ordered_pairing_snapshot_envelope(snapshot)
    except PairingOrderPreconditionError as exc:
        return PairingSubmission(status="blocked_precondition", api=api, reason=str(exc))
    if envelope is None:  # defensive; finalized check above already returned
        return PairingSubmission(status="waiting_unsettled", api=api,
                                 reason="finalized_pairing_none")
    if api == "replan":
        result = ledger.replan_pairing_receipts(envelope)
    else:
        result = ledger.ingest_pairing_receipts(envelope, replace_existing=True)
    return PairingSubmission(status="submitted", api=api, order=envelope["pairing_order"],
                             ledger_result=result)


__all__ = [
    "ORDER_SCHEMA_VERSION",
    "ORDERED_SNAPSHOT_SCHEMA_VERSION",
    "PairingOrderPreconditionError",
    "PairingSubmission",
    "build_pairing_order",
    "ordered_pairing_snapshot_envelope",
    "submit_pairing_snapshot",
]
