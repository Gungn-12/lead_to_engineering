from __future__ import annotations

import copy

import pytest
from jsonschema import Draft202012Validator

from smartmuscle.core import (
    ContractViolation,
    build_runtime_envelope_schema,
    envelope_from_json,
    load_runtime_envelope_schema,
    to_envelope_json,
    validate_runtime_envelope,
)


def test_runtime_envelope_schema_is_committed_and_valid():
    committed = load_runtime_envelope_schema()
    assert committed == build_runtime_envelope_schema()
    Draft202012Validator.check_schema(committed)


def test_valid_t1_and_t4_envelopes_validate_and_roundtrip(valid_envelopes):
    for envelope in valid_envelopes:
        result = validate_runtime_envelope(
            envelope, expected_time_scale=envelope["time_scale"]
        )
        assert result.valid, [e.to_dict() for e in result.errors]
        assert result.record_type == "runtime_envelope"
        restored = envelope_from_json(
            to_envelope_json(envelope), expected_time_scale=envelope["time_scale"]
        )
        assert restored == envelope

    # set_revision is 0-based and independent of a stored record's 1-based revision.
    t1 = valid_envelopes[0]
    assert t1["set_revision"] == 0
    assert t1["event_time_ms"] == 1000.0 and t1["available_at_ms"] == 1260.0


def test_runtime_envelope_rejects_time_scale_revision_and_time_order_errors(valid_envelopes):
    envelope = copy.deepcopy(valid_envelopes[0])
    mismatch = validate_runtime_envelope(envelope, expected_time_scale="T4")
    assert not mismatch.valid
    assert "ENVELOPE_TIME_SCALE_MISMATCH" in {e.code for e in mismatch.errors}

    negative_revision = copy.deepcopy(envelope)
    negative_revision["set_revision"] = -1
    assert "SCHEMA_MINIMUM" in {
        e.code
        for e in validate_runtime_envelope(negative_revision).errors
    }

    backwards_time = copy.deepcopy(envelope)
    backwards_time["available_at_ms"] = 999.0
    result = validate_runtime_envelope(backwards_time)
    assert "AVAILABLE_BEFORE_EVENT" in {e.code for e in result.errors}

    unknown = copy.deepcopy(envelope)
    unknown["revision"] = 1
    result = validate_runtime_envelope(unknown)
    assert not result.valid
    assert "SCHEMA_ADDITIONALPROPERTIES" in {e.code for e in result.errors}

    missing_ts = copy.deepcopy(envelope)
    missing_ts.pop("time_scale")
    result = validate_runtime_envelope(missing_ts)
    assert not result.valid
    assert "SCHEMA_REQUIRED" in {e.code for e in result.errors}


def test_runtime_envelope_is_strict_json(valid_envelopes):
    envelope = copy.deepcopy(valid_envelopes[0])
    envelope["event_time_ms"] = float("nan")
    with pytest.raises(ContractViolation) as excinfo:
        to_envelope_json(envelope)
    assert "NON_FINITE_NUMBER" in {e.code for e in excinfo.value.violations}

    text = to_envelope_json(valid_envelopes[0])
    with pytest.raises(ContractViolation):
        envelope_from_json(text, expected_time_scale="T4")
    with pytest.raises(ContractViolation) as excinfo:
        envelope_from_json("{\"envelope_version\": \"1.0.0\", \"event_time_ms\": NaN}")
    assert "INVALID_JSON" in {e.code for e in excinfo.value.violations}

