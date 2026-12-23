from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from smartmuscle.detection import (
    DetectorState,
    DetectorStateError,
    PERIOD_MS,
    SAMPLES_PER_BIN,
    flush,
    push_samples,
)

from _helpers import make_bin_chunk, make_packet_chunk


def _push_all(state, chunks):
    out = []
    for c in chunks:
        out.append(state.push_samples(c))
    return out


def test_five_80ms_packets_end_398_390_380_give_four_boxes():
    st = DetectorState(mode="emg_imu_flex", session_id="sess-test", warmup_bins=0)
    outs = [st.push_samples(make_packet_chunk(i, message_id=f"p{i}")) for i in range(5)]
    # The last sample times per modality are 398/390/380 ms; coverage right is 400.
    # (Asserts on the public outputs: four 100 ms boxes.)
    boxes = [b for o in outs for b in o.boxes]
    assert [b.box_index for b in boxes] == [0, 1, 2, 3]
    assert [(b.start_ms, b.end_ms) for b in boxes] == [(0.0, 100.0), (100.0, 200.0),
                                                        (200.0, 300.0), (300.0, 400.0)]
    assert st.watermark_ms == 400.0
    assert st.snapshot()["next_box_index"] == 4
    f = st.flush()
    assert f.coverage_complete is True and f.complete is True
    assert f.pending is None


def test_coverage_only_to_380_closes_first_three_then_coverage_completion_400_closes_fourth():
    st = DetectorState(mode="emg_imu_flex", session_id="sess-test", warmup_bins=0)
    covs = [80.0, 160.0, 240.0, 320.0, 380.0]
    boxes = []
    for i, c in enumerate(covs):
        o = st.push_samples(make_packet_chunk(i, coverage_right_ms=c, arrival_ms=c, message_id=f"p{i}"))
        boxes.extend(o.boxes)
    assert [b.box_index for b in boxes] == [0, 1, 2]
    assert st.watermark_ms == 380.0
    f = st.flush()
    assert f.coverage_complete is False  # box 3 has all samples but no coverage proof: not normal-closed
    # New state for the completion check (previous flush cannot be revived).
    st2 = DetectorState(mode="emg_imu_flex", session_id="sess-test", warmup_bins=0)
    for i, c in enumerate(covs):
        st2.push_samples(make_packet_chunk(i, coverage_right_ms=c, arrival_ms=c, message_id=f"q{i}"))
    o = st2.push_samples({
        "session_id": "sess-test", "message_id": "coverage-end", "arrival_ms": 420.0,
        "channels": {
            "emg": {"coverage_right_ms": 400.0},
            "imu": {"coverage_right_ms": 400.0},
            "flex": {"coverage_right_ms": 400.0},
        },
    })
    assert [b.box_index for b in o.boxes] == [3]
    assert o.boxes[0].available_at_ms == 420.0
    assert st2.watermark_ms == 400.0


def test_channel_watermark_is_min_required_and_optional_channel_does_not_block():
    # emg+imu path ignores flex
    st = DetectorState(mode="emg_imu", session_id="s", warmup_bins=0)
    c = make_bin_chunk(0, mode="emg_imu", session_id="s",
                       coverage_right_ms=80.0, arrival_ms=80.0, message_id="m")
    o = st.push_samples(c)
    assert o.boxes == ()
    assert st.watermark_ms == 80.0
    # imu coverage reaches 100, but emg is only 80 -> still blocked
    o = st.push_samples({"session_id": "s", "message_id": "imu-up", "arrival_ms": 100.0,
                         "channels": {"imu": {"coverage_right_ms": 100.0}}})
    assert o.boxes == () and st.watermark_ms == 80.0
    o = st.push_samples({"session_id": "s", "message_id": "emg-up", "arrival_ms": 100.0,
                         "channels": {"emg": {"coverage_right_ms": 100.0}}})
    assert [b.box_index for b in o.boxes] == [0]
    assert st.watermark_ms == 100.0
    # an extra flex coverage does not enter the emg+imu path watermark/box requirements
    assert st.required_channels == ("emg", "imu")
    # IMU-only path works without any emg/flex chunk at all.
    stu = DetectorState(mode="imu", session_id="s", warmup_bins=0)
    ou = stu.push_samples(make_bin_chunk(0, mode="imu", session_id="s", message_id="imu-only"))
    assert [b.box_index for b in ou.boxes] == [0]


