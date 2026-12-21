"""process_emg / EmgProcessState: causal filter, envelope, idempotency, gaps."""

from __future__ import annotations

import math

import numpy as np
import pytest

from smartmuscle.emg_features import (
    EmgChunk,
    EmgFeatureError,
    EmgProcessState,
    filter_provenance,
    process_emg,
)
from smartmuscle.emg_features.filtering import CausalSOSChain, chain_for_notch
from smartmuscle.emg_features.envelope import extract_envelope
from a07_helpers import sine


IDENT = dict(session_id="sess-1", source_id="emg-1", clock_segment="clock-1")


def _chunk(samples, start_ms, seq=0, **extra):
    payload = dict(samples_uv=np.asarray(samples, dtype=float), start_ms=float(start_ms), seq=int(seq))
    payload.update(IDENT)
    payload.update(extra)
    return EmgChunk(**payload)


def _digest(state: EmgProcessState):
    return (
        state.generation,
        state.session_id,
        state.source_id,
        state.clock_segment,
        state.last_end_ms,
        state.next_expected_seq,
        state.samples_in_segment,
        len(state.raw_history),
        len(state.filtered_history),
        len(state.envelope_values),
        tuple(state.valid_history[-5:]),
        tuple(state.processed.items()),
    )


def test_split_invariance_of_filtered_samples_and_envelope():
    raw = sine(10.0, 80.0, 600) + sine(4.0, 50.0, 600)
    one = EmgProcessState()
    whole = process_emg(_chunk(raw, 1000.0, 0), one)

    pieces = EmgProcessState()
    got = []
    offset = 0
    for size in (1, 17, 100, 57, 125, 300):
        got.append(process_emg(_chunk(raw[offset : offset + size], 1000.0 + offset * 2.0, offset), pieces))
        offset += size
    assert offset == 600
    def cat(field):
        return np.concatenate([np.asarray(getattr(r, field), dtype=float) for r in got])
    np.testing.assert_allclose(cat("filtered_uv"), np.asarray(whole.filtered_uv), rtol=0, atol=1e-12)
    np.testing.assert_allclose(cat("raw_uv"), np.asarray(whole.raw_uv), rtol=0, atol=0)
    assert np.array_equal(cat("warm").astype(bool), np.asarray(whole.warm, dtype=bool))
    np.testing.assert_allclose(cat("envelope_uv"), np.asarray(whole.envelope_uv), rtol=0, atol=1e-12)
    np.testing.assert_allclose(cat("envelope_time_ms"), np.asarray(whole.envelope_time_ms), rtol=0, atol=0)
    assert len(whole.envelope_uv) == len(pieces.envelope_values) > 0
    assert one.last_end_ms == pieces.last_end_ms == 1000.0 + 600 * 2.0


