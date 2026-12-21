"""A00-01 bootstrap/import checks for the first-batch skeleton."""

from __future__ import annotations

import inspect

import pytest

import smartmuscle
from smartmuscle.pipeline import (
    ConfigError,
    Pipeline,
    build_pipeline,
    load_runtime_config,
)
from tests.pipeline.fakes import message


def test_package_import_and_public_entry_surface() -> None:
    assert smartmuscle.__version__ == "0.2.0.dev0"
    assert smartmuscle.build_pipeline is build_pipeline
    for name in (
        "process_stream",
        "analyze_session",
        "finalize_set",
        "recompute_repetition",
    ):
        assert callable(getattr(Pipeline, name))
        assert list(inspect.signature(getattr(Pipeline, name)).parameters)[1:] != []


def test_empty_config_builds_and_reports_empty_state() -> None:
    pipeline = build_pipeline()
    report = pipeline.diagnostics()

    assert report.state == "empty"
    assert report.ok is True
    assert report.available_tasks == ()
    assert report.blocked_tasks == ()
    assert report.registered_modules == ()
    assert report.usable_modules == ()
    assert report.tasks == ()
    payload = report.as_dict()
    assert payload["schema_version"] == "a00.diagnostics.v1"
    assert payload["state"] == "empty"
    assert payload["module_issues"] == []


def test_empty_mapping_config_is_valid() -> None:
    report = build_pipeline({}, []).diagnostics()
    assert report.state == "empty"
    assert report.ok is True


def test_default_bootstrap_file_matches_empty_profile() -> None:
    config = load_runtime_config()
    assert config.schema_version == "runtime.v1"
    assert config.profile == "bootstrap"
    assert config.tasks == ()
    assert config.as_dict() == {
        "schema_version": "runtime.v1",
        "profile": "bootstrap",
        "tasks": [],
    }


def test_malformed_config_is_rejected_with_typed_error() -> None:
    with pytest.raises(ConfigError, match="unknown runtime config field"):
        build_pipeline({"profile": "x", "unexpected": 1})
    with pytest.raises(ConfigError, match="unsupported runtime schema_version"):
        build_pipeline({"schema_version": "runtime.v999"})
    with pytest.raises(ConfigError):
        build_pipeline({"tasks": "not-a-list"})
    with pytest.raises(ConfigError):
        load_runtime_config("configs/runtime/does-not-exist.json")


def test_empty_registry_still_accepts_a_well_formed_stream_packet() -> None:
    pipeline = build_pipeline()
    packet = message(dedupe_key="empty-registry-1")
    result = pipeline.process_stream(packet)

    assert result.operation == "process_stream"
    assert result.status == "no_handlers"
    assert result.invoked_modules == ()
    assert result.outputs == ()
    assert pipeline.latest_available_at_ms == 180.0

    duplicate = pipeline.process_stream(packet)
    assert duplicate.status == "duplicate"
    assert duplicate.invoked_modules == ()


@pytest.mark.parametrize(
    "mutate, pattern",
    [
        (lambda p: p.pop("kind"), "kind"),
        (lambda p: p.pop("session_id"), "session_id"),
        (lambda p: p.pop("dedupe_key"), "dedupe_key"),
        (lambda p: p.update(event_time_ms=float("nan")), "event_time_ms"),
        (lambda p: p.update(source_ids="emg-1"), "source_ids"),
        (lambda p: p.update(set_revision=-1), "set_revision"),
    ],
)
def test_invalid_stream_packets_fail_before_dispatch(mutate, pattern) -> None:
    from smartmuscle.pipeline import InvalidEnvelopeError

    packet = message(dedupe_key=f"invalid-{pattern}")
    mutate(packet)
    with pytest.raises(InvalidEnvelopeError, match=pattern):
        build_pipeline().process_stream(packet)