def _single_sample_chunks(arrival_ms=100.0):
    chunks = []
    for ch in ("emg", "imu", "flex"):
        n = SAMPLES_PER_BIN[ch]; per = PERIOD_MS[ch]
        for j in range(n):
            t = np.array([j * per], dtype=float)
            if ch == "imu":
                v = np.zeros((1, 9), dtype=float)
            elif ch == "flex":
                v = np.array([1000.0], dtype=float)
            else:
                v = np.array([1.0], dtype=float)
            chunks.append({
                "session_id": "s", "message_id": f"single-{ch}-{j}", "arrival_ms": arrival_ms,
                "channels": {ch: {"t_ms": t, "values": v,
                                   "coverage_right_ms": (j + 1) * per,
                                   "available_at_ms": arrival_ms,
                                   "sample_index_start": j, "continuity_id": "c1"}},
            })
    return chunks


def _random_chunks(seed=42, arrival_ms=100.0):
    rng = np.random.default_rng(seed)
    chunks = []
    for ch in ("emg", "imu", "flex"):
        n = SAMPLES_PER_BIN[ch]; per = PERIOD_MS[ch]
        # random contiguous partition, then shuffled arrival order
        cuts = sorted(set([0, n] + list(rng.integers(1, n, size=3))))
        pieces = [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1) if cuts[i + 1] > cuts[i]]
        rng.shuffle(pieces)
        for a, b in pieces:
            t = np.arange(a, b, dtype=float) * per
            if ch == "imu":
                v = np.zeros((b - a, 9), dtype=float)
            elif ch == "flex":
                v = np.full(b - a, 1000.0, dtype=float)
            else:
                v = np.ones(b - a, dtype=float)
            chunks.append({
                "session_id": "s", "message_id": f"rand-{ch}-{a}-{b}", "arrival_ms": arrival_ms,
                "channels": {ch: {"t_ms": t, "values": v,
                                   "coverage_right_ms": b * per,
                                   "available_at_ms": arrival_ms,
                                   "sample_index_start": a, "continuity_id": "c1"}},
            })
    return chunks


def test_per_sample_and_random_chunking_same_boxes_under_same_coverage_and_arrival():
    full = make_bin_chunk(0, session_id="s", arrival_ms=100.0, coverage_right_ms=100.0,
                          message_id="full")
    # make full chunk sample_index_start 0 explicit (already 0)
    states = []
    outs = []
    for chunks in ([full], _single_sample_chunks(), _random_chunks()):
        st = DetectorState(mode="emg_imu_flex", session_id="s", warmup_bins=0)
        got = []
        for c in chunks:
            got.extend(st.push_samples(c).boxes)
        states.append(st)
        outs.append(got)
    assert [len(x) for x in outs] == [1, 1, 1]
    dicts = [[b.to_dict() for b in x] for x in outs]
    assert dicts[0] == dicts[1] == dicts[2]
    assert dicts[0][0]["available_at_ms"] == 100.0
    assert all(st.watermark_ms == 100.0 for st in states)


def test_duplicate_message_id_is_idempotent_and_conflicting_replay_rejected():
    st = DetectorState(mode="emg_imu_flex", session_id="s", warmup_bins=0)
    c = make_bin_chunk(0, session_id="s", message_id="m-1")
    o1 = st.push_samples(c)
    assert [b.box_index for b in o1.boxes] == [0]
    snap = st.snapshot()
    o2 = st.push_samples(c)
    assert o2.duplicate is True and o2.accepted is False and o2.boxes == ()
    assert st.snapshot() == snap
    bad = copy.deepcopy(c)
    bad["channels"]["emg"]["values"][0] = 99.0
    with pytest.raises(DetectorStateError) as ei:
        st.push_samples(bad)
    assert ei.value.code == "message_conflict"
    assert st.snapshot() == snap


def test_session_switch_resets_boxes_and_segment():
    st = DetectorState(mode="emg_imu_flex", session_id="A", warmup_bins=0)
    o = st.push_samples(make_bin_chunk(0, session_id="A", message_id="a0"))
    assert [b.box_index for b in o.boxes] == [0]
    o = st.push_samples(make_bin_chunk(0, session_id="B", message_id="b0"))
    assert o.reset is True
    assert st.session_id == "B"
    assert [b.box_index for b in o.boxes] == [0]  # new session starts from box 0
    snap = st.snapshot()
    assert snap["next_box_index"] == 1 and snap["segment_id"] == 1


def test_continuity_change_does_not_close_a_box_across_gap():
    st = DetectorState(mode="emg_imu_flex", session_id="s", warmup_bins=0)
    o = st.push_samples(make_bin_chunk(0, session_id="s", continuity_id="c1", message_id="a"))
    assert [b.box_index for b in o.boxes] == [0]
    # next data start at t=200 (box 2), with a new continuity; box 1 is absent
    o = st.push_samples(make_bin_chunk(2, session_id="s", continuity_id="c2", message_id="b"))
    assert o.reset is True
    assert [b.box_index for b in o.boxes] == [2]
    assert all(b.box_index != 1 for b in o.boxes)
    assert st.snapshot()["segment_id"] >= 1


