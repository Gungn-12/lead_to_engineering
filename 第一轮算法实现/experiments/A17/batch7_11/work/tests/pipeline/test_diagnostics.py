"""A00-01: empty config, required dependencies and optional-capability degradation."""

from __future__ import annotations

import json

import pytest

from smartmuscle.pipeline import (
    EvidenceKind,
    ModuleRegistrationError,
    RegistryCycleError,
    ResetScope,
    TaskUnavailableError,
    TimeScale,
    build_pipeline,
)
from tests.pipeline.fakes import RecordingModule, make_spec, message


def _config(*tasks):
    return {
        "schema_version": "runtime.v1",
        "profile": "unit-test",
        "tasks": list(tasks),
    }


def _task(name, *routes):
    return {"name": name, "routes": list(routes)}


def _route(route_id, requires, optional=()):
    return {"route_id": route_id, "requires": list(requires), "optional": list(optional)}


def test_missing_optional_does_not_block_independent_tasks() -> None:
    modules = [
        RecordingModule(
            make_spec("fake.activity", ["candidate.activity"], time_scales=[TimeScale.T1])
        ).binding()
    ]
    config = _config(
        _task(
            "count",
            _route("act", ["candidate.activity"], optional=["candidate.flex"]),
        ),
        _task("posture", _route("imu", ["orientation.imu"])),
    )

    report = build_pipeline(config, modules).diagnostics()

    assert report.state == "blocked"
    assert report.ok is False
    assert report.available_tasks == ("count",)
    assert report.blocked_tasks == ("posture",)
    count = report.task("count")
    assert count.available is True
    assert count.routes[0].missing_required == ()
    assert count.routes[0].missing_optional == ("candidate.flex",)
    posture = report.task("posture")
    assert posture.available is False
    assert posture.missing_required == ("orientation.imu",)
    # Diagnostics are JSON-serialisable evidence.
    json.dumps(report.as_dict(), ensure_ascii=False)


def test_all_tasks_available_but_missing_optional_is_still_reported_as_warning() -> None:
    modules = [
        RecordingModule(
            make_spec("fake.activity", ["candidate.activity"], time_scales=[TimeScale.T1])
        ).binding(),
        RecordingModule(
            make_spec("fake.imu", ["orientation.imu"], time_scales=[TimeScale.T2])
        ).binding(),
    ]
    config = _config(
        _task(
            "count",
            _route("act", ["candidate.activity"], optional=["candidate.flex"]),
        ),
        _task("posture", _route("imu", ["orientation.imu"])),
    )

    report = build_pipeline(config, modules).diagnostics()

    assert report.ok is True
    assert report.state == "ready"
    assert report.available_tasks == ("count", "posture")
    assert report.task("count").routes[0].missing_optional == ("candidate.flex",)
    assert report.task("count").routes[0].missing_required == ()


def test_missing_required_is_explicit_and_does_not_block_an_independent_task() -> None:
    modules = [
        RecordingModule(
            make_spec(
                "fake.activity_only",
                ["candidate.activity"],
                time_scales=[TimeScale.T1],
            )
        ).binding(),
        RecordingModule(
            make_spec("fake.activity_flex", ["candidate.activity", "candidate.flex"])
        ).binding(),
        RecordingModule(
            make_spec("fake.posture", ["orientation.imu"], time_scales=[TimeScale.T2])
        ).binding(),
    ]
    config = _config(
        _task(
            "count_strict",
            _route("need-both", ["candidate.activity", "candidate.flex"]),
        ),
        _task("posture", _route("imu", ["orientation.imu"])),
    )
    # Remove the only provider of candidate.flex, leaving required component missing.
    without_flex = [modules[0], modules[2]]

    report = build_pipeline(config, without_flex).diagnostics()

    assert report.available_tasks == ("posture",)
    assert report.blocked_tasks == ("count_strict",)
    assert report.task("count_strict").missing_required == ("candidate.flex",)

    pipeline = build_pipeline(config, without_flex)
    with pytest.raises(TaskUnavailableError) as error:
        pipeline.process_stream(
            message(task="count_strict", dedupe_key="blocked-task")
        )
    assert error.value.task == "count_strict"
    assert error.value.missing_required == ("candidate.flex",)


