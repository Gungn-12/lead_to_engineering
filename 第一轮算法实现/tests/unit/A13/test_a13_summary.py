"""summarize_rom: denominators, conservation, duplicates and failed attempts."""

from __future__ import annotations

import pytest

from a13_helpers import curl_series, full_target, rep
from smartmuscle.vision import VisionInputError, assess_rom, extract_trajectory, summarize_rom


def _twelve_rep_results():
    amplitudes = [(45.0, 165.0)] * 12
    amplitudes[2] = (75.0, 165.0)
    amplitudes[7] = (75.0, 165.0)
    frames = curl_series(amplitudes, occluded_cycles=[5])
    traj = extract_trajectory(frames, "side", "right")
    results = [
        assess_rom(rep(f"rep-{i}", i * 1200.0, (i + 1) * 1200.0), full_target(), traj)
        for i in range(12)
    ]
    return results


def test_12_reps_9_achieved_2_short_1_occluded_gives_9_11_and_11_12():
    results = _twelve_rep_results()
    statuses = [r.status for r in results]
    assert statuses.count("achieved") == 9
    assert statuses.count("below_target") == 2
    assert statuses.count("unknown") == 1
    assert results[5].reason == "visual_occluded"

    summary = summarize_rom(results)
    assert summary.total_roundtrips == 12
    assert summary.achieved == 9
    assert summary.below_target == 2
    assert summary.unknown == 1
    assert summary.judgeable == 11
    assert summary.achieved_rate == pytest.approx(9.0 / 11.0)
    assert summary.coverage == pytest.approx(11.0 / 12.0)
    assert summary.fractions == {"achieved_rate": "9/11", "coverage": "11/12"}
    assert summary.conservation_ok is True
    assert summary.reason is None
    assert summary.failed_attempts == 0
    assert summary.non_target == 0
    assert summary.duplicates_merged == 0
    assert summary.by_action["curl"]["total_roundtrips"] == 12
    assert summary.by_side["right"]["achieved"] == 9


def test_failed_attempts_do_not_change_the_denominator():
    results = _twelve_rep_results()
    base = summarize_rom(results)
    attempts = [
        {"rep_id": f"attempt-{i}", "count_class": "failed_attempt", "action": "curl",
         "variant": "full", "side": "right"}
        for i in range(2)
    ]
    summary = summarize_rom(list(results) + attempts)
    assert summary.total_roundtrips == base.total_roundtrips == 12
    assert summary.judgeable == base.judgeable == 11
    assert summary.achieved == 9 and summary.below_target == 2 and summary.unknown == 1
    assert summary.achieved_rate == base.achieved_rate
    assert summary.coverage == base.coverage
    assert summary.failed_attempts == 2
    assert summary.non_target == 0
    assert summary.results_seen == 14
    assert summary.unique_items == 14
    assert summary.duplicates_merged == 0


def test_same_definite_rep_from_two_sources_is_counted_once():
    results = _twelve_rep_results()
    base = summarize_rom(results)
    duplicate = results[0].to_dict()
    duplicate["source_ids"] = ["camera-2"]
    summary = summarize_rom(list(results) + [duplicate])
    assert summary.total_roundtrips == 12
    assert summary.achieved == 9
    assert summary.achieved_rate == pytest.approx(9.0 / 11.0)
    assert summary.coverage == pytest.approx(11.0 / 12.0)
    assert summary.duplicates_merged == 1
    assert summary.duplicate_conflicts == 0
    assert summary.results_seen == 13
    assert summary.unique_items == 12
    assert summary.conservation_ok is True
    assert base.total_roundtrips == 12


def test_all_occluded_gives_coverage_zero_and_null_achieved_rate():
    results = [
        {"rep_id": f"occ-{i}", "count_class": "unknown", "reason": "visual_occluded",
         "action": "curl", "variant": "full", "side": "right"}
        for i in range(12)
    ]
    summary = summarize_rom(results)
    assert summary.total_roundtrips == 12
    assert summary.judgeable == 0
    assert summary.unknown == 12
    assert summary.coverage == 0.0
    assert summary.achieved_rate is None
    assert summary.reason == "no_judgable_reps"
    assert summary.reasons["achieved_rate"] == "no_judgable_reps"
    assert summary.reasons["coverage"] is None
    assert summary.conservation_ok is True
    assert summary.fractions == {"achieved_rate": None, "coverage": "0/12"}


