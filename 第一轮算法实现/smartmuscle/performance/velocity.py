"""A14 ``estimate_velocity_loss(trajectory, reference)``.

Only a calibrated scalar displacement (metres) on a real session-time axis
can produce a concentric mean linear velocity (m/s).  Time + joint angle
alone never yields m/s: it returns ``null`` with an explicit reason.

The formula is the signed design formula::

    VL_r = (v_ref - v_con,r) / v_ref * 100 %

where ``v_ref`` is the A16 frozen median of the first three valid same-phase
same-condition repetitions (read, never recomputed).  A negative VL means the
current repetition was faster.  A near-zero reference gives
``null (invalid_ref_velocity)``.  EMG contamination never gates this value.
"""

from __future__ import annotations

from typing import Any, Mapping

from .config import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    PerformanceConfig,
    load_config,
)
from .errors import PerformanceInputError
from .reference import (
    base_trace,
    gate_reference_metric,
    metric_trace,
    read_reference,
)
from .types import (
    VELOCITY_METRIC_KEY,
    VELOCITY_UNIT,
    MetricValue,
    ReferenceTrace,
    VelocityLossResult,
)
from .util import clamp01, get_field, is_number
from .windows import get_concentric_window

_ENCODER_METHODS = {"encoder_linear", "encoder", "linear_encoder"}
_VIDEO_METHODS = {"calibrated_video", "calibrated_trajectory"}
_POSITION_KEYS = ("position_m", "positions_m", "displacement_m", "position", "positions", "displacement")


def _strings(value: Any) -> tuple[str, ...]:
    if value is None or isinstance(value, str):
        return ()
    try:
        return tuple(str(x) for x in value)
    except TypeError:
        return ()


def _as_series(value: Any, code: str, label: str) -> list[Any]:
    if isinstance(value, (str, bytes, Mapping)) or value is None:
        raise PerformanceInputError(code, f"{label} must be a sequence")
    try:
        return list(value)
    except TypeError as exc:  # pragma: no cover - defensive
        raise PerformanceInputError(code, f"{label} must be a sequence") from exc


def _numeric_series(value: Any, code: str, label: str, *, allow_none: bool = False) -> list[float | None]:
    rows = _as_series(value, code, label)
    out: list[float | None] = []
    for index, item in enumerate(rows):
        if item is None and allow_none:
            out.append(None)
            continue
        if not is_number(item):
            raise PerformanceInputError(code, f"{label}[{index}] must be a finite number")
        out.append(float(item))
    return out


