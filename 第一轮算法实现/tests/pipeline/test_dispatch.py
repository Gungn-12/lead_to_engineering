"""A00-04 (scale boundary/substitute order) and stateful-entry lifecycle tests."""

from __future__ import annotations

import copy
from dataclasses import replace

import pytest

from smartmuscle.pipeline import (
    InvalidEnvelopeError,
    ModuleExecutionError,
    PipelineStateError,
    ResetScope,
    TimeScale,
    TimeScaleViolationError,
    build_pipeline,
)
from tests.pipeline.fakes import RecordingModule, make_spec, message


def _task_config(*tasks):
    return {"schema_version": "runtime.v1", "profile": "dispatch-test", "tasks": list(tasks)}


def _one_task(name, *routes):
    return {"name": name, "routes": list(routes)}


def _route(route_id, requires, optional=()):
    return {"route_id": route_id, "requires": list(requires), "optional": list(optional)}


def test_process_stream_is_t1_only_and_review_entries_are_t4_only() -> None:
    trace: list[str] = []
    t1 = RecordingModule(
        make_spec("fake.t1", ["cap.t1"], time_scales=[TimeScale.T1]), trace=trace
    )
    t4 = RecordingModule(
        make_spec("fake.t4", ["cap.t4"], time_scales=[TimeScale.T4]), trace=trace
    )
    pipeline = build_pipeline(_task_config(), [t1.binding(), t4.binding()])

    first = pipeline.process_stream(message(dedupe_key="t1-only"))
    assert first.status == "processed"
    assert first.invoked_modules == ("fake.t1",)
    assert t4.count == 0

    analysis = pipeline.analyze_session({"session_id": "sess-1"})
    assert analysis.status == "processed"
    assert analysis.invoked_modules == ("fake.t4",)
    assert t1.count == 1
    assert t4.count == 1

    finalization = pipeline.finalize_set("set-1")
    assert finalization.status == "processed"
    assert finalization.invoked_modules == ("fake.t4",)
    assert t1.count == 1
    assert t4.count == 2
    assert trace == ["fake.t1", "fake.t4", "fake.t4"]


def test_task_route_selects_only_the_needed_provider() -> None:
    relevant = RecordingModule(make_spec("fake.activity", ["cap.activity"]))
    unrelated = RecordingModule(make_spec("fake.unrelated", ["cap.other"]))
    config = _task_config(
        _one_task(
            "count",
            _route("activity-only", ["cap.activity"], optional=["cap.flex"]),
        )
    )
    pipeline = build_pipeline(config, [relevant.binding(), unrelated.binding()])

    result = pipeline.process_stream(message(task="count", dedupe_key="routed"))

    assert result.status == "processed"
    assert result.invoked_modules == ("fake.activity",)
    assert relevant.count == 1
    assert unrelated.count == 0


def test_dependency_closure_orders_required_provider_before_consumer() -> None:
    trace: list[str] = []
    fast = RecordingModule(
        make_spec(
            "fake.a_fast",
            ["cap.fast"],
            requires=["cap.slow"],
            time_scales=[TimeScale.T1],
        ),
        trace=trace,
    )
    slow = RecordingModule(
        make_spec(
            "fake.z_slow",
            ["cap.slow"],
            time_scales=[TimeScale.T1],
        ),
        trace=trace,
    )
    unrelated = RecordingModule(
        make_spec("fake.m_unrelated", ["cap.unrelated"]), trace=trace
    )
    config = _task_config(
        _one_task("combo", _route("combo-route", ["cap.fast"]))
    )

    for bindings in (
        [fast.binding(), slow.binding(), unrelated.binding()],
        [unrelated.binding(), slow.binding(), fast.binding()],
    ):
        trace.clear()
        fast.count = slow.count = unrelated.count = 0
        pipeline = build_pipeline(config, bindings)
        result = pipeline.process_stream(message(task="combo", dedupe_key="combo-1"))
        assert result.invoked_modules == ("fake.z_slow", "fake.a_fast")
        assert trace == ["fake.z_slow", "fake.a_fast"]
        assert unrelated.count == 0


