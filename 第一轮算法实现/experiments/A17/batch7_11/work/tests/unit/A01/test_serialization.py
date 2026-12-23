from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from smartmuscle.core import (
    CONTRACT_VERSION,
    ContractViolation,
    SessionStatus,
    from_json,
    to_json,
    validate_record,
)


def test_python_json_python_roundtrip_preserves_every_valid_record(valid_records):
    for record in valid_records:
        text = to_json(record)
        back = from_json(text)
        assert back == record, record["id"]
        assert back["record_type"] == record["record_type"]


def test_roundtrip_preserves_microseconds_enum_source_and_null(valid_records, valid_by_id):
    clock = valid_by_id["clock-emg-1"]
    metric = valid_by_id["metric-mdf-rep1"]
    # The timestamp is 2**53+1: a JS Number cannot represent it exactly.
    assert clock["device_time_origin_us"] == "9007199254740993"
    assert isinstance(clock["device_time_origin_us"], str)
    assert metric["value"] is None
    assert metric["status"] == "unavailable"
    assert metric["source_ids"] == ["stream-emg-1"]

    compact_clock = to_json(clock)
    compact_metric = to_json(metric)
    assert '"device_time_origin_us":"9007199254740993"' in compact_clock
    assert '"value":null' in compact_metric
    assert '"source_ids":["stream-emg-1"]' in compact_metric
    assert from_json(compact_clock) == clock
    assert from_json(compact_metric) == metric
    assert from_json(compact_metric)["value"] is None

    # A list is a collection, not one record; text entry must reject it.
    with pytest.raises(ContractViolation):
        from_json(json.dumps(valid_records))


def test_python_strenum_values_serialize_without_changing_wire_value(base_by_id):
    record = copy.deepcopy(base_by_id["sess-demo"])
    record["status"] = SessionStatus.COMPLETED
    text = to_json(record)
    decoded = from_json(text)
    assert decoded["status"] == "completed"
    assert decoded["status"] == SessionStatus.COMPLETED


def test_to_json_rejects_nonfinite_value_without_emitting_nan(base_by_id):
    record = copy.deepcopy(base_by_id["metric-zero-rep1"])
    record["value"] = float("nan")
    with pytest.raises(ContractViolation) as excinfo:
        to_json(record)
    assert "NON_FINITE_NUMBER" in {item.code for item in excinfo.value.violations}
    with pytest.raises(ValueError):
        to_json(record, validate=False)


def test_from_json_rejects_nan_token_and_infinite_literal():
    invalid = Path(__file__).resolve().parents[3] / "tests/fixtures/contracts/invalid/nonfinite_number.json"
    raw = invalid.read_text(encoding="utf-8")
    # Python's permissive loader accepts NaN; strict contract parsing must not.
    assert "NaN" in raw
    with pytest.raises(ContractViolation) as excinfo:
        from_json(raw)
    assert "NON_FINITE_NUMBER" in {item.code for item in excinfo.value.violations}

    overflowing = raw.replace("NaN", "1e400")
    with pytest.raises(ContractViolation) as excinfo:
        from_json(overflowing)
    assert "NON_FINITE_NUMBER" in {item.code for item in excinfo.value.violations}


def test_to_and_from_json_reject_schema_invalid_record(base_by_id):
    record = copy.deepcopy(base_by_id["phase-conc-rep1"])
    record["end_ms"] = 1.0
    with pytest.raises(ContractViolation) as excinfo:
        to_json(record)
    assert "INVALID_INTERVAL" in {item.code for item in excinfo.value.violations}
    with pytest.raises(ContractViolation):
        from_json(json.dumps(record, ensure_ascii=False))


def test_invalid_json_text_is_rejected_as_contract_violation():
    with pytest.raises(ContractViolation) as excinfo:
        from_json("{not json")
    assert excinfo.value.violations[0].code == "INVALID_JSON"
    with pytest.raises(ContractViolation) as excinfo:
        from_json("[]")
    assert excinfo.value.violations[0].code == "RECORD_NOT_OBJECT"


def test_from_json_deep_equal_to_original_for_every_valid_record(valid_records):
    # This is the acceptance-1 single-corpus round trip: Python dict -> str ->
    # Python dict for all 58 records, including all enum fields and nulls.
    for record in valid_records:
        assert from_json(to_json(record, sort_keys=True), expected_type=record["record_type"]) == record


def test_javascript_reads_device_microseconds_as_bigint_string(valid_records):
    node = shutil.which("node")
    if node is None:
        pytest.skip("local Node.js is not installed; JS-safe assertion is covered by string type/schema tests")
    path = Path(__file__).resolve().parents[3] / "tests/fixtures/contracts/valid/00_base_bundle.json"
    script = """
const fs = require('fs');
const recs = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
let us = [];
function walk(x, p) {
  if (Array.isArray(x)) x.forEach((v,i)=>walk(v,p+'['+i+']'));
  else if (x && typeof x === 'object') {
    for (const [k,v] of Object.entries(x)) {
      if (k.endsWith('_us')) us.push([p+'.'+k, v]);
      walk(v, p+'.'+k);
    }
  }
}
for (const r of recs) walk(r, r.id);
const bad = us.filter(([,v]) => typeof v !== 'string');
const c = recs.find(r => r.id === 'clock-emg-1');
const big = BigInt(c.device_time_origin_us) === 9007199254740993n;
const lost = String(Number(c.device_time_origin_us)) === '9007199254740992'
  && BigInt(c.device_time_origin_us) !== 9007199254740992n;
process.stdout.write(JSON.stringify({count: us.length, bad: bad.length, big, lost}));
"""
    completed = subprocess.run(
        [node, "-e", script, str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    result = json.loads(completed.stdout)
    assert result["count"] >= 7
    assert result["bad"] == 0
    assert result["big"] is True
    assert result["lost"] is True


def test_contract_version_is_exact_wire_value(valid_records):
    assert CONTRACT_VERSION == "1.0.0"
    assert {record["schema_version"] for record in valid_records} == {CONTRACT_VERSION}
    bad = copy.deepcopy(valid_records[0])
    bad["schema_version"] = "1.1.0"
    result = validate_record(bad)
    assert not result.valid
    assert any(error.code == "SCHEMA_CONST" for error in result.errors)
