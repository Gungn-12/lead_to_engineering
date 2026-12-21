"""Mode separation, cost composition and versioned config provenance."""

from __future__ import annotations

import pytest

from a15_helpers import side_event
from smartmuscle.coordination import (
    CoordinationInputError,
    pair_bilateral,
    parameter_provenance,
    read_config,
    resolve_limits,
)


def test_alternating_uses_chronological_turn_rule_not_synchronous_lag_or_iou():
    left = [
        side_event("left", 1, 0.0, length_ms=500.0),
        side_event("left", 2, 2_000.0, length_ms=500.0),
    ]
    right = [
        side_event("right", 1, 1_000.0, length_ms=500.0),
        side_event("right", 2, 3_000.0, length_ms=500.0),
    ]
    synchronous = pair_bilateral(left, right, "synchronous")
    assert synchronous.status == "unpaired"
    assert synchronous.matches == ()
    # 1000 ms lag and zero overlap are outside synchronous limits.
    assert all(
        u.reason == "no_compatible_counterpart_within_limits"
        for u in synchronous.unpaired
    )

    alternating = pair_bilateral(left, right, "alternating")
    assert alternating.mode == "alternating"
    assert alternating.status == "matched"
    assert [(m.left_id, m.right_id) for m in alternating.matches] == [
        ("L1", "R1"),
        ("L2", "R2"),
    ]
    assert all(m.cost == 0.0 and m.overlap_ms == 0.0 for m in alternating.matches)
    assert alternating.pairing_version != synchronous.pairing_version
    assert len(alternating.receipts) == 2
    assert all(
        "optional_alternating_round_parent" in item["payload"]["summary_suggestion"]
        for item in alternating.receipts
    )


def test_alternating_missing_counterpart_is_ambiguous_not_ordinal_hard_pair():
    left = [
        side_event("left", 1, 0.0, length_ms=500.0),
        side_event("left", 2, 2_000.0, length_ms=500.0),
        side_event("left", 3, 3_000.0, length_ms=500.0),
    ]
    right = [
        side_event("right", 1, 1_000.0, length_ms=500.0),
        side_event("right", 3, 4_000.0, length_ms=500.0),
    ]
    result = pair_bilateral(left, right, "alternating")
    assert result.status == "ambiguous"
    assert result.matches == ()
    assert (
        result.ambiguity["reason"] == "alternating_sequence_break_not_safely_pairable"
    )
    assert len(result.unpaired) == 5
    assert {item.reason for item in result.unpaired} == {
        "alternating_sequence_break_not_safely_pairable"
    }
    assert all(
        item["status"] == "pending" and len(item["payload"]["member_ids"]) == 1
        for item in result.receipts
    )


def test_alternating_overlap_or_wrong_declared_mode_blocks_instead_of_guessing():
    left = [side_event("left", 1, 0.0, length_ms=1_000.0)]
    right = [side_event("right", 1, 500.0, length_ms=1_000.0)]
    overlap = pair_bilateral(left, right, "alternating")
    assert overlap.status == "blocked"
    assert "alternating_turns_overlap_mode_suspect" in overlap.blocking_reasons
    assert overlap.matches == ()

    declared = pair_bilateral(
        [{**side_event("left", 1, 0.0, length_ms=500.0), "mode": "synchronous"}],
        [side_event("right", 1, 1_000.0, length_ms=500.0)],
        "alternating",
    )
    assert declared.status == "blocked"
    assert "declared_mode_mismatch" in declared.blocking_reasons
    assert declared.matches == ()


def test_match_cost_combines_normalized_time_deviation_and_interval_iou():
    left = side_event("left", 1, 1_000.0, length_ms=1_000.0)
    right = side_event("right", 1, 1_300.0, length_ms=1_000.0)
    result = pair_bilateral([left], [right])
    assert result.status == "matched"
    match = result.matches[0]
    assert match.lag_ms == pytest.approx(-300.0)
    assert match.overlap_ms == pytest.approx(700.0)
    assert match.iou == pytest.approx(700.0 / 1_300.0)
    expected_cost = 0.7 * (300.0 / 600.0) + 0.3 * (1.0 - 700.0 / 1_300.0)
    assert match.cost == pytest.approx(expected_cost)
    assert match.cost == pytest.approx(result.receipts[0]["payload"]["match_cost"])


def test_overlap_and_match_cost_caps_reject_even_when_onset_lag_is_short():
    left = side_event("left", 1, 1_000.0, length_ms=100.0)
    right = side_event("right", 1, 1_000.0, length_ms=10_000.0)
    # Lag is 0 but overlap IoU is 0.01, below the config proposal 0.15.
    default = pair_bilateral([left], [right])
    assert default.status == "unpaired"
    assert default.unpaired[0].reason == "no_compatible_counterpart_within_limits"
    relaxed = pair_bilateral([left], [right], limits={"min_overlap_iou": 0.0})
    assert relaxed.status == "matched"
    assert relaxed.matches[0].iou == pytest.approx(0.01)
    # The same low-overlap match can also be removed by the explicit cost cap.
    capped = pair_bilateral(
        [left], [right], limits={"min_overlap_iou": 0.0, "max_match_cost": 0.2}
    )
    assert capped.status == "unpaired"


def test_shipped_config_is_versioned_unfrozen_and_every_parameter_has_provenance():
    config = read_config()
    assert config["frozen"] is False
    assert config["config_version"] == "A15-CFG-B6-R1"
    provenance = parameter_provenance()
    assert len(provenance) == 10
    for name, item in provenance.items():
        assert isinstance(item["value"], (int, float))
        assert item["unit"] and item["source"]
        assert item["validation_status"] == "example_not_frozen"
    resolved = resolve_limits()
    assert resolved.config_version == config["config_version"]
    assert resolved.algorithm_version == config["algorithm_version"]
    for name in provenance:
        assert resolved.numeric_dict()[name] == pytest.approx(provenance[name]["value"])
    assert resolved.max_time_diff_ms == pytest.approx(600.0)
    assert resolved.skip_left_cost == resolved.skip_right_cost


def test_bad_limit_types_values_and_unknown_mode_raise_machine_readable_errors():
    left = [side_event("left", 1, 0.0)]
    right = [side_event("right", 1, 20.0)]
    for limits in (
        {"max_time_diff_ms": 0.0},
        {"min_overlap_iou": 1.1},
        {"ambiguity_margin": -0.1},
        {"max_match_cost": 1.5},
        {"max_time_diff_ms": float("nan")},
    ):
        with pytest.raises(CoordinationInputError) as caught:
            pair_bilateral(left, right, limits=limits)
        assert caught.value.code == "invalid_limit"
    with pytest.raises(CoordinationInputError) as caught:
        pair_bilateral(left, right, "simultaneous")
    assert caught.value.code == "invalid_mode"
