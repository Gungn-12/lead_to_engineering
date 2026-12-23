from __future__ import annotations

import numpy as np
import pytest

from smartmuscle.detection import (
    historical_postprocess,
    hysteresis_segments,
    mask_to_intervals,
    true_runs,
)


def _mask(n: int, runs):
    a = np.zeros(n, dtype=bool)
    for s, e in runs:
        a[s:e] = True
    return a


def test_historical_single_internal_hole_bridged_two_not_bridged():
    one = _mask(30, [(5, 25)])
    one[14] = False  # internal single-bin hole
    out = historical_postprocess(one)
    assert out[14] and true_runs(out) == [(5, 25)]
    two = one.copy()
    two[13] = two[14] = False  # internal two-bin hole
    out2 = historical_postprocess(two)
    assert not out2[13] and not out2[14]
    assert true_runs(out2) == [(5, 13), (15, 25)]


def test_historical_leading_and_trailing_holes_are_not_bridged():
    a = _mask(20, [(1, 19)])
    # leading hole a=0 (6 bins long) and trailing hole b=len must not be filled
    out = historical_postprocess(a)
    assert not out[0] and not out[19]
    assert true_runs(out) == [(1, 19)]
    b = _mask(20, [(0, 19)])
    outb = historical_postprocess(b)
    assert not outb[19]
    # leading/trailing negatives remain negative; the internal positive run stays
    assert bool(outb[0]) is True
    assert true_runs(outb) == [(0, 19)]


def test_historical_min_positive_run_five_kept_under_five_removed():
    a = _mask(30, [(2, 7), (10, 14), (16, 21), (24, 28)])
    out = historical_postprocess(a)
    assert true_runs(out) == [(2, 7), (16, 21)]
    # length 4 removed, length 5 kept (gaps are >1 bin so bridging does not interfere)
    assert (2, 7) in true_runs(out)
    assert (10, 14) not in true_runs(out)


def test_historical_bridge_runs_before_short_run_removal():
    # Two length-2 positives separated by a single internal negative become 5
    # only if bridging happens before the <5-bin removal (the original detect()).
    a = _mask(10, [(2, 4), (5, 7)])
    a[4] = False
    out = historical_postprocess(a)
    assert true_runs(out) == [(2, 7)]


def test_mask_to_intervals_half_open_ms_and_empty():
    a = _mask(20, [(0, 1), (3, 5)])
    assert mask_to_intervals(a, bin_ms=100.0) == [(0.0, 100.0), (300.0, 500.0)]
    assert mask_to_intervals(np.zeros(5, dtype=bool)) == []
    assert true_runs(np.zeros(5, dtype=bool)) == []


def test_hysteresis_segments_enter_exit_confirm_and_tail_preserved():
    p = np.array([0.1, 0.9, 0.9, 0.9, 0.2, 0.2, 0.1, 0.9, 0.9, 0.2, 0.2])
    segs = hysteresis_segments(p, enter=0.8, exit=0.3, confirm_frames=2)
    assert len(segs) == 2
    a, b = segs
    # first high streak starts at bin 1; enter confirmed at bin 2; exit confirmed at 5
    assert (a.start_index, a.end_index, a.enter_confirm_index, a.exit_confirm_index) == (1, 4, 2, 5)
    assert a.complete is True and abs(a.max_probability - 0.9) < 1e-15
    # tail entry requires its own 2 high frames, exit confirmed at bin 10 -> end 9
    assert (b.start_index, b.end_index, b.enter_confirm_index, b.exit_confirm_index) == (7, 9, 8, 10)
    assert b.complete is True
    # no short candidate gets deleted by an old <5-bin filter
    short = hysteresis_segments(np.array([0.95, 0.95, 0.1, 0.1]), enter=0.8, exit=0.3, confirm_frames=1)
    assert len(short) == 1 and short[0].end_index - short[0].start_index == 2
    # stream ending while active: keep the tail, mark incomplete
    tail = hysteresis_segments(np.array([0.9, 0.9, 0.9]), enter=0.8, exit=0.3, confirm_frames=2)
    assert len(tail) == 1 and tail[0].complete is False and tail[0].end_index == 3


def test_hysteresis_threshold_equality_semantics():
    # enter uses >= ; exit uses strictly <
    p = np.array([0.8, 0.8, 0.3, 0.3])
    segs = hysteresis_segments(p, enter=0.8, exit=0.3, confirm_frames=2)
    assert len(segs) == 1 and segs[0].complete is False  # p==exit never exits
    p2 = np.array([0.8, 0.8, 0.299999, 0.299999])
    segs2 = hysteresis_segments(p2, enter=0.8, exit=0.3, confirm_frames=2)
    assert len(segs2) == 1
    assert segs2[0].complete is True and segs2[0].end_index == 2
    assert segs2[0].exit_confirm_index == 3


def test_hysteresis_confirm_frames_controls_entry_and_waiting_high_does_not_emit():
    p = np.array([0.9, 0.9, 0.9, 0.1, 0.1, 0.1])
    one = hysteresis_segments(p, enter=0.8, exit=0.3, confirm_frames=1)
    three = hysteresis_segments(p, enter=0.8, exit=0.3, confirm_frames=4)
    assert one[0].start_index == 0 and one[0].end_index == 3
    assert three == []  # no 4 consecutive high bins -> no candidate
    # invalid threshold ordering rejected
    with pytest.raises(ValueError):
        hysteresis_segments(p, enter=0.2, exit=0.8, confirm_frames=1)