def test_multiple_providers_are_not_summed_by_device_count() -> None:
    first = RecordingModule(make_spec("fake.a_provider", ["cap.activity"]))
    second = RecordingModule(make_spec("fake.b_provider", ["cap.activity"]))
    config = _task_config(
        _one_task("count", _route("single-route", ["cap.activity"]))
    )
    pipeline = build_pipeline(config, [second.binding(), first.binding()])

    result = pipeline.process_stream(message(task="count", dedupe_key="one-provider"))

    # First-batch placeholder is deterministic lexical preference, not a claim
    # about later evidence-quality selection.  Crucially, both are never run as
    # two independent votes or two counted events.
    assert result.invoked_modules == ("fake.a_provider",)
    assert first.count == 1
    assert second.count == 0


def test_t1_output_cannot_cross_into_t4_during_the_same_dispatch() -> None:
    t4 = RecordingModule(
        make_spec("fake.t4_guard", ["cap.t4"], time_scales=[TimeScale.T4])
    )
    bad_t1 = RecordingModule(
        make_spec("fake.bad_t1", ["cap.bad"], time_scales=[TimeScale.T1]),
        responder=lambda _message, _context: [
            {"kind": "illegal.deferred", "time_scale": "T4"}
        ],
    )
    pipeline = build_pipeline(_task_config(), [bad_t1.binding(), t4.binding()])

    with pytest.raises(TimeScaleViolationError) as error:
        pipeline.process_stream(message(dedupe_key="cross-scale"))
    assert error.value.module == "fake.bad_t1"
    assert error.value.expected == "T1"
    assert error.value.observed == "T4"
    assert t4.count == 0


def test_duplicate_packet_is_deduplicated_before_handlers() -> None:
    module = RecordingModule(make_spec("fake.counting", ["cap.count"]))
    pipeline = build_pipeline(_task_config(), [module.binding()])
    packet = message(dedupe_key="same-source-copy")

    assert pipeline.process_stream(packet).status == "processed"
    assert module.count == 1

    copied_delivery = copy.deepcopy(packet)
    copied_delivery["message_id"] = "another-transport-copy"
    duplicate = pipeline.process_stream(copied_delivery)
    assert duplicate.status == "duplicate"
    assert duplicate.invoked_modules == ()
    assert module.count == 1

    new_packet = copy.deepcopy(packet)
    new_packet["dedupe_key"] = "new-observation"
    new_packet["message_id"] = "new-observation-message"
    assert pipeline.process_stream(new_packet).status == "processed"
    assert module.count == 2


def test_session_switch_resets_session_scoped_modules_and_isolates_dedupe() -> None:
    trace: list[str] = []
    module = RecordingModule(
        make_spec(
            "fake.stateful",
            ["cap.state"],
            time_scales=[TimeScale.T1],
            reset_scopes=[ResetScope.SESSION],
        ),
        trace=trace,
    )
    pipeline = build_pipeline(_task_config(), [module.binding()])

    pipeline.process_stream(message(session_id="sess-A", dedupe_key="same-key"))
    assert module.count == 1
    assert pipeline.process_stream(
        message(session_id="sess-A", dedupe_key="same-key")
    ).status == "duplicate"

    pipeline.process_stream(message(session_id="sess-B", dedupe_key="same-key"))
    assert module.count == 2
    assert [event.scope for event in module.resets] == [ResetScope.SESSION]
    assert module.resets[0].session_id == "sess-A"
    assert module.resets[0].reason == "session_switch"
    assert trace == [
        "fake.stateful",
        "reset:fake.stateful:session",
        "fake.stateful",
    ]

    pipeline.process_stream(message(session_id="sess-A", dedupe_key="a-new-key"))
    assert module.count == 3
    assert [event.session_id for event in module.resets] == ["sess-A", "sess-B"]


