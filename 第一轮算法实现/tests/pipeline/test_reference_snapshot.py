"""A00-04: a T4 review substitute receives a frozen as-of reference snapshot.

The real reference policy belongs to A16 and the real tempo logic to A14.
This test only proves the A00 boundary does not expose a live mutable
reference object to the current T4 consumer.
"""

from __future__ import annotations

import pytest

from smartmuscle.pipeline import TimeScale, build_pipeline, freeze_snapshot
from tests.pipeline.fakes import RecordingModule, make_spec


def test_a14_substitute_sees_only_the_frozen_snapshot_captured_for_the_call() -> None:
    seen_by_a14: list[dict] = []

    def a14_substitute(message, context):
        snapshot = context.reference_snapshot
        seen_by_a14.append(
            {
                "reference_revision": snapshot["reference_revision"],
                "as_of_ms": snapshot["as_of_ms"],
                "tempo": snapshot["values"]["tempo"],
            }
        )
        return [
            {
                "kind": "a14_substitute_observation",
                "reference_revision": snapshot["reference_revision"],
            }
        ]

    a14 = RecordingModule(
        make_spec(
            "fake.a14",
            ["performance.tempo"],
            time_scales=[TimeScale.T4],
            state_owner="A14-substitute",
        ),
        responder=a14_substitute,
    )
    pipeline = build_pipeline({}, [a14.binding()])

    # This dict stands in for A16's live reference object.  A00 must copy/freeze
    # it for the call instead of handing the live object to A14.
    live_reference = {
        "reference_revision": 1,
        "as_of_ms": 1000.0,
        "values": {"tempo": 1.0},
        "labels": ["baseline"],
    }
    result = pipeline.analyze_session(
        {
            "session_id": "sess-ref",
            "set_id": "set-ref",
            "reference_snapshot": live_reference,
        }
    )
    assert result.status == "processed"
    assert result.outputs == (
        {"kind": "a14_substitute_observation", "reference_revision": 1},
    )

    call = a14.calls[0]
    context = call["context"]
    frozen = context.reference_snapshot
    assert "reference_snapshot" not in call["message"]
    assert frozen["reference_revision"] == 1
    assert frozen["labels"] == ("baseline",)

    # Simulate A16 updating the current reference for a later action after the
    # snapshot was captured.  A14's captured value remains the old as-of view.
    live_reference["reference_revision"] = 2
    live_reference["values"]["tempo"] = 0.5
    live_reference["labels"].append("updated-after-current-action")
    assert frozen["reference_revision"] == 1
    assert frozen["values"]["tempo"] == 1.0
    assert frozen["labels"] == ("baseline",)
    assert seen_by_a14 == [
        {"reference_revision": 1, "as_of_ms": 1000.0, "tempo": 1.0}
    ]
    assert result.outputs[0]["reference_revision"] == 1

    with pytest.raises(TypeError):
        frozen["reference_revision"] = 99
    with pytest.raises(TypeError):
        frozen["values"]["tempo"] = 0.0


def test_freeze_snapshot_copies_nested_plain_containers() -> None:
    source = {"items": [{"value": 1}], "flags": {"a"}}
    frozen = freeze_snapshot(source)
    source["items"][0]["value"] = 2
    source["flags"].add("b")
    assert frozen["items"] == ({"value": 1},)
    assert frozen["flags"] == frozenset({"a"})

