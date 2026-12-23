"""A11 single-turn candidates, fallback gates and the separate extended route.

The historical path implements the supplied replication formula literally.
The extended path is a small, explicitly unvalidated research implementation:
adaptive phase-window cost minimization plus sustained sign-change, plateau,
A04 cross-check and closure gates.  It is kept in separate candidate names and
never changes the historical result.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Mapping

import numpy as np

from .config import TURN_STRATEGIES, PhaseConfig, config_from_mapping
from .errors import PhaseInputError
from .signals import PhaseGrid, build_grid, rep_identity, rep_interval
from .types import (
    AxisEstimate,
    BoundaryEstimate,
    TurnCandidate,
    TurnCandidates,
)


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _smooth(x: np.ndarray, window: int) -> np.ndarray:
    return np.convolve(x, np.ones(window, dtype=np.float64) / float(window), "same")


def _normalise_range(x: np.ndarray, floor: float) -> np.ndarray:
    return (x - np.min(x)) / max(float(np.ptp(x)), float(floor))


def _cost_confidence(cost: np.ndarray, index: int, floor: float) -> float:
    """Uncalibrated evidence score: 1 at the observed minimum, 0 at the maximum."""

    best = float(cost[index])
    high = float(np.max(cost))
    low = float(np.min(cost))
    return float(np.clip(1.0 - (best - low) / max(high - low, floor), 0.0, 1.0))


def _axis_estimate(grid: PhaseGrid, cfg: PhaseConfig) -> tuple[AxisEstimate, np.ndarray | None]:
    if grid.gyro_rad_s is None:
        reason = grid.diagnostics.imu_reason or "imu_unavailable"
        return (
            AxisEstimate(
                vector_rad_s=None,
                norm_rad_s=None,
                epsilon_rad_s=cfg.axis_degenerate_rad_s,
                early_sample_count=0,
                late_sample_count=0,
                status="unavailable",
                reason=reason,
            ),
            None,
        )
    phase = grid.phase
    early = (phase >= cfg.early_low_phase) & (phase < cfg.early_high_phase)
    late = (phase >= cfg.late_low_phase) & (phase < cfg.late_high_phase)
    if not bool(early.any() and late.any()):
        return (
            AxisEstimate(
                vector_rad_s=None,
                norm_rad_s=None,
                epsilon_rad_s=cfg.axis_degenerate_rad_s,
                early_sample_count=int(early.sum()),
                late_sample_count=int(late.sum()),
                status="unavailable",
                reason="axis_window_empty",
            ),
            None,
        )
    vector = grid.gyro_rad_s[early].mean(axis=0) - grid.gyro_rad_s[late].mean(axis=0)
    norm = float(np.linalg.norm(vector))
    if norm < cfg.axis_degenerate_rad_s:
        return (
            AxisEstimate(
                vector_rad_s=(float(vector[0]), float(vector[1]), float(vector[2])),
                norm_rad_s=norm,
                epsilon_rad_s=cfg.axis_degenerate_rad_s,
                early_sample_count=int(early.sum()),
                late_sample_count=int(late.sum()),
                status="degenerate",
                reason="axis_degenerate",
            ),
            vector,
        )
    return (
        AxisEstimate(
            vector_rad_s=(float(vector[0]), float(vector[1]), float(vector[2])),
            norm_rad_s=norm,
            epsilon_rad_s=cfg.axis_degenerate_rad_s,
            early_sample_count=int(early.sum()),
            late_sample_count=int(late.sum()),
            status="available",
            reason=None,
        ),
        vector,
    )


def _candidate(
    name: str,
    method: str,
    *,
    time_ms: float | None = None,
    phase: float | None = None,
    cost: float | None = None,
    confidence: float | None = None,
    available: bool = True,
    reason: str | None = None,
    low: float | None = None,
    high: float | None = None,
) -> TurnCandidate:
    return TurnCandidate(
        name=name,
        method=method,
        time_ms=time_ms,
        phase=phase,
        cost=cost,
        confidence=confidence,
        available=available,
        reason=reason,
        search_low_phase=low,
        search_high_phase=high,
    )


def _baseline_candidates(
    grid: PhaseGrid,
    cfg: PhaseConfig,
    axis_vector: np.ndarray | None,
    axis: AxisEstimate,
) -> tuple[tuple[TurnCandidate, ...], np.ndarray | None, np.ndarray | None]:
    if grid.diagnostics.sample_count == 0:
        reason = "empty_phase_grid"
        return tuple(
            _candidate(name, f"historical_{name}", available=False, reason=reason)
            for name in ("flex_only", "magnitude", "magnitude_plus_flex", "axis", "axis_plus_flex")
        ), None, None
    has_flex = grid.flex_interpolated is not None
    has_imu = grid.gyro_rad_s is not None
    flex_reason = grid.diagnostics.flex_reason or "flex_unavailable"
    if grid.diagnostics.sample_count < cfg.smoothing_window_samples:
        return tuple(
            _candidate(name, f"historical_{name}", available=False, reason="too_few_samples_for_smoothing")
            for name in ("flex_only", "magnitude", "magnitude_plus_flex", "axis", "axis_plus_flex")
        ), None, None
    mid = (grid.phase >= cfg.baseline_low_phase) & (grid.phase <= cfg.baseline_high_phase)
    if not bool(mid.any()):
        reason = "candidate_window_empty"
        return tuple(
            _candidate(name, f"historical_{name}", available=False, reason=reason)
            for name in ("flex_only", "magnitude", "magnitude_plus_flex", "axis", "axis_plus_flex")
        ), None, None
    low, high = cfg.baseline_low_phase, cfg.baseline_high_phase
    candidates: list[TurnCandidate] = []
    smooth_proj: np.ndarray | None = None

    candidate_indices = np.flatnonzero(mid)

    def add(name: str, cost_window: np.ndarray | None, fail_reason: str | None = None) -> None:
        if cost_window is None:
            candidates.append(
                _candidate(
                    name,
                    f"historical_{name}",
                    available=False,
                    reason=fail_reason,
                    low=low,
                    high=high,
                )
            )
            return
        cost = cost_window
        index = int(np.argmin(cost))
        time_ms = float(grid.t_ms[candidate_indices[index]])
        phase = float(grid.phase[candidate_indices[index]])
        candidates.append(
            _candidate(
                name,
                f"historical_{name}",
                time_ms=time_ms,
                phase=phase,
                cost=float(cost[index]),
                confidence=_cost_confidence(cost, index, cfg.normalization_floor),
                low=low,
                high=high,
            )
        )

    amp: np.ndarray | None = None
    speed_norm: np.ndarray | None = None
    signed_norm: np.ndarray | None = None
    if has_flex:
        assert grid.flex_interpolated is not None
        amp = _normalise_range(_smooth(grid.flex_interpolated, cfg.smoothing_window_samples)[mid], cfg.normalization_floor)
        add("flex_only", 1.0 - amp)
    else:
        add("flex_only", None, flex_reason)

    if has_imu:
        assert grid.gyro_rad_s is not None
        speed = np.linalg.norm(grid.gyro_rad_s, axis=1)
        speed_norm = _normalise_range(_smooth(speed, cfg.smoothing_window_samples)[mid], cfg.normalization_floor)
        add("magnitude", speed_norm)
        add("magnitude_plus_flex", speed_norm + 1.0 - amp if amp is not None else None, flex_reason)
    else:
        reason = grid.diagnostics.imu_reason or "imu_unavailable"
        add("magnitude", None, reason)
        add("magnitude_plus_flex", None, reason)

    if axis_vector is not None and axis.status == "available":
        assert grid.gyro_rad_s is not None
        projected = (grid.gyro_rad_s * axis_vector).sum(axis=1)
        smooth_proj = _smooth(projected, cfg.smoothing_window_samples)
        signed_norm = _normalise_range(np.abs(smooth_proj)[mid], cfg.normalization_floor)
        add("axis", signed_norm)
        add("axis_plus_flex", signed_norm + 1.0 - amp if amp is not None else None, flex_reason)
    else:
        reason = axis.reason or "axis_unavailable"
        add("axis", None, reason)
        add("axis_plus_flex", None, reason)
    return tuple(candidates), smooth_proj, amp


def _parse_target_rhythm(target: Any) -> float | None:
    if target is None:
        return None
    if isinstance(target, Mapping):
        concentric = target.get("concentric_ms", target.get("up_ms", target.get("concentric")))
        eccentric = target.get("eccentric_ms", target.get("down_ms", target.get("eccentric")))
    elif isinstance(target, Sequence) and not isinstance(target, (str, bytes)) and len(target) == 2:
        concentric, eccentric = target
    else:
        raise PhaseInputError(
            "invalid_target_rhythm",
            "target rhythm must be {concentric_ms, eccentric_ms} or a two-value sequence",
        )
    if concentric is None or eccentric is None:
        raise PhaseInputError("invalid_target_rhythm", "target rhythm needs concentric_ms and eccentric_ms")
    try:
        up = float(concentric)
        down = float(eccentric)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_target_rhythm", "target rhythm durations must be numeric") from exc
    if not (math.isfinite(up) and math.isfinite(down) and up > 0.0 and down > 0.0):
        raise PhaseInputError("invalid_target_rhythm", "target rhythm durations must be finite and > 0")
    return float(up / (up + down))


def _flex_evidence(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    decision = _get(raw, "decision")
    status = _get(raw, "status")
    interval = _get(raw, "interval")
    start = _get(raw, "start_ms")
    end = _get(raw, "end_ms")
    if isinstance(interval, Mapping):
        start = interval.get("start_ms", start)
        end = interval.get("end_ms", end)
    if decision is None:
        return {
            "present": True,
            "decision": None,
            "status": str(status) if status is not None else None,
            "start_ms": float(start) if start is not None else None,
            "end_ms": float(end) if end is not None else None,
            "supports_top_hold": False,
            "conflict": False,
            "reason": "malformed_flex_evidence",
        }
    decision = str(decision)
    start_num = None if start is None else float(start)
    end_num = None if end is None else float(end)
    interval_ok = start_num is not None and end_num is not None and end_num > start_num
    return {
        "present": True,
        "decision": decision,
        "status": str(status) if status is not None else None,
        "start_ms": start_num,
        "end_ms": end_num,
        "supports_top_hold": decision == "top_hold" and interval_ok,
        "conflict": decision == "bottom_release",
        "reason": None if interval_ok or decision == "unavailable" else "malformed_flex_evidence",
    }


def _label_runs(labels: np.ndarray) -> list[tuple[int, int, int]]:
    """Maximal runs of +1/-1 labels as ``(sign, start, end_inclusive)``."""

    runs: list[tuple[int, int, int]] = []
    if len(labels) == 0:
        return runs
    start = 0
    for index in range(1, len(labels) + 1):
        if index == len(labels) or labels[index] != labels[start]:
            if labels[start] != 0:
                runs.append((int(labels[start]), start, index - 1))
            start = index
    return runs


def _interpolate_zero(t: np.ndarray, value: np.ndarray, left: int, right: int) -> float:
    x0, x1 = float(value[left]), float(value[right])
    t0, t1 = float(t[left]), float(t[right])
    denom = x0 - x1
    if abs(denom) < 1e-15:
        return (t0 + t1) / 2.0
    return float(t0 + (t1 - t0) * x0 / denom)


def _boundary_available(
    name: str, time_ms: float, cfg: PhaseConfig, confidence: float | None, method: str
) -> BoundaryEstimate:
    return BoundaryEstimate(
        name=name,
        time_ms=float(time_ms),
        status="available",
        reason=None,
        error_ms=float(cfg.boundary_error_ms),
        confidence=None if confidence is None else float(np.clip(confidence, 0.0, 1.0)),
        method=method,
    )


def _boundary_unavailable(name: str, reason: str) -> BoundaryEstimate:
    return BoundaryEstimate(
        name=name,
        time_ms=None,
        status="unavailable",
        reason=reason,
        error_ms=None,
        confidence=None,
        method=None,
    )


def _sustained_runs(runs: list[tuple[int, int, int]], samples: int) -> list[tuple[int, int, int]]:
    return [run for run in runs if run[2] - run[1] + 1 >= samples]


def _extended_boundaries(
    grid: PhaseGrid,
    cfg: PhaseConfig,
    smooth_proj: np.ndarray,
    amp_full: np.ndarray | None,
    best_index: int,
    evidence: dict[str, Any] | None,
    confidence: float | None,
) -> tuple[tuple[BoundaryEstimate, ...], dict[str, Any], tuple[str, ...]]:
    t = grid.t_ms
    labels_eps = cfg.direction_epsilon_ratio * float(np.max(np.abs(smooth_proj)))
    # Keep true sign transitions even for tiny synthetic signals; the ratio is
    # applied only as a deadband where the signal has a usable maximum.
    eps = max(labels_eps, 0.0)
    labels = np.where(smooth_proj > eps, 1, np.where(smooth_proj < -eps, -1, 0))
    runs = _label_runs(labels)
    sustained = _sustained_runs(runs, cfg.direction_persistence_samples)
    positive_before = [r for r in sustained if r[0] == 1 and r[2] < best_index]
    negative_after = [r for r in sustained if r[0] == -1 and r[1] >= best_index]
    if not positive_before or not negative_after:
        unavailable = tuple(
            _boundary_unavailable(name, "no_sustained_direction_transition")
            for name in ("up_end", "top_leave", "down_end", "next_onset")
        )
        details = {
            "sign_epsilon_rad_s": eps,
            "direction_validation": {
                "status": "failed",
                "reason": "no_sustained_direction_transition",
                "positive_run_found": bool(positive_before),
                "negative_run_found": bool(negative_after),
            },
            "plateau": None,
            "a04_crosscheck": evidence,
            "boundaries": unavailable,
        }
        return unavailable, details, ("no_sustained_direction_transition",)

    pos = positive_before[-1]
    neg = negative_after[0]
    # A sustained negative run beginning inside the candidate point's local
    # shoulder is also accepted by selecting the next negative run after pos.
    zero_start = pos[2] + 1
    zero_end = neg[1] - 1
    zero_duration = float(t[neg[1]] - t[zero_start]) if zero_start <= zero_end else 0.0
    use_a04 = False
    hold_start: float | None = None
    hold_end: float | None = None
    plateau_reason: str | None = None
    plateau_status = "absent"
    plateau_method: str | None = None
    plateau_high: bool | None = None

    if evidence is not None and evidence.get("supports_top_hold"):
        start = evidence.get("start_ms")
        end = evidence.get("end_ms")
        turn = float(t[best_index])
        if (
            start is not None
            and end is not None
            and grid.diagnostics.rep_start_ms <= start <= turn <= end <= grid.diagnostics.rep_end_ms
        ):
            use_a04 = True
            hold_start, hold_end = float(start), float(end)
            plateau_status = "supported_by_a04"
            plateau_method = "a04_top_hold"
        else:
            plateau_reason = "a04_top_hold_not_enclosing_turn"
    elif evidence is not None and evidence.get("conflict"):
        plateau_reason = "a04_bottom_release_conflict"

    if not use_a04 and zero_duration >= cfg.top_hold_min_ms and plateau_reason is None:
        if amp_full is not None:
            segment = amp_full[zero_start:neg[1]]
            high = float(np.median(segment)) >= cfg.flex_high_ratio if len(segment) else False
            plateau_high = high
            if high:
                use_a04 = False
                hold_start, hold_end = float(t[zero_start]), float(t[neg[1]])
                plateau_status = "signal_heuristic"
                plateau_method = "axis_speed_low_flex_high"
            else:
                plateau_reason = "flex_not_high_during_low_speed"
        else:
            plateau_reason = "flex_unavailable_for_plateau"
    elif not use_a04 and plateau_reason is None:
        plateau_reason = "platform_shorter_than_minimum" if zero_duration > 0.0 else None

    a04 = evidence
    if a04 is not None and plateau_status == "signal_heuristic":
        a04 = dict(a04)
        a04["crosscheck"] = "a04_top_hold_not_supplied"
    elif a04 is not None and plateau_status == "supported_by_a04":
        a04 = dict(a04)
        a04["crosscheck"] = "a04_top_hold_support"

    method = plateau_method or "axis_zero_crossing"
    if hold_start is not None and hold_end is not None:
        up_end = _boundary_available("up_end", hold_start, cfg, confidence, method)
        top_leave = _boundary_available("top_leave", hold_end, cfg, confidence, method)
    else:
        # A short flat gap is still represented by the adjacent sustained-sign
        # zero crossing; it is not promoted to a top-hold phase.
        crossing = _interpolate_zero(t, smooth_proj, pos[2], neg[1])
        up_end = _boundary_available("up_end", crossing, cfg, confidence, method)
        top_leave = _boundary_available("top_leave", crossing, cfg, confidence, method)

    boundaries: dict[str, BoundaryEstimate] = {"up_end": up_end, "top_leave": top_leave}
    # Eccentric movement is the first sustained negative run after the turn.
    # Its end is the first non-negative sample followed by closure evidence.
    neg_end = neg[2]
    after = neg_end + 1
    if after >= len(t):
        boundaries["down_end"] = _boundary_unavailable("down_end", "bottom_not_closed")
        boundaries["next_onset"] = _boundary_unavailable("next_onset", "bottom_not_closed")
        down_end = None
        next_onset = None
    else:
        if labels[after] == 0:
            down_end = float(t[after])
            down_reason = None
        else:
            down_end = _interpolate_zero(t, smooth_proj, neg_end, after)
            down_reason = None
        boundaries["down_end"] = _boundary_available(
            "down_end", down_end, cfg, confidence, "eccentric_negative_run_end"
        )
        # Search for the first sustained positive run after the negative run.
        later_positive = [
            run
            for run in sustained
            if run[0] == 1 and run[1] > neg_end
        ]
        if later_positive:
            next_index = later_positive[0][1]
            if labels[after] == 0:
                next_onset = float(t[next_index])
            else:
                next_onset = down_end
            boundaries["next_onset"] = _boundary_available(
                "next_onset", next_onset, cfg, confidence, "next_sustained_positive_run"
            )
        else:
            next_onset = None
            boundaries["next_onset"] = _boundary_unavailable("next_onset", "next_onset_not_observed")
        if down_reason is not None:
            boundaries["down_end"] = _boundary_unavailable("down_end", down_reason)

    ordered = tuple(boundaries[name] for name in ("up_end", "top_leave", "down_end", "next_onset"))
    details = {
        "sign_epsilon_rad_s": eps,
        "direction_validation": {
            "status": "passed",
            "positive_run_samples": pos[2] - pos[1] + 1,
            "negative_run_samples": neg[2] - neg[1] + 1,
            "persistence_samples": cfg.direction_persistence_samples,
        },
        "plateau": {
            "status": plateau_status if hold_start is not None else "absent",
            "reason": plateau_reason,
            "start_ms": hold_start,
            "end_ms": hold_end,
            "duration_ms": None if hold_start is None or hold_end is None else hold_end - hold_start,
            "minimum_ms": cfg.top_hold_min_ms,
            "flex_high_ratio": cfg.flex_high_ratio,
            "flex_high": plateau_high,
            "method": plateau_method,
            "zero_zone_start_ms": float(t[zero_start]) if zero_start <= zero_end else None,
            "zero_zone_end_ms": float(t[zero_end]) if zero_start <= zero_end else None,
        }
        if hold_start is not None
        else {
            "status": "absent",
            "reason": plateau_reason,
            "minimum_ms": cfg.top_hold_min_ms,
            "flex_high": plateau_high,
            "method": plateau_method,
        },
        "a04_crosscheck": a04,
        "boundaries": ordered,
    }
    reasons: tuple[str, ...] = ()
    if plateau_reason in {"a04_bottom_release_conflict", "a04_top_hold_not_enclosing_turn"}:
        reasons = (plateau_reason,)
    return ordered, details, reasons


def turn_candidates(
    rep: Any,
    signals: Any,
    *,
    strategy: str = "historical",
    target_rhythm_ms: Any = None,
    flex_evidence: Any = None,
    config: PhaseConfig | Mapping[str, Any] | None = None,
) -> TurnCandidates:
    """Compute single-turn candidates for one A09-owned repetition interval.

    Parameters
    ----------
    rep:
        Mapping/object with integer-ms ``start_ms`` and ``end_ms``.  Optional
        identity fields are ``id``/``rep_id``, ``session_id``, ``set_id`` and
        ``revision``.  Plan labels are never read.
    signals:
        Mapping/object with full-session native arrays.  ``imu`` is ``(N,6)``
        or ``(N,9)`` in the A10 order (gyro columns 3:6), or ``gyro`` is
        ``(N,3)`` rad/s.  ``flex`` is ADC at 50 Hz.  Optional native ``t_ms``
        must be the zero-origin 10/20 ms grid.  A channel may be absent; the
        result then states the missing dependency rather than padding it.
    strategy:
        ``"historical"`` (default) reproduces the fixed 20%-80% baseline.
        ``"extended"`` keeps all baseline candidates and adds adaptive,
        sign-validated candidates and four named boundary candidates.
    target_rhythm_ms:
        Extended-only target ``{"concentric_ms": ..., "eccentric_ms": ...}``
        or a two-value sequence.  It adapts the search window; it is never a
        label or ground truth.
    flex_evidence:
        Optional A04 ``FlexEvidence``-like object/mapping.  Integrated for
        the extended low-speed/high-plateau gate; no A04 import is required.
    """

    if strategy not in TURN_STRATEGIES:
        raise PhaseInputError("invalid_strategy", f"strategy must be one of {TURN_STRATEGIES}")
    if strategy == "historical" and target_rhythm_ms is not None:
        raise PhaseInputError(
            "target_rhythm_requires_extended",
            "target_rhythm_ms is only valid with strategy='extended'",
        )
    cfg = config_from_mapping(config) if not isinstance(config, PhaseConfig) else config
    a, b = rep_interval(rep)
    identity = rep_identity(rep)
    grid = build_grid(rep, signals, config=cfg)
    axis, axis_vector = _axis_estimate(grid, cfg)
    baseline, smooth_proj, amp_baseline = _baseline_candidates(grid, cfg, axis_vector, axis)
    by_name = {candidate.name: candidate for candidate in baseline}
    reasons: list[str] = []
    if grid.diagnostics.flex_status != "available":
        if grid.diagnostics.flex_reason:
            reasons.append(grid.diagnostics.flex_reason)
    if grid.diagnostics.imu_status != "available":
        if grid.diagnostics.imu_reason:
            reasons.append(grid.diagnostics.imu_reason)
    if axis.status == "degenerate":
        reasons.append("axis_degenerate")

    if strategy == "historical":
        preferred: str | None = None
        if by_name["axis_plus_flex"].available:
            preferred = "axis_plus_flex"
        elif by_name["axis"].available:
            preferred = "axis"
        if grid.gyro_rad_s is None or grid.diagnostics.imu_status == "incomplete":
            status = "incomplete" if grid.diagnostics.imu_status == "incomplete" else "unavailable"
        elif axis.status == "degenerate":
            status = "axis_degenerate"
        elif preferred is None:
            status = "unknown"
        else:
            status = "available"
        return TurnCandidates(
            strategy=strategy,
            rep_id=identity["rep_id"],
            session_id=identity["session_id"],
            set_id=identity["set_id"],
            revision=identity["revision"],
            start_ms=a,
            end_ms=b,
            grid=grid.diagnostics,
            axis=axis,
            candidates=baseline,
            preferred=preferred,
            status=status,
            reason=reasons[0] if reasons else None,
            reasons=tuple(dict.fromkeys(reasons)),
            search_low_phase=cfg.baseline_low_phase,
            search_high_phase=cfg.baseline_high_phase,
            extended={},
        )

    # Extended route.  Baseline estimates above remain available unchanged.
    expected_phase = _parse_target_rhythm(target_rhythm_ms)
    if expected_phase is None:
        low, high = cfg.extended_default_low_phase, cfg.extended_default_high_phase
    else:
        low = max(cfg.extended_default_low_phase, expected_phase - cfg.target_rhythm_margin_phase)
        high = min(cfg.extended_default_high_phase, expected_phase + cfg.target_rhythm_margin_phase)
    if not (0.0 <= low < high <= 1.0):
        raise PhaseInputError("invalid_search_window", "extended search window is empty or invalid")
    candidates = list(baseline)
    extended: dict[str, Any] = {
        "target_turn_phase": expected_phase,
        "search_low_phase": low,
        "search_high_phase": high,
    }
    preferred = None
    status = "unknown"
    ext_reasons: list[str] = []
    if grid.diagnostics.sample_count and (
        (axis.status == "available" and smooth_proj is not None)
    ):
        mask = (grid.phase >= low) & (grid.phase <= high)
        if not bool(mask.any()):
            ext_reasons.append("candidate_window_empty")
        elif float(np.ptp(smooth_proj)) < 1e-15:
            ext_reasons.append("axis_projection_flat")
        else:
            amp_full = (
                _normalise_range(
                    _smooth(grid.flex_interpolated, cfg.smoothing_window_samples),
                    cfg.normalization_floor,
                )
                if grid.flex_interpolated is not None
                else None
            )
            amp = amp_full[mask] if amp_full is not None else None
            signed = _normalise_range(np.abs(smooth_proj)[mask], cfg.normalization_floor)
            adaptive_cost = signed + 1.0 - amp if amp is not None else signed
            max_abs = float(np.max(np.abs(smooth_proj)))
            eps = max(cfg.direction_epsilon_ratio * max_abs, 0.0)
            labels = np.where(smooth_proj > eps, 1, np.where(smooth_proj < -eps, -1, 0))
            runs = _label_runs(labels)
            sustained = _sustained_runs(runs, cfg.direction_persistence_samples)
            positive_before = [run for run in sustained if run[0] == 1]
            negative_after = [run for run in sustained if run[0] == -1]
            pass_mask = np.zeros(len(smooth_proj), dtype=bool)
            for i in np.flatnonzero(mask):
                if any(run[2] < i for run in positive_before) and any(run[1] >= i for run in negative_after):
                    pass_mask[i] = True
            if not bool(pass_mask.any()):
                ext_reasons.append("no_sustained_direction_transition")
            else:
                mask_indices = np.flatnonzero(mask)
                allowed_local = np.flatnonzero(pass_mask[mask_indices])
                allowed_indices = mask_indices[allowed_local]
                best_local_in_allowed = int(np.argmin(adaptive_cost[allowed_local]))
                allowed_local = int(allowed_local[best_local_in_allowed])
                best_index = int(allowed_indices[best_local_in_allowed])
                best_cost = float(adaptive_cost[allowed_local])
                conf = _cost_confidence(adaptive_cost, allowed_local, cfg.normalization_floor)
                ev = flex_evidence
                if ev is None and isinstance(signals, Mapping):
                    ev = signals.get("flex_evidence")
                ev_info = _flex_evidence(ev)
                boundaries, details, boundary_reasons = _extended_boundaries(
                    grid,
                    cfg,
                    smooth_proj,
                    amp_full,
                    best_index,
                    ev_info,
                    conf,
                )
                name = "adaptive_axis_plus_flex" if amp is not None else "adaptive_axis"
                method = (
                    "extended_axis_plus_flex_cost_sustained_sign"
                    if amp is not None
                    else "extended_axis_cost_sustained_sign_without_flex"
                )
                adaptive = _candidate(
                    name,
                    method,
                    time_ms=float(grid.t_ms[best_index]),
                    phase=float(grid.phase[best_index]),
                    cost=best_cost,
                    confidence=conf,
                    low=low,
                    high=high,
                )
                candidates.append(adaptive)
                preferred = name
                extended.update(details)
                ext_reasons.extend(boundary_reasons)
                if grid.diagnostics.flex_status != "available":
                    ext_reasons.append(grid.diagnostics.flex_reason or "flex_unavailable")
                # If a longer plateau was skipped for a missing/contradictory
                # cross-check, the result is still a valid directional estimate
                # but cannot be claimed as a confirmed complete four-stage.
                status = "available"
    if grid.diagnostics.imu_status == "incomplete":
        status = "incomplete"
    elif axis.status == "degenerate":
        status = "axis_degenerate"
    elif preferred is None:
        status = "unknown"
    if status == "available" and grid.diagnostics.flex_status != "available":
        # Directional evidence may still be usable without FLEX; the resolver
        # exposes the pending status and never claims a complete four-stage.
        ext_reasons.append("pending_flex_independent_direction")
    # If axis is valid but no adaptive candidate was found, no boundary data.
    if "boundaries" not in extended:
        extended["boundaries"] = tuple(
            _boundary_unavailable(n, ext_reasons[0] if ext_reasons else "extended_candidate_unavailable")
            for n in ("up_end", "top_leave", "down_end", "next_onset")
        )
        extended["direction_validation"] = {
            "status": "failed",
            "reason": ext_reasons[0] if ext_reasons else "extended_candidate_unavailable",
        }
        extended["plateau"] = None
        extended["a04_crosscheck"] = None
    all_reasons = list(dict.fromkeys([*reasons, *ext_reasons]))
    return TurnCandidates(
        strategy=strategy,
        rep_id=identity["rep_id"],
        session_id=identity["session_id"],
        set_id=identity["set_id"],
        revision=identity["revision"],
        start_ms=a,
        end_ms=b,
        grid=grid.diagnostics,
        axis=axis,
        candidates=tuple(candidates),
        preferred=preferred,
        status=status,
        reason=all_reasons[0] if all_reasons else None,
        reasons=tuple(all_reasons),
        search_low_phase=low,
        search_high_phase=high,
        extended=extended,
    )


__all__ = ["turn_candidates"]
