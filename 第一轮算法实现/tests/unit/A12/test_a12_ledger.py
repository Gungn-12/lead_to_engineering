"""A12 stateful adapter: duplicate / switch / reset / out-of-order behaviour."""

from __future__ import annotations

import copy

import pytest

from smartmuscle.alignment import AlignmentInputError, OnsetLedger
from a12_helpers import onset_scenario


def _message(scenario, **overrides):
    message = {
        "message_id": "msg-1",
        "session_id": "sess-a12",
        "set_id": "set-a12",
        "seq": 0,
        "event_time_ms": 80.0,
        "native": copy.deepcopy(scenario["native"]),
        "quality": scenario["quality"],
        "delays": scenario["delays"],
    }
    message.update(overrides)
    return message


def _ledger(scenario):
    return OnsetLedger(config=scenario["config"])


def test_first_message_is_accepted_and_stored_by_rep_id():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    out = ledger.push(_message(scenario))
    assert out.accepted is True
    assert out.status == "accepted"
    assert out.changed is True
    assert out.generation == 1 or out.generation == 0
    assert out.result is not None
    assert out.result.rep_id == "rep-a12-1"
    assert set(ledger.results_by_rep()) == {"rep-a12-1"}
    snap = ledger.snapshot()
    assert snap["n_processed"] == 1
    assert snap["last_seq"] == 0
    assert snap["watermark_ms"] == 80.0
    assert snap["session_id"] == "sess-a12"


def test_duplicate_message_same_content_is_idempotent():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    message = _message(scenario)
    assert ledger.push(message).accepted
    before = ledger.snapshot()
    out = ledger.push(copy.deepcopy(message))
    after = ledger.snapshot()
    assert out.accepted is False
    assert out.status == "duplicate_message"
    assert out.changed is False
    assert out.result is None
    assert after["n_processed"] == before["n_processed"] == 1
    assert after["generation"] == before["generation"]
    assert after["n_duplicates"] == 1


def test_same_message_id_different_content_is_a_conflict():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario)).accepted
    changed = _message(scenario)
    changed["native"]["rep_id"] = "rep-a12-other"
    out = ledger.push(changed)
    assert out.status == "duplicate_conflict"
    assert out.accepted is False
    assert ledger.snapshot()["n_processed"] == 1


def test_duplicate_content_without_message_id_is_detected():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario, message_id=None)).accepted
    out = ledger.push(_message(scenario, message_id=None, seq=1))
    assert out.status == "duplicate_content"
    assert out.changed is False
    assert ledger.snapshot()["n_processed"] == 1


def test_session_switch_resets_state_and_accepts_new_scope():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario)).accepted
    first_generation = ledger.generation
    second = _message(scenario)
    second["message_id"] = "msg-2"
    second["session_id"] = "sess-B"
    second["seq"] = 0
    second["native"]["session_id"] = "sess-B"
    second["native"]["rep_id"] = "rep-sess-B-1"
    out = ledger.push(second)
    assert out.accepted is True
    assert out.generation == first_generation + 1
    assert out.diagnostics["scope_switch_from"]["session_id"] == "sess-a12"
    assert set(ledger.results_by_rep()) == {"rep-sess-B-1"}
    assert ledger.snapshot()["last_seq"] == 0
    assert ledger.snapshot()["n_processed"] == 1


def test_set_switch_resets_state():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario)).accepted
    second = _message(scenario)
    second["message_id"] = "msg-2"
    second["set_id"] = "set-B"
    second["native"]["set_id"] = "set-B"
    second["native"]["rep_id"] = "rep-set-B-1"
    out = ledger.push(second)
    assert out.accepted is True
    assert out.diagnostics["scope_switch_from"]["set_id"] == "set-a12"
    assert set(ledger.results_by_rep()) == {"rep-set-B-1"}


def test_stream_reset_clears_watermark_and_allows_lower_seq_again():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario, seq=5)).accepted
    generation = ledger.generation
    reset = _message(scenario, message_id="msg-reset", seq=0, stream_reset=True)
    reset["native"]["rep_id"] = "rep-a12-after-reset"
    out = ledger.push(reset)
    assert out.accepted is True
    assert out.generation == generation + 1
    assert out.diagnostics["stream_reset"] is True
    assert ledger.snapshot()["last_seq"] == 0
    assert "rep-a12-after-reset" in ledger.results_by_rep()
    # a replayed old message is still a duplicate after the stream reset
    replay = ledger.push(_message(scenario, seq=5))
    assert replay.status == "duplicate_message"
    assert ledger.snapshot()["n_processed"] == 2


def test_out_of_order_seq_is_rejected_without_changing_state():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario, seq=5)).accepted
    late = _message(scenario, message_id="msg-late", seq=3)
    late["native"]["rep_id"] = "rep-late"
    before = ledger.snapshot()
    out = ledger.push(late)
    after = ledger.snapshot()
    assert out.status == "out_of_order_arrival"
    assert out.reason == "seq_not_greater_than_last_seq"
    assert out.accepted is False
    assert after["n_processed"] == before["n_processed"] == 1
    assert after["last_seq"] == before["last_seq"] == 5
    assert after["generation"] == before["generation"]
    assert "rep-late" not in ledger.results_by_rep()
    assert after["n_out_of_order"] == 1


def test_out_of_order_event_time_is_rejected_even_with_higher_seq():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario, seq=0, event_time_ms=500.0)).accepted
    late = _message(scenario, message_id="msg-late", seq=1, event_time_ms=400.0)
    late["native"]["rep_id"] = "rep-late"
    out = ledger.push(late)
    assert out.status == "out_of_order_arrival"
    assert out.reason == "event_time_before_watermark"
    assert out.accepted is False
    assert ledger.snapshot()["watermark_ms"] == 500.0
    assert ledger.snapshot()["n_processed"] == 1


def test_explicit_start_session_and_reset_stream_methods():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    assert ledger.push(_message(scenario)).accepted
    out = ledger.start_session("sess-new", set_id="set-new")
    assert out.status == "session_switched"
    assert ledger.session_id == "sess-new"
    assert ledger.results_by_rep() == {}
    reset = ledger.reset_stream("sensor_gap")
    assert reset.status == "stream_reset"
    assert reset.reason == "sensor_gap"
    assert ledger.watermark_ms is None
    # after reset a lower seq is accepted
    scenario_native = copy.deepcopy(scenario["native"])
    scenario_native["session_id"] = "sess-new"
    scenario_native["set_id"] = "set-new"
    scenario_native["rep_id"] = "rep-new-1"
    msg = _message(
        scenario,
        message_id="new-1",
        session_id="sess-new",
        set_id="set-new",
        seq=0,
        native=scenario_native,
    )
    assert ledger.push(msg).accepted is True
    assert set(ledger.results_by_rep()) == {"rep-new-1"}


def test_invalid_message_raises_but_keeps_state():
    scenario = onset_scenario()
    ledger = _ledger(scenario)
    with pytest.raises(AlignmentInputError):
        ledger.push({"message_id": "bad"})
    assert ledger.snapshot()["n_processed"] == 0
    with pytest.raises(AlignmentInputError):
        ledger.push(_message(scenario, seq=-1))
    assert ledger.snapshot()["n_processed"] == 0
