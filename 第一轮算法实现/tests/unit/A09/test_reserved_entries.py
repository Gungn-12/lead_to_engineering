"""Reserved 5th/6th batch entry shapes: A13 visual candidates and A15 receipts."""

from __future__ import annotations

from smartmuscle.core import validate_record
from smartmuscle.repetitions import (
    RepetitionLedger,
    ingest_pairing_receipts,
    ingest_visual_candidates,
    configure,
)
from a09_helpers import candidate, visual_evidence


def _a13_contract_candidate(cid: str, start: float, end: float, *, side: str = "right") -> dict:
    return {
        "schema_version": "1.0.0",
        "record_type": "candidate",
        "id": cid,
        "revision": 1,
        "source_ids": ["camera-1"],
        "event_time_ms": float(start),
        "available_at_ms": float(end + 100),
        "revision_time_ms": float(end + 110),
        "kind": "visual_repetition",
        "side": side,
        "source_path": "a13:visual_candidates:camera-1",
        "start_ms": float(start),
        "end_ms": float(end),
        "score": 0.9,
        "status": "tentative",
        "countable": False,
        "evidence_ids": ["ev-visual-1"],
    }


def test_ingest_visual_candidates_accepts_contract_candidate_record_and_dedupes():
    record = _a13_contract_candidate("a13-cam1-1", 1000, 3000)
    assert validate_record(record).valid
    ledger = RepetitionLedger(session_id="sess-vis", set_id="set-vis")
    ledger.ingest_candidates(evidence=[visual_evidence("ev-visual-1", interval=(1000, 3000))])
    result = ledger.ingest_visual_candidates(
        [record],
        evidence=[visual_evidence("ev-visual-1", interval=(1000, 3000))],
    )
    assert result.counts.completed_roundtrip == 1
    (event,) = ledger.active_reps().events
    assert event.id == "rep-a13-cam1-1"
    assert "ev-visual-1" in event.evidence_ids


def test_two_vision_cameras_and_main_still_one_event_through_reserved_entry():
    ledger = RepetitionLedger(session_id="sess-vis", set_id="set-vis")
    main = candidate("ring-1", 0, 2000, source="arm-ring")
    ledger.ingest_candidates(main=[main])
    result = ledger.ingest_visual_candidates(
        [
            candidate("cam1-1", 0, 2010, origin="vision", source="camera-1"),
            candidate("cam2-1", 5, 1995, origin="vision", source="camera-2"),
        ]
    )
    assert result.counts.completed_roundtrip == 1
    assert result.counts.event_units == 1
    assert set(result.events[0].candidate_ids) == {"ring-1", "cam1-1", "cam2-1"}


def test_module_level_reserved_entries_are_callable():
    configure(session_id="sess-reserved", set_id="set-reserved")
    result = ingest_visual_candidates(
        [candidate("cam-1", 0, 1000, origin="vision", source="camera-1")]
    )
    assert result.counts.completed_roundtrip == 1
    # empty receipt list is a no-op on the same default ledger
    again = ingest_pairing_receipts([])
    assert again.changed is False
    assert again.counts.completed_roundtrip == 1
