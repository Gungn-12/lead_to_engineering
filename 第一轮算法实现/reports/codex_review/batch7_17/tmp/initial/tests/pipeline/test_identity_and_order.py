"""A00-03 substitute: device order, unrelated sources and duplicate forwarding.

The simulated event id/count is evidence about scheduler idempotence only,
not a claim about any real multi-source counter.
"""

from __future__ import annotations

import copy

from smartmuscle.pipeline import TimeScale, build_pipeline
from tests.pipeline.fakes import RecordingModule, make_spec, message


def _task_config():
    return {
        "schema_version": "runtime.v1",
        "profile": "identity-test",
        "tasks": [
            {
                "name": "main_event",
                "routes": [
                    {
                        "route_id": "emg-imu",
                        "requires": ["cap.main"],
                        "optional": ["cap.flex"],
                    }
                ],
            }
        ],
    }


def _build(reverse_registration: bool):
    relevant_sources = {"emg-1", "imu-1"}

    def main_responder(packet, _context):
        # The substitute deliberately ignores ordering of transport source_ids
        # and unrelated receivers.  This is the expected contract shape for a
        # real A09 primary-event identity, not a numeric algorithm result.
        present = sorted(s for s in packet["source_ids"] if s in relevant_sources)
        event_id = (
            f"main:{packet['session_id']}:{packet['kind']}:{packet['event_time_ms']:.3f}"
        )
        return [
            {
                "kind": "main_event_candidate",
                "event_id": event_id,
                "relevant_source_ids": tuple(present),
                "already_counted_once": True,
            }
        ]

    main = RecordingModule(
        make_spec("fake.main_event", ["cap.main"], time_scales=[TimeScale.T1]),
        responder=main_responder,
    )
    unrelated = RecordingModule(
        make_spec("fake.unrelated", ["cap.unrelated"], time_scales=[TimeScale.T1])
    )
    modules = [unrelated, main] if reverse_registration else [main, unrelated]
    return build_pipeline(_task_config(), [m.binding() for m in modules]), main, unrelated


def test_source_and_registration_order_plus_unrelated_source_preserve_main_identity() -> None:
    base_packet = message(
        task="main_event",
        dedupe_key="main-1",
        source_ids=["emg-1", "imu-1"],
        event_time_ms=1000.0,
        available_at_ms=1260.0,
    )

    normal, normal_main, normal_unrelated = _build(reverse_registration=False)
    normal_result = normal.process_stream(base_packet)
    assert normal_result.status == "processed"
    assert normal_result.invoked_modules == ("fake.main_event",)
    assert normal_main.count == 1
    assert normal_unrelated.count == 0

    reversed_packet = copy.deepcopy(base_packet)
    reversed_packet["source_ids"] = ["imu-1", "emg-1"]
    reversed_pipeline, reversed_main, reversed_unrelated = _build(
        reverse_registration=True
    )
    reversed_result = reversed_pipeline.process_stream(reversed_packet)
    assert reversed_result.status == "processed"
    assert reversed_result.invoked_modules == ("fake.main_event",)
    assert reversed_main.count == 1
    assert reversed_unrelated.count == 0
    assert reversed_result.outputs == normal_result.outputs

    with_unrelated = copy.deepcopy(base_packet)
    with_unrelated["dedupe_key"] = "main-with-camera"
    with_unrelated["message_id"] = "transport-with-camera"
    with_unrelated["source_ids"] = ["imu-1", "camera-99", "emg-1"]
    extra_source_pipeline, extra_source_main, extra_source_unrelated = _build(
        reverse_registration=False
    )
    extra_result = extra_source_pipeline.process_stream(with_unrelated)
    assert extra_result.status == "processed"
    assert extra_source_main.count == 1
    assert extra_source_unrelated.count == 0
    assert extra_result.outputs == normal_result.outputs

    # A second forwarding copy of the same source observation must not produce
    # another primary event or invoke the provider again.
    duplicate_packet = copy.deepcopy(base_packet)
    duplicate_packet["message_id"] = "second-forwarder-copy"
    duplicate = normal.process_stream(duplicate_packet)
    assert duplicate.status == "duplicate"
    assert duplicate.invoked_modules == ()
    assert normal_main.count == 1
    assert len(normal_main.calls) == 1
