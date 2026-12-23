"""Deterministic synthetic A15 fixtures (no measured data claimed)."""

from __future__ import annotations

from typing import Any, Iterable

from smartmuscle.coordination import pair_bilateral
from smartmuscle.repetitions import RepetitionLedger

SESSION_ID = "sess-a15-synth"
SET_ID = "set-a15-synth"
CLOCK_GROUP = "clock-group-a15-synth"


def side_event(
    side: str,
    index: int,
    start_ms: float,
    *,
    length_ms: float = 1200.0,
    prefix: str | None = None,
    revision: int = 1,
    body_site: str = "upper_arm",
    calibration_id: str | None = None,
    calibration_version: str | None = None,
    reference_id: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    prefix = prefix if prefix is not None else side[0].upper()
    event: dict[str, Any] = {
        "id": f"{prefix}{index}",
        "revision": revision,
        "side": side,
        "body_site": body_site,
        "start_ms": float(start_ms),
        "end_ms": float(start_ms + length_ms),
        "countable": True,
        "status": "confirmed",
        "session_id": SESSION_ID,
        "set_id": SET_ID,
        "clock_group_id": CLOCK_GROUP,
        "calibration_id": calibration_id or f"cal-{side}-upper-arm",
        "calibration_version": calibration_version or "cal-synth-v1",
        "reference_id": reference_id or f"ref-{side}-upper-arm",
        "source_ids": [f"stream-{side}-arm"],
    }
    event.update(overrides)
    return event


def ten_right_missing_left_fifth() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Right 10; left lacks #5; 2000 ms spacing versus the 600 ms default."""

    right = [side_event("right", i, 10_000.0 + i * 2_000.0) for i in range(1, 11)]
    left = [
        side_event("left", i, 10_020.0 + i * 2_000.0) for i in range(1, 11) if i != 5
    ]
    return left, right


def tied_pair() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """One right event lies symmetrically between two equally costly left events."""

    left = [
        side_event("left", 1, 1_600.0, length_ms=2_000.0),
        side_event("left", 2, 2_400.0, length_ms=2_000.0),
    ]
    right = [side_event("right", 9, 2_000.0, length_ms=2_000.0)]
    return left, right


def synergy_node(
    site: str,
    *,
    side: str = "left",
    intervals: Iterable[Iterable[float]] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "id": f"node-{side}-{site}",
        "revision": 1,
        "side": side,
        "body_site": site,
        "calibration_id": f"cal-{side}-{site}",
        "calibration_version": "cal-synth-v1",
        "reference_id": f"ref-{side}-{site}",
        "activity_intervals_ms": [list(item) for item in (intervals or [])],
    }
    event.update(overrides)
    return event


def delay_pair(
    *,
    left_onset: float = 1_120.0,
    left_top_entry: float = 1_650.0,
    left_top_exit: float = 1_750.0,
    left_end: float = 2_700.0,
    right_onset: float = 1_000.0,
    right_top_entry: float = 1_500.0,
    right_top_exit: float = 1_600.0,
    right_end: float = 2_500.0,
    left_rom: float | None = None,
    right_rom: float | None = None,
    rom_unit: str = "deg",
) -> dict[str, Any]:
    left: dict[str, Any] = {
        "id": "rep-L9",
        "side": "left",
        "start_ms": left_onset,
        "onset_ms": left_onset,
        "top_entry_ms": left_top_entry,
        "top_exit_ms": left_top_exit,
        "end_ms": left_end,
    }
    right: dict[str, Any] = {
        "id": "rep-R9",
        "side": "right",
        "start_ms": right_onset,
        "onset_ms": right_onset,
        "top_entry_ms": right_top_entry,
        "top_exit_ms": right_top_exit,
        "end_ms": right_end,
    }
    if left_rom is not None:
        left["rom"] = {"value": left_rom, "unit": rom_unit}
    if right_rom is not None:
        right["rom"] = {"value": right_rom, "unit": rom_unit}
    return {
        "group_event_id": "bg-a15-delay-example",
        "pairing_version": "A15-B6-R1:synthetic-delay-example",
        "left": left,
        "right": right,
    }


def swapped_delay_pair(pair: dict[str, Any]) -> dict[str, Any]:
    left = dict(pair["right"])
    right = dict(pair["left"])
    left["side"], right["side"] = "left", "right"
    left["id"], right["id"] = "rep-L9", "rep-R9"
    return {
        "group_event_id": pair.get("group_event_id"),
        "pairing_version": pair.get("pairing_version"),
        "left": left,
        "right": right,
    }


def a09_ledger_and_enriched_leaves(
    left_starts: Iterable[float],
    right_starts: Iterable[float],
    *,
    left_labels: Iterable[str] | None = None,
    right_labels: Iterable[str] | None = None,
) -> tuple[RepetitionLedger, list[dict[str, Any]]]:
    """Create real A09 leaves and attach the A15-required node metadata read-only.

    A09 ``RepetitionEvent.to_dict`` does not itself carry calibration/reference
    metadata, so the test wraps a copy.  No A09 source file or object is
    mutated.  Event ids and revisions below are the real A09 leaf ids.
    """

    ledger = RepetitionLedger(session_id=SESSION_ID, set_id=SET_ID)
    candidates: list[dict[str, Any]] = []
    for side, starts, labels in (
        ("left", left_starts, left_labels),
        ("right", right_starts, right_labels),
    ):
        labels_list = list(labels) if labels is not None else None
        for ordinal, start in enumerate(starts, start=1):
            label = (
                labels_list[ordinal - 1]
                if labels_list is not None
                else f"{side[0].upper()}{ordinal}"
            )
            candidates.append(
                {
                    "id": label,
                    "side": side,
                    "kind": "activity",
                    "start_ms": float(start),
                    "end_ms": float(start + 1_200.0),
                    "event_time_ms": float(start + 1_200.0),
                    "available_at_ms": float(start + 1_300.0),
                    "source_path": "arm-ring",
                    "source_ids": [f"stream-{side}-arm"],
                    "score": 1.0,
                }
            )
    ledger.ingest_candidates(main=candidates)
    enriched: list[dict[str, Any]] = []
    for event in ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm",
            clock_group_id=CLOCK_GROUP,
            calibration_id=f"cal-{event.side}-upper-arm",
            calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        enriched.append(payload)
    return ledger, enriched


def split_for_pairing(
    enriched: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return (
        [item for item in enriched if item["side"] == "left"],
        [item for item in enriched if item["side"] == "right"],
    )


def paired_result_for_a09(ledger: RepetitionLedger) -> tuple[Any, dict[str, Any]]:
    """Return ``(PairingResult, A09 LedgerResult)`` using real leaf IDs."""

    enriched = []
    for event in ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm",
            clock_group_id=CLOCK_GROUP,
            calibration_id=f"cal-{event.side}-upper-arm",
            calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        enriched.append(payload)
    left, right = split_for_pairing(enriched)
    pairing = pair_bilateral(left, right)
    a09_result = ledger.ingest_pairing_receipts(pairing.receipts)
    return pairing, a09_result
