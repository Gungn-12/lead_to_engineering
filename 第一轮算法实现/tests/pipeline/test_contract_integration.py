"""A00/B1-R2: integration of A00 dispatch with A01 contract 1.0.0."""

from __future__ import annotations

import json
import tomllib
from importlib.metadata import version

import pytest

import smartmuscle
from smartmuscle.core import (
    CONTRACT_VERSION,
    RECORD_TYPES,
    RUNTIME_ENVELOPE_VERSION,
    TIME_SCALES,
    to_envelope_json,
    validate_runtime_envelope,
)
from smartmuscle.pipeline import (
    PROJECT_ROOT,
    InvalidEnvelopeError,
    TimeScale,
    build_pipeline,
)
from tests.pipeline.fakes import RecordingModule, make_spec, message


def _valid_envelopes() -> list[dict]:
    path = PROJECT_ROOT / "tests" / "fixtures" / "contracts" / "valid_envelopes.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _notice(notice_id, *, revision, replaces, creates):
    return {
        "notice_id": notice_id,
        "session_id": "sess-t4",
        "set_id": "set-1",
        "revision": revision,
        "replaces": replaces,
        "creates": creates,
    }


def test_contract_version_dependency_and_a00_enums_match() -> None:
    assert CONTRACT_VERSION == RUNTIME_ENVELOPE_VERSION == "1.0.0"
    assert smartmuscle.__contract_version__ == CONTRACT_VERSION
    assert tuple(scale.value for scale in TimeScale) == TIME_SCALES
    assert len(RECORD_TYPES) == 30

    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    dependencies = pyproject["project"]["dependencies"]
    assert "jsonschema>=4.18" in dependencies
    installed = version("jsonschema")
    assert int(installed.split(".")[0]) >= 4


def test_a01_valid_envelopes_are_accepted_by_a00_entry_points() -> None:
    envelopes = _valid_envelopes()
    t1_envelope, t4_envelope = envelopes
    assert t1_envelope["time_scale"] == "T1"
    assert t4_envelope["time_scale"] == "T4"

    t1_module = RecordingModule(
        make_spec("fake.contract_t1", ["contract.review"], time_scales=[TimeScale.T1])
    )
    t1_pipeline = build_pipeline({}, [t1_module.binding()])
    t1_result = t1_pipeline.process_stream(t1_envelope)
    assert t1_result.status == "processed"
    assert t1_result.invoked_modules == ("fake.contract_t1",)
    t1_call = t1_module.calls[0]
    assert t1_call["message"] == {
        key: value
        for key, value in t1_envelope.items()
        if key != "reference_snapshot"
    }
    assert validate_runtime_envelope(
        t1_call["message"], expected_time_scale="T1"
    ).valid
    assert t1_call["context"].set_revision == 0
    assert t1_call["context"].reference_snapshot is None

    # Round-tripping through A01's strict serializer remains acceptable at A00.
    restored = json.loads(to_envelope_json(t1_envelope))
    fresh_t1 = RecordingModule(
        make_spec(
            "fake.contract_t1_roundtrip",
            ["contract.review"],
            time_scales=[TimeScale.T1],
        )
    )
    roundtrip_result = build_pipeline({}, [fresh_t1.binding()]).process_stream(restored)
    assert roundtrip_result.status == "processed"

    t4_module = RecordingModule(
        make_spec(
            "fake.contract_t4",
            ["review.session.post_set"],
            time_scales=[TimeScale.T4],
        )
    )
    config = {
        "schema_version": "runtime.v1",
        "profile": "contract-integration",
        "tasks": [
            {
                "name": "post_set_review",
                "routes": [
                    {
                        "route_id": "a01-fixture-route",
                        "requires": ["review.session.post_set"],
                    }
                ],
            }
        ],
    }
    t4_pipeline = build_pipeline(config, [t4_module.binding()])
    t4_result = t4_pipeline.analyze_session(t4_envelope)
    assert t4_result.status == "processed"
    assert t4_result.invoked_modules == ("fake.contract_t4",)
    t4_message = t4_module.calls[0]["message"]
    assert validate_runtime_envelope(t4_message, expected_time_scale="T4").valid
    assert t4_message["set_revision"] == 0
    assert "revision" not in t4_message