def test_alternative_route_is_available_when_first_route_is_missing_a_component() -> None:
    modules = [
        RecordingModule(
            make_spec("fake.alt", ["count.primary"], time_scales=[TimeScale.T1])
        ).binding()
    ]
    config = _config(
        _task(
            "count",
            _route("needs-flex", ["count.primary", "candidate.flex"]),
            _route("primary-only", ["count.primary"]),
        )
    )
    diagnosis = build_pipeline(config, modules).diagnostics().task("count")
    assert diagnosis.available is True
    assert diagnosis.available_routes == ("primary-only",)
    assert diagnosis.routes[0].missing_required == ("candidate.flex",)


def test_missing_module_dependency_is_reported_without_blocking_other_modules() -> None:
    dependent = RecordingModule(
        make_spec(
            "fake.quality",
            ["emg.quality"],
            requires=["raw.emg"],
            time_scales=[TimeScale.T1],
        )
    )
    independent = RecordingModule(
        make_spec("fake.posture", ["orientation.imu"], time_scales=[TimeScale.T1])
    )
    config = _config(
        _task("quality", _route("raw", ["emg.quality"])),
        _task("posture", _route("imu", ["orientation.imu"])),
    )

    report = build_pipeline(config, [dependent.binding(), independent.binding()]).diagnostics()

    assert report.available_tasks == ("posture",)
    assert report.blocked_tasks == ("quality",)
    issue = next(issue for issue in report.module_issues if issue.module == "fake.quality")
    assert issue.missing_required == ("raw.emg",)
    assert "fake.quality" not in report.usable_modules
    assert "fake.posture" in report.usable_modules


def test_required_dependency_cycle_is_rejected_at_build_time() -> None:
    first = RecordingModule(
        make_spec("fake.cycle_a", ["cap.a"], requires=["cap.b"])
    )
    second = RecordingModule(
        make_spec("fake.cycle_b", ["cap.b"], requires=["cap.a"])
    )
    with pytest.raises(RegistryCycleError) as error:
        build_pipeline(_config(), [first.binding(), second.binding()])
    assert {"fake.cycle_a", "fake.cycle_b"}.issubset(set(error.value.modules))
    assert "dependency cycle" in str(error.value)


def test_registration_rejects_duplicates_bad_metadata_and_unverifiable_sources() -> None:
    module = RecordingModule(make_spec("fake.dupe", ["cap.x"]))
    with pytest.raises(ModuleRegistrationError, match="duplicate module name"):
        build_pipeline(_config(), [module.binding(), module.binding()])

    bad_timeout = RecordingModule(
        make_spec("fake.bad_timeout", ["cap.x"], timeout_ms=0)
    )
    with pytest.raises(ModuleRegistrationError, match="timeout_ms"):
        build_pipeline(_config(), [bad_timeout.binding()])

    stateful_without_reset = RecordingModule(
        make_spec(
            "fake.bad_reset",
            ["cap.x"],
            reset_scopes=[ResetScope.STREAM],
        )
    )
    binding = stateful_without_reset.binding()
    from dataclasses import replace

    with pytest.raises(ModuleRegistrationError, match="reset callable"):
        build_pipeline(_config(), [replace(binding, reset=None)])

    missing_file = RecordingModule(
        make_spec("fake.missing_file", ["cap.x"], source_path="tests/pipeline/nope.py")
    )
    with pytest.raises(ModuleRegistrationError, match="does not exist"):
        build_pipeline(_config(), [missing_file.binding()])

    mislabelled = RecordingModule(
        make_spec(
            "fake.mislabelled",
            ["cap.x"],
            source_path="tests/pipeline/fakes.py",
            evidence=EvidenceKind.REAL,
        )
    )
    with pytest.raises(ModuleRegistrationError, match="substitute"):
        build_pipeline(_config(), [mislabelled.binding()])

