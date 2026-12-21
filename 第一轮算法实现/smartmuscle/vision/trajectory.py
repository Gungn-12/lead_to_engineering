"""A13 ``extract_trajectory``: keypoints -> per-frame kinematics.

Coordinate conventions (all documented in docs/modules/A13.md):

* Input keypoints may be normalized (x,y in [0,1] of the frame) or pixel
  coordinates.  Normalized coordinates are converted to isotropic pixels by
  multiplying x by width and y by height; pixel coordinates are kept.  Every
  angle is therefore resolution-invariant.
* ``mirrored`` frames are un-mirrored by ``x_px -> width - x_px``.  Anatomical
  landmark labels (left/right) are selected by the ``side`` argument, never
  by where a point happens to sit on screen.  A mirror never changes an angle.
* Image y grows downward.  ``wrist_above_shoulder`` is
  ``(y_shoulder - y_wrist) / body_scale``: positive means the wrist is higher
  than the shoulder on screen.  ``body_scale`` is the median
  shoulder->hip torso length, else the median shoulder->elbow upper-arm
  length (recorded in ``body_scale_source``).
* ``upper_arm_trunk_deg`` is the angle between shoulder->elbow and
  shoulder->hip: 0 deg = upper arm aligned with the trunk (hanging down).
* ``trunk_from_vertical_deg`` is the unsigned angle between shoulder->hip and
  image-down; ``trunk_lean_signed_deg`` is positive when the hip is on the
  screen-left of the shoulder after mirror un-flipping.  Interpreting a sign
  as anterior/posterior lean needs extra facing metadata; A13 does not
  invent it.  Without a usable hip both trunk metrics are ``None``.
* The elbow angle is the interior shoulder-elbow-wrist angle in [0,180] via
  a clamped cosine.  A zero-length bone yields ``None`` (unknown).
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Mapping, Sequence

import numpy as np

from .config import ALGORITHM_VERSION, VisionConfig, load_config
from .errors import VisionInputError
from .specs import (
    PROJECTION_SAGITTAL,
    PROJECTION_UNKNOWN,
    normalize_side,
    normalize_view,
)
from .types import Trajectory

_RECORD_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_MEDIAPIPE_INDEX = {
    "left": {"shoulder": 11, "elbow": 13, "wrist": 15, "hip": 23},
    "right": {"shoulder": 12, "elbow": 14, "wrist": 16, "hip": 24},
}
_POINT_NAMES = ("shoulder", "elbow", "wrist", "hip")
_SAME_METRIC_REASON_KEYS = ("elbow", "upper_arm_trunk", "trunk", "wrist")


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _first(obj: Any, names: Sequence[str], default: Any = None) -> Any:
    for name in names:
        value = _get(obj, name, None)
        if value is not None:
            return value
    return default


def _finite(value: Any, code: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise VisionInputError(code, f"expected a finite number, got {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise VisionInputError(code, f"non-finite number {value!r}")
    return number


def _confidence_of(point: Any) -> float:
    for key in ("confidence", "visibility", "score"):
        value = _get(point, key, None)
        if value is not None:
            number = _finite(value, "invalid_confidence")
            if not 0.0 <= number <= 1.0:
                raise VisionInputError("invalid_confidence", f"confidence {number} outside [0,1]")
            return number
    return 1.0


def _sequence(value: Any) -> list[Any] | None:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return None


def _keypoint_map(raw: Any, side: str) -> dict[str, Any] | None:
    """Return a mapping of our four point names to raw landmark objects."""

    if raw is None:
        return None
    seq = _sequence(raw)
    if seq is not None and not isinstance(raw, Mapping):
        if len(seq) < 33:
            raise VisionInputError(
                "missing_keypoints",
                "a landmark list must be a MediaPipe-length list (>=33) or a name mapping",
            )
        indices = _MEDIAPIPE_INDEX[side]
        return {name: seq[indices[name]] for name in _POINT_NAMES}
    if isinstance(raw, Mapping):
        lowered = {str(key).lower(): value for key, value in raw.items()}
        aliases: dict[str, tuple[str, ...]] = {
            "shoulder": (f"{side}_shoulder", "shoulder", f"{side[0]}s"),
            "elbow": (f"{side}_elbow", "elbow", f"{side[0]}e"),
            "wrist": (f"{side}_wrist", "wrist", f"{side[0]}w"),
            "hip": (f"{side}_hip", "hip", f"{side[0]}h"),
        }
        out: dict[str, Any] = {}
        for name in _POINT_NAMES:
            for alias in aliases[name]:
                if alias in lowered:
                    out[name] = lowered[alias]
                    break
        return out
    raise VisionInputError("invalid_keypoints", "keypoints must be a mapping or landmark sequence")


def _frame_size(frame: Any) -> tuple[Any, Any]:
    width = _first(frame, ("width", "image_width", "frame_width"))
    height = _first(frame, ("height", "image_height", "frame_height"))
    if width is None or height is None:
        size = _first(frame, ("image_size", "image_size_px", "frame_size"))
        if isinstance(size, Mapping):
            width = width if width is not None else size.get("width")
            height = height if height is not None else size.get("height")
        elif isinstance(size, (list, tuple)) and len(size) == 2:
            width = width if width is not None else size[0]
            height = height if height is not None else size[1]
    if width is not None:
        width = _finite(width, "invalid_frame_size")
        if width <= 0:
            raise VisionInputError("invalid_frame_size", "width must be > 0")
    if height is not None:
        height = _finite(height, "invalid_frame_size")
        if height <= 0:
            raise VisionInputError("invalid_frame_size", "height must be > 0")
    return width, height


def _coord_space(frame: Any) -> str:
    text = str(_first(frame, ("coord_space", "coordinates", "coordinate_space"), "normalized")).strip().lower()
    if text in {"normalized", "norm", "unit", "0_1"}:
        return "normalized"
    if text in {"pixel", "pixels", "px"}:
        return "pixel"
    raise VisionInputError("invalid_coord_space", f"unknown coordinate space {text!r}")


def _source_ids(frame: Any) -> list[str]:
    value = _first(frame, ("source_ids", "source_id"), None)
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    seq = _sequence(value)
    if seq is None:
        raise VisionInputError("invalid_source_id", "source_ids must be a string or sequence of strings")
    return [str(item) for item in seq]


def _validate_source_id(token: str) -> None:
    if not _RECORD_ID.match(token):
        raise VisionInputError("invalid_source_id", f"source id {token!r} is not an ASCII record-id token")


def _as_number_tuple(values: Sequence[Any], name: str, *, allow_none: bool = False) -> tuple[Any, ...]:
    out: list[Any] = []
    for value in values:
        if value is None:
            if not allow_none:
                raise VisionInputError("invalid_trajectory", f"{name} cannot contain null")
            out.append(None)
        else:
            number = _finite(value, "invalid_trajectory")
            out.append(number)
    return tuple(out)


def _id_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        for key in ("id", "calibration_id", "version"):
            if value.get(key) is not None:
                return value.get(key)
        return repr(sorted(value.items()))
    return value


def extract_trajectory(
    frames: Sequence[Any],
    view: str,
    side: str,
    *,
    config: VisionConfig | None = None,
    session_id: str | None = None,
) -> Trajectory:
    """Extract a per-frame kinematic trajectory from pose keypoints.

    Parameters
    ----------
    frames:
        Sequence of per-frame mappings.  Required: ``t_ms`` (session ms at
        *frame acquisition*), ``keypoints``; for normalized coordinates also
        ``width``/``height``.  Optional: ``mirrored``, ``coord_space``
        (``normalized`` default or ``pixel``), ``source_id(s)``,
        ``binding_id``/``binding_segment_id``, ``calibration_id``/**mapping**,
        ``track_id``/``person_id``, per-frame ``view``/``side`` (must agree).
    view, side:
        Camera position text (``side``/``sagittal``/``left_side``/``right_side``
        -> sagittal; ``front``/``back``/``frontal`` -> frontal) and the
        anatomical side whose landmarks are read.
    config:
        Optional :class:`VisionConfig`; default loaded from
        ``configs/A13/vision.v1.json``.
    session_id:
        Optional; if frames carry ``session_id`` too they must agree.

    Returns
    -------
    Trajectory
        ``t_ms`` strictly increasing (session ms); angles in degrees, wrist
        height in body-scale units.  Unknown values are ``None`` with a reason
        in ``reasons[i]``; no interpolation across occlusion or gaps.

    Raises
    ------
    VisionInputError
        Stable ``code`` for malformed keys/times/coordinates/confidence/ids,
        invalid view/side or mixed session ids.
    """

    cfg = config or load_config()
    side_n = normalize_side(side)
    view_text, projection = normalize_view(view)
    if not view_text:
        raise VisionInputError("invalid_view", "view must be a non-empty string")

    seq = _sequence(frames)
    if seq is None:
        raise VisionInputError("frames_not_sequence", "frames must be a sequence of per-frame mappings")
    if not seq:
        raise VisionInputError("empty_frames", "at least one frame is required")

    width_first: Any = None
    height_first: Any = None
    mirrored_first: bool | None = None
    session_ids: list[str] = []
    source_ids: list[str] = []
    default_source_used = False
    rows: list[dict[str, Any]] = []

    for order, frame in enumerate(seq):
        if frame is None:
            raise VisionInputError("invalid_frame", f"frame {order} is None")
        t_ms = _first(frame, ("t_ms", "time_ms", "timestamp_ms"))
        if t_ms is None:
            raise VisionInputError("missing_time", f"frame {order} has no t_ms")
        t_ms = _finite(t_ms, "non_finite_time")
        if t_ms < 0:
            raise VisionInputError("negative_time", f"frame {order} has negative t_ms")
        width, height = _frame_size(frame)
        space = _coord_space(frame)
        if space == "normalized" and (width is None or height is None):
            raise VisionInputError(
                "missing_frame_size",
                f"frame {order}: normalized coordinates need width and height",
            )
        mirrored = bool(_first(frame, ("mirrored", "mirror"), False))
        if mirrored and width is None:
            raise VisionInputError("missing_frame_size", f"frame {order}: mirrored frame needs width")
        frame_view = _first(frame, ("view",), None)
        if frame_view is not None:
            _text, frame_projection = normalize_view(frame_view)
            if frame_projection != projection and not (frame_projection == PROJECTION_UNKNOWN and projection == PROJECTION_UNKNOWN):
                raise VisionInputError(
                    "view_mismatch",
                    f"frame {order} view {frame_view!r} disagrees with extract view {view!r}",
                )
        frame_side = _first(frame, ("side",), None)
        if frame_side is not None and normalize_side(frame_side) != side_n:
            raise VisionInputError("side_mismatch", f"frame {order} side disagrees with extract side")

        raw_points = _first(frame, ("keypoints", "landmarks", "pose"))
        if raw_points is None:
            raise VisionInputError("missing_keypoints", f"frame {order} has no keypoints")
        point_map = _keypoint_map(raw_points, side_n)
        if point_map is None:
            raise VisionInputError("missing_keypoints", f"frame {order} has no keypoints")

        points: dict[str, tuple[float, float, float] | None] = {}
        missing_reasons: dict[str, str] = {}
        for name in _POINT_NAMES:
            raw_point = point_map.get(name)
            if raw_point is None:
                points[name] = None
                missing_reasons[name] = "missing"
                continue
            x = _finite(_first(raw_point, ("x",)), "invalid_keypoint")
            y = _finite(_first(raw_point, ("y",)), "invalid_keypoint")
            conf = _confidence_of(raw_point)
            if conf < cfg.min_confidence:
                points[name] = None
                missing_reasons[name] = "low_confidence"
                continue
            if space == "normalized":
                x = x * width
                y = y * height
            if mirrored:
                x = width - x
            points[name] = (x, y, conf)

        frame_session = _first(frame, ("session_id",), None)
        if frame_session is not None:
            session_ids.append(str(frame_session))
        frame_sources = _source_ids(frame)
        if frame_sources:
            source_ids.extend(frame_sources)
        else:
            default_source_used = True

        if width_first is None:
            width_first = width
            height_first = height
            mirrored_first = mirrored
        rows.append(
            {
                "t_ms": t_ms,
                "order": order,
                "points": points,
                "missing": missing_reasons,
                "width": width,
                "height": height,
                "mirrored": mirrored,
                "binding_id": _id_value(_first(frame, ("binding_id", "binding_segment_id"), None)),
                "calibration_id": _id_value(_first(frame, ("calibration_id", "calibration"), None)),
                "track_id": _id_value(_first(frame, ("track_id", "person_id", "subject_id"), None)),
                "source_ids": frame_sources,
                "session_id": frame_session,
            }
        )

    distinct_sessions = sorted(set(session_ids))
    if len(distinct_sessions) > 1:
        raise VisionInputError("mixed_session_ids", f"frames carry several session ids: {distinct_sessions}")
    if distinct_sessions and session_id is not None and str(session_id) != distinct_sessions[0]:
        raise VisionInputError("session_id_mismatch", "session_id argument disagrees with frame session_id")
    if session_id is not None:
        final_session_id: str | None = str(session_id)
    elif distinct_sessions:
        final_session_id = distinct_sessions[0]
    else:
        final_session_id = None

    if source_ids:
        # Preserve first-seen order and drop exact repeats.
        source_ids = list(dict.fromkeys(source_ids))
        for token in source_ids:
            _validate_source_id(token)
    else:
        source_ids = ["a13-video-frames"]
        default_source_used = True

    # Stable time sort; duplicate timestamps keep the earliest input order.
    rows.sort(key=lambda row: (row["t_ms"], row["order"]))
    deduped: list[dict[str, Any]] = []
    dup_times = 0
    for row in rows:
        if deduped and row["t_ms"] == deduped[-1]["t_ms"]:
            dup_times += 1
            continue
        deduped.append(row)
    rows = deduped

    n = len(rows)
    times = np.asarray([row["t_ms"] for row in rows], dtype=np.float64)

    def usable(name: str, i: int) -> tuple[float, float, float] | None:
        return rows[i]["points"][name]

    def make_reason(missing: str | None, name: str) -> str | None:
        if missing is not None:
            if missing == "low_confidence":
                return f"low_confidence_{name}"
            return f"landmark_missing_{name}"
        return None

    # ---------- body scale (global, deterministic) ----------
    torso_lengths: list[float] = []
    upper_lengths: list[float] = []
    for i in range(n):
        sh = usable("shoulder", i)
        hip = usable("hip", i)
        el = usable("elbow", i)
        if sh is not None and hip is not None:
            length = math.hypot(hip[0] - sh[0], hip[1] - sh[1])
            if length > cfg.min_bone_px:
                torso_lengths.append(length)
        if sh is not None and el is not None:
            length = math.hypot(el[0] - sh[0], el[1] - sh[1])
            if length > cfg.min_bone_px:
                upper_lengths.append(length)
    if torso_lengths:
        body_scale: float | None = float(np.median(np.asarray(torso_lengths)))
        body_scale_source = "torso_length"
    elif upper_lengths:
        body_scale = float(np.median(np.asarray(upper_lengths)))
        body_scale_source = "upper_arm_length"
    else:
        body_scale = None
        body_scale_source = None

    # ---------- per-frame metrics ----------
    elbow_angle: list[float | None] = []
    elbow_conf: list[float] = []
    uat_angle: list[float | None] = []
    uat_conf: list[float] = []
    trunk_deg: list[float | None] = []
    trunk_signed: list[float | None] = []
    trunk_conf: list[float] = []
    wrist_h: list[float | None] = []
    wrist_conf: list[float] = []
    reasons: list[dict[str, str | None]] = []

    for i, row in enumerate(rows):
        missing = row["missing"]
        sh = usable("shoulder", i)
        el = usable("elbow", i)
        wr = usable("wrist", i)
        hip = usable("hip", i)
        reason: dict[str, str | None] = {key: None for key in _SAME_METRIC_REASON_KEYS}

        # elbow angle
        if sh is None:
            reason["elbow"] = make_reason(missing.get("shoulder"), "shoulder")
        elif el is None:
            reason["elbow"] = make_reason(missing.get("elbow"), "elbow")
        elif wr is None:
            reason["elbow"] = make_reason(missing.get("wrist"), "wrist")
        else:
            u = np.asarray(sh[:2]) - np.asarray(el[:2])
            v = np.asarray(wr[:2]) - np.asarray(el[:2])
            nu = float(np.linalg.norm(u))
            nv = float(np.linalg.norm(v))
            if nu <= cfg.min_bone_px:
                reason["elbow"] = "degenerate_upper_arm"
            elif nv <= cfg.min_bone_px:
                reason["elbow"] = "degenerate_forearm"
            else:
                cos = float(np.clip(np.dot(u, v) / (nu * nv), -1.0, 1.0))
                elbow_angle.append(math.degrees(math.acos(cos)))
                elbow_conf.append(min(sh[2], el[2], wr[2]))
                reason["elbow"] = None
        if reason["elbow"] is not None:
            elbow_angle.append(None)
            elbow_conf.append(0.0)

        # upper arm relative to trunk (needs hip)
        if sh is None:
            reason["upper_arm_trunk"] = make_reason(missing.get("shoulder"), "shoulder")
        elif el is None:
            reason["upper_arm_trunk"] = make_reason(missing.get("elbow"), "elbow")
        elif hip is None:
            reason["upper_arm_trunk"] = make_reason(missing.get("hip"), "hip")
        else:
            a = np.asarray(el[:2]) - np.asarray(sh[:2])
            t = np.asarray(hip[:2]) - np.asarray(sh[:2])
            na = float(np.linalg.norm(a))
            nt = float(np.linalg.norm(t))
            if na <= cfg.min_bone_px:
                reason["upper_arm_trunk"] = "degenerate_upper_arm"
            elif nt <= cfg.min_bone_px:
                reason["upper_arm_trunk"] = "degenerate_trunk"
            else:
                cos = float(np.clip(np.dot(a, t) / (na * nt), -1.0, 1.0))
                uat_angle.append(math.degrees(math.acos(cos)))
                uat_conf.append(min(sh[2], el[2], hip[2]))
                reason["upper_arm_trunk"] = None
        if reason["upper_arm_trunk"] is not None:
            uat_angle.append(None)
            uat_conf.append(0.0)

        # trunk from vertical
        if sh is None:
            reason["trunk"] = make_reason(missing.get("shoulder"), "shoulder")
        elif hip is None:
            reason["trunk"] = make_reason(missing.get("hip"), "hip")
        else:
            t = np.asarray(hip[:2]) - np.asarray(sh[:2])
            nt = float(np.linalg.norm(t))
            if nt <= cfg.min_bone_px:
                reason["trunk"] = "degenerate_trunk"
            else:
                # angle between trunk vector and image-down (0,1)
                cos = float(np.clip(t[1] / nt, -1.0, 1.0))
                trunk_deg.append(math.degrees(math.acos(cos)))
                # positive = hip is on the screen-left of the shoulder (mirror-normalized frame)
                trunk_signed.append(math.degrees(math.atan2(-float(t[0]), float(t[1]))))
                trunk_conf.append(min(sh[2], hip[2]))
                reason["trunk"] = None
        if reason["trunk"] is not None:
            trunk_deg.append(None)
            trunk_signed.append(None)
            trunk_conf.append(0.0)

        # wrist height relative to shoulder, body-scale units, positive = above
        if sh is None:
            reason["wrist"] = make_reason(missing.get("shoulder"), "shoulder")
        elif wr is None:
            reason["wrist"] = make_reason(missing.get("wrist"), "wrist")
        elif body_scale is None:
            reason["wrist"] = "no_body_scale"
        else:
            wrist_h.append((sh[1] - wr[1]) / body_scale)
            wrist_conf.append(min(sh[2], wr[2]))
            reason["wrist"] = None
        if reason["wrist"] is not None:
            wrist_h.append(None)
            wrist_conf.append(0.0)

        reasons.append(reason)

    # ---------- breaks (long gap / position / calibration / mirror / resolution) ----------
    break_before: list[str | None] = [None] * n
    for i in range(1, n):
        prev = rows[i - 1]
        cur = rows[i]
        if times[i] - times[i - 1] > cfg.max_gap_ms:
            break_before[i] = "long_gap"
        elif prev["binding_id"] != cur["binding_id"] or prev["track_id"] != cur["track_id"]:
            break_before[i] = "position_change"
        elif prev["calibration_id"] != cur["calibration_id"]:
            break_before[i] = "calibration_change"
        elif prev["mirrored"] != cur["mirrored"]:
            break_before[i] = "mirror_change"
        elif prev["width"] != cur["width"] or prev["height"] != cur["height"]:
            break_before[i] = "resolution_change"

    visible = tuple(value is not None for value in elbow_angle)

    # visible runs (used by diagnostics; visual_candidates recomputes runs per signal)
    segments: list[dict[str, Any]] = []
    start: int | None = None
    for i in range(n):
        if not visible[i]:
            if start is not None:
                segments.append(
                    {
                        "segment_id": f"seg-{len(segments):03d}",
                        "start_index": start,
                        "end_index": i - 1,
                        "start_ms": float(times[start]),
                        "end_ms": float(times[i - 1]),
                        "n_frames": i - start,
                        "end_reason": "occlusion",
                    }
                )
                start = None
            continue
        if start is None:
            start = i
        elif break_before[i] is not None:
            segments.append(
                {
                    "segment_id": f"seg-{len(segments):03d}",
                    "start_index": start,
                    "end_index": i - 1,
                    "start_ms": float(times[start]),
                    "end_ms": float(times[i - 1]),
                    "n_frames": i - start,
                    "end_reason": break_before[i],
                }
            )
            start = i
    if start is not None:
        segments.append(
            {
                "segment_id": f"seg-{len(segments):03d}",
                "start_index": start,
                "end_index": n - 1,
                "start_ms": float(times[start]),
                "end_ms": float(times[n - 1]),
                "n_frames": n - start,
                "end_reason": "end",
            }
        )

    digest_src = "|".join(
        [side_n, view_text, f"{times[0]:.6f}", f"{times[-1]:.6f}", ",".join(source_ids), str(n)]
    )
    digest = hashlib.sha1(digest_src.encode("utf-8")).hexdigest()[:10]
    trajectory_id = f"traj-{side_n[0]}-{digest}"

    diagnostics: dict[str, Any] = {
        "n_input_frames": len(seq),
        "n_frames": n,
        "duplicate_timestamps_dropped": dup_times,
        "default_source_used": default_source_used,
        "n_visible_elbow_frames": int(sum(visible)),
        "segments": segments,
        "n_breaks": {name: break_before.count(name) for name in set(break_before) if name is not None},
        "n_context_breaks": int(sum(1 for value in break_before if value is not None)),
        "result_resolution": (width_first, height_first),
        "mirrored": mirrored_first,
        "view_input": view,
        "contract_version": "1.0.0",
    }

    return Trajectory(
        trajectory_id=trajectory_id,
        t_ms=tuple(float(value) for value in times),
        elbow_angle_deg=tuple(elbow_angle),
        visible=visible,
        elbow_confidence=tuple(elbow_conf),
        upper_arm_trunk_deg=tuple(uat_angle),
        upper_arm_trunk_confidence=tuple(uat_conf),
        trunk_from_vertical_deg=tuple(trunk_deg),
        trunk_lean_signed_deg=tuple(trunk_signed),
        trunk_confidence=tuple(trunk_conf),
        wrist_above_shoulder=tuple(wrist_h),
        wrist_confidence=tuple(wrist_conf),
        reasons=tuple(reasons),
        break_before=tuple(break_before),
        view=view_text,
        projection=projection,
        side=side_n,
        mirrored=mirrored_first,
        width=width_first,
        height=height_first,
        qualified=projection == PROJECTION_SAGITTAL,
        source_ids=tuple(source_ids),
        session_id=final_session_id,
        body_scale=body_scale,
        body_scale_source=body_scale_source,
        diagnostics=diagnostics,
        version=ALGORITHM_VERSION,
    )


def coerce_trajectory(obj: Any, config: VisionConfig | None = None) -> Trajectory:
    """Accept a :class:`Trajectory`, its ``to_dict()`` mapping, or A11-style mapping.

    A11-style ``ElbowTrajectory`` mappings (only ``t_ms``, ``elbow_angle_deg``,
    ``visible``, ``confidence``, ``view``, ``side``, ``qualified``,
    ``source_ids``, ``version``) are accepted; the other metric arrays are
    filled with ``None``/0.0 and marked unavailable.  This lets A13 consume
    trajectories produced by other producers without inventing values.
    """

    from .specs import normalize_view

    if isinstance(obj, Trajectory):
        return obj
    if not isinstance(obj, Mapping):
        # attribute-style object (e.g. A11's ElbowTrajectory dataclass)
        t_ms = _get(obj, "t_ms", None)
        elbow = _get(obj, "elbow_angle_deg", None)
        if t_ms is None or elbow is None:
            raise VisionInputError("invalid_trajectory", "trajectory needs t_ms and elbow_angle_deg")
        data = {
            "t_ms": t_ms,
            "elbow_angle_deg": elbow,
            "visible": _get(obj, "visible", None),
            "confidence": _get(obj, "confidence", None),
            "view": _get(obj, "view", None),
            "side": _get(obj, "side", None),
            "qualified": _get(obj, "qualified", None),
            "source_ids": _get(obj, "source_ids", ()),
            "version": _get(obj, "version", None),
        }
    else:
        data = dict(obj)

    times_raw = data.get("t_ms")
    angles_raw = data.get("elbow_angle_deg")
    if times_raw is None or angles_raw is None:
        raise VisionInputError("invalid_trajectory", "trajectory needs t_ms and elbow_angle_deg")
    times_seq = _sequence(times_raw)
    angles_seq = _sequence(angles_raw)
    if times_seq is None or angles_seq is None:
        raise VisionInputError("invalid_trajectory", "t_ms and elbow_angle_deg must be sequences")
    if not times_seq:
        raise VisionInputError("empty_trajectory", "trajectory must contain at least one frame")
    if len(times_seq) != len(angles_seq):
        raise VisionInputError("trajectory_length_mismatch", "t_ms and elbow_angle_deg lengths differ")
    times = _as_number_tuple(times_seq, "t_ms")
    angles = _as_number_tuple(angles_seq, "elbow_angle_deg", allow_none=True)
    for i in range(1, len(times)):
        if times[i] <= times[i - 1]:
            raise VisionInputError("trajectory_time_not_increasing", "t_ms must be strictly increasing")

    def optional_array(name: str, default: Any, *, allow_none: bool = True) -> tuple[Any, ...]:
        value = data.get(name)
        if value is None:
            return tuple(default for _ in range(len(times)))
        seq = _sequence(value)
        if seq is None or len(seq) != len(times):
            raise VisionInputError("trajectory_length_mismatch", f"{name} length differs from t_ms")
        if allow_none:
            return _as_number_tuple(seq, name, allow_none=True)
        return _as_number_tuple(seq, name, allow_none=False)

    visible_raw = data.get("visible")
    if visible_raw is None:
        visible = tuple(angle is not None for angle in angles)
    else:
        vis_seq = _sequence(visible_raw)
        if vis_seq is None or len(vis_seq) != len(times):
            raise VisionInputError("trajectory_length_mismatch", "visible length differs from t_ms")
        visible = tuple(bool(item) for item in vis_seq)
        for i, is_visible in enumerate(visible):
            if is_visible and angles[i] is None:
                raise VisionInputError("trajectory_invalid_visibility", f"visible frame {i} has no elbow angle")
            if not is_visible and angles[i] is not None:
                angles = list(angles)
                angles[i] = None
                angles = tuple(angles)

    conf_raw = data.get("confidence")
    if conf_raw is None:
        conf_raw = data.get("elbow_confidence")
    if conf_raw is None:
        elbow_conf = tuple(1.0 if v is not None else 0.0 for v in angles)
    else:
        elbow_conf = optional_array("confidence", 0.0, allow_none=False) if "confidence" in data else optional_array("elbow_confidence", 0.0, allow_none=False)
    for i, value in enumerate(elbow_conf):
        if not 0.0 <= value <= 1.0:
            raise VisionInputError("invalid_trajectory", "confidence must be within [0,1]")
    for i, value in enumerate(angles):
        if value is not None and not 0.0 <= value <= 180.0:
            raise VisionInputError("invalid_trajectory", "elbow angle outside [0,180]")

    view_text = data.get("view")
    view_text = str(view_text).strip().lower() if view_text is not None else "unknown"
    projection = data.get("projection")
    if projection is None:
        _text, projection = normalize_view(view_text)
    qualified = data.get("qualified")
    if qualified is None:
        qualified = projection == PROJECTION_SAGITTAL

    side = data.get("side")
    side = str(side) if side is not None else None
    if side is None:
        side = "unknown"

    break_before_raw = data.get("break_before")
    if break_before_raw is None:
        cfg = config or load_config()
        break_before_list: list[str | None] = [None] * len(times)
        for i in range(1, len(times)):
            if times[i] - times[i - 1] > cfg.max_gap_ms:
                break_before_list[i] = "long_gap"
        break_before = tuple(break_before_list)
    else:
        seq = _sequence(break_before_raw)
        if seq is None or len(seq) != len(times):
            raise VisionInputError("trajectory_length_mismatch", "break_before length differs from t_ms")
        break_before = tuple(None if item is None else str(item) for item in seq)

    reasons_raw = data.get("reasons")
    if reasons_raw is None:
        reasons = tuple({"elbow": None if v is not None else "unavailable"} for v in angles)
    else:
        seq = _sequence(reasons_raw)
        if seq is None or len(seq) != len(times):
            raise VisionInputError("trajectory_length_mismatch", "reasons length differs from t_ms")
        reasons = tuple(dict(item) if isinstance(item, Mapping) else {"elbow": str(item)} for item in seq)

    source_ids_raw = data.get("source_ids") or ["a13-video-frames"]
    if isinstance(source_ids_raw, str):
        source_ids_raw = [source_ids_raw]
    source_ids = tuple(str(item) for item in source_ids_raw)
    if not source_ids:
        source_ids = ("a13-video-frames",)

    def arr(name: str) -> tuple[Any, ...]:
        if name == "elbow_angle_deg":
            return tuple(angles)
        if name == "elbow_confidence":
            return tuple(elbow_conf)
        value = data.get(name)
        if value is None:
            if name.endswith("_confidence"):
                return tuple(0.0 for _ in times)
            return tuple(None for _ in times)
        seq = _sequence(value)
        if seq is None or len(seq) != len(times):
            raise VisionInputError("trajectory_length_mismatch", f"{name} length differs from t_ms")
        return _as_number_tuple(seq, name, allow_none="conf" not in name)

    uat = arr("upper_arm_trunk_deg")
    uat_conf = arr("upper_arm_trunk_confidence")
    trunk_deg = arr("trunk_from_vertical_deg")
    trunk_signed = arr("trunk_lean_signed_deg")
    trunk_conf = arr("trunk_confidence")
    wrist_h = arr("wrist_above_shoulder")
    wrist_conf = arr("wrist_confidence")

    diagnostics = dict(data.get("diagnostics") or {})
    digest_src = "|".join([side, view_text, f"{times[0]:.6f}", f"{times[-1]:.6f}", ",".join(source_ids), str(len(times))])
    digest = hashlib.sha1(digest_src.encode("utf-8")).hexdigest()[:10]
    trajectory_id = str(data.get("trajectory_id") or f"traj-{side[:1]}-{digest}")

    return Trajectory(
        trajectory_id=trajectory_id,
        t_ms=times,
        elbow_angle_deg=tuple(angles),
        visible=visible,
        elbow_confidence=tuple(elbow_conf),
        upper_arm_trunk_deg=tuple(uat),
        upper_arm_trunk_confidence=tuple(uat_conf),
        trunk_from_vertical_deg=tuple(trunk_deg),
        trunk_lean_signed_deg=tuple(trunk_signed),
        trunk_confidence=tuple(trunk_conf),
        wrist_above_shoulder=tuple(wrist_h),
        wrist_confidence=tuple(wrist_conf),
        reasons=reasons,
        break_before=break_before,
        view=view_text,
        projection=str(projection),
        side=side,
        mirrored=data.get("mirrored"),
        width=data.get("width"),
        height=data.get("height"),
        qualified=bool(qualified),
        source_ids=source_ids,
        session_id=data.get("session_id"),
        body_scale=data.get("body_scale"),
        body_scale_source=data.get("body_scale_source"),
        diagnostics=diagnostics,
        version=str(data.get("version") or ALGORITHM_VERSION),
    )


__all__ = ["extract_trajectory", "coerce_trajectory"]