def test_a00_synthesized_t4_envelopes_are_formal_and_use_set_revision() -> None:
    capture = RecordingModule(
        make_spec("fake.t4_capture", ["review.capture"], time_scales=[TimeScale.T4])
    )
    pipeline = build_pipeline({}, [capture.binding()])

    # Seed the active session with a valid formal T1 envelope (no T1 handler here).
    seed = message(session_id="sess-t4", set_id="set-1", dedupe_key="seed")
    assert pipeline.process_stream(seed).status == "no_handlers"

    analysis = pipeline.analyze_session({"session_id": "sess-t4"})
    assert analysis.status == "processed"
    assert pipeline.finalize_set("set-1").status == "processed"

    initial = pipeline.apply_revision(
        _notice(
            "ci-0",
            revision=0,
            replaces=[],
            creates=[
                {
                    "rep_id": "rep-1",
                    "start_ms": 1000.0,
                    "end_ms": 1500.0,
                }
            ],
        )
    )
    assert initial.status == "applied"
    rev0 = pipeline.recompute_repetition("rep-1", 0)
    assert rev0.status == "processed"

    split = pipeline.apply_revision(
        _notice(
            "ci-1",
            revision=1,
            replaces=["rep-1"],
            creates=[
                {"rep_id": "rep-a", "start_ms": 1000.0, "end_ms": 1200.0},
                {"rep_id": "rep-b", "start_ms": 1300.0, "end_ms": 1500.0},
            ],
        )
    )
    assert split.status == "applied"
    rev1 = pipeline.recompute_repetition("rep-1", 1)
    assert rev1.status == "processed"

    messages = [call["message"] for call in capture.calls]
    contexts = [call["context"] for call in capture.calls]
    assert [context.operation for context in contexts] == [
        "analyze_session",
        "finalize_set",
        "recompute_repetition",
        "recompute_repetition",
    ]
    for envelope in messages:
        assert envelope["envelope_version"] == "1.0.0"
        assert envelope["time_scale"] == "T4"
        assert "set_revision" in envelope
        assert "revision" not in envelope
        result = validate_runtime_envelope(envelope, expected_time_scale="T4")
        assert result.valid, [error.to_dict() for error in result.errors]

    assert [envelope["set_revision"] for envelope in messages] == [0, 0, 0, 1]
    assert [context.set_revision for context in contexts] == [0, 0, 0, 1]
    assert contexts[2].revision == 0  # compatibility alias only

    # The synthesized availability boundary must still satisfy the formal
    # event/available ordering; it is dispatch metadata, not measured evidence.
    recompute_message = messages[-1]
    assert recompute_message["event_time_ms"] == 1000.0
    assert recompute_message["available_at_ms"] >= recompute_message["event_time_ms"]
    assert recompute_message["set_revision"] == contexts[-1].set_revision == 1


@pytest.mark.parametrize(
    "mutator, code",
    [
        (lambda env: env.pop("envelope_version"), "SCHEMA_REQUIRED"),
        (lambda env: env.update(revision=1), "SCHEMA_ADDITIONALPROPERTIES"),
        (lambda env: env.update(available_at_ms=99.0), "AVAILABLE_BEFORE_EVENT"),
        (lambda env: env.update(set_revision=-1), "SCHEMA_MINIMUM"),
        (lambda env: env.update(time_scale="T4"), "ENVELOPE_TIME_SCALE_MISMATCH"),
        (lambda env: env.update(extra="nope"), "SCHEMA_ADDITIONALPROPERTIES"),
        (lambda env: env.update(payload=[]), "SCHEMA_TYPE"),
    ],
)
def test_invalid_formal_envelopes_are_rejected_before_handler(mutator, code) -> None:
    module = RecordingModule(
        make_spec("fake.invalid_guard", ["guard"], time_scales=[TimeScale.T1])
    )
    pipeline = build_pipeline({}, [module.binding()])
    envelope = message(dedupe_key=f"invalid-{code}")
    mutator(envelope)

    with pytest.raises(InvalidEnvelopeError) as error:
        pipeline.process_stream(envelope)

    assert code in error.value.codes
    assert str(error.value)
    assert module.count == 0
    assert pipeline.current_session_id is None
    assert pipeline.latest_available_at_ms is None