def test_no_roundtrips_gives_null_for_both_rates():
    empty = summarize_rom([])
    assert empty.total_roundtrips == 0
    assert empty.coverage is None
    assert empty.achieved_rate is None
    assert empty.reason == "no_reps"
    assert empty.reasons == {"coverage": "no_reps", "achieved_rate": "no_reps"}
    assert empty.conservation_ok is True

    only_attempt = summarize_rom(
        [{"rep_id": "attempt-1", "count_class": "failed_attempt", "action": "curl"}]
    )
    assert only_attempt.total_roundtrips == 0
    assert only_attempt.coverage is None and only_attempt.achieved_rate is None
    assert only_attempt.failed_attempts == 1
    assert only_attempt.reason == "no_reps"

    only_non_target = summarize_rom(
        [{"rep_id": "nt-1", "count_class": "non_target", "action": "curl"}]
    )
    assert only_non_target.total_roundtrips == 0
    assert only_non_target.non_target == 1
    assert only_non_target.coverage is None


def test_conflicting_two_source_outcomes_become_one_conservative_unknown():
    results = [
        {"rep_id": "rep-1", "count_class": "achieved", "source_ids": ["camera-1"],
         "action": "curl", "variant": "full", "side": "right"},
        {"rep_id": "rep-1", "count_class": "below_target", "source_ids": ["camera-2"],
         "action": "curl", "variant": "full", "side": "right"},
    ]
    summary = summarize_rom(results)
    assert summary.total_roundtrips == 1
    assert summary.unknown == 1
    assert summary.achieved == 0
    assert summary.below_target == 0
    assert summary.judgeable == 0
    assert summary.coverage == 0.0
    assert summary.achieved_rate is None
    assert summary.duplicate_conflicts == 1
    assert summary.duplicates_merged == 1
    assert summary.conservation_ok is True


def test_items_without_rep_id_are_deduplicated_by_interval_identity():
    shared = {
        "session_id": "s", "set_id": "set", "side": "right",
        "start_ms": 0.0, "end_ms": 1200.0,
        "count_class": "achieved", "action": "curl", "variant": "full",
    }
    other = dict(shared, end_ms=2400.0, start_ms=1200.0)
    summary = summarize_rom([shared, dict(shared, source_ids=["cam2"]), other])
    assert summary.total_roundtrips == 2
    assert summary.achieved == 2
    assert summary.duplicates_merged == 1
    assert summary.duplicate_conflicts == 0


def test_summary_accepts_to_dict_mappings_and_aliases():
    summary = summarize_rom(
        [
            {"rep_id": "a", "status": "achieved"},
            {"rep_id": "b", "count_class": "below"},
            {"rep_id": "c", "status": "unavailable", "reason": "visual_occluded"},
            {"rep_id": "d", "outcome": "failed_attempt"},
        ]
    )
    assert summary.total_roundtrips == 3
    assert summary.achieved == 1 and summary.below_target == 1 and summary.unknown == 1
    assert summary.failed_attempts == 1
    assert summary.achieved_rate == pytest.approx(0.5)
    assert summary.coverage == pytest.approx(2.0 / 3.0)


def test_bad_results_raise_stable_codes():
    with pytest.raises(VisionInputError) as exc:
        summarize_rom([{"count_class": "achieved"}])
    assert exc.value.code == "result_missing_identity"
    with pytest.raises(VisionInputError) as exc:
        summarize_rom([{"rep_id": "x", "count_class": "maybe"}])
    assert exc.value.code == "invalid_count_class"
    with pytest.raises(VisionInputError) as exc:
        summarize_rom([object()])
    assert exc.value.code == "invalid_result"
