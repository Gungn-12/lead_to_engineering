from __future__ import annotations

import json

import numpy as np
import pytest

from smartmuscle.detection import (
    DetectorState,
    DetectorStateError,
    flush,
)
from _helpers import (
    SequenceEstimator,
    fake_rest,
    make_bin_chunk,
    make_detector_model,
)


def _make_state(probs, **kw):
    model = make_detector_model("emg", probabilities=probs, **kw)
    return DetectorState(model=model, session_id="sess-test", warmup_bins=0,
                         rest_reference=fake_rest())


def _feed(state, n, mode="emg"):
    return [state.push_samples(make_bin_chunk(k, mode=mode, session_id="sess-test",
                                               message_id=f"m{k}")) for k in range(n)]


def test_hysteresis_emits_exact_intervals_and_pending_transitions():
    probs = [0.1, 0.9, 0.9, 0.9, 0.2, 0.2, 0.1, 0.9, 0.9, 0.2, 0.2]
    st = _make_state(probs)
    outs = _feed(st, len(probs))
    assert [len(o.candidates) for o in outs] == [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    c1 = outs[5].candidates[0]
    c2 = outs[10].candidates[0]
    assert (c1.start_ms, c1.end_ms) == (100.0, 400.0)
    assert (c2.start_ms, c2.end_ms) == (700.0, 900.0)
    assert c1.complete and c2.complete
    assert c1.score == pytest.approx(0.9) and c2.score == pytest.approx(0.9)
    assert c1.available_at_ms == 600.0 and c1.onset_available_at_ms == 300.0
    assert c1.reason == "hysteresis_exit_confirmed"
    assert st.pending is None
    assert st._machine_state == "rest"
    # per-box state transitions: box 2 confirms enter; box 5 confirms exit/rest
    assert outs[0].boxes[0].state == "prep"
    assert outs[1].boxes[0].state == "prep"
    assert outs[2].boxes[0].state == "active"
    assert outs[5].boxes[0].state == "rest"
    assert outs[1].pending is not None and outs[1].pending["kind"] == "enter_confirmation"
    assert outs[2].pending is not None and outs[2].pending["kind"] == "active_candidate"
    assert outs[2].pending["start_ms"] == 100.0
    assert outs[5].pending is None


def test_threshold_equality_enter_ge_exit_strict_and_flush_incomplete_tail():
    st = _make_state([0.8, 0.8, 0.3, 0.3], enter=0.8, exit=0.3, confirm_frames=2)
    outs = _feed(st, 4)
    assert [len(o.candidates) for o in outs] == [0, 0, 0, 0]
    # p==exit never exits; tail is still usable but marked incomplete at flush
    f = flush(st)
    assert len(f.candidates) == 1
    c = f.candidates[0]
    assert (c.start_ms, c.end_ms, c.complete, c.status) == (0.0, 400.0, False, "flushed")
    assert f.coverage_complete is True and f.complete is False
    assert f.pending is None
    assert st.flushed
    with pytest.raises(DetectorStateError):
        st.push_samples(make_bin_chunk(4, "emg"))
    # strict below exit does confirm
    st2 = _make_state([0.8, 0.8, 0.2999, 0.2999], enter=0.8, exit=0.3, confirm_frames=2)
    outs2 = _feed(st2, 4)
    assert len(outs2[3].candidates) == 1
    assert (outs2[3].candidates[0].start_ms, outs2[3].candidates[0].end_ms) == (0.0, 200.0)
    assert outs2[3].candidates[0].complete
    assert flush(st2).candidates == ()


def test_short_activity_candidate_is_kept_not_filtered_by_old_5bin_rule():
    st = _make_state([0.95, 0.95, 0.1, 0.1], enter=0.8, exit=0.3, confirm_frames=1)
    outs = _feed(st, 4)
    c = outs[2].candidates[0]
    assert (c.start_ms, c.end_ms) == (0.0, 200.0)
    assert c.n_bins == 2 and c.complete is True
    assert len(c.to_dict()) > 0


def test_prefix_outputs_are_identical_under_different_future_suffixes():
    prefix = [0.1, 0.9, 0.9, 0.9, 0.2, 0.2, 0.9, 0.9]
    suffix_a = [0.9, 0.2, 0.2, 0.1]
    suffix_b = [0.1, 0.1, 0.1, 0.1]
    st_a = _make_state(prefix + suffix_a)
    st_b = _make_state(prefix + suffix_b)
    pre_a = [o.to_dict() for o in _feed(st_a, len(prefix))]
    pre_b = [o.to_dict() for o in _feed(st_b, len(prefix))]
    assert pre_a == pre_b
    frozen = json.dumps(pre_a, sort_keys=True)
    # The prefix has one completed candidate and one still-open candidate.
    assert sum(len(o["candidates"]) for o in pre_a) == 1
    assert pre_a[-1]["pending"]["kind"] == "active_candidate"
    # feed suffix using the same box indices (continue state)
    outs_a2 = [st_a.push_samples(make_bin_chunk(k, "emg", session_id="sess-test",
                                                  message_id=f"m{k}"))
               for k in range(len(prefix), len(prefix) + len(suffix_a))]
    outs_b2 = [st_b.push_samples(make_bin_chunk(k, "emg", session_id="sess-test",
                                                  message_id=f"m{k}"))
               for k in range(len(prefix), len(prefix) + len(suffix_b))]
    # The already-emitted prefix messages remain byte-for-byte the frozen originals.
    assert json.dumps(pre_a, sort_keys=True) == frozen
    assert st_a.pending is None and st_b.pending is None
    # Different futures produce different candidate ends; prefix is not revised.
    ca = [c for o in outs_a2 for c in o.candidates]
    cb = [c for o in outs_b2 for c in o.candidates]
    assert len(ca) == 1 and len(cb) == 1
    assert ca[0].end_ms != cb[0].end_ms


def test_path_switch_interrupts_pending_candidate_and_resets_segment():
    old = make_detector_model("emg", probabilities=[0.9, 0.9, 0.9, 0.9, 0.9])
    st = DetectorState(model=old, session_id="sess-test", warmup_bins=0,
                       rest_reference=fake_rest())
    _feed(st, 2)
    assert st.pending is not None and st.pending["kind"] == "active_candidate"
    new = make_detector_model("imu", probabilities=[0.1, 0.1, 0.1])
    cs = st.switch_mode("imu", new_model=new)
    assert len(cs) == 1
    assert cs[0].complete is False and cs[0].reason == "path_switch"
    assert (cs[0].start_ms, cs[0].end_ms) == (0.0, 200.0)
    assert st.mode == "imu" and st.model is new and st.pending is None
    seg = st.snapshot()["segment_id"]
    o = st.push_samples(make_bin_chunk(0, "imu", session_id="sess-test",
                                        message_id="post-switch-0"))
    assert seg >= 1
    assert len(o.boxes) == 1 and o.boxes[0].probability is not None
    assert o.boxes[0].probability == pytest.approx(0.1)


def test_offline_model_rejected_by_streaming_state():
    from smartmuscle.detection import OFFLINE_BASELINE

    m = make_detector_model("emg", probabilities=[0.1])
    m.profile = OFFLINE_BASELINE
    with pytest.raises(DetectorStateError) as ei:
        DetectorState(model=m, session_id="s", warmup_bins=0, rest_reference=fake_rest())
    assert ei.value.code == "offline_model_not_streamable"


class _RecordingEstimator:
    classes_ = np.array([0, 1])

    def __init__(self):
        self.seen = []

    def predict_proba(self, X):
        a = np.asarray(X, dtype=np.float64).copy()
        self.seen.append(a)
        p = 0.1
        return np.asarray([[1.0 - p, p]], dtype=float).repeat(len(a), axis=0)


def test_flex_negative_polarity_flips_raw_flex_to_canonical_features():
    vals = np.array([1010.0, 1020.0, 1030.0, 1020.0, 1010.0])
    e1 = _RecordingEstimator()
    m1 = make_detector_model("flex", estimator=e1, warmup_bins=0)
    s1 = DetectorState(model=m1, session_id="s", warmup_bins=0,
                       rest_reference=fake_rest(), flex_polarity=1)
    s1.push_samples(make_bin_chunk(0, "flex", session_id="s",
                                   values_by_channel={"flex": vals}, message_id="f1"))
    e2 = _RecordingEstimator()
    m2 = make_detector_model("flex", estimator=e2, warmup_bins=0)
    s2 = DetectorState(model=m2, session_id="s", warmup_bins=0,
                       rest_reference=fake_rest(), flex_polarity=-1)
    s2.push_samples(make_bin_chunk(0, "flex", session_id="s",
                                   values_by_channel={"flex": -vals}, message_id="f2"))
    assert len(e1.seen) == 1 and len(e2.seen) == 1
    assert np.array_equal(e1.seen[0], e2.seen[0])
    with pytest.raises(DetectorStateError) as ei:
        DetectorState(mode="flex", session_id="s", warmup_bins=0,
                      rest_reference=fake_rest(), flex_polarity=0)
    assert ei.value.code == "invalid_flex_polarity"