def test_explicit_stream_lost_resets_and_next_segment_restarts_at_next_complete_box():
    st = DetectorState(mode="emg_imu_flex", session_id="s", warmup_bins=0)
    st.push_samples(make_bin_chunk(0, session_id="s", message_id="a"))
    o = st.push_samples({"session_id": "s", "event": "stream_lost", "arrival_ms": 500.0})
    assert o.reset is True
    assert st.watermark_ms is None and st.snapshot()["next_box_index"] == 0
    o = st.push_samples(make_bin_chunk(5, session_id="s", continuity_id="c2", message_id="b"))
    boxes = [b.box_index for b in o.boxes if b.status == "closed"]
    assert boxes == [5]  # no box 1..4 fabricated across the confirmed gap
    assert st.snapshot()["segment_id"] == 1


def test_out_of_order_block_waits_then_fills_without_gap():
    st = DetectorState(mode="emg_imu_flex", session_id="s", warmup_bins=0)
    b1 = make_bin_chunk(1, session_id="s", message_id="b1")
    o = st.push_samples(b1)
    assert o.boxes == ()  # buffered, not advanced
    assert st.watermark_ms is None
    o = st.push_samples(make_bin_chunk(0, session_id="s", message_id="b0"))
    assert [b.box_index for b in o.boxes] == [0, 1]
    assert st.snapshot()["pending_out_of_order_chunks"]["emg"] == []


def test_flush_does_not_fill_missing_samples_and_marks_partial():
    st = DetectorState(mode="emg", session_id="s", warmup_bins=0)
    # full box 0
    st.push_samples(make_bin_chunk(0, mode="emg", session_id="s", message_id="m0"))
    # 25 of 50 samples of box 1 (t=100..148), coverage only 150 (<200)
    c = make_bin_chunk(1, mode="emg", session_id="s", message_id="m1",
                       coverage_right_ms=150.0, arrival_ms=150.0)
    # trim to 25 samples and give only half the bin coverage evidence
    ch = c["channels"]["emg"]
    ch["t_ms"] = ch["t_ms"][:25]
    ch["values"] = ch["values"][:25]
    before = st.snapshot()["next_box_index"]
    st.push_samples(c)
    f = flush(st)
    assert f.boxes == () and f.candidates == ()
    assert f.coverage_complete is False and f.complete is False
    assert st.snapshot()["next_box_index"] == before
    with pytest.raises(DetectorStateError):
        st.push_samples(make_bin_chunk(1, mode="emg", session_id="s"))


def test_real_a02_decoded_block_path_keeps_coverage_right_semantics():
    # Reuse A02's SMB1 test fixture by path (read-only; no import side effects).
    a02_tests = Path(__file__).resolve().parents[1] / "A02"
    sys.path.insert(0, str(a02_tests))
    try:
        from _smb1_fixture import decoded_at
    finally:
        sys.path.remove(str(a02_tests))
    st = DetectorState(mode="emg_imu_flex", session_id="sess-le-1", warmup_bins=0)
    outs = []
    for i in range(5):
        block = decoded_at(i)
        outs.append(st.push_samples({"block": block, "arrival_ms": (i + 1) * 80.0}))
    boxes = [b for o in outs for b in o.boxes]
    assert [b.box_index for b in boxes] == [0, 1, 2, 3]
    assert boxes[-1].end_ms == 400.0
    assert st.watermark_ms == 400.0
    # block availability follows actual arrival_ms (80ms packets -> arrival 80..400)
    assert boxes[0].available_at_ms == 160.0  # box 0 closes only when second packet shows coverage >=100


def test_real_a02_push_result_path_also_accepted_directly():
    from smartmuscle.acquisition import ClockFit, IngestConfig, IngestState, push_block

    a02_tests = Path(__file__).resolve().parents[1] / "A02"
    sys.path.insert(0, str(a02_tests))
    try:
        from _smb1_fixture import decoded_at
    finally:
        sys.path.remove(str(a02_tests))
    ing = IngestState(session_id="sess-le-2", clock=ClockFit.identity(),
                      config=IngestConfig(warmup_ms=0))
    st = DetectorState(mode="emg_imu_flex", session_id="sess-le-2", warmup_bins=0)
    boxes = []
    for i in range(5):
        pr = push_block(ing, decoded_at(i), arrival_ms=(i + 1) * 80.0)
        out = st.push_samples(pr)
        boxes.extend(out.boxes)
    assert [b.box_index for b in boxes] == [0, 1, 2, 3]
    assert st.watermark_ms == 400.0