def test_stream_reset_and_clock_rollback_reset_only_dependent_nodes() -> None:
    emg = RecordingModule(
        make_spec(
            "fake.emg_node",
            ["cap.emg"],
            reset_scopes=[ResetScope.STREAM, ResetScope.CLOCK_SEGMENT],
            depends_on_sources=["emg-1"],
        )
    )
    imu = RecordingModule(
        make_spec(
            "fake.imu_node",
            ["cap.imu"],
            reset_scopes=[ResetScope.STREAM, ResetScope.CLOCK_SEGMENT],
            depends_on_sources=["imu-1"],
        )
    )
    pipeline = build_pipeline(_task_config(), [emg.binding(), imu.binding()])

    rollback = pipeline.reset_for_clock_rollback("emg-1", "clock-seg-2")
    assert rollback.invoked_modules == ("fake.emg_node",)
    assert len(emg.resets) == 1
    assert emg.resets[0].scope == ResetScope.CLOCK_SEGMENT
    assert emg.resets[0].clock_segment == "clock-seg-2"
    assert imu.resets == []
    assert pipeline.clock_segments == {"emg-1": "clock-seg-2"}

    with pytest.raises(PipelineStateError, match="must differ"):
        pipeline.reset_for_clock_rollback("emg-1", "clock-seg-2")
    assert len(emg.resets) == 1

    stream_reset = pipeline.reset_stream("emg-1", "confirmed_gap")
    assert stream_reset.invoked_modules == ("fake.emg_node",)
    assert emg.resets[-1].scope == ResetScope.STREAM
    assert emg.resets[-1].reason == "confirmed_gap"
    assert imu.resets == []

    assert pipeline.reset_stream("imu-1").invoked_modules == ("fake.imu_node",)
    assert len(imu.resets) == 1


def test_out_of_order_arrival_does_not_rewind_runtime_clock() -> None:
    module = RecordingModule(make_spec("fake.arrival", ["cap.arrival"]))
    pipeline = build_pipeline(_task_config(), [module.binding()])

    later = message(dedupe_key="later", event_time_ms=300.0, available_at_ms=360.0)
    earlier = message(dedupe_key="earlier", event_time_ms=200.0, available_at_ms=250.0)
    assert pipeline.process_stream(later).status == "processed"
    assert pipeline.process_stream(earlier).status == "processed"
    assert module.count == 2
    assert pipeline.latest_available_at_ms == 360.0
    # A00 does not silently sort or treat receive time as coverage closure;
    # A02/A08 own out-of-order completion and watermark rules.


def test_handler_failure_is_typed_and_does_not_poison_dedupe() -> None:
    module = RecordingModule(
        make_spec("fake.failing", ["cap.fail"]),
        responder=lambda _m, _c: 1 / 0,
    )
    pipeline = build_pipeline(_task_config(), [module.binding()])
    packet = message(dedupe_key="retry-after-failure")
    with pytest.raises(ModuleExecutionError) as error:
        pipeline.process_stream(packet)
    assert error.value.module == "fake.failing"
    assert "ZeroDivisionError" in error.value.detail

    module.responder = None
    retried = pipeline.process_stream(packet)
    assert retried.status == "processed"
    assert module.count == 2


def test_entry_guard_errors_for_missing_session_or_bad_entry_message() -> None:
    pipeline = build_pipeline(_task_config())
    with pytest.raises(PipelineStateError, match="active session"):
        pipeline.finalize_set("set-1")
    with pytest.raises(InvalidEnvelopeError, match="session_id"):
        pipeline.analyze_session({})
    with pytest.raises(InvalidEnvelopeError, match="time_scale"):
        pipeline.analyze_session({"session_id": "s", "time_scale": "T1"})

