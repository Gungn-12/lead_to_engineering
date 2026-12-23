"""A14 fatigue-candidate helper normalisation and threshold tests."""

from __future__ import annotations

from dataclasses import replace


from smartmuscle.performance import (
    load_config,
    normalize_confounders,
    normalize_mdf_trend,
)
from smartmuscle.performance.candidate import decide_fatigue_candidate


def test_normalize_mdf_trend_derives_direction_from_delta_and_aliases():
    assert normalize_mdf_trend(None) is None
    down = normalize_mdf_trend({"delta": -5.0, "metric_key": "mdf_hz", "unit": "Hz"})
    assert down is not None and down["direction"] == "down" and down["delta"] == -5.0
    up = normalize_mdf_trend({"delta": 3.0})
    assert up["direction"] == "up"
    flat = normalize_mdf_trend({"delta": 0.0})
    assert flat["direction"] == "flat"
    assert normalize_mdf_trend({"direction": "declining"})["direction"] == "down"
    assert normalize_mdf_trend({"trend": "up"})["direction"] == "up"
    assert normalize_mdf_trend({"direction": "stable"})["direction"] == "flat"


def test_normalize_mdf_trend_reports_conflict_or_missing_direction():
    conflict = normalize_mdf_trend({"direction": "down", "delta": 5.0})
    assert conflict["status"] == "unavailable"
    assert conflict["reason"] == "mdf_trend_direction_conflict"
    missing = normalize_mdf_trend({"metric_key": "mdf_hz", "status": "available"})
    assert missing["status"] == "unavailable"
    assert missing["reason"] == "mdf_direction_missing"
    unavailable = normalize_mdf_trend({"status": "unavailable", "reason": "window_too_short"})
    assert unavailable["status"] == "unavailable"
    assert unavailable["reason"] == "window_too_short"
    invalid = normalize_mdf_trend({"direction": "maybe"})
    assert invalid["status"] == "unavailable"
    assert invalid["reason"] == "mdf_direction_invalid"


def test_normalize_confounders_accepts_bool_and_tokens_and_tracks_missing():
    ok = normalize_confounders(
        {"load": True, "rom": "matched", "target_tempo": "same", "electrode_contact": "clean", "joint_angle": "controlled"}
    )
    assert ok["controlled_all"] is True
    assert len(ok["controlled"]) == 5

    missing = normalize_confounders({"load": True})
    assert missing["controlled_all"] is None
    assert set(missing["missing"]) == {"rom", "target_tempo", "electrode_contact", "joint_angle"}

    changed = normalize_confounders(
        {"load": "changed", "rom": "matched", "target_tempo": "same", "electrode_contact": "clean", "joint_angle": "controlled"}
    )
    assert changed["controlled_all"] is False
    assert changed["not_controlled"] == ["load"]

    assert normalize_confounders(None)["controlled_all"] is None


def _velocity_result(loss=20.0, status="available"):
    return {"status": status, "velocity_loss_pct": loss, "reason": None}


def _mdf(direction="down", delta=-5.0):
    return {
        "metric_key": "mdf_hz",
        "unit": "Hz",
        "direction": direction,
        "delta": delta,
        "comparable": True,
        "emg_clean": True,
        "status": "available",
    }


def _confounders():
    return {key: "controlled" for key in ("load", "rom", "target_tempo", "electrode_contact", "joint_angle")}


def test_decide_fatigue_candidate_threshold_comes_from_config():
    cfg = load_config()
    candidate = decide_fatigue_candidate(
        _velocity_result(20.0),
        _mdf(),
        emg_clean=True,
        confounders=_confounders(),
        comparable=True,
        config=cfg,
    )
    assert candidate.status == "candidate"

    strict = replace(cfg, fatigue_candidate_min_velocity_loss_pct=25.0)
    blocked = decide_fatigue_candidate(
        _velocity_result(20.0),
        _mdf(),
        emg_clean=True,
        confounders=_confounders(),
        comparable=True,
        config=strict,
    )
    assert blocked.status == "evidence_conflict"
    assert blocked.reason == "mdf_decline_without_velocity_loss"
    assert blocked.velocity_loss_threshold_pct == 25.0


def test_decide_fatigue_candidate_never_claims_when_evidence_is_missing():
    missing_velocity = decide_fatigue_candidate(None, _mdf(), comparable=True)
    assert missing_velocity.status == "not_assessed"
    assert missing_velocity.reason == "velocity_loss_missing"

    unavailable_velocity = decide_fatigue_candidate(
        {"status": "unavailable", "velocity_loss_pct": None, "reason": "invalid_ref_velocity"},
        _mdf(),
        comparable=True,
    )
    assert unavailable_velocity.status == "not_assessed"
    assert unavailable_velocity.reason == "invalid_ref_velocity"

    no_mdf = decide_fatigue_candidate(_velocity_result(), None, comparable=True)
    assert no_mdf.status == "not_assessed"
    assert no_mdf.reason == "mdf_trend_missing"

    not_comparable = decide_fatigue_candidate(
        _velocity_result(), _mdf(), emg_clean=True, confounders=_confounders(), comparable=False
    )
    assert not_comparable.status == "inconclusive"
    assert not_comparable.reason == "not_comparable"

    unclean = decide_fatigue_candidate(
        _velocity_result(), _mdf(), emg_clean=False, confounders=_confounders(), comparable=True
    )
    assert unclean.status == "emg_joint_paused"

    mdf_not_comparable = decide_fatigue_candidate(
        _velocity_result(),
        {**_mdf(), "comparable": None},
        emg_clean=True,
        confounders=_confounders(),
        comparable=True,
    )
    assert mdf_not_comparable.status == "inconclusive"
    assert mdf_not_comparable.reason == "mdf_comparability_unknown"
