"""Multi-evidence fatigue-candidate gating (never a fatigue percentage).

The design allows a *Fatigue Candidate State* only when

* the same-condition velocity reference is comparable and available;
* signed velocity loss rises above the configured gate;
* the same-phase EMG MDF trend declines;
* EMG is clean and the five confounders (load, ROM, target tempo, electrode
  contact, joint angle) are explicitly reported as controlled.

Anything missing is ``inconclusive`` / ``not_assessed``; opposing directions
are ``evidence_conflict``.  The raw velocity loss and MDF direction are always
reported alongside.  No fatigue percentage is ever produced.
"""

from __future__ import annotations

from typing import Any, Mapping

from .config import PerformanceConfig, load_config
from .errors import PerformanceInputError
from .types import FatigueCandidate
from .util import get_field, is_number

REQUIRED_CONFOUNDERS = ("load", "rom", "target_tempo", "electrode_contact", "joint_angle")

_DIRECTION_ALIASES = {
    "down": "down",
    "decrease": "down",
    "decreased": "down",
    "decreasing": "down",
    "decline": "down",
    "declining": "down",
    "negative": "down",
    "lower": "down",
    "up": "up",
    "increase": "up",
    "increased": "up",
    "increasing": "up",
    "rise": "up",
    "rising": "up",
    "positive": "up",
    "higher": "up",
    "flat": "flat",
    "stable": "flat",
    "unchanged": "flat",
    "same": "flat",
    "zero": "flat",
}

_CONTROLLED_TOKENS = {
    "controlled",
    "control",
    "matched",
    "match",
    "same",
    "clean",
    "ok",
    "pass",
    "passed",
    "stable",
    "identical",
    "true",
    "yes",
    "1",
}

_NOT_CONTROLLED_TOKENS = {
    "changed",
    "change",
    "mismatch",
    "mismatched",
    "different",
    "not_controlled",
    "uncontrolled",
    "unmatched",
    "fail",
    "failed",
    "false",
    "no",
    "0",
}


def normalize_mdf_trend(raw: Any) -> dict[str, Any] | None:
    """Normalize the caller's A07 MDF-trend evidence (read-only copy)."""

    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise PerformanceInputError("invalid_mdf_trend", "mdf_trend must be a mapping")
    status = str(raw.get("status", "available"))
    base = {
        "status": status,
        "reason": raw.get("reason"),
        "direction": None,
        "delta": None,
        "metric_key": raw.get("metric_key"),
        "unit": raw.get("unit"),
        "phase": raw.get("phase"),
        "quality": float(raw["quality"]) if is_number(raw.get("quality")) else None,
        "comparable": raw.get("comparable") if isinstance(raw.get("comparable"), bool) else None,
        "emg_clean": raw.get("emg_clean") if isinstance(raw.get("emg_clean"), bool) else None,
        "source_ids": tuple(str(x) for x in (raw.get("source_ids") or ())),
    }
    if status != "available":
        base["reason"] = str(raw.get("reason") or f"mdf_trend_{status}")
        return base

    raw_direction = raw.get("direction", raw.get("trend"))
    direction: str | None = None
    if raw_direction is not None:
        if not isinstance(raw_direction, str) or raw_direction.strip().lower() not in _DIRECTION_ALIASES:
            base["status"] = "unavailable"
            base["reason"] = "mdf_direction_invalid"
            return base
        direction = _DIRECTION_ALIASES[raw_direction.strip().lower()]

    raw_delta = raw.get("delta", raw.get("delta_hz", raw.get("change")))
    delta: float | None = None
    if raw_delta is not None:
        if not is_number(raw_delta):
            raise PerformanceInputError("invalid_mdf_trend", "mdf_trend.delta must be a finite number")
        delta = float(raw_delta)
        if direction is None:
            if delta < 0:
                direction = "down"
            elif delta > 0:
                direction = "up"
            else:
                direction = "flat"
        else:
            derived = "down" if delta < 0 else "up" if delta > 0 else "flat"
            if derived != direction:
                base["status"] = "unavailable"
                base["reason"] = "mdf_trend_direction_conflict"
                base["direction"] = direction
                base["delta"] = delta
                return base

    if direction is None:
        base["status"] = "unavailable"
        base["reason"] = "mdf_direction_missing"
        return base

    base["direction"] = direction
    base["delta"] = delta
    return base


def normalize_confounders(confounders: Any) -> dict[str, Any]:
    """Return ``controlled``/``missing``/``not_controlled`` lists."""

    if confounders is None:
        return {
            "controlled": [],
            "missing": list(REQUIRED_CONFOUNDERS),
            "not_controlled": [],
            "controlled_all": None,
        }
    if not isinstance(confounders, Mapping):
        raise PerformanceInputError("invalid_confounders", "confounders must be a mapping")

    controlled: list[str] = []
    missing: list[str] = []
    not_controlled: list[str] = []
    for key in REQUIRED_CONFOUNDERS:
        if key not in confounders or confounders[key] is None:
            missing.append(key)
            continue
        value = confounders[key]
        if isinstance(value, bool):
            ok = value
        elif isinstance(value, str):
            token = value.strip().lower()
            if token in _CONTROLLED_TOKENS:
                ok = True
            elif token in _NOT_CONTROLLED_TOKENS:
                ok = False
            else:
                ok = False
        elif isinstance(value, Mapping):
            state = str(value.get("status", value.get("state", ""))).strip().lower()
            ok = state in _CONTROLLED_TOKENS or value.get("controlled") is True
        else:
            ok = False
        if ok:
            controlled.append(key)
        else:
            not_controlled.append(key)

    all_ok: bool | None
    if missing:
        all_ok = None if not not_controlled else False
    elif not_controlled:
        all_ok = False
    else:
        all_ok = True
    return {
        "controlled": controlled,
        "missing": missing,
        "not_controlled": not_controlled,
        "controlled_all": all_ok,
    }


