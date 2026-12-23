"""Small read-only adapter from A02 ``NativeStream`` slices to ``update_imu`` samples.

A02's native IMU stream stores SI physical values in axis order::

    (ax, ay, az, gx, gy, gz[, mx, my, mz])   # m/s^2, rad/s, uT (9-axis)

``update_imu`` expects named tuples (``acc_m_s2``, ``gyro_rad_s``, ``mag_uT``);
this helper maps one stream's rows without changing units and keeps
``t_session_ms`` / ``sample_index`` / source ids.  It does not own filter
state: feed the returned mappings to ``update_imu(sample, state, cal)`` in
order.  Gap/continuity/warm-up are detected by the A06 state machine itself
(``t_ms`` / sample-index jump); a caller that sees an A02 continuity change
may call ``state.reset(...)`` explicitly.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .errors import OrientationInputError

EXPECTED_A02_IMU_AXES: tuple[str, ...] = (
    "ax_m_s2",
    "ay_m_s2",
    "az_m_s2",
    "gx_rad_s",
    "gy_rad_s",
    "gz_rad_s",
    "mx_uT",
    "my_uT",
    "mz_uT",
)


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def a02_imu_stream_to_samples(
    stream: Any,
    *,
    device_id: str,
    session_id: str | None = None,
    start: int = 0,
    end: int | None = None,
    source_ids: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Map rows ``[start, end)`` of an A02 IMU ``NativeStream`` to sample dicts.

    ``stream``: A02 ``NativeStream`` (or a mapping with the same fields:
    ``values``, ``t_session_ms``, ``sample_index``, optional ``axis_names``,
    ``clock_segment_id``, ``stream_id``).  ``device_id`` is required (A02's
    NativeStream does not carry one).  Returns a list of mappings accepted by
    :func:`smartmuscle.orientation.update_imu`; raises
    ``OrientationInputError('a02_axis_order_unexpected')`` if ``axis_names``
    is present and not the documented A02 order.
    """

    values = _get(stream, "values")
    t_ms = _get(stream, "t_session_ms")
    if values is None or t_ms is None:
        raise OrientationInputError(
            "A02 IMU stream needs values and t_session_ms", code="malformed_a02_stream"
        )
    n = len(t_ms)
    if end is None:
        end = n
    if not (0 <= start <= end <= n) or len(values) < end:
        raise OrientationInputError("invalid A02 stream slice", code="malformed_a02_stream")
    axis_names = _get(stream, "axis_names")
    if axis_names is not None and tuple(str(x) for x in axis_names[:6]) != EXPECTED_A02_IMU_AXES[:6]:
        raise OrientationInputError(
            "A02 IMU axis order is not (ax,ay,az,gx,gy,gz[,mx,my,mz])",
            code="a02_axis_order_unexpected",
        )
    idx = _get(stream, "sample_index")
    clock = _get(stream, "clock_segment_id") or _get(stream, "stream_id") or "clock-default"
    stream_id = _get(stream, "stream_id")
    if source_ids is None:
        source_ids = (str(stream_id),) if stream_id else ()
    out: list[dict[str, Any]] = []
    for i in range(start, end):
        row = values[i]
        if len(row) not in (6, 9):
            raise OrientationInputError(
                f"A02 IMU row {i} must have 6 or 9 axes, got {len(row)}", code="malformed_a02_stream"
            )
        sample: dict[str, Any] = {
            "device_id": device_id,
            "clock_segment_id": str(clock),
            "t_ms": float(t_ms[i]),
            "acc_m_s2": [float(x) for x in row[0:3]],
            "gyro_rad_s": [float(x) for x in row[3:6]],
            "source_ids": [str(s) for s in source_ids],
        }
        if len(row) == 9:
            sample["mag_uT"] = [float(x) for x in row[6:9]]
            sample["mag_valid"] = True
        else:
            sample["mag_valid"] = False
        if idx is not None and i < len(idx):
            sample["sample_index"] = int(idx[i])
        if session_id is not None:
            sample["session_id"] = session_id
        out.append(sample)
    return out


__all__ = ["EXPECTED_A02_IMU_AXES", "a02_imu_stream_to_samples"]
