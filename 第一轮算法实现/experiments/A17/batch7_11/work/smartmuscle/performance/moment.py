"""A14 ``review_moment(load, geometry, phases)`` — external-load gravity moment.

Strict applicability (first version)
------------------------------------
Known dumbbell mass, fixed camera, pixel->metre scale calibration, an
approximate sagittal plane, slow curl, a real dumbbell-centre COM (the wrist
keypoint alone is never accepted as the COM) and a known gravity direction.

``M_ext(t) = m * g * d(t)`` where ``d`` is the perpendicular distance from the
elbow rotation axis to the line of action of gravity through the dumbbell
centre of mass (metres).  This is **not** a net joint moment: forearm weight
and angular-acceleration inertial terms are not included.

When absolute calibration is missing the review is explicitly *relative*
(``moment_high_basis = "relative_lever"``), never N*m.  Three peak families
are reported side-by-side on one concentric progress axis:

* ``moment_high_intervals``    high external-gravity-moment (or relative-lever) regions
* ``deceleration_intervals``  mid-range sustained speed-deceleration regions
* ``emg_peak_intervals``       local EMG activity regions

They may be absent and are never forced to coincide.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from typing import Any, Mapping

from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    PerformanceConfig,
    load_config,
)
from .errors import PerformanceInputError
from .types import (
    DISCLAIMER,
    MOMENT_UNIT,
    MetricValue,
    MomentReview,
    PeakRegion,
)
from .util import get_field, is_number
from .windows import get_concentric_window

_ARM_KEYS = ("horizontal_arm_m", "horizontal_lever_m", "lever_arm_m", "lever_arm")
_COM_KEYS = (
    "dumbbell_center_px",
    "dumbbell_com_px",
    "display_center_px",
    "object_center_px",
    "dumbbell_center",
)
_WRIST_KEYS = ("wrist_px", "wrist_point_px", "wrist_center_px")
_ELBOW_KEYS = ("elbow_axis_px", "elbow_px", "elbow_center_px")
_GRAVITY_KEYS = ("gravity_direction", "gravity_dir", "gravity_vector")
_SCALE_KEYS = ("meters_per_pixel", "scale_m_per_px", "pixel_to_meter", "m_per_px")


def _first_field(obj: Any, keys: tuple[str, ...]) -> tuple[Any, str | None]:
    for key in keys:
        value = get_field(obj, key, None)
        if value is not None:
            return value, key
    return None, None


def _float_list(value: Any, code: str, label: str, *, allow_none: bool = True) -> list[float | None]:
    if isinstance(value, (str, bytes, Mapping)) or value is None:
        raise PerformanceInputError(code, f"{label} must be a sequence")
    try:
        rows = list(value)
    except TypeError as exc:  # pragma: no cover - defensive
        raise PerformanceInputError(code, f"{label} must be a sequence") from exc
    out: list[float | None] = []
    for i, item in enumerate(rows):
        if item is None and allow_none:
            out.append(None)
            continue
        if not is_number(item):
            raise PerformanceInputError(code, f"{label}[{i}] must be a finite number")
        out.append(float(item))
    return out


def _point_xy(point: Any) -> tuple[float, float] | None:
    if point is None:
        return None
    if isinstance(point, Mapping):
        x = point.get("x")
        y = point.get("y")
    elif isinstance(point, (list, tuple)) and len(point) >= 2:
        x, y = point[0], point[1]
    else:
        return None
    if not is_number(x) or not is_number(y):
        return None
    return float(x), float(y)


def _points(value: Any, n: int, *, constant_ok: bool, label: str) -> list[tuple[float, float] | None] | None:
    """Read one point or a per-frame point sequence; ``None`` if malformed constant."""

    if value is None:
        return None
    single = _point_xy(value)
    if single is not None and isinstance(value, Mapping):
        if constant_ok:
            return [single] * n
        return None
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and all(is_number(item) for item in value):
            if constant_ok:
                return [(float(value[0]), float(value[1]))] * n
            return None
        if len(value) != n:
            raise PerformanceInputError(
                "geometry_length_mismatch", f"{label} must have the same length as t_ms"
            )
        points = []
        for i, item in enumerate(value):
            xy = _point_xy(item)
            if item is not None and xy is None:
                raise PerformanceInputError(
                    "invalid_keypoint", f"{label}[{i}] must be an [x, y] point or null"
                )
            points.append(xy)
        return points
    raise PerformanceInputError("invalid_keypoint", f"{label} must be a point sequence")


def _gravity_vector(value: Any) -> tuple[float, float] | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"down", "downward"}:
            return 0.0, 1.0
        if text in {"up", "upward"}:
            return 0.0, -1.0
        return None
    point = _point_xy(value)
    if point is None and isinstance(value, Mapping):
        dx = value.get("dx", value.get("vx"))
        dy = value.get("dy", value.get("vy"))
        if is_number(dx) and is_number(dy):
            point = (float(dx), float(dy))
    if point is None:
        return None
    if point[0] == 0.0 and point[1] == 0.0:
        return None
    return point


def _scale_of(geometry: Any) -> tuple[float | None, str | None]:
    calibration = get_field(geometry, "calibration", None)
    for key in _SCALE_KEYS:
        value = get_field(geometry, key, None)
        version = get_field(geometry, "calibration_version", None)
        if value is None and isinstance(calibration, Mapping):
            value = calibration.get(key)
            version = calibration.get("calibration_version", version)
        if is_number(value):
            if float(value) <= 0.0:
                return None, None
            return float(value), None if version is None else str(version)
    return None, None


def _parse_load(load: Any) -> dict[str, Any]:
    if load is None:
        return {"mass_kg": None, "reason": "load_missing", "source_ids": ()}
    if isinstance(load, bool):
        raise PerformanceInputError("invalid_load", "load must be kg mass, not a bool")
    if is_number(load):
        mass = float(load)
        if mass < 0.0:
            raise PerformanceInputError("invalid_load_mass", "mass kg must be >= 0")
        return {"mass_kg": mass, "reason": None, "source_ids": ()}
    if isinstance(load, Mapping):
        raw_mass = load.get("mass_kg", load.get("mass"))
        unit = load.get("unit")
        if raw_mass is None:
            return {
                "mass_kg": None,
                "reason": "load_missing",
                "source_ids": tuple(str(x) for x in (load.get("source_ids") or ())),
            }
        if unit is not None and str(unit) != "kg":
            return {
                "mass_kg": None,
                "reason": "load_unit_not_kg",
                "source_ids": tuple(str(x) for x in (load.get("source_ids") or ())),
            }
        if not is_number(raw_mass):
            raise PerformanceInputError("invalid_load_mass", "mass_kg must be a finite number")
        mass = float(raw_mass)
        if mass < 0.0:
            raise PerformanceInputError("invalid_load_mass", "mass kg must be >= 0")
        return {
            "mass_kg": mass,
            "reason": None,
            "source_ids": tuple(str(x) for x in (load.get("source_ids") or ())),
        }
    raise PerformanceInputError("invalid_load", "load must be a mass in kg or a mapping")


def _angle_at(times: list[float], angles: list[float | None] | None, target: float) -> float | None:
    if angles is None or len(angles) != len(times):
        return None
    idx = bisect_right(times, target)
    # exact match or interpolation between finite bracketing samples
    left = idx - 1
    if left < 0:
        left = 0
    if left < len(times) and times[left] == target:
        return angles[left]
    if 0 <= left < len(times) - 1:
        right = left + 1
        a, b = angles[left], angles[right]
        if a is not None and b is not None and times[right] != times[left]:
            weight = (target - times[left]) / (times[right] - times[left])
            return float(a) + (float(b) - float(a)) * weight
        if a is not None:
            return float(a)
        if b is not None:
            return float(b)
    if 0 <= left < len(times) and angles[left] is not None:
        return float(angles[left])
    return None


def _smooth(values: list[float | None], width: int) -> list[float | None]:
    if width <= 1:
        return list(values)
    half = width // 2
    out: list[float | None] = []
    n = len(values)
    for i in range(n):
        window = [v for v in values[max(0, i - half) : min(n, i + half + 1)] if v is not None]
        out.append(sum(window) / len(window) if window else None)
    return out


def review_moment(
    load: Any,
    geometry: Any,
    phases: Any,
    *,
    emg_activity: Any = None,
    emg_clean: bool | None = None,
    config: PerformanceConfig | None = None,
) -> MomentReview:
    """Review high external-gravity-moment, deceleration and EMG peak regions.

    Parameters
    ----------
    load:
        Known dumbbell mass in kg: ``10`` / ``10.0`` or
        ``{"mass_kg": 10.0, "unit": "kg"}``.  Missing mass -> absolute moment
        ``null`` (reason ``load_missing``).
    geometry:
        Mapping with ``t_ms`` (session ms, strictly increasing) and either
        ``horizontal_arm_m`` (metres; scalar or per-sample) or pixel geometry:
        ``dumbbell_center_px`` (COM, not the wrist), ``elbow_axis_px``,
        ``gravity_direction`` ([gx,gy] or ``"down"``) and
        ``meters_per_pixel`` + ``calibration_version``.  Optional
        ``elbow_angle_deg`` (for deceleration and angle axis),
        ``speed_mps``, ``calibration`` sub-mapping, identity/source fields.
        Absolute moment additionally requires
        ``action`` containing ``curl``, ``camera_fixed: true``,
        ``plane``/``view`` sagittal and ``speed_class: "slow"`` (or
        ``applicability`` sub-mapping with those keys).
    phases:
        A11 ``PhaseResolution``/to_dict, a phase interval list or a mapping
        with ``phases``.  Only its ``concentric`` interval is used
        (``[start_ms, end_ms)``).
    emg_activity:
        Optional local EMG envelope mapping (``t_ms``, ``value_uv``,
        optional ``valid``/``emg_clean``/``source_ids``).  May also be
        embedded in ``geometry["emg_activity"]``.  ``emg_clean is False``
        suppresses only the EMG interpretation, never the speed/moment work.
    emg_clean:
        Cleanliness flag from A09/A05 (``None`` = unknown).
    config:
        Optional :class:`PerformanceConfig`.

    Returns
    -------
    MomentReview
        Three interval families, pairwise peak separations on the shared
        concentric progress axis, absolute/relative moment status and the
        explicit non-net-joint-moment disclaimer.
    """

    cfg = config or load_config()
    reasons: list[str] = []
    warnings: list[str] = []

    if not isinstance(geometry, Mapping):
        raise PerformanceInputError("invalid_geometry", "geometry must be a mapping")

    emg_activity = emg_activity if emg_activity is not None else geometry.get("emg_activity")
    if emg_clean is None and isinstance(emg_activity, Mapping):
        if isinstance(emg_activity.get("emg_clean"), bool):
            emg_clean = emg_activity.get("emg_clean")
    if emg_clean is None and isinstance(geometry.get("emg_clean"), bool):
        emg_clean = geometry.get("emg_clean")

    raw_t = geometry.get("t_ms", geometry.get("times_ms"))
    if raw_t is None:
        raise PerformanceInputError("geometry_times_missing", "geometry needs t_ms")
    t_values = _float_list(raw_t, "invalid_time_series", "t_ms", allow_none=False)
    t_ms = [float(v) for v in t_values if v is not None]
    for i in range(1, len(t_ms)):
        if t_ms[i] <= t_ms[i - 1]:
            raise PerformanceInputError(
                "geometry_time_not_increasing", "t_ms must be strictly increasing"
            )
    n = len(t_ms)

    angles_raw = geometry.get("elbow_angle_deg", geometry.get("angle_deg"))
    angles: list[float | None] | None = None
    if angles_raw is not None:
        angles = _float_list(angles_raw, "invalid_angle_series", "elbow_angle_deg")
        if len(angles) != n:
            raise PerformanceInputError("geometry_length_mismatch", "elbow_angle_deg length != t_ms")

    window = get_concentric_window(phases)
    phase_status: str | None = None
    phase_start: float | None = None
    phase_end: float | None = None
    if window is not None:
        phase_start = float(window["start_ms"])
        phase_end = float(window["end_ms"])
        phase_status = window.get("status")

    def _identity(*names: str) -> Any:
        for name in names:
            value = get_field(geometry, name, None)
            if value is not None:
                return value
            value = get_field(phases, name, None)
            if value is not None:
                return value
        return None

    session_id = _identity("session_id")
    set_id = _identity("set_id")
    rep_id = _identity("rep_id", "id")
    revision = _identity("revision")
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)):
        revision = None

    source_ids_list: list[str] = []
    for holder in (geometry, phases):
        raw_ids = get_field(holder, "source_ids", None)
        if isinstance(raw_ids, (list, tuple)):
            source_ids_list.extend(str(x) for x in raw_ids)
        elif isinstance(raw_ids, str) and raw_ids:
            source_ids_list.append(raw_ids)
    source_ids = tuple(dict.fromkeys(source_ids_list))

    load_info = _parse_load(load)
    mass = load_info["mass_kg"]

    # ------------------------------------------------------------- lever arm
    lever_reason: str | None = None
    lever_values: list[float | None] | None = None
    lever_unit: str | None = None
    lever_mode: str | None = None
    wrist_only = bool(
        geometry.get("only_wrist_point") is True
        or geometry.get("com_is_wrist_point") is True
        or str(geometry.get("com_source", geometry.get("center_source", ""))).lower().find("wrist") >= 0
    )

    raw_arm, arm_key = _first_field(geometry, _ARM_KEYS)
    if raw_arm is not None:
        if is_number(raw_arm):
            lever_values = [abs(float(raw_arm))] * n
        else:
            parsed = _float_list(raw_arm, "invalid_lever_series", "horizontal_arm_m")
            if len(parsed) != n:
                raise PerformanceInputError(
                    "geometry_length_mismatch", "horizontal_arm_m must have the same length as t_ms"
                )
            lever_values = [None if v is None else abs(float(v)) for v in parsed]
        lever_unit = "m"
        lever_mode = "direct_horizontal_arm_m"
    elif wrist_only:
        lever_reason = "com_unavailable_wrist_not_com"
    else:
        raw_com, com_key = _first_field(geometry, _COM_KEYS)
        raw_elbow, elbow_key = _first_field(geometry, _ELBOW_KEYS)
        if raw_com is None:
            raw_wrist, _ = _first_field(geometry, _WRIST_KEYS)
            if raw_wrist is not None:
                lever_reason = "com_unavailable_wrist_not_com"
            else:
                lever_reason = "lever_arm_missing"
        elif raw_elbow is None:
            lever_reason = "elbow_axis_missing"
        else:
            com_points = _points(raw_com, n, constant_ok=False, label="dumbbell_center_px")
            elbow_points = _points(raw_elbow, n, constant_ok=True, label="elbow_axis_px")

            raw_gravity, _ = _first_field(geometry, _GRAVITY_KEYS)
            gravity = _gravity_vector(raw_gravity)
            if gravity is None:
                lever_reason = "gravity_direction_missing"
            else:
                magnitude = math.hypot(gravity[0], gravity[1])
                gx = gravity[0] / magnitude
                gy = gravity[1] / magnitude
                scale, _version = _scale_of(geometry)
                dist_px: list[float | None] = []
                for i in range(n):
                    com = com_points[i] if com_points is not None else None
                    elbow = elbow_points[i] if elbow_points is not None else None
                    if com is None or elbow is None:
                        dist_px.append(None)
                        continue
                    vx = com[0] - elbow[0]
                    vy = com[1] - elbow[1]
                    # perpendicular distance from the elbow axis to the gravity line
                    dist_px.append(abs(vx * gy - vy * gx))
                if scale is not None:
                    lever_values = [None if d is None else d * scale for d in dist_px]
                    lever_unit = "m"
                    lever_mode = "pixel_calibrated"
                else:
                    lever_values = dist_px
                    lever_unit = "px"
                    lever_mode = "pixel_uncalibrated"
                    warnings.append("scale_missing_relative_lever_only")

    lever_available = lever_values is not None and any(v is not None for v in lever_values)

    # ---------------------------------------------------- applicability gates
    applicability_view: Mapping[str, Any] = geometry
    nested = geometry.get("applicability")
    if isinstance(nested, Mapping):
        merged = dict(geometry)
        for key, value in nested.items():
            merged.setdefault(key, value)
        applicability_view = merged

    raw_action = applicability_view.get("action", applicability_view.get("exercise"))
    action_text = raw_action.strip().lower() if isinstance(raw_action, str) else ""
    action_ok = "curl" in action_text
    camera_ok = applicability_view.get("camera_fixed") is True
    raw_view = applicability_view.get("plane", applicability_view.get("view"))
    view_text = raw_view.strip().lower() if isinstance(raw_view, str) else ""
    plane_ok = ("sagittal" in view_text) or (view_text in {"side", "left_side", "right_side"})
    raw_speed = applicability_view.get("speed_class", applicability_view.get("motion_speed"))
    speed_text = raw_speed.strip().lower() if isinstance(raw_speed, str) else ""

    checks: list[dict[str, Any]] = []

    def _check(name: str, passed: bool, reason: str | None, detail: Any = None) -> None:
        checks.append(
            {
                "name": name,
                "status": "pass" if passed else "fail",
                "reason": None if passed else reason,
                "detail": detail,
            }
        )

    _check("load_known", mass is not None, load_info.get("reason"))
    _check(
        "lever_available",
        lever_available,
        lever_reason or "lever_arm_missing",
        {"mode": lever_mode, "unit": lever_unit},
    )
    _check(
        "scale_calibrated",
        lever_available and lever_unit == "m",
        "uncalibrated_scale",
        {"unit": lever_unit},
    )
    _check(
        "dumbbell_center_not_wrist",
        not wrist_only and (lever_available or lever_reason != "com_unavailable_wrist_not_com"),
        "com_unavailable_wrist_not_com",
    )
    _check(
        "gravity_direction_known",
        lever_mode in {"direct_horizontal_arm_m", "pixel_calibrated", "pixel_uncalibrated"},
        "gravity_direction_missing",
    )
    _check("action_curl", action_ok, "action_unverified" if not action_text else "unsupported_action")
    _check("camera_fixed", camera_ok, "camera_fixed_unknown" if applicability_view.get("camera_fixed") is None else "camera_not_fixed")
    _check("approximate_planar_sagittal", plane_ok, "plane_unknown" if not view_text else "unsupported_view")
    _check("slow_curl", "slow" in speed_text, "speed_class_unknown" if not speed_text else "not_slow_curl")

    absolute_reason: str | None = None
    for check in checks:
        if check["status"] != "pass":
            absolute_reason = check["reason"]
            break
    absolute_available = absolute_reason is None and mass is not None and lever_available and lever_unit == "m"
    if window is None:
        absolute_available = False
        if absolute_reason is None:
            absolute_reason = "concentric_phase_missing"

    gravity_m_s2 = cfg.gravity_m_s2
    raw_g = geometry.get("gravity_m_s2")
    if raw_g is not None:
        if not is_number(raw_g) or float(raw_g) <= 0.0:
            raise PerformanceInputError("invalid_gravity", "gravity_m_s2 must be > 0")
        gravity_m_s2 = float(raw_g)

    moment_values: list[float | None] | None = None
    if absolute_available and lever_values is not None:
        moment_values = [
            None if d is None else float(mass) * gravity_m_s2 * float(d) for d in lever_values
        ]

    # ------------------------------------------------------------- time windows
    analysis_start: float | None = None
    analysis_end: float | None = None
    if phase_start is not None and phase_end is not None:
        dur = phase_end - phase_start
        analysis_start = phase_start + cfg.exclusion_start_fraction * dur
        analysis_end = phase_end - cfg.exclusion_end_fraction * dur
        if analysis_end <= analysis_start:
            analysis_start = phase_start
            analysis_end = phase_end
            warnings.append("exclusion_window_empty_using_full_concentric_phase")

    def _finite_in_window(values: list[float | None] | None, start: float, end: float) -> list[int]:
        if values is None:
            return []
        return [i for i, v in enumerate(values) if v is not None and start <= t_ms[i] <= end]

    def _progress(t: float) -> float:
        if phase_start is None or phase_end is None or phase_end <= phase_start:
            return 0.0
        return max(0.0, min(1.0, (t - phase_start) / (phase_end - phase_start)))

    # -------------------------------------------------- high-moment intervals
    moment_high_intervals: list[PeakRegion] = []
    moment_high_status = "unavailable"
    moment_high_reason: str | None = None
    moment_high_basis: str | None = None
    max_moment_nm: float | None = None
    max_relative_lever: float | None = None

    if phase_start is None or phase_end is None:
        moment_high_reason = "concentric_phase_missing"
        reasons.append(moment_high_reason)
    elif not lever_available or lever_values is None:
        moment_high_reason = lever_reason or "lever_arm_missing"
        reasons.append(moment_high_reason)
    else:
        idx_in_phase = _finite_in_window(lever_values, phase_start, phase_end)
        if not idx_in_phase:
            moment_high_reason = "no_samples_in_concentric_phase"
            moment_high_status = "unavailable"
            reasons.append(moment_high_reason)
        else:
            d_max = max(float(lever_values[i]) for i in idx_in_phase)
            key = "moment" if absolute_available else "relative"
            moment_high_basis = "absolute_Nm" if absolute_available else "relative_lever"
            if d_max <= 0.0:
                moment_high_status = "not_detected"
                moment_high_reason = "zero_lever_arm"
                reasons.append(moment_high_reason)
            else:
                max_relative_lever = 1.0
                if absolute_available and moment_values is not None:
                    max_moment_nm = float(mass) * gravity_m_s2 * d_max
                threshold = cfg.high_moment_fraction * d_max
                selected = [
                    i
                    for i in idx_in_phase
                    if float(lever_values[i]) >= threshold - 1e-12
                ]
                groups: list[list[int]] = []
                for i in selected:
                    if groups and i == groups[-1][-1] + 1:
                        groups[-1].append(i)
                    else:
                        groups.append([i])
                for group in groups:
                    start_i = group[0]
                    end_i = group[-1]
                    duration = t_ms[end_i] - t_ms[start_i]
                    if duration < cfg.min_high_moment_duration_ms - 1e-9:
                        continue
                    peak_i = max(group, key=lambda i: float(lever_values[i]))
                    peak_t = t_ms[peak_i]
                    peak_d = float(lever_values[peak_i])
                    peak_abs = (
                        float(mass) * gravity_m_s2 * peak_d if absolute_available else None
                    )
                    rel = peak_d / d_max
                    details = {
                        "threshold_fraction": cfg.high_moment_fraction,
                        "threshold_value_in_basis": threshold if not absolute_available else cfg.high_moment_fraction * max_moment_nm,
                        "duration_ms": duration,
                        "n_samples": len(group),
                        "lever_peak": peak_d,
                        "lever_unit": lever_unit,
                        "relative_lever_peak": rel,
                        "moment_nm_peak": peak_abs,
                    }
                    moment_high_intervals.append(
                        PeakRegion(
                            kind="moment_high",
                            start_ms=t_ms[start_i],
                            end_ms=t_ms[end_i],
                            peak_time_ms=peak_t,
                            peak_progress=_progress(peak_t),
                            peak_progress_pct=_progress(peak_t) * 100.0,
                            peak_angle_deg=_angle_at(t_ms, angles, peak_t),
                            peak_value=peak_abs,
                            unit=MOMENT_UNIT if absolute_available else None,
                            peak_relative_lever=rel,
                            status="available",
                            reason=None,
                            details=details,
                        )
                    )
            if moment_high_intervals:
                moment_high_status = "available"
            elif moment_high_status != "not_detected":
                moment_high_status = "not_detected"
                moment_high_reason = "no_high_moment_interval"
                reasons.append(moment_high_reason)

    # ---------------------------------------------------- deceleration signal
    deceleration_intervals: list[PeakRegion] = []
    deceleration_status = "unavailable"
    deceleration_reason: str | None = None
    speed_unit: str | None = None
    speed_signal: str | None = None
    speed_values: list[float | None] | None = None

    raw_speed_series = geometry.get("speed_mps", geometry.get("speed_series"))
    if raw_speed_series is not None:
        parsed_speed = _float_list(raw_speed_series, "invalid_speed_series", "speed_mps")
        if len(parsed_speed) != n:
            raise PerformanceInputError("geometry_length_mismatch", "speed_mps length != t_ms")
        speed_values = [None if v is None else abs(float(v)) for v in parsed_speed]
        speed_unit = "m/s"
        speed_signal = "linear_speed_mps"
    elif angles is not None:
        derived: list[float | None] = [None] * n
        if n >= 2:
            for i in range(n):
                if i == 0:
                    a0, a1 = angles[0], angles[1]
                    dt = t_ms[1] - t_ms[0]
                    if a0 is not None and a1 is not None and dt > 0:
                        derived[0] = abs(float(a1) - float(a0)) / dt * 1000.0
                elif i == n - 1:
                    a0, a1 = angles[n - 2], angles[n - 1]
                    dt = t_ms[n - 1] - t_ms[n - 2]
                    if a0 is not None and a1 is not None and dt > 0:
                        derived[i] = abs(float(a1) - float(a0)) / dt * 1000.0
                else:
                    a0, a1 = angles[i - 1], angles[i + 1]
                    dt = t_ms[i + 1] - t_ms[i - 1]
                    if a0 is not None and a1 is not None and dt > 0:
                        derived[i] = abs(float(a1) - float(a0)) / dt * 1000.0
        speed_values = derived
        speed_unit = "deg/s"
        speed_signal = "elbow_angular_speed_deg_s"

    if speed_values is None:
        deceleration_reason = "deceleration_signal_missing"
        reasons.append(deceleration_reason)
    elif phase_start is None or phase_end is None:
        deceleration_reason = "concentric_phase_missing"
        reasons.append(deceleration_reason)
    else:
        smoothed = _smooth(speed_values, cfg.deceleration_smoothing_samples)
        window_indices = [
            i
            for i in range(n)
            if analysis_start <= t_ms[i] <= analysis_end and smoothed[i] is not None
        ]
        if len(window_indices) < 3:
            deceleration_status = "unavailable"
            deceleration_reason = "insufficient_samples_in_mid_window"
            reasons.append(deceleration_reason)
        else:
            v = [float(smoothed[i]) for i in window_indices]  # type: ignore[arg-type]
            times = [t_ms[i] for i in window_indices]
            m = len(v)
            i = 0
            while i < m - 1:
                while i < m - 1 and v[i] <= 0.0:
                    i += 1
                if i >= m - 1:
                    break
                while i + 1 < m and v[i + 1] >= v[i]:
                    i += 1
                peak_idx = i
                if peak_idx >= m - 1:
                    break
                nadir_idx = peak_idx
                k = peak_idx + 1
                while k < m and v[k] < v[peak_idx]:
                    if v[k] < v[nadir_idx]:
                        nadir_idx = k
                    k += 1
                if nadir_idx > peak_idx and v[peak_idx] > 0.0:
                    drop = (v[peak_idx] - v[nadir_idx]) / v[peak_idx]
                    duration = times[nadir_idx] - times[peak_idx]
                    if (
                        drop >= cfg.deceleration_speed_drop_fraction - 1e-12
                        and duration >= cfg.deceleration_min_duration_ms - 1e-9
                    ):
                        peak_t = times[nadir_idx]
                        details = {
                            "speed_at_local_peak": v[peak_idx],
                            "speed_at_nadir": v[nadir_idx],
                            "speed_drop_fraction": drop,
                            "duration_ms": duration,
                            "signal": speed_signal,
                            "signal_unit": speed_unit,
                            "smoothing_samples": cfg.deceleration_smoothing_samples,
                            "local_peak_time_ms": times[peak_idx],
                        }
                        deceleration_intervals.append(
                            PeakRegion(
                                kind="deceleration",
                                start_ms=times[peak_idx],
                                end_ms=times[nadir_idx],
                                peak_time_ms=peak_t,
                                peak_progress=_progress(peak_t),
                                peak_progress_pct=_progress(peak_t) * 100.0,
                                peak_angle_deg=_angle_at(t_ms, angles, peak_t),
                                peak_value=v[nadir_idx],
                                unit=speed_unit,
                                status="available",
                                reason=None,
                                details=details,
                            )
                        )
                i = max(nadir_idx + 1, peak_idx + 1)
            if deceleration_intervals:
                deceleration_status = "available"
            else:
                deceleration_status = "not_detected"
                deceleration_reason = "no_sustained_deceleration_found"
                reasons.append(deceleration_reason)

    # -------------------------------------------------------------- EMG peaks
    emg_intervals: list[PeakRegion] = []
    emg_status = "unavailable"
    emg_reason: str | None = None

    if emg_clean is False:
        emg_status = "paused_emg_contaminated"
        emg_reason = "emg_contaminated_joint_paused"
        reasons.append(emg_reason)
    elif emg_activity is None:
        emg_reason = "emg_activity_missing"
        reasons.append(emg_reason)
    elif not isinstance(emg_activity, Mapping):
        raise PerformanceInputError("invalid_emg_activity", "emg_activity must be a mapping")
    else:
        raw_et = emg_activity.get("t_ms", emg_activity.get("times_ms"))
        raw_ev = emg_activity.get(
            "value_uv", emg_activity.get("values", emg_activity.get("value", emg_activity.get("envelope_uv")))
        )
        if raw_et is None or raw_ev is None:
            emg_reason = "emg_activity_incomplete"
            reasons.append(emg_reason)
        else:
            et = _float_list(raw_et, "invalid_emg_times", "emg_activity.t_ms", allow_none=False)
            et_ms = [float(x) for x in et if x is not None]
            ev = _float_list(raw_ev, "invalid_emg_values", "emg_activity.value_uv")
            if len(ev) != len(et_ms):
                raise PerformanceInputError("emg_length_mismatch", "emg t_ms and value_uv lengths differ")
            e_valid_raw = emg_activity.get("valid")
            if e_valid_raw is not None:
                e_valid_list = list(e_valid_raw)
                if len(e_valid_list) != len(et_ms):
                    raise PerformanceInputError("emg_length_mismatch", "emg valid length differs")
            else:
                e_valid_list = [True] * len(et_ms)
            if phase_start is None or phase_end is None:
                emg_reason = "concentric_phase_missing"
                reasons.append(emg_reason)
            else:
                inside = [
                    i
                    for i in range(len(et_ms))
                    if phase_start <= et_ms[i] <= phase_end
                    and e_valid_list[i]
                    and ev[i] is not None
                    and float(ev[i]) >= 0.0
                ]
                if not inside:
                    emg_status = "not_detected"
                    emg_reason = "no_valid_emg_samples_in_concentric_phase"
                    reasons.append(emg_reason)
                else:
                    max_ev = max(float(ev[i]) for i in inside)  # type: ignore[arg-type]
                    if max_ev <= 0.0:
                        emg_status = "not_detected"
                        emg_reason = "no_emg_activity"
                        reasons.append(emg_reason)
                    else:
                        threshold = cfg.emg_activity_fraction * max_ev
                        selected = [i for i in inside if float(ev[i]) >= threshold - 1e-12]
                        groups2: list[list[int]] = []
                        for i in selected:
                            if groups2 and i == groups2[-1][-1] + 1:
                                groups2[-1].append(i)
                            else:
                                groups2.append([i])
                        for group in groups2:
                            duration = et_ms[group[-1]] - et_ms[group[0]]
                            if duration < cfg.emg_min_duration_ms - 1e-9:
                                continue
                            peak_i = max(group, key=lambda i: float(ev[i]))
                            peak_t = et_ms[peak_i]
                            peak_val = float(ev[peak_i])
                            emg_intervals.append(
                                PeakRegion(
                                    kind="emg_activity",
                                    start_ms=et_ms[group[0]],
                                    end_ms=et_ms[group[-1]],
                                    peak_time_ms=peak_t,
                                    peak_progress=_progress(peak_t),
                                    peak_progress_pct=_progress(peak_t) * 100.0,
                                    peak_angle_deg=_angle_at(t_ms, angles, peak_t),
                                    peak_value=peak_val,
                                    unit="uV",
                                    status="available",
                                    reason=None,
                                    details={
                                        "threshold_uv": threshold,
                                        "duration_ms": duration,
                                        "n_samples": len(group),
                                        "emg_clean": emg_clean,
                                    },
                                )
                            )
                        if emg_intervals:
                            emg_status = "available"
                        else:
                            emg_status = "not_detected"
                            emg_reason = "no_emg_activity_interval"
                            reasons.append(emg_reason)

    # ------------------------------------------------------------- separations
    ordered_kinds = [
        ("moment_high", moment_high_intervals),
        ("deceleration", deceleration_intervals),
        ("emg_activity", emg_intervals),
    ]
    separations: list[dict[str, Any]] = []
    for a_idx in range(len(ordered_kinds)):
        kind_a, items_a = ordered_kinds[a_idx]
        for b_idx in range(a_idx + 1, len(ordered_kinds)):
            kind_b, items_b = ordered_kinds[b_idx]
            for a in items_a:
                for b in items_b:
                    sep: dict[str, Any] = {
                        "kind_a": kind_a,
                        "kind_b": kind_b,
                        "peak_a_time_ms": a.peak_time_ms,
                        "peak_b_time_ms": b.peak_time_ms,
                        "delta_ms": b.peak_time_ms - a.peak_time_ms,
                        "delta_progress_pct": b.peak_progress_pct - a.peak_progress_pct,
                    }
                    if a.peak_angle_deg is not None and b.peak_angle_deg is not None:
                        sep["delta_angle_deg"] = b.peak_angle_deg - a.peak_angle_deg
                    separations.append(sep)

    # --------------------------------------------------------------- metrics
    quality_base = 1.0
    if phase_status in {"unavailable", "invalid", "rejected", "superseded"}:
        quality_base = 0.0
    elif window is not None and window.get("confidence") is not None:
        quality_base = max(0.0, min(1.0, float(window["confidence"])))

    metrics: list[MetricValue] = [
        MetricValue(
            value=max_moment_nm,
            unit=MOMENT_UNIT,
            quality=quality_base if absolute_available else 0.0,
            status="available" if absolute_available else "unavailable",
            reason=None if absolute_available else absolute_reason,
            source_ids=source_ids,
            version=ALGORITHM_VERSION,
        )
    ]
    for kind, items in ordered_kinds:
        if items:
            metrics.append(
                MetricValue(
                    value=float(items[0].peak_progress_pct),
                    unit="%",
                    quality=quality_base,
                    status="available",
                    reason=None,
                    source_ids=source_ids,
                    version=ALGORITHM_VERSION,
                )
            )

    # ---------------------------------------------------------------- verdict
    has_any = bool(
        moment_high_intervals or deceleration_intervals or emg_intervals
    )
    if window is None:
        status = "unavailable"
        reason = "concentric_phase_missing"
        reasons.append(reason)
    elif absolute_available:
        status = "available"
        reason = None
    elif has_any or moment_high_status in {"available", "not_detected"}:
        status = "partial"
        reason = absolute_reason
    else:
        status = "unavailable"
        reason = absolute_reason or (reasons[0] if reasons else "unavailable")

    reasons = list(dict.fromkeys(r for r in reasons if r))

    if absolute_available and max_moment_nm is not None:
        reasons_clean = [r for r in reasons if r not in {"uncalibrated_scale"}]
        reasons = reasons_clean

    return MomentReview(
        status=status,
        reason=reason,
        reasons=tuple(reasons),
        session_id=None if session_id is None else str(session_id),
        set_id=None if set_id is None else str(set_id),
        rep_id=None if rep_id is None else str(rep_id),
        revision=revision,
        concentric_start_ms=phase_start,
        concentric_end_ms=phase_end,
        phase_status=phase_status,
        analysis_start_ms=analysis_start,
        analysis_end_ms=analysis_end,
        exclusion_start_fraction=float(cfg.exclusion_start_fraction),
        exclusion_end_fraction=float(cfg.exclusion_end_fraction),
        load_mass_kg=None if mass is None else float(mass),
        gravity_m_s2=gravity_m_s2,
        absolute_moment_status="available" if absolute_available else "unavailable",
        absolute_moment_reason=None if absolute_available else absolute_reason,
        applicability={"checks": checks},
        moment_high_status=moment_high_status,
        moment_high_reason=moment_high_reason,
        moment_high_basis=moment_high_basis,
        deceleration_status=deceleration_status,
        deceleration_reason=deceleration_reason,
        emg_activity_status=emg_status,
        emg_activity_reason=emg_reason,
        emg_clean=emg_clean,
        moment_high_intervals=tuple(moment_high_intervals),
        deceleration_intervals=tuple(deceleration_intervals),
        emg_peak_intervals=tuple(emg_intervals),
        peak_separations=tuple(separations),
        max_moment_nm=max_moment_nm,
        max_relative_lever=max_relative_lever,
        source_ids=source_ids,
        quality=quality_base,
        warnings=tuple(dict.fromkeys(warnings)),
        disclaimer=DISCLAIMER,
        metrics=tuple(metrics),
        version=ALGORITHM_VERSION,
        config_version=CONFIG_VERSION,
    )


__all__ = ["review_moment"]
