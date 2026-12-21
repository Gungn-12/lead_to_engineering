"""A13 ``visual_candidates``: event-independent round-trip candidates.

The detector never reads A09 confirmed events, A10 labels, plan boundaries or
targets.  It only looks at one geometrically qualified signal series:

* sagittal (side) view  -> ``elbow_angle_deg``  (high -> low -> high cycle)
* frontal (front/back) -> ``upper_arm_trunk_deg`` (low -> high -> low cycle)
* explicit choice        -> ``wrist_above_shoulder`` for a press trajectory

A turning point is confirmed by a hysteresis reversal threshold (default
10 deg); there is no absolute 145 degree gate, no 0.8 s minimum duration and no
"first three reps define the target" rule.  Occlusion, a gap longer than
``max_gap_ms``, and a position/calibration/mirror/resolution change all cut
the series; nothing is interpolated across a cut.
"""

from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

import numpy as np

from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    SCHEMA_VERSION,
    VisionConfig,
    load_config,
)
from .errors import VisionInputError
from .specs import (
    METRIC_FIELDS,
    SIGNAL_ABBREV,
    SIGNAL_CYCLE,
    SIGNAL_QUALIFIED_PROJECTIONS,
)
from .trajectory import coerce_trajectory
from .types import Trajectory, VisualCandidateSet

_SIGNALS = ("elbow_angle_deg", "upper_arm_trunk_deg", "wrist_above_shoulder")
_REASON_KEYS = {
    "elbow_angle_deg": "elbow",
    "upper_arm_trunk_deg": "upper_arm_trunk",
    "wrist_above_shoulder": "wrist",
}


def _series(traj: Trajectory, signal: str) -> tuple[list[float | None], list[float]]:
    if signal == "elbow_angle_deg":
        return list(traj.elbow_angle_deg), list(traj.elbow_confidence)
    if signal == "upper_arm_trunk_deg":
        return list(traj.upper_arm_trunk_deg), list(traj.upper_arm_trunk_confidence)
    return list(traj.wrist_above_shoulder), list(traj.wrist_confidence)


def _visible_runs(
    values: Sequence[float | None],
    times: Sequence[float],
    break_before: Sequence[str | None],
    max_gap_ms: float,
) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for i, value in enumerate(values):
        if value is None:
            if start is not None:
                runs.append((start, i - 1))
                start = None
            continue
        if start is None:
            start = i
        elif break_before[i] is not None or times[i] - times[i - 1] > max_gap_ms:
            runs.append((start, i - 1))
            start = i
    if start is not None:
        runs.append((start, len(values) - 1))
    return runs


def _smooth(values: Sequence[float], window: int) -> list[float]:
    if window <= 1:
        return [float(v) for v in values]
    radius = window // 2
    n = len(values)
    out: list[float] = []
    for i in range(n):
        lo = max(0, i - radius)
        hi = min(n, i + radius + 1)
        out.append(float(np.mean(values[lo:hi])))
    return out


def _turning_points(values: Sequence[float], threshold: float) -> list[tuple[int, str]]:
    """Hysteresis zigzag: confirmed local extrema (index, 'max'|'min')."""

    n = len(values)
    if n < 3:
        return []
    turns: list[tuple[int, str]] = []
    direction = 0
    hi = 0
    lo = 0
    for i in range(1, n):
        value = values[i]
        if direction == 0:
            if value > values[hi]:
                hi = i
            if value < values[lo]:
                lo = i
            if values[hi] - value >= threshold:
                turns.append((hi, "max"))
                direction = -1
                lo = i
            elif value - values[lo] >= threshold:
                turns.append((lo, "min"))
                direction = 1
                hi = i
        elif direction == 1:
            if value > values[hi]:
                hi = i
            elif values[hi] - value >= threshold:
                turns.append((hi, "max"))
                direction = -1
                lo = i
        else:  # direction == -1
            if value < values[lo]:
                lo = i
            elif value - values[lo] >= threshold:
                turns.append((lo, "min"))
                direction = 1
                hi = i
    # A series may end exactly at the returned extreme (no following reversal
    # exists to confirm it).  If the final running extreme is at least one
    # hysteresis threshold beyond the last confirmed turn, record it as a
    # terminal turn.  This keeps the final completed repetition and never
    # fills a missing return with invented samples.
    if direction == 1 and turns and values[hi] - values[turns[-1][0]] >= threshold:
        turns.append((hi, "max"))
    elif direction == -1 and turns and values[turns[-1][0]] - values[lo] >= threshold:
        turns.append((lo, "min"))
    return turns


