"""A13 elbow-trajectory input and the curl-only minimum route.

The batch-5 bridge accepts A13-B5-R1's ``Trajectory``/``to_dict()``,
``VisualCandidateSet.a11_elbow``, the A11 ``ElbowTrajectory`` shape, or an
equivalent frame mapping.  A13 ``break_before`` and long frame gaps cut
visible runs; missing/occluded points are never interpolated across.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from .config import PhaseConfig
from .errors import PhaseInputError
from .signals import rep_interval
from .types import TurnCandidate


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


@dataclass(frozen=True)
class ElbowTrajectory:
    """A13 hand-off shape for an already extracted elbow angle trajectory.

    ``t_ms`` are session milliseconds at frame-acquisition time.
    ``elbow_angle_deg`` is the interior shoulder-elbow-wrist angle in degrees.
    ``visible`` explicitly gates every frame; ``None`` angles are permitted
    only on invisible frames.  ``qualified`` is A13's view/visibility gate.
    """

    t_ms: tuple[float, ...]
    elbow_angle_deg: tuple[float | None, ...]
    visible: tuple[bool, ...]
    confidence: tuple[float, ...] | None = None
    view: str | None = None
    side: str | None = None
    qualified: bool | None = None
    source_ids: tuple[str, ...] = ()
    version: str | None = None
    trajectory_id: str | None = None
    session_id: str | None = None
    projection: str | None = None
    break_before: tuple[str | None, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "t_ms": [float(value) for value in self.t_ms],
            "elbow_angle_deg": [
                None if value is None else float(value) for value in self.elbow_angle_deg
            ],
            "visible": [bool(value) for value in self.visible],
            "confidence": None if self.confidence is None else [float(value) for value in self.confidence],
            "view": self.view,
            "side": self.side,
            "qualified": self.qualified,
            "source_ids": list(self.source_ids),
            "version": self.version,
            "trajectory_id": self.trajectory_id,
            "session_id": self.session_id,
            "projection": self.projection,
            "break_before": None
            if self.break_before is None
            else [None if item is None else str(item) for item in self.break_before],
        }


@dataclass(frozen=True)
class VisionEvaluation:
    """Result of the optional elbow-minimum evaluator (never raises for occlusion)."""

    status: str
    reason: str | None
    candidate: TurnCandidate | None
    trajectory_count: int
    visible_count: int
    view: str | None
    side: str | None
    qualified: bool | None
    prominence_deg: float | None
    source_ids: tuple[str, ...] = ()
    trajectory_id: str | None = None
    version: str | None = None
    coverage: float | None = None
    median_confidence: float | None = None
    break_count: int = 0
    break_metadata_present: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sequence(value: Any) -> list[Any]:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _samples_to_arrays(samples: Any) -> dict[str, list[Any]]:
    rows = _sequence(samples)
    times: list[Any] = []
    angles: list[Any] = []
    visible: list[Any] = []
    confidence: list[Any] = []
    break_before: list[Any] = []
    for row in rows:
        times.append(_get(row, "t_ms", _get(row, "time_ms", _get(row, "timestamp_ms"))))
        angles.append(_get(row, "elbow_angle_deg", _get(row, "elbow_angle", _get(row, "angle_deg"))))
        visible.append(_get(row, "visible", _get(row, "is_visible", True)))
        confidence.append(_get(row, "confidence", _get(row, "quality")))
        break_before.append(_get(row, "break_before"))
    return {
        "t_ms": times,
        "elbow_angle_deg": angles,
        "visible": visible,
        "confidence": confidence,
        "break_before": break_before,
    }


def _select_container(vision: Any) -> Any:
    for attribute in ("trajectory", "elbow", "elbow_trajectory", "a11_elbow"):
        nested = _get(vision, attribute)
        if nested is not None:
            return nested
    return vision


def coerce_elbow_trajectory(vision: Any) -> ElbowTrajectory:
    """Read the explicit hand-off shape; malformed shapes raise ``PhaseInputError``."""

    if isinstance(vision, ElbowTrajectory):
        return vision
    container = _select_container(vision)
    samples = _get(container, "samples", _get(container, "frames"))
    if samples is not None and _get(container, "t_ms") is None:
        arrays = _samples_to_arrays(samples)
    else:
        arrays = {}
    times = _get(container, "t_ms", _get(container, "times_ms", arrays.get("t_ms")))
    angles = _get(
        container,
        "elbow_angle_deg",
        _get(container, "elbow_angle", _get(container, "angle_deg", arrays.get("elbow_angle_deg"))),
    )
    visible = _get(container, "visible", _get(container, "visibility", arrays.get("visible")))
    confidence = _get(container, "confidence", _get(container, "quality", arrays.get("confidence")))
    view = _get(container, "view", _get(vision, "view"))
    side = _get(container, "side", _get(vision, "side"))
    qualified = _get(
        container,
        "qualified",
        _get(container, "view_qualified", _get(container, "eligible", _get(vision, "qualified"))),
    )
    source_ids = _get(container, "source_ids", _get(vision, "source_ids", ())) or ()
    version = _get(container, "version", _get(vision, "version"))
    trajectory_id = _get(container, "trajectory_id", _get(vision, "trajectory_id"))
    session_id = _get(container, "session_id", _get(vision, "session_id"))
    projection = _get(container, "projection", _get(vision, "projection"))
    break_before = _get(
        container,
        "break_before",
        _get(vision, "break_before", arrays.get("break_before")),
    )
    if times is None or angles is None:
        raise PhaseInputError(
            "invalid_elbow_trajectory",
            "vision needs t_ms and elbow_angle_deg, or samples with those fields",
        )
    times_list = _sequence(times)
    angles_list = _sequence(angles)
    if not times_list or not angles_list:
        raise PhaseInputError("empty_elbow_trajectory", "vision trajectory is empty")
    if len(times_list) != len(angles_list):
        raise PhaseInputError("elbow_trajectory_length_mismatch", "t_ms and elbow_angle_deg lengths differ")
    if visible is None:
        visible_list = [angle is not None for angle in angles_list]
    else:
        visible_list = _sequence(visible)
        if len(visible_list) != len(times_list):
            raise PhaseInputError("elbow_visibility_length_mismatch", "visible length differs from t_ms")
    try:
        numeric_t = [float(value) for value in times_list]
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_elbow_time", "vision t_ms must be numeric") from exc
    if not all(math.isfinite(value) for value in numeric_t):
        raise PhaseInputError("invalid_elbow_time", "vision t_ms contains NaN or infinity")
    if any(numeric_t[i] >= numeric_t[i + 1] for i in range(len(numeric_t) - 1)):
        raise PhaseInputError("vision_time_not_strictly_increasing", "vision t_ms must be strictly increasing")
    numeric_angles: list[float | None] = []
    numeric_visible: list[bool] = []
    for angle, is_visible in zip(angles_list, visible_list):
        is_vis = bool(is_visible)
        numeric_visible.append(is_vis)
        if is_vis:
            try:
                number = float(angle)
            except (TypeError, ValueError) as exc:
                raise PhaseInputError("invalid_elbow_angle", "visible frames need finite elbow angle") from exc
            if not math.isfinite(number):
                raise PhaseInputError("invalid_elbow_angle", "visible frames need finite elbow angle")
            if not (0.0 <= number <= 180.0):
                raise PhaseInputError("elbow_angle_out_of_range", "elbow angle must be in [0,180] degrees")
            numeric_angles.append(number)
        else:
            numeric_angles.append(None)
    numeric_confidence: tuple[float, ...] | None = None
    if confidence is not None:
        values = _sequence(confidence)
        if len(values) != len(times_list):
            raise PhaseInputError("elbow_confidence_length_mismatch", "confidence length differs from t_ms")
        try:
            numeric_confidence = tuple(float(value) for value in values)
        except (TypeError, ValueError) as exc:
            raise PhaseInputError("invalid_elbow_confidence", "vision confidence must be numeric") from exc
        if not all(math.isfinite(value) and 0.0 <= value <= 1.0 for value in numeric_confidence):
            raise PhaseInputError("invalid_elbow_confidence", "vision confidence must be finite in [0,1]")
    q = None if qualified is None else bool(qualified)
    sid = tuple(str(item) for item in source_ids) if _sequence(source_ids) else ()
    breaks: tuple[str | None, ...] | None = None
    if break_before is not None:
        values = _sequence(break_before)
        if len(values) != len(times_list):
            raise PhaseInputError(
                "elbow_break_before_length_mismatch",
                "break_before length differs from t_ms",
            )
        breaks = tuple(None if item is None else str(item) for item in values)
    return ElbowTrajectory(
        t_ms=tuple(numeric_t),
        elbow_angle_deg=tuple(numeric_angles),
        visible=tuple(numeric_visible),
        confidence=numeric_confidence,
        view=str(view) if view is not None else None,
        side=str(side) if side is not None else None,
        qualified=q,
        source_ids=sid,
        version=str(version) if version is not None else None,
        trajectory_id=str(trajectory_id) if trajectory_id is not None else None,
        session_id=str(session_id) if session_id is not None else None,
        projection=str(projection) if projection is not None else None,
        break_before=breaks,
    )


def _view_name_is_qualified(view: str | None) -> bool:
    if view is None:
        return False
    text = view.strip().lower()
    return text in {"side", "sagittal", "left_side", "right_side"} or text.endswith("_side")


def evaluate_elbow_minimum(
    vision: Any,
    rep: Any,
    *,
    predicted_class: str | None,
    cfg: PhaseConfig,
) -> VisionEvaluation:
    """Evaluate the A13-style elbow minimum only after A10 confirms ``curl``.

    Visibility breaks runs: no interpolation is performed over an occluded
    frame.  A candidate needs a visible contiguous trough with at least
    ``elbow_min_prominence_deg`` depth on both sides.  Returned confidence is
    an uncalibrated heuristic, not a probability.
    """

    if predicted_class != "curl":
        return VisionEvaluation("unavailable", "class_not_curl", None, 0, 0, None, None, None, None)
    if vision is None:
        return VisionEvaluation("unavailable", "vision_unavailable", None, 0, 0, None, None, None, None)
    traj = coerce_elbow_trajectory(vision)
    traj_n = len(traj.t_ms)
    traj_visible = tuple(bool(value) for value in traj.visible)
    visible_total = int(sum(traj_visible))
    a, b = rep_interval(rep)
    times = np.asarray(traj.t_ms, dtype=np.float64)
    in_rep = (times >= a) & (times < b)
    visible_array = np.asarray(traj_visible, dtype=bool)
    rep_frame_count = int(in_rep.sum())
    rep_visible_count = int(np.sum(visible_array & in_rep))
    coverage = float(rep_visible_count / rep_frame_count) if rep_frame_count else 0.0
    median_confidence: float | None = None
    if traj.confidence is not None:
        in_rep_conf = [
            traj.confidence[i]
            for i in np.flatnonzero(in_rep)
            if traj_visible[int(i)]
        ]
        if in_rep_conf:
            median_confidence = float(np.median(np.asarray(in_rep_conf, dtype=np.float64)))
    break_count = 0
    if traj.break_before is not None:
        break_count = int(
            sum(
                1
                for i in range(traj_n)
                if in_rep[i] and traj.break_before[i] is not None
            )
        )

    def reviewed(
        status: str,
        reason: str | None,
        candidate: TurnCandidate | None = None,
        prominence: float | None = None,
    ) -> VisionEvaluation:
        return VisionEvaluation(
            status=status,
            reason=reason,
            candidate=candidate,
            trajectory_count=traj_n,
            visible_count=visible_total,
            view=traj.view,
            side=traj.side,
            qualified=traj.qualified,
            prominence_deg=prominence,
            source_ids=traj.source_ids,
            trajectory_id=traj.trajectory_id,
            version=traj.version,
            coverage=coverage,
            median_confidence=median_confidence,
            break_count=break_count,
            break_metadata_present=traj.break_before is not None,
        )

    artifact_status = _get(vision, "status")
    if artifact_status == "unavailable" and _get(vision, "a11_elbow") is not None:
        return reviewed(
            "unavailable",
            str(_get(vision, "reason") or "vision_unavailable"),
        )
    if traj.qualified is False or (traj.qualified is None and not _view_name_is_qualified(traj.view)):
        return reviewed("unavailable", "vision_not_qualified_side_view")
    rep_side = _get(rep, "side")
    if traj.side is not None and rep_side is not None and traj.side != rep_side:
        return reviewed("unavailable", "vision_side_mismatch")
    rep_session = _get(rep, "session_id")
    if (
        traj.session_id is not None
        and rep_session is not None
        and str(traj.session_id) != str(rep_session)
    ):
        return reviewed("unavailable", "vision_session_mismatch")
    if rep_frame_count < 3:
        return reviewed("unavailable", "vision_too_few_frames_in_rep")
    # Split on visibility, A13 break_before, and long frame gaps.  A break at
    # the first frame of a new run is its boundary, not a point to bridge.
    best: tuple[float, float, int, int] | None = None
    index = 0
    n = traj_n
    while index < n:
        if not (visible_array[index] and in_rep[index]):
            index += 1
            continue
        run_start = index
        index += 1
        while index < n and visible_array[index] and in_rep[index]:
            if traj.break_before is not None and traj.break_before[index] is not None:
                break
            if times[index] - times[index - 1] > cfg.elbow_max_gap_ms:
                break
            index += 1
        run_end = index - 1
        if run_end - run_start + 1 < 3:
            continue
        angles: list[float] = []
        for i in range(run_start, run_end + 1):
            value = traj.elbow_angle_deg[i]
            if value is not None:
                angles.append(float(value))
        if len(angles) < 3:
            continue
        angle_arr = np.asarray([traj.elbow_angle_deg[i] for i in range(run_start, run_end + 1)], dtype=np.float64)
        minimum = float(np.min(angle_arr))
        min_positions = np.flatnonzero(np.isclose(angle_arr, minimum, rtol=0.0, atol=1e-9))
        centre_local = int(np.rint(np.mean(min_positions)))
        left = angle_arr[:centre_local]
        right = angle_arr[centre_local + 1 :]
        if len(left) == 0 or len(right) == 0:
            continue
        prominence = float(min(float(np.max(left)) - minimum, float(np.max(right)) - minimum))
        if prominence < cfg.elbow_min_prominence_deg:
            continue
        # Midpoint of the minimum-angle plateau, in session ms.
        plateau_start = run_start + int(min_positions[0])
        plateau_end = run_start + int(min_positions[-1])
        candidate_time = float((times[plateau_start] + times[plateau_end]) / 2.0)
        confidence = float(np.clip(prominence / max(cfg.elbow_min_prominence_deg, 1.0), 0.0, 1.0))
        if traj.confidence is not None:
            q_values = [traj.confidence[i] for i in range(plateau_start, plateau_end + 1)]
            confidence *= float(np.median(q_values)) if q_values else 1.0
        # Higher prominence wins; earlier time breaks an equal-prominence tie.
        if best is None or prominence > best[0] or (prominence == best[0] and candidate_time < best[1]):
            best = (prominence, candidate_time, plateau_start, plateau_end)
    if best is None:
        return reviewed("unavailable", "vision_no_usable_elbow_minimum")
    prominence, candidate_time, _, _ = best
    confidence = float(np.clip(prominence / max(cfg.elbow_min_prominence_deg, 1.0), 0.0, 1.0))
    if traj.confidence is not None:
        plateau_start, plateau_end = best[2], best[3]
        q_values = [traj.confidence[i] for i in range(plateau_start, plateau_end + 1)]
        if q_values:
            confidence *= float(np.median(q_values))
    candidate = TurnCandidate(
        name="vision_elbow_minimum",
        method="a13_elbow_angle_minimum",
        time_ms=candidate_time,
        phase=float((candidate_time - a) / float(b - a)),
        cost=None,
        confidence=confidence,
        available=True,
        reason=None,
        search_low_phase=0.0,
        search_high_phase=1.0,
    )
    return reviewed("available", None, candidate, prominence)


__all__ = [
    "ElbowTrajectory",
    "VisionEvaluation",
    "coerce_elbow_trajectory",
    "evaluate_elbow_minimum",
]
