"""A13 ``assess_rom`` and ``summarize_rom``: target-aware range of motion.

``assess_rom`` only judges a *confirmed* repetition (A09) whose action class
has been decided by A10 and whose variant/side match a *confirmed* target
(A16/user goal).  It never invents a target, never uses the old 145 degree
gate or 0.8 s filter, and never turns missing visual evidence into a zero.

``summarize_rom`` owns the denominators and conservation rule::

    total_roundtrips = achieved + below_target + unknown
    judgeable        = achieved + below_target
    achieved_rate    = achieved / judgeable   (None if judgeable == 0)
    coverage         = judgeable / total_roundtrips (None if total == 0)

Failed attempts and non-target movements are reported separately and never
enter ``total_roundtrips``.  Duplicate results that identify the same
confirmed repetition (same ``rep_id``) are merged and counted once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

import numpy as np

from .config import ALGORITHM_VERSION, VisionConfig, load_config
from .errors import VisionInputError
from .specs import (
    A10_CLASSES,
    ACTION_METRIC,
    ACTION_VIEWS,
    METRIC_FIELDS,
)
from .trajectory import coerce_trajectory
from .types import RomResult, RomSummary


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _number(value: Any, code: str, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise VisionInputError(code, f"{label} must be a finite number, got {value!r}")
    number = float(value)
    if not (number == number) or number in (float("inf"), float("-inf")):
        raise VisionInputError(code, f"{label} must be finite")
    return number


def _optional_number(value: Any, code: str, label: str) -> float | None:
    if value is None:
        return None
    return _number(value, code, label)


def _band(value: Any, label: str) -> dict[str, float] | None:
    if value is None:
        return None
    if isinstance(value, Mapping):
        low = value.get("low")
        high = value.get("high")
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        low, high = value
    else:
        raise VisionInputError("invalid_target", f"{label} must be {{low, high}} or [low, high]")
    if low is None or high is None:
        raise VisionInputError("invalid_target", f"{label} needs both low and high")
    low_n = _number(low, "invalid_target", f"{label}.low")
    high_n = _number(high, "invalid_target", f"{label}.high")
    if low_n > high_n:
        raise VisionInputError("invalid_target", f"{label}.low must be <= {label}.high")
    return {"low": low_n, "high": high_n}


def _parse_target(target: Any) -> dict[str, Any]:
    if target is None:
        raise VisionInputError("invalid_target", "target is required")
    if not isinstance(target, Mapping) and not hasattr(target, "__getattr__") and not hasattr(target, "__dict__"):
        raise VisionInputError("invalid_target", "target must be a mapping")
    action = _get(target, "action")
    if action is None:
        action = _get(target, "predicted_class")
    if not isinstance(action, str) or action not in A10_CLASSES:
        raise VisionInputError("invalid_target", f"target.action must be one of {A10_CLASSES}, got {action!r}")
    metric = _get(target, "metric")
    if metric is None:
        metric = ACTION_METRIC[action]
    if metric is not None and metric not in METRIC_FIELDS:
        raise VisionInputError("invalid_target", f"unknown metric {metric!r}")
    expected_metric = ACTION_METRIC[action]
    if metric is None and expected_metric is not None:
        metric = expected_metric
    unit = _get(target, "unit")
    if metric is not None:
        expected_unit = METRIC_FIELDS[metric][2]
        if unit is None:
            unit = expected_unit
        elif unit != expected_unit:
            raise VisionInputError(
                "invalid_target", f"target.unit {unit!r} does not match metric {metric!r} ({expected_unit!r})"
            )

    comparator = _get(target, "comparator")
    low = _get(target, "target_low")
    high = _get(target, "target_high")
    value = _get(target, "target_value")
    if comparator is None:
        if low is not None or high is not None:
            comparator = "range"
        elif value is not None:
            comparator = "gte"
        else:
            raise VisionInputError("invalid_target", "target needs a comparator or target_low/high/value")
    if comparator not in {"range", "gte", "lte", "eq"}:
        raise VisionInputError("invalid_target", f"unsupported comparator {comparator!r}")
    tolerance = _get(target, "tolerance")
    tolerance_n = 0.0 if tolerance is None else _number(tolerance, "invalid_target", "tolerance")
    if tolerance_n < 0.0:
        raise VisionInputError("invalid_target", "tolerance must be >= 0")
    low_n = _optional_number(low, "invalid_target", "target_low")
    high_n = _optional_number(high, "invalid_target", "target_high")
    value_n = _optional_number(value, "invalid_target", "target_value")
    if comparator == "range":
        if low_n is None or high_n is None:
            raise VisionInputError("invalid_target", "range target needs target_low and target_high")
        if low_n > high_n:
            raise VisionInputError("invalid_target", "target_low must be <= target_high")
    else:
        if value_n is None:
            raise VisionInputError("invalid_target", f"{comparator} target needs target_value")

    start_band = _band(_get(target, "start"), "start")
    end_band = _band(_get(target, "end"), "end")
    start_tol = _get(target, "start_tolerance")
    end_tol = _get(target, "end_tolerance")
    start_tol_n = tolerance_n if start_tol is None else _number(start_tol, "invalid_target", "start_tolerance")
    end_tol_n = tolerance_n if end_tol is None else _number(end_tol, "invalid_target", "end_tolerance")
    if start_tol_n < 0.0 or end_tol_n < 0.0:
        raise VisionInputError("invalid_target", "start/end tolerance must be >= 0")
    confirmed = _get(target, "confirmed") is True or _get(target, "status") == "confirmed"
    variant = _get(target, "variant")
    side = _get(target, "side")
    target_id = _get(target, "target_id")
    if target_id is None:
        target_id = _get(target, "id")
    return {
        "action": action,
        "metric": metric,
        "unit": unit,
        "comparator": comparator,
        "target_low": low_n,
        "target_high": high_n,
        "target_value": value_n,
        "tolerance": tolerance_n,
        "start": start_band,
        "end": end_band,
        "start_tolerance": start_tol_n,
        "end_tolerance": end_tol_n,
        "confirmed": bool(confirmed),
        "variant": None if variant is None else str(variant),
        "side": None if side is None else str(side),
        "target_id": None if target_id is None else str(target_id),
    }


def _median_conf(values: list[float]) -> float:
    if not values:
        return 0.0
    return float(np.clip(float(np.median(np.asarray(values, dtype=np.float64))), 0.0, 1.0))


def _make_result(
    *,
    rep_id: str | None,
    session_id: str | None,
    set_id: str | None,
    action: str | None,
    variant: str | None,
    side: str | None,
    start_ms: float | None,
    end_ms: float | None,
    status: str,
    reason: str,
    rom: float | None,
    unit: str,
    coverage: float,
    quality: float,
    measured: dict[str, Any],
    checks: tuple[dict[str, Any], ...],
    target_id: str | None,
    source_ids: tuple[str, ...],
    n_frames: int,
    n_visible: int,
    details: dict[str, Any],
) -> RomResult:
    return RomResult(
        rep_id=rep_id,
        session_id=session_id,
        set_id=set_id,
        action=action,
        variant=variant,
        side=side,
        start_ms=start_ms,
        end_ms=end_ms,
        status=status,
        reason=reason,
        rom=rom,
        unit=unit,
        coverage=coverage,
        quality=quality,
        measured=measured,
        checks=checks,
        target_id=target_id,
        source_ids=source_ids,
        n_frames=n_frames,
        n_visible=n_visible,
        details=details,
        version=ALGORITHM_VERSION,
    )


def assess_rom(
    rep: Any,
    target: Any,
    trajectory: Any,
    *,
    config: VisionConfig | None = None,
) -> RomResult:
    """Assess the peak-to-trough ROM of one confirmed repetition.

    Parameters
    ----------
    rep:
        A09 confirmed repetition or a mapping with ``start_ms``/``end_ms``
        (session ms; window is ``[start_ms, end_ms)``), ``rep_id``/``id``,
        ``side``, optional ``variant`` and A10's ``predicted_class`` (or
        ``action``).  Confirmation is ``status=="confirmed"`` or
        ``confirmed==True``.
    target:
        Confirmed target mapping: ``action``, optional ``variant``/``side``,
        ``metric`` (one of the three A13 metrics; defaults per action),
        ``unit`` (``deg`` or ``1``), ``comparator`` in
        ``range|gte|lte|eq``, ``target_low/target_high`` or ``target_value``,
        ``tolerance`` (default 0), optional ``start``/``end`` bands
        (``{low, high}``) with ``start_tolerance``/``end_tolerance`` and
        ``confirmed==True`` (or ``status=="confirmed"``).
    trajectory:
        :class:`Trajectory` or mapping from ``extract_trajectory``.
    config:
        Optional :class:`VisionConfig`.

    Returns
    -------
    RomResult
        ``status`` is ``achieved``, ``below_target`` or ``unknown`` (its
        ``count_class`` alias); ``rom`` is the peak-to-trough excursion in
        ``unit`` or ``None`` with ``reason``.  For elbow targets ``start`` is
        the extension maximum and ``end`` the flexion minimum; for elevation
        and wrist-height targets ``start`` is the low position and ``end`` the
        high/turnaround value.

    Raises
    ------
    VisionInputError
        ``invalid_target``, ``invalid_rep`` and trajectory shape errors.
    """

    cfg = config or load_config()
    tinfo = _parse_target(target)
    if not isinstance(rep, Mapping) and not hasattr(rep, "__dict__") and not hasattr(rep, "__getattr__"):
        raise VisionInputError("invalid_rep", "rep must be a mapping or object")
    traj = coerce_trajectory(trajectory, cfg)

    rep_id_raw = _get(rep, "rep_id")
    if rep_id_raw is None:
        rep_id_raw = _get(rep, "id")
    rep_id = None if rep_id_raw is None else str(rep_id_raw)
    session_id = _get(rep, "session_id")
    set_id = _get(rep, "set_id")
    start_ms = _number(_get(rep, "start_ms"), "invalid_rep", "rep.start_ms")
    end_ms = _number(_get(rep, "end_ms"), "invalid_rep", "rep.end_ms")
    if not start_ms < end_ms:
        raise VisionInputError("invalid_rep", "rep.start_ms must be < rep.end_ms")
    side_raw = _get(rep, "side")
    if side_raw is None:
        side_raw = traj.side
    side = str(side_raw)
    action_raw = _get(rep, "predicted_class")
    if action_raw is None:
        action_raw = _get(rep, "action")
    if action_raw is None:
        action_raw = _get(rep, "class")
    action = None if action_raw is None else str(action_raw)
    variant_raw = _get(rep, "variant")
    if variant_raw is None:
        variant_raw = _get(rep, "variant_id")
    variant = None if variant_raw is None else str(variant_raw)

    rep_status = _get(rep, "status")
    if rep_status is not None:
        rep_confirmed = str(rep_status) == "confirmed"
    else:
        rep_confirmed = _get(rep, "confirmed") is True

    unit = tinfo["unit"] or "deg"
    wanted_metric = tinfo["metric"]

    def unknown(reason: str, *, coverage: float = 0.0, n_frames: int = 0, n_visible: int = 0,
                measured: dict[str, Any] | None = None, checks: tuple[dict[str, Any], ...] = (),
                details: dict[str, Any] | None = None) -> RomResult:
        return _make_result(
            rep_id=rep_id,
            session_id=None if session_id is None else str(session_id),
            set_id=None if set_id is None else str(set_id),
            action=action,
            variant=variant,
            side=side,
            start_ms=start_ms,
            end_ms=end_ms,
            status="unknown",
            reason=reason,
            rom=None,
            unit=unit,
            coverage=float(max(0.0, min(1.0, coverage))),
            quality=0.0,
            measured=measured or {},
            checks=checks,
            target_id=tinfo["target_id"],
            source_ids=tuple(traj.source_ids),
            n_frames=n_frames,
            n_visible=n_visible,
            details=dict(details or {}),
        )

    # ---- identity / target gates -------------------------------------------------
    if not tinfo["confirmed"]:
        return unknown("goal_not_confirmed")
    if not rep_confirmed:
        return unknown("rep_not_confirmed")
    if action is None:
        return unknown("class_not_confirmed")
    if action not in A10_CLASSES:
        return unknown("invalid_class")
    if action != tinfo["action"]:
        return unknown("action_mismatch")
    if tinfo["variant"] is not None:
        if variant is None:
            return unknown("variant_missing")
        if variant != tinfo["variant"]:
            return unknown("variant_mismatch")
    if tinfo["side"] is not None and str(tinfo["side"]) != side:
        return unknown("side_mismatch")
    if side != traj.side:
        return unknown("side_mismatch")

    expected_metric = ACTION_METRIC[action]
    if expected_metric is None:
        return unknown("action_view_unvalidated")
    if wanted_metric != expected_metric:
        return unknown("metric_not_supported_for_action")
    if traj.projection not in ACTION_VIEWS[action]:
        return unknown("projection_insufficient")

    value_field, conf_field, _unit = METRIC_FIELDS[wanted_metric]
    series = list(getattr(traj, value_field))
    conf_series = list(getattr(traj, conf_field))

    times = np.asarray(traj.t_ms, dtype=np.float64)
    mask = (times >= start_ms) & (times < end_ms)
    idx = np.flatnonzero(mask)
    n_frames = int(idx.size)
    if n_frames == 0:
        return unknown("no_visual_frames", coverage=0.0, n_frames=0, n_visible=0)

    window_values = [series[int(i)] for i in idx]
    n_visible = int(sum(1 for value in window_values if value is not None))
    coverage = float(n_visible) / float(n_frames)
    if n_visible == 0:
        return unknown(
            "visual_occluded", coverage=0.0, n_frames=n_frames, n_visible=0,
            details={"window_start_ms": float(times[idx[0]]), "window_end_ms": float(times[idx[-1]])},
        )
    if n_visible < cfg.min_visible_frames:
        return unknown("too_few_visible_frames", coverage=coverage, n_frames=n_frames, n_visible=n_visible)
    if coverage < cfg.min_rom_coverage:
        return unknown("partial_occlusion", coverage=coverage, n_frames=n_frames, n_visible=n_visible)

    win_times = times[idx]
    if float(win_times[0]) - start_ms > cfg.edge_tolerance_ms:
        return unknown("partial_rep_window", coverage=coverage, n_frames=n_frames, n_visible=n_visible)
    if end_ms - float(win_times[-1]) > cfg.edge_tolerance_ms:
        return unknown("partial_rep_window", coverage=coverage, n_frames=n_frames, n_visible=n_visible)
    if len(win_times) > 1 and float(np.max(np.diff(win_times))) > cfg.max_gap_ms:
        return unknown("trajectory_gap_in_rep", coverage=coverage, n_frames=n_frames, n_visible=n_visible)

    valid_positions = [j for j, value in enumerate(window_values) if value is not None]
    valid_values = [float(window_values[j]) for j in valid_positions]  # type: ignore[arg-type]
    arr = np.asarray(valid_values, dtype=np.float64)
    peak = float(np.max(arr))
    trough = float(np.min(arr))
    peak_pos = valid_positions[int(np.argmax(arr))]
    trough_pos = valid_positions[int(np.argmin(arr))]
    peak_t = float(win_times[peak_pos])
    trough_t = float(win_times[trough_pos])
    excursion = float(peak - trough)

    min_excursion = (
        cfg.min_visible_excursion_deg if unit == "deg" else cfg.min_visible_excursion_ratio
    )
    if excursion < min_excursion:
        return unknown(
            "insufficient_visible_excursion",
            coverage=coverage,
            n_frames=n_frames,
            n_visible=n_visible,
            measured={"peak": peak, "trough": trough, "excursion": excursion,
                      "peak_time_ms": peak_t, "trough_time_ms": trough_t},
        )

    if wanted_metric == "elbow_angle_deg":
        start_value, end_value = peak, trough
    else:
        start_value, end_value = trough, peak

    measured: dict[str, Any] = {
        "peak": peak,
        "trough": trough,
        "excursion": excursion,
        "peak_time_ms": peak_t,
        "trough_time_ms": trough_t,
        "start_value": start_value,
        "end_value": end_value,
    }
    if wanted_metric == "elbow_angle_deg":
        measured["elbow_min_deg"] = trough
        measured["elbow_max_deg"] = peak
    valid_conf = [float(conf_series[int(i)]) for i in idx if series[int(i)] is not None]
    quality = _median_conf(valid_conf) * coverage

    checks: list[dict[str, Any]] = []
    failing: list[str] = []
    comparator = tinfo["comparator"]
    tol = tinfo["tolerance"]
    if comparator == "range":
        low_bound = float(tinfo["target_low"]) - tol
        high_bound = float(tinfo["target_high"]) + tol
        passed = bool(low_bound <= excursion <= high_bound)
        check = {
            "name": "rom",
            "measured": excursion,
            "comparator": "range",
            "low": low_bound,
            "high": high_bound,
            "nominal_low": tinfo["target_low"],
            "nominal_high": tinfo["target_high"],
            "tolerance": tol,
            "pass": passed,
        }
        if not passed:
            failing.append("rom_below_target" if excursion < low_bound else "rom_above_target")
    elif comparator == "gte":
        bound = float(tinfo["target_value"]) - tol
        passed = bool(excursion >= bound)
        check = {"name": "rom", "measured": excursion, "comparator": "gte", "bound": bound,
                 "nominal": tinfo["target_value"], "tolerance": tol, "pass": passed}
        if not passed:
            failing.append("rom_below_target")
    elif comparator == "lte":
        bound = float(tinfo["target_value"]) + tol
        passed = bool(excursion <= bound)
        check = {"name": "rom", "measured": excursion, "comparator": "lte", "bound": bound,
                 "nominal": tinfo["target_value"], "tolerance": tol, "pass": passed}
        if not passed:
            failing.append("rom_above_target")
    else:  # eq
        delta = abs(excursion - float(tinfo["target_value"]))
        passed = bool(delta <= tol)
        check = {"name": "rom", "measured": excursion, "comparator": "eq",
                 "nominal": tinfo["target_value"], "tolerance": tol, "pass": passed}
        if not passed:
            failing.append("rom_out_of_tolerance")
    checks.append(check)

    if tinfo["start"] is not None:
        lo = tinfo["start"]["low"] - tinfo["start_tolerance"]
        hi = tinfo["start"]["high"] + tinfo["start_tolerance"]
        passed = bool(lo <= start_value <= hi)
        checks.append({"name": "start", "measured": start_value, "low": lo, "high": hi,
                       "nominal_low": tinfo["start"]["low"], "nominal_high": tinfo["start"]["high"],
                       "tolerance": tinfo["start_tolerance"], "pass": passed})
        if not passed:
            failing.append("start_out_of_target")
    if tinfo["end"] is not None:
        lo = tinfo["end"]["low"] - tinfo["end_tolerance"]
        hi = tinfo["end"]["high"] + tinfo["end_tolerance"]
        passed = bool(lo <= end_value <= hi)
        checks.append({"name": "end", "measured": end_value, "low": lo, "high": hi,
                       "nominal_low": tinfo["end"]["low"], "nominal_high": tinfo["end"]["high"],
                       "tolerance": tinfo["end_tolerance"], "pass": passed})
        if not passed:
            failing.append("end_out_of_target")

    details = {
        "required_metric": expected_metric,
        "view": traj.view,
        "projection": traj.projection,
        "target": tinfo,
        "failure_codes": failing,
        "window_start_ms": float(win_times[0]),
        "window_end_ms": float(win_times[-1]),
        "elapsed_ms": float(win_times[-1] - win_times[0]),
        "n_conf_used": len(valid_conf),
    }
    status = "achieved" if not failing else "below_target"
    reason = "ok" if not failing else failing[0]

    return _make_result(
        rep_id=rep_id,
        session_id=None if session_id is None else str(session_id),
        set_id=None if set_id is None else str(set_id),
        action=action,
        variant=variant,
        side=side,
        start_ms=start_ms,
        end_ms=end_ms,
        status=status,
        reason=reason,
        rom=excursion,
        unit=unit,
        coverage=coverage,
        quality=float(max(0.0, min(1.0, quality))),
        measured=measured,
        checks=tuple(checks),
        target_id=tinfo["target_id"],
        source_ids=tuple(traj.source_ids),
        n_frames=n_frames,
        n_visible=n_visible,
        details=details,
    )


# ---------------------------------------------------------------------------
# summarize_rom
# ---------------------------------------------------------------------------

_ROUNDTRIP = ("achieved", "below_target", "unknown")
_EXTRA = ("failed_attempt", "non_target")
_ALIASES = {
    "achieved": "achieved",
    "achieved_target": "achieved",
    "below_target": "below_target",
    "below": "below_target",
    "short": "below_target",
    "unknown": "unknown",
    "unavailable": "unknown",
    "pending": "unknown",
    "failed_attempt": "failed_attempt",
    "failed": "failed_attempt",
    "incomplete_attempt": "failed_attempt",
    "non_target": "non_target",
    "non_target_motion": "non_target",
}


def _outcome(item: Mapping[str, Any]) -> str:
    raw = item.get("count_class")
    if raw is None:
        raw = item.get("outcome")
    if raw is None:
        raw = item.get("classification")
    if raw is None:
        raw = item.get("status")
    if raw is None:
        raise VisionInputError("result_missing_outcome", "result needs count_class/outcome/status")
    resolved = _ALIASES.get(str(raw))
    if resolved is None:
        raise VisionInputError("invalid_count_class", f"unknown ROM count class {raw!r}")
    return resolved


def _identity(item: Mapping[str, Any]) -> tuple[Any, ...]:
    rep_id = item.get("rep_id")
    if rep_id is None:
        rep_id = item.get("id")
    if isinstance(rep_id, str) and rep_id:
        return ("rep", rep_id)
    start = item.get("start_ms")
    end = item.get("end_ms")
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) and not isinstance(start, bool):
        return (
            "interval",
            item.get("session_id"),
            item.get("set_id"),
            item.get("side"),
            float(start),
            float(end),
        )
    raise VisionInputError(
        "result_missing_identity", "a ROM result needs rep_id (or start_ms/end_ms) for de-duplication"
    )


def _as_item(value: Any) -> dict[str, Any]:
    if isinstance(value, RomResult):
        return value.to_dict()
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "to_dict"):
        produced = value.to_dict()
        if isinstance(produced, Mapping):
            return dict(produced)
    raise VisionInputError("invalid_result", "each ROM result must be a RomResult or a mapping")


@dataclass
class _Group:
    key: tuple[Any, ...]
    outcomes: list[str]
    sources: list[str]
    base: dict[str, Any]


def summarize_rom(results: Iterable[Any]) -> RomSummary:
    """Aggregate per-rep ROM results with conservation and denominator guards.

    ``results`` may contain :class:`RomResult` objects or their ``to_dict()``
    mappings.  Items with ``count_class``/``status`` in
    ``failed_attempt`` or ``non_target`` are reported separately and never
    enter the denominator.  Items sharing ``rep_id`` are merged; conflicting
    outcomes on the same confirmed rep become ``unknown`` (conservative, one
    count only).

    Returns
    -------
    RomSummary
        ``total_roundtrips = achieved + below_target + unknown``;
        ``achieved_rate = achieved / judgeable`` (``None`` if judgeable is 0);
        ``coverage = judgeable / total_roundtrips`` (``None`` if total is 0).
        All-unknown gives coverage 0.0 and achieved_rate None; no round trips
        gives both None.  ``reason`` is ``no_judgable_reps`` or ``no_reps``.
    """

    items = [_as_item(value) for value in results]
    results_seen = len(items)
    groups: dict[tuple[Any, ...], _Group] = {}
    for item in items:
        outcome = _outcome(item)
        key = _identity(item)
        group = groups.get(key)
        if group is None:
            group = _Group(key=key, outcomes=[], sources=[], base=item)
            groups[key] = group
        group.outcomes.append(outcome)
        sources_raw = item.get("source_ids") or ()
        if isinstance(sources_raw, str):
            sources_raw = [sources_raw]
        for source in sources_raw:
            token = str(source)
            if token not in group.sources:
                group.sources.append(token)

    duplicate_conflicts = 0
    counts = {name: 0 for name in _ROUNDTRIP + _EXTRA}
    resolved: list[tuple[str, _Group]] = []
    for group in groups.values():
        distinct = set(group.outcomes)
        if len(distinct) == 1:
            outcome = group.outcomes[0]
        else:
            outcome = "unknown"
            duplicate_conflicts += 1
        counts[outcome] += 1
        resolved.append((outcome, group))

    total = counts["achieved"] + counts["below_target"] + counts["unknown"]
    judgeable = counts["achieved"] + counts["below_target"]
    coverage = (float(judgeable) / float(total)) if total > 0 else None
    achieved_rate = (float(counts["achieved"]) / float(judgeable)) if judgeable > 0 else None
    conservation_ok = total == counts["achieved"] + counts["below_target"] + counts["unknown"]

    if total == 0:
        reason: str | None = "no_reps"
    elif judgeable == 0:
        reason = "no_judgable_reps"
    else:
        reason = None
    reasons = {
        "coverage": "no_reps" if total == 0 else None,
        "achieved_rate": "no_reps" if total == 0 else ("no_judgable_reps" if judgeable == 0 else None),
    }
    fractions = {
        "achieved_rate": (
            f"{counts['achieved']}/{judgeable}" if judgeable > 0 else None
        ),
        "coverage": f"{judgeable}/{total}" if total > 0 else None,
    }

    def breakdown(attr: str) -> dict[str, dict[str, Any]]:
        buckets: dict[str, dict[str, int]] = {}
        for outcome, group in resolved:
            if outcome not in _ROUNDTRIP:
                continue
            value = group.base.get(attr)
            key = "unknown" if value is None else str(value)
            bucket = buckets.setdefault(key, {"achieved": 0, "below_target": 0, "unknown": 0})
            bucket[outcome] += 1
        out: dict[str, dict[str, Any]] = {}
        for key in sorted(buckets):
            bucket = buckets[key]
            total_b = bucket["achieved"] + bucket["below_target"] + bucket["unknown"]
            judgeable_b = bucket["achieved"] + bucket["below_target"]
            out[key] = {
                "total_roundtrips": total_b,
                "achieved": bucket["achieved"],
                "below_target": bucket["below_target"],
                "unknown": bucket["unknown"],
                "judgeable": judgeable_b,
                "coverage": (float(judgeable_b) / float(total_b)) if total_b > 0 else None,
                "achieved_rate": (
                    float(bucket["achieved"]) / float(judgeable_b) if judgeable_b > 0 else None
                ),
            }
        return out

    return RomSummary(
        total_roundtrips=total,
        achieved=counts["achieved"],
        below_target=counts["below_target"],
        unknown=counts["unknown"],
        judgeable=judgeable,
        coverage=coverage,
        achieved_rate=achieved_rate,
        failed_attempts=counts["failed_attempt"],
        non_target=counts["non_target"],
        results_seen=results_seen,
        unique_items=len(groups),
        duplicates_merged=results_seen - len(groups),
        duplicate_conflicts=duplicate_conflicts,
        conservation_ok=conservation_ok,
        reason=reason,
        reasons=reasons,
        fractions=fractions,
        by_action=breakdown("action"),
        by_variant=breakdown("variant"),
        by_side=breakdown("side"),
        version=ALGORITHM_VERSION,
    )


__all__ = ["assess_rom", "summarize_rom"]
