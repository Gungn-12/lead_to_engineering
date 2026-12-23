from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from smartmuscle.core import (
    RECORD_TYPES,
    SUPPORTED_SCHEMA_VERSIONS,
    build_contract_schema,
    load_contract_schema,
    schema_for,
    validate_record,
    validate_records,
)
from smartmuscle.core.schema import record_definition_name


def test_committed_schema_matches_builder_and_is_valid_json_schema():
    committed = load_contract_schema()
    built = build_contract_schema()
    assert committed == built, "contracts/v1/schema/contract.schema.json is stale; regenerate it"
    Draft202012Validator.check_schema(committed)
    assert SUPPORTED_SCHEMA_VERSIONS == ("1.0.0",)
    metric_schema = schema_for("metric")
    assert metric_schema["title"] == "metric"
    assert "$defs" in metric_schema
    with pytest.raises(KeyError):
        schema_for("not_a_record")


def test_every_record_type_has_one_definition_and_root_validator_accepts_all(valid_records):
    schema = load_contract_schema()
    record_defs = {k for k in schema["$defs"] if k.endswith("Record")}
    assert record_defs == {record_definition_name(rt) for rt in RECORD_TYPES}
    assert len(record_defs) == 30
    validator = Draft202012Validator(schema)
    for record in valid_records:
        errors = list(validator.iter_errors(record))
        assert errors == [], (record["id"], [e.message for e in errors[:2]])


def test_all_valid_bundle_is_exactly_the_six_bundles(valid_bundle_paths, valid_records):
    raw = json.loads(
        (Path(__file__).resolve().parents[3] / "tests/fixtures/contracts/valid/all_valid.json").read_text(
            encoding="utf-8"
        )
    )
    assert raw == valid_records
    assert len(valid_bundle_paths) == 6


def test_all_valid_records_pass_single_and_collection_validation(valid_records):
    before = copy.deepcopy(valid_records)
    for record in valid_records:
        result = validate_record(record)
        assert result.valid, (record["id"], [e.to_dict() for e in result.errors[:4]])
    result = validate_records(valid_records, require_sources=True, require_references=True)
    assert result.valid, [e.to_dict() for e in result.errors[:10]]
    assert result.checked_records == len(valid_records)
    assert valid_records == before, "validation must not mutate records"


def test_valid_fixture_corpus_covers_all_30_record_types(valid_records):
    counts = Counter(record["record_type"] for record in valid_records)
    assert set(counts) == set(RECORD_TYPES)
    assert counts["metric"] >= 4
    assert counts["evidence"] >= 4
    assert counts["repetition"] >= 7
    assert counts["bilateral_group"] == 1
    assert counts["model_manifest"] == 1
    assert len(valid_records) == 58


def test_all_invalid_examples_are_rejected_with_the_declared_code(
    invalid_index, base_records
):
    assert validate_records(base_records).valid
    seen_codes = set()
    for case in invalid_index["cases"]:
        path = Path(__file__).resolve().parents[3] / "tests/fixtures/contracts/invalid" / case["file"]
        data = json.loads(path.read_text(encoding="utf-8"))
        if case["mode"] == "single":
            result = validate_record(data)
        elif case["mode"] == "append_base":
            fragment = data if isinstance(data, list) else [data]
            result = validate_records(base_records + fragment)
        else:  # pragma: no cover - index error guard
            raise AssertionError(case["mode"])
        codes = {error.code for error in result.errors}
        assert not result.valid, case["file"]
        assert case["expected_code"] in codes, (case["file"], sorted(codes))
        assert all(error.path.startswith("$") for error in result.errors)
        seen_codes.add(case["expected_code"])
    required = {
        "INVALID_INTERVAL",
        "SCHEMA_MAXIMUM",
        "NON_FINITE_NUMBER",
        "SCHEMA_ENUM",
        "MISSING_REASON",
        "LINEAGE_CYCLE",
        "CROSS_CLOCK_STITCH",
    }
    assert required <= seen_codes
    assert len(invalid_index["cases"]) == 11


def test_expected_record_type_assertion_is_checked(base_by_id):
    result = validate_record(base_by_id["rep-1"], record_type="candidate")
    assert not result.valid
    assert "RECORD_TYPE_MISMATCH" in {error.code for error in result.errors}


def test_unknown_record_type_is_rejected():
    result = validate_record({"schema_version": "1.0.0", "record_type": "bogus", "id": "x", "revision": 1})
    assert not result.valid
    assert "UNKNOWN_RECORD_TYPE" in {error.code for error in result.errors}