def _cycles(turns: Sequence[tuple[int, str]], polarity: str) -> list[tuple[int, int, int]]:
    pattern = ("max", "min", "max") if polarity == "high_low_high" else ("min", "max", "min")
    out: list[tuple[int, int, int]] = []
    for i in range(len(turns) - 2):
        kinds = (turns[i][1], turns[i + 1][1], turns[i + 2][1])
        if kinds == pattern:
            out.append((turns[i][0], turns[i + 1][0], turns[i + 2][0]))
    return out


def _unavailable_cause(traj: Trajectory, signal: str) -> str:
    key = _REASON_KEYS[signal]
    codes = []
    for reason in traj.reasons:
        code = reason.get(key)
        if code:
            codes.append(code)
    if not codes:
        return "no_usable_signal"
    if any(code.startswith("landmark_missing") or code.startswith("low_confidence") for code in codes):
        return "visual_occluded"
    if any(code.startswith("degenerate") for code in codes):
        return "degenerate_geometry"
    if any(code == "no_body_scale" for code in codes):
        return "no_body_scale"
    return "visual_unavailable"


def _unavailable_evidence(
    traj: Trajectory,
    signal: str | None,
    reason: str,
    n_usable: int,
    config_version: str = CONFIG_VERSION,
) -> dict[str, Any]:
    digest_src = "|".join(
        [traj.trajectory_id, str(signal), reason, ",".join(traj.source_ids)]
    )
    digest = hashlib.sha1(digest_src.encode("utf-8")).hexdigest()[:12]
    times = traj.t_ms
    payload: dict[str, Any] = {
        "signal": signal,
        "view": traj.view,
        "projection": traj.projection,
        "side": traj.side,
        "visible_frames": int(n_usable),
        "total_frames": int(len(times)),
        "algorithm_version": ALGORITHM_VERSION,
        "config_version": config_version,
    }
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "record_type": "evidence",
        "id": f"ev-visual-{digest}",
        "revision": 1,
        "source_ids": list(traj.source_ids),
        "event_time_ms": float(times[0]),
        "available_at_ms": float(times[-1]),
        "revision_time_ms": float(times[-1]),
        "kind": "visual_candidate",
        "quality": 0.0,
        "status": "unavailable",
        "reason": reason,
        "payload": payload,
    }
    if times[-1] > times[0]:
        record["interval"] = {"start_ms": float(times[0]), "end_ms": float(times[-1])}
    return record


