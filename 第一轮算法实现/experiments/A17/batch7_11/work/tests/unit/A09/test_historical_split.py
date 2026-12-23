"""A09-01: historical FLEX-gap split rule (500 ms subsegment bound)."""

from __future__ import annotations

import random

import pytest

from smartmuscle.repetitions import (
    RepetitionLedger,
    flex_gaps_from_intervals,
    historical_split_interval,
)
from a09_helpers import flex_for_gap, main_candidate


def test_taskbook_three_segments_from_two_gaps():
    gaps = flex_gaps_from_intervals([(0, 600), (800, 1500), (1700, 3000)])
    assert [(gap.start_ms, gap.end_ms) for gap in gaps] == [(600, 800), (1500, 1700)]
    result = historical_split_interval(0, 3000, gaps, min_subsegment_ms=500)
    assert result.segments == ((0.0, 600.0), (800.0, 1500.0), (1700.0, 3000.0))
    assert result.cuts == ((600.0, 800.0), (1500.0, 1700.0))


@pytest.mark.parametrize(
    "gap,expected",
    [
        ((500, 1500), ((0.0, 500.0), (1500.0, 2000.0))),  # both sides exactly 500 -> allowed
        ((500, 1500.001), ((0.0, 2000.0),)),  # right child 499.999 -> not cut
        ((500, 1501), ((0.0, 2000.0),)),  # right child 499 -> not cut
        ((499.999, 1500), ((0.0, 2000.0),)),  # left 499.999 -> not cut
        ((499, 1500), ((0.0, 2000.0),)),  # left 499 -> not cut
    ],
)
def test_exactly_500_ms_is_allowed_and_499_is_not(gap, expected):
    result = historical_split_interval(0, 2000, [gap], min_subsegment_ms=500)
    assert result.segments == expected


def test_right_boundary_500_exact_and_499_not():
    # [0,1500): gap (500,1000) leaves exactly 500 on both sides -> cut
    allowed = historical_split_interval(0, 1500, [(500, 1000)])
    assert allowed.segments == ((0.0, 500.0), (1000.0, 1500.0))
    # right child 499.999 -> no cut
    assert historical_split_interval(0, 1500, [(500, 1000.001)]).segments == ((0.0, 1500.0),)


def test_multiple_cuts_use_the_updated_left_anchor():
    gaps = [(600, 800), (900, 1100), (1500, 1700), (2000, 2200)]
    result = historical_split_interval(0, 3000, gaps, min_subsegment_ms=500)
    # after [0,600) the anchor is 800: the gap (900,1100) would leave only
    # 100 ms -> skipped; (1500,1700) leaves 700 ms -> cut; (2000,2200) skipped
    assert result.segments == ((0.0, 600.0), (800.0, 1500.0), (1700.0, 3000.0))
    assert result.cuts == ((600.0, 800.0), (1500.0, 1700.0))


def test_gap_order_in_input_does_not_matter_and_invalid_gaps_ignored():
    result = historical_split_interval(0, 3000, [(1500, 1700), (600, 800), (700, 700), (2500, 2600)])
    assert result.segments == ((0.0, 600.0), (800.0, 1500.0), (1700.0, 3000.0))


def test_500_ms_is_subsegment_bound_not_global_drop():
    # a 300 ms main segment without any gap is kept as one candidate
    result = historical_split_interval(0, 300, [], min_subsegment_ms=500)
    assert result.segments == ((0.0, 300.0),)
    # a 400 ms main with a qualifying gap (200 ms on each side) is likewise kept whole
    assert historical_split_interval(0, 400, [(150, 250)]).segments == ((0.0, 400.0),)


def test_adjacent_flex_interval_gaps_only_positive_gaps():
    gaps = flex_gaps_from_intervals([(0, 500), (400, 800), (1000, 1200), (1000, 1400)])
    assert [(g.start_ms, g.end_ms) for g in gaps] == [(800.0, 1000.0)]