def test_raw_filtered_and_envelope_are_separate_and_warmup_is_125_samples():
    raw = sine(20.0, 60.0, 200)
    state = EmgProcessState()
    r = process_emg(_chunk(raw, 0.0, 0), state)
    assert r.disposition == "accepted" and r.gap_detected is False
    assert np.array_equal(np.asarray(r.raw_uv), raw)
    assert not np.allclose(np.asarray(r.filtered_uv), raw)
    warm = np.asarray(r.warm, dtype=bool)
    assert int(warm.sum()) == 125
    assert warm[:125].all() and not warm[125:].any()
    assert r.warmup_samples_total == 125
    # first emit index is 125 + 25 - 1 = 149; then every 5 samples
    n_expected = (199 - 149) // 5 + 1
    assert len(r.envelope_uv) == n_expected
    assert r.envelope_time_ms[0] == pytest.approx(275.0)  # 250..300 ms midpoint
    assert r.envelope_window_start_ms[0] == pytest.approx(250.0)
    assert r.envelope_window_end_ms[0] == pytest.approx(300.0)
    expected0 = float(np.sqrt(np.mean(np.asarray(r.filtered_uv)[125:150] ** 2)))
    assert r.envelope_uv[0] == pytest.approx(expected0)

    snap = state.snapshot()
    batch = extract_envelope(np.asarray(snap.filtered_uv), start_ms=snap.start_ms, valid_mask=snap.valid_mask)
    keep = np.asarray(batch.valid, dtype=bool)
    np.testing.assert_allclose(np.asarray(batch.value_uv)[keep], np.asarray(r.envelope_uv), rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(np.asarray(batch.time_ms)[keep], np.asarray(r.envelope_time_ms), rtol=0, atol=1e-12)
    assert snap.valid_mask[:125] == tuple([False] * 125)
    assert snap.filter_provenance is not None and snap.filter_provenance["warmup_samples"] == 125


def test_gap_resets_sos_state_and_warmup_but_keeps_session_history():
    raw = sine(10.0, 80.0, 400)
    state = EmgProcessState()
    r1 = process_emg(_chunk(raw[:200], 0.0, 0), state)
    assert r1.disposition == "accepted"
    r2 = process_emg(_chunk(raw[200:400], 1000.0, 200), state)
    assert r2.disposition == "gap_reset" and r2.gap_detected
    assert r2.reason == "time_gap"
    assert state.gaps == [(400.0, 1000.0)]
    assert state.gap_events[-1]["reason"] == "time_gap"
    # post-gap filter starts from zero state: equals a fresh chain on the new chunk
    fresh = CausalSOSChain(chain_for_notch("50"))
    fresh_out = np.array([fresh.next(float(v)) for v in raw[200:400]])
    np.testing.assert_allclose(np.asarray(r2.filtered_uv), fresh_out, rtol=0, atol=1e-12)
    warm2 = np.asarray(r2.warm, dtype=bool)
    assert warm2[:125].all() and not warm2[125:].any()
    assert len(r2.envelope_uv) == 11  # restarted at segment index 149
    assert r2.envelope_window_start_ms[0] == pytest.approx(1000.0 + 250.0)
    assert len(state.raw_history) == 400  # history retained for snapshot
    assert state.samples_in_segment == 200
    # snapshot validity: both warm windows are invalid, gaps are recorded
    snap = state.snapshot()
    assert snap.valid_mask[:125] == tuple([False] * 125)
    assert snap.valid_mask[200:325] == tuple([False] * 125)
    assert snap.gaps == ((400.0, 1000.0),)


def test_gap_before_flag_and_sequence_jump_both_force_reset():
    raw = sine(10.0, 80.0, 400)
    state = EmgProcessState()
    first = process_emg(_chunk(raw[:100], 0.0, 0), state)
    assert first.disposition == "accepted"
    r = process_emg(_chunk(raw[100:200], 200.0, 100, gap_before=True), state)
    assert r.disposition == "gap_reset" and r.reason == "gap_before_flag"
    assert state.gap_events[-1]["reason"] == "gap_before_flag"
    assert state.gaps == []  # no missing time interval, just a forced break
    assert np.asarray(r.warm, dtype=bool)[:125].all()
    fresh = CausalSOSChain(chain_for_notch("50"))
    np.testing.assert_allclose(
        np.asarray(r.filtered_uv),
        np.array([fresh.next(float(v)) for v in raw[100:200]]), rtol=0, atol=1e-12,
    )

    # sequence jump with continuous time still breaks continuity (new segment)
    state2 = EmgProcessState()
    process_emg(_chunk(raw[:100], 0.0, 0), state2)
    rj = process_emg(_chunk(raw[100:200], 200.0, 150), state2)
    assert rj.disposition == "gap_reset" and rj.reason == "sequence_gap"
    assert state2.gap_events[-1]["reason"] == "sequence_gap"
    assert state2.gaps == []
    assert state2.samples_in_segment == 100
    assert np.asarray(rj.warm, dtype=bool)[:125].all()


def test_duplicate_same_message_is_noop_and_conflict_leaves_state_unchanged():
    raw = sine(10.0, 80.0, 400)
    state = EmgProcessState()
    first = process_emg(_chunk(raw[:100], 0.0, 0, message_id="m-1"), state)
    assert first.disposition == "accepted"
    before = _digest(state)
    dup = process_emg(_chunk(raw[:100], 0.0, 0, message_id="m-1"), state)
    assert dup.disposition == "duplicate" and dup.reason == "duplicate_message_id"
    assert _digest(state) == before
    assert dup.raw_uv == () and dup.envelope_uv == ()

    changed = raw[:100].copy()
    changed[10] += 1.0
    conflict = process_emg(_chunk(changed, 0.0, 0, message_id="m-1"), state)
    assert conflict.disposition == "conflict" and conflict.reason == "message_id_content_conflict"
    assert _digest(state) == before

    nxt = process_emg(_chunk(raw[100:200], 200.0, 100, message_id="m-2"), state)
    assert nxt.disposition == "accepted"
    assert state.last_end_ms == 400.0 and state.next_expected_seq == 200
    assert "m-1" in state.processed and "m-2" in state.processed


def test_out_of_order_chunks_are_rejected_without_state_change():
    raw = sine(10.0, 80.0, 400)
    state = EmgProcessState()
    process_emg(_chunk(raw[:100], 0.0, 0), state)
    before = _digest(state)

    overlap = process_emg(_chunk(raw[50:150], 100.0, 50), state)
    assert overlap.disposition == "out_of_order"
    assert overlap.reason == "overlapping_or_backward_time"
    assert _digest(state) == before

    seq_back = process_emg(_chunk(raw[100:150], 200.0, 50), state)
    assert seq_back.disposition == "out_of_order" and seq_back.reason == "sequence_below_expected"
    assert _digest(state) == before

    ok = process_emg(_chunk(raw[100:200], 200.0, 100), state)
    assert ok.disposition == "accepted"
    assert state.next_expected_seq == 200


def test_session_or_source_switch_resets_history_and_filter():
    raw = sine(10.0, 80.0, 300)
    other = sine(5.0, 120.0, 160)
    state = EmgProcessState()
    process_emg(_chunk(raw[:100], 0.0, 0, session_id="A", source_id="emg-A"), state)
    gen_before = state.generation
    r = process_emg(_chunk(other, 0.0, 0, session_id="B", source_id="emg-B"), state)
    assert r.disposition == "session_switched"
    assert state.session_id == "B" and state.source_id == "emg-B"
    assert state.generation == gen_before + 1
    assert len(state.raw_history) == 160
    assert np.array_equal(np.asarray(state.raw_history), other)
    fresh = CausalSOSChain(chain_for_notch("50"))
    np.testing.assert_allclose(
        np.asarray(r.filtered_uv), np.array([fresh.next(float(v)) for v in other]), rtol=0, atol=1e-12
    )
    assert state.next_expected_seq == 160

    # a clock_segment change is also a session switch
    r2 = process_emg(_chunk(other[:50], 0.0, 0, session_id="B", source_id="emg-B", clock_segment="clock-2"), state)
    assert r2.disposition == "session_switched"
    assert len(state.raw_history) == 50


def test_explicit_reset_clears_everything_and_increments_generation():
    raw = sine(10.0, 80.0, 200)
    state = EmgProcessState()
    process_emg(_chunk(raw, 0.0, 0, message_id="m"), state)
    gen = state.generation
    state.reset()
    assert state.generation == gen + 1
    assert state.session_id is None and state.raw_history == [] and state.envelope_values == []
    assert state.gaps == [] and state.processed == {} and state.last_end_ms is None
    r = process_emg(_chunk(raw, 0.0, 0, message_id="m"), state)
    assert r.disposition == "accepted"  # old ledger was cleared by explicit reset
    assert len(state.raw_history) == 200


def test_filter_provenance_records_sos_order_warmup_and_causal_delay():
    prov = filter_provenance()
    assert prov["notch"] == "50"
    assert prov["chain_order"] == "notch_then_band_4_sos"
    assert prov["initial_state"] == "zeros"
    assert prov["warmup_samples"] == 125
    assert prov["warmup_ms"] == 250.0
    assert prov["engine_js_observed_warm_samples"] == 124
    assert len(prov["band_sos_500"]) == 4 and all(len(row) == 6 for row in prov["band_sos_500"])
    assert len(prov["notch_sos_500"]) == 1
    assert prov["group_delay_ms_by_hz"]["80.0"] > 0.0
    assert all(math.isfinite(v) for v in prov["group_delay_ms_by_hz"].values())
    assert prov["source_filters_js_sha256"] == "b68ac1ffcd597cca023dc4d8390e865dd6ff3cf89f57c97074045c4f59f8d3b4"
    assert prov["source_engine_js_sha256"] == "0736fa3df1a181133c3a2b1504a0babf528967b6135d6520cd8d733bb669d002"


def test_invalid_chunks_raise_coded_errors_and_mapping_chunks_work():
    state = EmgProcessState()
    with pytest.raises(EmgFeatureError) as e1:
        process_emg({"samples_uv": [], "start_ms": 0.0}, state)
    assert e1.value.code == "empty_emg_chunk"
    with pytest.raises(EmgFeatureError) as e2:
        process_emg({"samples_uv": [1.0, float("nan")], "start_ms": 0.0}, state)
    assert e2.value.code == "non_finite_emg"
    with pytest.raises(EmgFeatureError) as e3:
        process_emg({"samples_uv": [1.0, 2.0], "start_ms": -1.0}, state)
    assert e3.value.code == "invalid_chunk_start_ms"
    with pytest.raises(EmgFeatureError) as e4:
        process_emg({"samples_uv": [1.0, 2.0], "start_ms": 0.0, "sampling_rate_hz": 1000.0}, state)
    assert e4.value.code == "unsupported_sampling_rate"
    assert state.raw_history == []  # rejected before any change

    r = process_emg(
        {"samples_uv": [1.0, 2.0, 3.0], "start_ms": 0.0, "seq": 0, **IDENT}, state
    )
    assert r.disposition == "accepted" and r.input_sample_count == 3
    assert state.raw_history == [1.0, 2.0, 3.0]
