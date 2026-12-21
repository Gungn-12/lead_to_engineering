"""A09 public entry names, minimal call, config and A01 record validation."""

from __future__ import annotations

import inspect
import json

import pytest

from smartmuscle.core import from_json, to_json, validate_record, validate_records
from smartmuscle.repetitions import (
    RepetitionConfig,
    RepetitionLedger,
    active_reps,
    config_from_mapping,
    configure,
    ingest_candidates,
    load_config,
)
from a09_helpers import (
    bilateral_receipt,
    direction_evidence,
    flex_evidence,
    flex_for_gap,
    main_candidate,
)


def test_frozen_entry_names_and_signatures_exist():
    import smartmuscle.repetitions as module

    assert list(inspect.signature(module.ingest_candidates).parameters) == [
        "main",
        "flex",
        "vision",
        "evidence",
    ]
    assert list(inspect.signature(module.resolve_pending).parameters) == ["watermark"]
    assert list(inspect.signature(module.active_reps).parameters) == []
    ledger = RepetitionLedger(session_id="s", set_id="t")
    assert list(inspect.signature(ledger.ingest_candidates).parameters) == [
        "main",
        "flex",
        "vision",
        "evidence",
    ]
    assert list(inspect.signature(ledger.resolve_pending).parameters) == ["watermark"]
    assert list(inspect.signature(ledger.active_reps).parameters) == []


def test_module_level_minimal_call_on_default_ledger():
    configure(session_id="sess-demo", set_id="set-demo")
    result = ingest_candidates(main=[main_candidate("c1", 0, 1000)])
    assert result.counts.completed_roundtrip == 1
    view = active_reps()
    assert len(view) == 1
    assert list(view)[0].id == "rep-c1"
    assert view.events[0].to_record()["record_type"] == "repetition"
    # a new configure is a fresh ledger (no carried count)
    configure(session_id="sess-demo", set_id="set-demo")
    assert active_reps().events == ()
    assert active_reps().counts.completed_roundtrip == 0


def test_default_config_json_matches_baked_defaults():
    loaded = load_config()
    assert loaded == RepetitionConfig()
    assert loaded.config_version == "A09-CFG-B4-R1"
    assert loaded.branch == "deployment"
    assert loaded.min_subsegment_ms == 500.0
    payload = json.loads(
        __import__("pathlib").Path("configs/A09/repetition_config.v1.json").read_text(encoding="utf-8")
    )
    assert payload["parameters"]["min_subsegment_ms"]["validation_status"].startswith("historical")
    assert payload["parameters"]["pending_window_ms"]["validation_status"] == "example_not_frozen"
    assert payload["parameters"]["evidence_interval_tolerance_ms"]["validation_status"] == "example_not_frozen"


def test_config_rejects_unknown_parameters_and_bad_branch():
    with pytest.raises(ValueError):
        RepetitionConfig(branch="whatever")
    with pytest.raises(ValueError):
        config_from_mapping({"unknown_key": 1})
    with pytest.raises(ValueError):
        RepetitionConfig(min_subsegment_ms=-1)


def test_ledger_records_pass_a01_schema_and_history_lineage_validation():
    ledger = RepetitionLedger(session_id="sess-demo", set_id="set-demo")
    ledger.ingest_candidates(
        main=[
            main_candidate("m", 0, 3000, side="left", source="left-arm"),
            main_candidate("R", 4000, 5000, side="right", source="right-arm"),
        ],
        flex=flex_for_gap(600, 800, side="left", source="flex-left"),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(True, interval=(600, 800)),
        ],
    )
    ledger.ingest_pairing_receipts(
        [bilateral_receipt(("rep-m-s1", "rep-R"), group_event_id="bg-test")]
    )
    records = [event.to_record() for event in ledger.history_events()]
    records += [group.to_record() for group in ledger.active_reps().bilateral_groups]
    for record in records:
        result = validate_record(record)
        assert result.valid, (record["id"], result.to_dict())
    collection = validate_records(records, require_references=False)
    assert collection.valid, collection.to_dict()
    # serialization round-trip of each A01 record
    for record in records[:2]:
        assert from_json(to_json(record)) == record


def test_bilateral_group_is_not_mixed_with_split_replacement_records():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(
        main=[
            main_candidate("L", 0, 1000, side="left", source="left-arm"),
            main_candidate("R", 0, 1000, side="right", source="right-arm"),
        ]
    )
    ledger.ingest_pairing_receipts([bilateral_receipt(("rep-L", "rep-R"))])
    view = ledger.active_reps()
    assert view.replacement_records == ()
    assert all(e.status == "confirmed" and e.countable for e in view.events)
    assert all(group.id not in {e.id for e in view.events} for group in view.bilateral_groups)
    assert all(not group.id.startswith("rep-") for group in view.bilateral_groups)


def test_old_revision_snapshots_are_immutable_history():
    ledger = RepetitionLedger(session_id="s", set_id="t")
    ledger.ingest_candidates(main=[main_candidate("m", 0, 3000)])
    before = ledger.active_reps().events[0]
    snapshot = before.to_dict()
    ledger.ingest_candidates(
        flex=flex_for_gap(600, 800),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(True, interval=(600, 800)),
        ],
    )
    assert before.to_dict() == snapshot
    history = ledger.history_events("rep-m")
    assert len(history) == 2
    assert history[0].status == "confirmed" and history[1].status == "superseded"
    assert history[0].revision == 1 and history[1].revision == 2
    assert history[1].revision_time_ms > history[0].revision_time_ms
    assert history[1].available_at_ms >= history[0].available_at_ms