def reference_split(main, helpers):
    """Inline copy of 复算长段拆分.py::split (only for differential testing)."""

    gaps = sorted(
        (t, u) for seq in helpers for (_, t), (u, _) in zip(seq, seq[1:]) if t < u
    )
    result = []
    for a, b in main:
        for t, u in gaps:
            if a + 500 <= t < u <= b - 500:
                result.append((a, t))
                a = u
        result.append((a, b))
    return sorted(result)


def test_differential_against_reference_script_semantics_on_random_cases():
    rng = random.Random(20261220)
    for _ in range(200):
        main = []
        for _ in range(rng.randint(1, 3)):
            a = rng.randint(0, 2000)
            main.append((a, a + rng.randint(100, 3000)))
        helpers = []
        for _ in range(rng.randint(1, 3)):
            seq = []
            t = 0
            for _ in range(rng.randint(1, 5)):
                t += rng.randint(50, 700)
                end = t + rng.randint(30, 700)
                seq.append((t, end))
                t = end
            helpers.append(seq)
        gaps = []
        for seq in helpers:
            gaps.extend(flex_gaps_from_intervals(seq))
        ours = []
        for a, b in main:
            ours.extend(historical_split_interval(a, b, gaps).segments)
        assert sorted(ours) == reference_split(main, helpers)


def test_ledger_historical_branch_splits_into_three_children():
    ledger = RepetitionLedger(session_id="sess-hist", set_id="set-hist", branch="historical")
    flex = flex_for_gap(600, 800)
    # build the three-segment helper from the taskbook case
    from a09_helpers import flex_segments

    flex = flex_segments([(0, 600), (800, 1500), (1700, 3000)])
    result = ledger.ingest_candidates(main=[main_candidate("m-long", 0, 3000)], flex=flex)
    assert [(e.start_ms, e.end_ms) for e in result.events] == [
        (0.0, 600.0),
        (800.0, 1500.0),
        (1700.0, 3000.0),
    ]
    assert result.counts.completed_roundtrip == 3
    assert result.counts.event_units == 3
    # parent is superseded, uncountable, and targets the three children
    parent = ledger.history_events("rep-m-long")[-1]
    assert parent.status == "superseded"
    assert parent.countable is False
    assert parent.replaced_by == ("rep-m-long-s1", "rep-m-long-s2", "rep-m-long-s3")
    assert parent.rest_intervals == ((600.0, 800.0), (1500.0, 1700.0))
    assert all(child.supersedes == ("rep-m-long",) for child in result.events)
    assert result.new_replacements[0].rest_intervals == ((600.0, 800.0), (1500.0, 1700.0))
    assert result.new_replacements[0].branch == "historical"


def test_ledger_historical_branch_ignores_deployment_evidence():
    """The historical branch is reproducible regression only (no protections)."""

    from a09_helpers import flex_evidence

    ledger = RepetitionLedger(session_id="sess-hist", set_id="set-hist", branch="historical")
    result = ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)],
        flex=flex_for_gap(600, 800),
        evidence=[flex_evidence("top_hold", interval=(600, 800))],
    )
    assert result.counts.completed_roundtrip == 2
    assert all(e.split_branch == "historical" for e in result.events)


def test_min_subsegment_comes_from_config_not_hardcoded():
    from dataclasses import replace

    from smartmuscle.repetitions import RepetitionConfig

    config = replace(RepetitionConfig(), min_subsegment_ms=600.0)
    ledger = RepetitionLedger(session_id="s", set_id="t", config=config, branch="historical")
    # gap 600-800 leaves 600 on the left (allowed) but the right side is 2200 (fine)
    assert ledger.ingest_candidates(
        main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(600, 800)
    ).counts.completed_roundtrip == 2
    # a gap at 550 leaves 550 < 600 -> no cut
    ledger2 = RepetitionLedger(session_id="s", set_id="t", config=config, branch="historical")
    assert ledger2.ingest_candidates(
        main=[main_candidate("m", 0, 3000)], flex=flex_for_gap(550, 800)
    ).counts.completed_roundtrip == 1