def _normalize_method(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower()
    if text in _ENCODER_METHODS:
        return "encoder_linear"
    if text in _VIDEO_METHODS:
        return "calibrated_video"
    return None


def _has_video_calibration(trajectory: Any) -> bool:
    calibration = get_field(trajectory, "calibration", None)
    version = get_field(trajectory, "calibration_version", None)
    scale = get_field(trajectory, "scale_m_per_px", None)
    if isinstance(calibration, Mapping):
        version = calibration.get("calibration_version", version)
        scale = calibration.get(
            "scale_m_per_px",
            calibration.get("meters_per_pixel", calibration.get("pixel_to_meter", scale)),
        )
    if not isinstance(version, str) or not version.strip():
        return False
    return is_number(scale) and float(scale) > 0.0


def _valid_mask(trajectory: Any, n: int, t_ms: list[float]) -> tuple[list[bool] | None, str | None]:
    raw_valid = get_field(trajectory, "valid", None)
    mask: list[bool] | None = None
    if raw_valid is not None:
        values = _as_series(raw_valid, "invalid_valid_mask", "valid")
        if len(values) != n:
            raise PerformanceInputError("length_mismatch", "valid must have the same length as t_ms")
        mask = [bool(item) for item in values]

    raw_interval = get_field(trajectory, "valid_interval", None)
    if raw_interval is not None:
        if isinstance(raw_interval, Mapping):
            start = raw_interval.get("start_ms")
            end = raw_interval.get("end_ms")
        else:
            start = get_field(raw_interval, "start_ms", None)
            end = get_field(raw_interval, "end_ms", None)
        if not is_number(start) or not is_number(end) or float(end) < float(start):
            raise PerformanceInputError("invalid_valid_interval", "valid_interval needs start_ms <= end_ms")
        start_f = float(start)
        end_f = float(end)
        interval_mask = [start_f <= value <= end_f for value in t_ms]
        if mask is None:
            mask = interval_mask
        else:
            mask = [a and b for a, b in zip(mask, interval_mask)]

    if mask is None:
        return None, "valid_interval_missing"
    return mask, None


def _empty_metrics(
    source_ids: tuple[str, ...],
    reason: str,
    status: str,
    current_velocity: float | None = None,
    quality: float = 0.0,
) -> tuple[MetricValue, ...]:
    return (
        MetricValue(
            value=current_velocity,
            unit=VELOCITY_UNIT,
            quality=quality if current_velocity is not None else 0.0,
            status="available" if current_velocity is not None else status,
            reason=None if current_velocity is not None else reason,
            source_ids=source_ids,
            version=ALGORITHM_VERSION,
        ),
        MetricValue.missing(
            unit="%",
            version=ALGORITHM_VERSION,
            source_ids=source_ids,
            status=status,
            reason=reason,
        ),
    )


def estimate_velocity_loss(
    trajectory: Any,
    reference: Any,
    *,
    config: PerformanceConfig | None = None,
) -> VelocityLossResult:
    """Estimate the concentric mean linear velocity loss against an A16 snapshot.

    Parameters
    ----------
    trajectory:
        Calibrated scalar-displacement trajectory mapping (or object) with:
        ``t_ms`` (strictly increasing session ms), ``position_m`` (metres;
        signed scalar coordinate), optional ``valid`` mask or
        ``valid_interval`` (session ms), ``concentric_sign`` (+1/-1),
        ``coordinate_definition``, ``displacement_definition``,
        ``measurement_method`` (``encoder_linear`` or ``calibrated_video``),
        ``measurement_definition`` (must equal the snapshot's metric
        definition; e.g. ``encoder_mean_velocity.v1``), a concentric window
        (``concentric``/``concentric_interval`` or A11 ``phases``), optional
        ``calibration`` for ``calibrated_video``, plus identity/source ids.
        An A13 ``Trajectory`` (angles only) has no ``position_m`` and returns
        ``null (linear_displacement_unavailable)`` — never m/s.
    reference:
        The one A16 frozen snapshot (or its mapping).  Read only; its
        ``comparability.comparable`` and ``statuses[concentric_mean_velocity_mps]``
        are the gate.  No reference is filled in when fewer than 3 valid
        historical repetitions exist.
    config:
        Optional :class:`PerformanceConfig`.

    Returns
    -------
    VelocityLossResult
        ``current_velocity_mps`` (m/s), ``reference_velocity_mps`` (m/s),
        signed ``velocity_loss_pct`` (%), ``signed_delta_mps`` (=current-ref),
        coverage, quality, provenance and read-only snapshot trace.
    """

    cfg = config or load_config()
    view = read_reference(reference)
    warnings = list(view.warnings)

    t_raw = get_field(trajectory, "t_ms", None)
    if t_raw is None:
        t_raw = get_field(trajectory, "times_ms", None)

    rep_id = get_field(trajectory, "rep_id", None)
    session_id = get_field(trajectory, "session_id", None)
    set_id = get_field(trajectory, "set_id", None)
    revision = get_field(trajectory, "revision", None)
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)):
        revision = None
    source_ids = _strings(get_field(trajectory, "source_ids", None))
    if not source_ids:
        one = get_field(trajectory, "source_id", None)
        if isinstance(one, str) and one:
            source_ids = (one,)

    measurement_method: str | None = None
    measurement_definition: str | None = None
    phase_start: float | None = None
    phase_end: float | None = None
    covered_start: float | None = None
    covered_end: float | None = None
    elapsed_ms: float | None = None
    n_valid_samples = 0
    coverage: float | None = None
    quality = 0.0
    current_velocity: float | None = None

    def _result(
        *,
        status: str,
        reason: str | None,
        reasons: tuple[str, ...] = (),
        reference_trace: ReferenceTrace | None = None,
        reference_velocity: float | None = None,
        vl_pct: float | None = None,
        signed_delta: float | None = None,
        metrics: tuple[MetricValue, ...] | None = None,
    ) -> VelocityLossResult:
        trace = reference_trace if reference_trace is not None else base_trace(view)
        return VelocityLossResult(
            status=status,
            reason=reason,
            reasons=reasons,
            rep_id=None if rep_id is None else str(rep_id),
            session_id=None if session_id is None else str(session_id),
            set_id=None if set_id is None else str(set_id),
            revision=revision,
            measurement_method=measurement_method,
            measurement_definition=measurement_definition,
            phase_start_ms=phase_start,
            phase_end_ms=phase_end,
            covered_start_ms=covered_start,
            covered_end_ms=covered_end,
            elapsed_ms=elapsed_ms,
            n_valid_samples=n_valid_samples,
            coverage=coverage,
            quality=quality,
            current_velocity_mps=current_velocity,
            reference_velocity_mps=reference_velocity,
            velocity_loss_pct=vl_pct,
            signed_delta_mps=signed_delta,
            reference=trace,
            warnings=tuple(dict.fromkeys(warnings)),
            source_ids=source_ids,
            metrics=metrics
            if metrics is not None
            else _empty_metrics(source_ids, reason or "unavailable", status, current_velocity, quality),
            version=ALGORITHM_VERSION,
            config_version=CONFIG_VERSION,
        )

    if trajectory is None or t_raw is None:
        return _result(status="unavailable", reason="trajectory_missing", reasons=("trajectory_missing",))

    t_list = _as_series(t_raw, "invalid_time_series", "t_ms")
    if any(not is_number(item) for item in t_list):
        raise PerformanceInputError("invalid_time_series", "t_ms must contain only finite numbers")
    t_ms = [float(item) for item in t_list]
    for i in range(1, len(t_ms)):
        if t_ms[i] <= t_ms[i - 1]:
            raise PerformanceInputError(
                "trajectory_time_not_increasing", "t_ms must be strictly increasing"
            )

    position_raw = None
    position_key = None
    for key in _POSITION_KEYS:
        value = get_field(trajectory, key, None)
        if value is not None:
            position_raw = value
            position_key = key
            break

    if position_raw is None:
        # Time + angle only (e.g. a real A13 Trajectory) => no m/s.
        angle_present = (
            get_field(trajectory, "elbow_angle_deg", None) is not None
            or get_field(trajectory, "elbow_angle", None) is not None
            or get_field(trajectory, "joint_angle_deg", None) is not None
        )
        reason = "linear_displacement_unavailable" if angle_present else "position_missing"
        return _result(
            status="unavailable",
            reason=reason,
            reasons=(reason, "time_and_angle_only_no_velocity_unit"),
        )

    if position_key in {"position_m", "positions_m", "displacement_m"}:
        position_unit = "m"
    else:
        raw_unit = get_field(trajectory, "position_unit", None)
        if raw_unit is None:
            raw_unit = get_field(trajectory, "unit", None)
        position_unit = None if raw_unit is None else str(raw_unit)

    if position_unit is None:
        return _result(status="unavailable", reason="position_unit_missing", reasons=("position_unit_missing",))
    if position_unit != "m":
        return _result(
            status="unavailable",
            reason="position_unit_not_m",
            reasons=("position_unit_not_m",),
        )

    positions = _numeric_series(position_raw, "invalid_position_series", "position_m", allow_none=True)
    if len(positions) != len(t_ms):
        raise PerformanceInputError("length_mismatch", "position_m and t_ms must have the same length")

    raw_method = get_field(trajectory, "measurement_method", None)
    measurement_method = _normalize_method(raw_method)
    if measurement_method is None:
        reason = "measurement_method_missing" if raw_method is None else "uncalibrated_trajectory"
        return _result(status="unavailable", reason=reason, reasons=(reason,))

    if measurement_method == "calibrated_video" and not _has_video_calibration(trajectory):
        return _result(
            status="unavailable",
            reason="uncalibrated_trajectory",
            reasons=("uncalibrated_trajectory",),
        )

    raw_definition = get_field(trajectory, "measurement_definition", None)
    measurement_definition = raw_definition.strip() if isinstance(raw_definition, str) else None
    if not measurement_definition:
        return _result(
            status="unavailable",
            reason="measurement_definition_missing",
            reasons=("measurement_definition_missing",),
        )

    coordinate = get_field(trajectory, "coordinate_definition", None)
    if coordinate is None:
        coordinate = get_field(trajectory, "coordinate", None)
    coordinate_text = coordinate.strip() if isinstance(coordinate, str) else None
    if not coordinate_text and isinstance(coordinate, Mapping) and coordinate:
        coordinate_text = "mapping"
    if not coordinate_text:
        return _result(
            status="unavailable",
            reason="coordinate_undefined",
            reasons=("coordinate_undefined",),
        )

    displacement_def = get_field(trajectory, "displacement_definition", None)
    if not isinstance(displacement_def, str) or not displacement_def.strip():
        return _result(
            status="unavailable",
            reason="displacement_definition_missing",
            reasons=("displacement_definition_missing",),
        )

    raw_sign = get_field(trajectory, "concentric_sign", None)
    if raw_sign is None:
        raw_sign = get_field(trajectory, "direction_sign", None)
    sign: float | None = None
    if is_number(raw_sign) and float(raw_sign) in (1.0, -1.0):
        sign = float(raw_sign)
    elif isinstance(raw_sign, str):
        text = raw_sign.strip().lower()
        if text in {"positive", "+", "pos", "increasing"}:
            sign = 1.0
        elif text in {"negative", "-", "neg", "decreasing"}:
            sign = -1.0
    if sign is None:
        return _result(
            status="unavailable",
            reason="direction_undefined",
            reasons=("direction_undefined",),
        )

    mask, mask_reason = _valid_mask(trajectory, len(t_ms), t_ms)
    if mask is None:
        return _result(
            status="unavailable",
            reason=mask_reason or "valid_interval_missing",
            reasons=(mask_reason or "valid_interval_missing",),
        )

    window = get_concentric_window(trajectory)
    if window is None:
        return _result(
            status="unavailable",
            reason="concentric_phase_missing",
            reasons=("concentric_phase_missing",),
        )
    phase_start = float(window["start_ms"])
    phase_end = float(window["end_ms"])
    if not phase_end > phase_start:
        return _result(
            status="unavailable",
            reason="invalid_concentric_window",
            reasons=("invalid_concentric_window",),
        )

    inside_indices = [
        i for i, t in enumerate(t_ms) if phase_start <= t <= phase_end
    ]
    valid_indices = [
        i
        for i in inside_indices
        if mask[i] and positions[i] is not None and is_number(positions[i])
    ]
    n_valid_samples = len(valid_indices)

    if n_valid_samples < 2:
        return _result(
            status="unavailable",
            reason="insufficient_valid_samples",
            reasons=("insufficient_valid_samples",),
        )

    valid_times = [t_ms[i] for i in valid_indices]
    max_gap = 0.0
    for i in range(1, len(valid_times)):
        max_gap = max(max_gap, valid_times[i] - valid_times[i - 1])
    if max_gap > cfg.max_velocity_gap_ms:
        return _result(
            status="unavailable",
            reason="gap_in_concentric_window",
            reasons=("gap_in_concentric_window",),
        )

    covered_start = valid_times[0]
    covered_end = valid_times[-1]
    span = covered_end - covered_start
    if span <= 0.0:
        return _result(
            status="unavailable",
            reason="insufficient_valid_samples",
            reasons=("insufficient_valid_samples",),
        )

    coverage = clamp01(span / (phase_end - phase_start))
    caller_quality = get_field(trajectory, "quality", None)
    caller_quality_float = (
        clamp01(float(caller_quality)) if is_number(caller_quality) else 1.0
    )
    quality = clamp01(coverage * caller_quality_float)
    elapsed_ms = span

    if coverage < cfg.min_velocity_coverage:
        return _result(
            status="unavailable",
            reason="insufficient_velocity_coverage",
            reasons=("insufficient_velocity_coverage",),
        )

    x_first = positions[valid_indices[0]]
    x_last = positions[valid_indices[-1]]
    assert x_first is not None and x_last is not None
    velocity = sign * (float(x_last) - float(x_first)) / (span / 1000.0)
    if velocity < 0.0:
        return _result(
            status="unavailable",
            reason="negative_concentric_velocity",
            reasons=("negative_concentric_velocity",),
        )
    current_velocity = velocity

    evaluation = gate_reference_metric(
        view,
        VELOCITY_METRIC_KEY,
        expected_unit=VELOCITY_UNIT,
        expected_measurement_definition=measurement_definition,
    )
    trace = metric_trace(view, VELOCITY_METRIC_KEY, evaluation)

    current_metric = MetricValue(
        value=current_velocity,
        unit=VELOCITY_UNIT,
        quality=quality,
        status="available",
        reason=None,
        source_ids=source_ids,
        version=ALGORITHM_VERSION,
    )

    if not evaluation["available"]:
        status = str(evaluation["status"])
        reason = str(evaluation["reason"])
        metrics = (
            current_metric,
            MetricValue.missing(
                unit="%",
                version=ALGORITHM_VERSION,
                source_ids=source_ids,
                status=status,
                reason=reason,
            ),
        )
        return _result(
            status=status,
            reason=reason,
            reasons=(reason,),
            reference_trace=trace,
            metrics=metrics,
        )

    reference_velocity = float(evaluation["value"])
    if reference_velocity <= 0.0 or reference_velocity < cfg.velocity_epsilon_mps:
        status = "unavailable"
        reason = "invalid_ref_velocity"
        metrics = (
            current_metric,
            MetricValue.missing(
                unit="%",
                version=ALGORITHM_VERSION,
                source_ids=source_ids,
                status=status,
                reason=reason,
            ),
        )
        return _result(
            status=status,
            reason=reason,
            reasons=(reason,),
            reference_trace=trace,
            reference_velocity=reference_velocity,
            metrics=metrics,
        )

    velocity_loss_pct = (reference_velocity - current_velocity) / reference_velocity * 100.0
    signed_delta = current_velocity - reference_velocity

    metrics = (
        current_metric,
        MetricValue(
            value=velocity_loss_pct,
            unit="%",
            quality=quality,
            status="available",
            reason=None,
            source_ids=source_ids,
            version=ALGORITHM_VERSION,
        ),
        MetricValue(
            value=signed_delta,
            unit=VELOCITY_UNIT,
            quality=quality,
            status="available",
            reason=None,
            source_ids=source_ids,
            version=ALGORITHM_VERSION,
        ),
    )

    return _result(
        status="available",
        reason=None,
        reasons=(),
        reference_trace=trace,
        reference_velocity=reference_velocity,
        vl_pct=velocity_loss_pct,
        signed_delta=signed_delta,
        metrics=metrics,
    )


__all__ = ["estimate_velocity_loss"]