def decide_fatigue_candidate(
    velocity: Any,
    mdf_trend: Any = None,
    *,
    emg_clean: bool | None = None,
    confounders: Any = None,
    comparable: bool | None = None,
    comparable_reason: str | None = None,
    active_slowdown: bool = False,
    config: PerformanceConfig | None = None,
) -> FatigueCandidate:
    """Combine one signed velocity loss with same-phase MDF evidence."""

    cfg = config or load_config()
    threshold = float(cfg.fatigue_candidate_min_velocity_loss_pct)

    def _fail(status: str, reason: str, **extra: Any) -> FatigueCandidate:
        return FatigueCandidate(
            status=status,
            reason=reason,
            reasons=(reason,),
            active_slowdown=bool(active_slowdown),
            comparable=comparable,
            emg_clean=emg_clean,
            velocity_loss_threshold_pct=threshold,
            **extra,
        )

    if velocity is None:
        return _fail("not_assessed", "velocity_loss_missing")

    velocity_status = get_field(velocity, "status", None)
    raw_vl = get_field(velocity, "velocity_loss_pct", None)
    vl_pct = float(raw_vl) if is_number(raw_vl) else None
    if velocity_status != "available" or vl_pct is None:
        reason = get_field(velocity, "reason", None) or "velocity_loss_unavailable"
        return _fail("not_assessed", str(reason), velocity_loss_pct=vl_pct)

    mdf = normalize_mdf_trend(mdf_trend)
    if mdf is None:
        return _fail("not_assessed", "mdf_trend_missing", velocity_loss_pct=vl_pct)
    if mdf.get("status") != "available":
        return _fail(
            "not_assessed",
            str(mdf.get("reason") or "mdf_trend_unavailable"),
            velocity_loss_pct=vl_pct,
            mdf_direction=mdf.get("direction"),
            mdf_delta=mdf.get("delta"),
            mdf_metric_key=mdf.get("metric_key"),
            mdf_unit=mdf.get("unit"),
        )

    mdf_direction = mdf.get("direction")
    mdf_delta = mdf.get("delta")
    velocity_rising = vl_pct >= threshold
    mdf_down = mdf_direction == "down"

    base_extra = {
        "velocity_loss_pct": vl_pct,
        "mdf_direction": mdf_direction,
        "mdf_delta": mdf_delta,
        "mdf_metric_key": mdf.get("metric_key"),
        "mdf_unit": mdf.get("unit"),
    }

    if not velocity_rising and not mdf_down:
        reason = (
            "active_slowdown_velocity_stable"
            if active_slowdown
            else "velocity_loss_below_threshold"
        )
        if not velocity_rising and not active_slowdown:
            reason = "velocity_loss_below_threshold"
        return _fail("not_supported", reason, **base_extra)

    if velocity_rising != mdf_down:
        reason = (
            "velocity_loss_without_mdf_decline"
            if velocity_rising
            else "mdf_decline_without_velocity_loss"
        )
        return _fail("evidence_conflict", reason, **base_extra)

    # Both directions point to the candidate; every confounder gate must pass.
    if comparable is not True:
        return _fail(
            "inconclusive",
            comparable_reason or "not_comparable",
            **base_extra,
        )

    resolved_emg_clean = emg_clean
    if resolved_emg_clean is None and mdf.get("emg_clean") is not None:
        resolved_emg_clean = mdf.get("emg_clean")
    if resolved_emg_clean is False:
        return _fail("emg_joint_paused", "emg_contaminated_joint_paused", **base_extra)
    if resolved_emg_clean is None:
        return _fail("inconclusive", "emg_cleanliness_unknown", **base_extra)

    if mdf.get("comparable") is not True:
        return _fail(
            "inconclusive",
            "mdf_comparability_unknown" if mdf.get("comparable") is None else "mdf_not_comparable",
            **base_extra,
        )

    normalized_confounders = normalize_confounders(confounders)
    controlled_all = normalized_confounders["controlled_all"]
    if controlled_all is True:
        return FatigueCandidate(
            status="candidate",
            reason="multi_evidence_consistent_fatigue_candidate",
            reasons=(
                "velocity_loss_above_threshold",
                "mdf_declining",
                "same_condition_comparable",
                "emg_clean",
                "confounders_controlled",
            ),
            active_slowdown=bool(active_slowdown),
            comparable=comparable,
            emg_clean=resolved_emg_clean,
            confounders_controlled=True,
            velocity_loss_threshold_pct=threshold,
            **base_extra,
        )

    if normalized_confounders["missing"]:
        reason = "confounders_not_reported"
    else:
        reason = "confounders_not_controlled"
    return FatigueCandidate(
        status="inconclusive",
        reason=reason,
        reasons=(reason,),
        active_slowdown=bool(active_slowdown),
        comparable=comparable,
        emg_clean=resolved_emg_clean,
        confounders_controlled=controlled_all,
        confounders_missing=tuple(normalized_confounders["missing"]),
        confounders_not_controlled=tuple(normalized_confounders["not_controlled"]),
        velocity_loss_threshold_pct=threshold,
        **base_extra,
    )


__all__ = [
    "REQUIRED_CONFOUNDERS",
    "decide_fatigue_candidate",
    "normalize_confounders",
    "normalize_mdf_trend",
]