def visual_candidates(
    trajectory: Trajectory | Mapping[str, Any],
    *,
    config: VisionConfig | None = None,
    signal: str = "auto",
) -> VisualCandidateSet:
    """Detect independent visual round-trip candidates from one trajectory.

    Parameters
    ----------
    trajectory:
        :class:`Trajectory` or its ``to_dict()`` mapping (A11-style elbow
        mappings are accepted via ``coerce_trajectory``).
    config:
        Optional :class:`VisionConfig`.
    signal:
        ``auto`` (sagittal -> elbow angle; frontal -> upper-arm/trunk angle),
        or an explicit metric key.  No class label, confirmed rep, target or
        plan boundary is read.

    Returns
    -------
    VisualCandidateSet
        ``candidates`` are A01 ``candidate`` records (``kind="visual_repetition"``,
        ``status="tentative"``, ``countable=False``) ready for A09
        ``ingest_visual_candidates``; ``evidence`` are A01 ``evidence`` records
        (``kind="visual_candidate"``); ``turns`` carry the elbow angle and
        heuristic confidence for A11; ``a11_elbow`` is an ElbowTrajectory-shaped
        mapping with the full angle/confidence series.

    Raises
    ------
    VisionInputError
        ``invalid_trajectory``, ``unknown_signal`` or coerced-array shape
        errors.
    """

    cfg = config or load_config()
    traj = coerce_trajectory(trajectory, cfg)

    if signal not in ("auto",) and signal not in _SIGNALS:
        raise VisionInputError("unknown_signal", f"signal must be 'auto' or one of {_SIGNALS}")

    a11_elbow = traj.to_a11_elbow_trajectory()
    n = traj.n_frames

    chosen: str | None
    if signal == "auto":
        if traj.projection == "sagittal":
            chosen = "elbow_angle_deg"
        elif traj.projection == "frontal":
            chosen = "upper_arm_trunk_deg"
        else:
            chosen = None
    else:
        chosen = signal

    if chosen is None:
        evidence = _unavailable_evidence(traj, None, "view_not_qualified", 0)
        return VisualCandidateSet(
            status="unavailable",
            reason="view_not_qualified",
            signal=None,
            candidates=(),
            evidence=(evidence,),
            turns=(),
            a11_elbow=a11_elbow,
            diagnostics={
                "n_frames": n,
                "n_usable_signal_frames": 0,
                "n_runs": 0,
                "n_turning_points": 0,
                "n_candidates": 0,
                "view": traj.view,
                "projection": traj.projection,
            },
        )

    qualified = traj.projection in SIGNAL_QUALIFIED_PROJECTIONS[chosen]
    values, confidences = _series(traj, chosen)
    n_usable = sum(1 for value in values if value is not None)
    if not qualified:
        evidence = _unavailable_evidence(traj, chosen, "view_not_qualified", n_usable)
        return VisualCandidateSet(
            status="unavailable",
            reason="view_not_qualified",
            signal=chosen,
            candidates=(),
            evidence=(evidence,),
            turns=(),
            a11_elbow=a11_elbow,
            diagnostics={
                "n_frames": n,
                "n_usable_signal_frames": n_usable,
                "n_runs": 0,
                "n_turning_points": 0,
                "n_candidates": 0,
                "view": traj.view,
                "projection": traj.projection,
            },
        )

    unit = METRIC_FIELDS[chosen][2]
    threshold = cfg.hysteresis_deg if unit == "deg" else cfg.hysteresis_wrist_ratio
    runs = _visible_runs(values, traj.t_ms, traj.break_before, cfg.max_gap_ms)

    candidates: list[dict[str, Any]] = []
    evidence_list: list[dict[str, Any]] = []
    turns_out: list[dict[str, Any]] = []
    n_turning_points = 0
    n_short_runs = 0

    for start_i, end_i in runs:
        run_len = end_i - start_i + 1
        if run_len < cfg.min_visible_frames:
            n_short_runs += 1
            continue
        run_values = [float(values[i]) for i in range(start_i, end_i + 1)]  # type: ignore[arg-type]
        run_values = _smooth(run_values, cfg.smoothing_samples)
        run_turns = _turning_points(run_values, threshold)
        n_turning_points += len(run_turns)
        if len(run_turns) < 3:
            continue
        for local_start, local_turn, local_end in _cycles(run_turns, SIGNAL_CYCLE[chosen]):
            start_idx = start_i + local_start
            turn_idx = start_i + local_turn
            end_idx = start_i + local_end
            start_t = float(traj.t_ms[start_idx])
            turn_t = float(traj.t_ms[turn_idx])
            end_t = float(traj.t_ms[end_idx])
            if not start_t < end_t:
                continue
            span_values = [float(values[i]) for i in range(start_idx, end_idx + 1)]  # type: ignore[arg-type]
            high = float(np.max(span_values))
            low = float(np.min(span_values))
            excursion = float(high - low)
            if excursion <= 0.0:
                continue
            start_value = float(values[start_idx])  # type: ignore[arg-type]
            end_value = float(values[end_idx])  # type: ignore[arg-type]
            turn_value = float(values[turn_idx])  # type: ignore[arg-type]
            span_conf = np.asarray(
                [float(confidences[i]) for i in range(start_idx, end_idx + 1)], dtype=np.float64
            )
            score = float(np.clip(float(np.median(span_conf)), 0.0, 1.0))

            digest_src = "|".join(
                [
                    traj.session_id or "",
                    traj.side,
                    chosen,
                    traj.trajectory_id,
                    f"{start_t:.3f}",
                    f"{end_t:.3f}",
                    ",".join(traj.source_ids),
                ]
            )
            hash8 = hashlib.sha1(digest_src.encode("utf-8")).hexdigest()[:8]
            cand_id = (
                f"vc-{traj.side[0]}-{SIGNAL_ABBREV[chosen]}-"
                f"{int(round(start_t * 1000))}-{int(round(end_t * 1000))}-{hash8}"
            )
            ev_id = f"{cand_id}-ev"

            payload: dict[str, Any] = {
                "candidate_id": cand_id,
                "signal": chosen,
                "unit": unit,
                "view": traj.view,
                "projection": traj.projection,
                "side": traj.side,
                "start_ms": start_t,
                "end_ms": end_t,
                "turn_time_ms": turn_t,
                "start_value": start_value,
                "turn_value": turn_value,
                "end_value": end_value,
                "peak_value": high,
                "trough_value": low,
                "excursion": excursion,
                "n_frames": int(end_idx - start_idx + 1),
                "elapsed_ms": end_t - start_t,
                "frame_confidence_median": score,
                "confidence_semantics": (
                    "heuristic median of per-frame keypoint confidence, not a probability"
                ),
                "algorithm_version": ALGORITHM_VERSION,
                "config_version": CONFIG_VERSION,
            }
            if chosen == "elbow_angle_deg":
                payload["elbow_angle_deg"] = turn_value
                payload["elbow_confidence"] = score
                payload["prominence_deg"] = excursion
                payload["a11_turn_hint"] = {
                    "time_ms": turn_t,
                    "elbow_angle_deg": turn_value,
                    "prominence_deg": excursion,
                    "confidence": score,
                }

            evidence_record: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "record_type": "evidence",
                "id": ev_id,
                "revision": 1,
                "source_ids": list(traj.source_ids),
                "event_time_ms": turn_t,
                "available_at_ms": end_t,
                "revision_time_ms": end_t,
                "kind": "visual_candidate",
                "interval": {"start_ms": start_t, "end_ms": end_t},
                "quality": score,
                "status": "available",
                "payload": payload,
            }
            candidate_record: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "record_type": "candidate",
                "id": cand_id,
                "revision": 1,
                "source_ids": list(traj.source_ids),
                "event_time_ms": start_t,
                "available_at_ms": end_t,
                "revision_time_ms": end_t,
                "kind": "visual_repetition",
                "side": traj.side,
                "source_path": "vision",
                "start_ms": start_t,
                "end_ms": end_t,
                "score": score,
                "status": "tentative",
                "countable": False,
                "evidence_ids": [ev_id],
                "reason": f"visual_roundtrip:{chosen}",
            }
            candidates.append(candidate_record)
            evidence_list.append(evidence_record)
            turns_out.append(
                {
                    "candidate_id": cand_id,
                    "time_ms": turn_t,
                    "time_index": int(turn_idx),
                    "signal": chosen,
                    "value": turn_value,
                    "elbow_angle_deg": turn_value if chosen == "elbow_angle_deg" else None,
                    "prominence": excursion,
                    "prominence_deg": excursion if unit == "deg" else None,
                    "confidence": score,
                    "side": traj.side,
                    "view": traj.view,
                    "source_ids": list(traj.source_ids),
                    "version": ALGORITHM_VERSION,
                }
            )

    diagnostics: dict[str, Any] = {
        "n_frames": n,
        "n_usable_signal_frames": n_usable,
        "n_runs": len(runs),
        "n_short_runs": n_short_runs,
        "n_turning_points": n_turning_points,
        "n_candidates": len(candidates),
        "view": traj.view,
        "projection": traj.projection,
        "signal": chosen,
        "hysteresis": threshold,
    }

    if not candidates:
        reason = _unavailable_cause(traj, chosen) if n_usable == 0 else "no_roundtrip_detected"
        evidence_list = [_unavailable_evidence(traj, chosen, reason, n_usable)]
        return VisualCandidateSet(
            status="unavailable",
            reason=reason,
            signal=chosen,
            candidates=(),
            evidence=tuple(evidence_list),
            turns=(),
            a11_elbow=a11_elbow,
            diagnostics=diagnostics,
        )

    return VisualCandidateSet(
        status="available",
        reason=None,
        signal=chosen,
        candidates=tuple(candidates),
        evidence=tuple(evidence_list),
        turns=tuple(turns_out),
        a11_elbow=a11_elbow,
        diagnostics=diagnostics,
    )


__all__ = ["visual_candidates"]
