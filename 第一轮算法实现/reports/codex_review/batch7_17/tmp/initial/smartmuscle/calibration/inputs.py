"""A04 输入形状归一化（纯函数，不修改调用方对象）。

支持的通道样例（全部是 JSON 原生对象）：

    flex = {"t_ms": [0, 20, ...], "adc": [100, 101, ...]}
    emg  = {"t_ms": [...], "uV": [...]}
    gyro = {"t_ms": [...], "x_rad_s": [...], "y_rad_s": [...], "z_rad_s": [...]}

也接受 ``[(t_ms, value), ...]``、``[{"t_ms":..., "adc":...}, ...]``、
``{"flex": {...}}`` 包装，以及 A02 的 ``NativeStream``（有 ``t_session_ms``
与 ``values`` 属性）。

单位冻结（contract 1.0.0）：``t_ms`` 是会话毫秒；EMG ``µV``；陀螺仪
``rad/s``；FLEX ``ADC`` 原码。本模块不做任何单位换算。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .errors import CalibrationInputError, FlexInputError


def _is_sequence_like(obj: Any) -> bool:
    return isinstance(obj, Sequence) and not isinstance(obj, (str, bytes, bytearray))


def _num(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CalibrationInputError("NON_NUMERIC", f"{what} must be a number, got {type(value).__name__}")
    out = float(value)
    if not math.isfinite(out):
        raise CalibrationInputError("NON_FINITE_NUMBER", f"{what} must be finite")
    return out


def _series_from_pairs(obj: Any, value_keys: tuple[str, ...], what: str) -> tuple[tuple[float, ...], tuple[float, ...]]:
    times: list[float] = []
    values: list[float] = []
    for i, item in enumerate(obj):
        if isinstance(item, Mapping):
            t = item.get("t_ms", item.get("t_session_ms", item.get("t")))
            v = None
            for key in value_keys:
                if key in item:
                    v = item[key]
                    break
            if t is None or v is None:
                raise CalibrationInputError("MALFORMED_SAMPLE", f"{what}[{i}] needs t_ms and one of {value_keys}")
            times.append(_num(t, f"{what}[{i}].t_ms"))
            values.append(_num(v, f"{what}[{i}].value"))
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            times.append(_num(item[0], f"{what}[{i}][0]"))
            values.append(_num(item[1], f"{what}[{i}][1]"))
        else:
            raise CalibrationInputError("MALFORMED_SAMPLE", f"{what}[{i}] is not a sample")
    return tuple(times), tuple(values)


def parse_series(obj: Any, value_keys: tuple[str, ...], what: str) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return ``(t_ms, values)`` tuples from any supported simple shape."""

    if obj is None:
        return (), ()
    # A02 NativeStream-like object (t_session_ms + values).
    if hasattr(obj, "t_session_ms") and hasattr(obj, "values"):
        times = tuple(_num(x, f"{what}.t_session_ms") for x in obj.t_session_ms)
        values = tuple(_num(x, f"{what}.values") for x in obj.values)
        return times, values
    if isinstance(obj, Mapping):
        if "t_ms" in obj or "t_session_ms" in obj:
            t_raw = obj.get("t_ms", obj.get("t_session_ms"))
            v_raw = None
            for key in value_keys:
                if key in obj:
                    v_raw = obj[key]
                    break
            if v_raw is None:
                raise CalibrationInputError("MISSING_VALUES", f"{what} has t_ms but none of {value_keys}")
            if not _is_sequence_like(t_raw) or not _is_sequence_like(v_raw):
                raise CalibrationInputError("MALFORMED_CHANNEL", f"{what}.t_ms and values must be sequences")
            times = tuple(_num(x, f"{what}.t_ms[{i}]") for i, x in enumerate(t_raw))
            values = tuple(_num(x, f"{what}.values[{i}]") for i, x in enumerate(v_raw))
            if len(times) != len(values):
                raise CalibrationInputError("LENGTH_MISMATCH", f"{what}: t_ms has {len(times)}, values has {len(values)}")
            return times, values
        if "samples" in obj and _is_sequence_like(obj["samples"]):
            return _series_from_pairs(obj["samples"], value_keys, what)
        if len(obj) == 1:
            # A one-key wrapper such as {"flex": {...}} is unwrapped by callers,
            # not here, to avoid silently guessing.
            pass
        raise CalibrationInputError("MALFORMED_CHANNEL", f"{what} needs t_ms and one of {value_keys}")
    if _is_sequence_like(obj):
        return _series_from_pairs(obj, value_keys, what)
    raise CalibrationInputError("MALFORMED_CHANNEL", f"{what} must be a mapping or sequence")


def parse_flex_series(obj: Any) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Parse FLEX ADC samples; accepts an outer ``{"flex": ...}`` wrapper."""

    if isinstance(obj, Mapping) and "flex" in obj and "t_ms" not in obj and "t_session_ms" not in obj:
        obj = obj["flex"]
    return parse_series(obj, ("adc", "flex_adc", "value", "values"), "flex")


def parse_emg_series(obj: Any) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Parse EMG samples in µV; accepts an outer ``{"emg": ...}`` wrapper."""

    if isinstance(obj, Mapping) and "emg" in obj and "t_ms" not in obj and "t_session_ms" not in obj:
        obj = obj["emg"]
    return parse_series(obj, ("uV", "uv", "emg_uV", "emg_uv", "value", "values"), "emg")


def _gyro_axis(obj: Mapping[str, Any], candidates: tuple[str, ...]) -> Any:
    for key in candidates:
        if key in obj:
            return obj[key]
    return None


def parse_gyro_series(obj: Any) -> tuple[tuple[float, ...], tuple[float, ...], tuple[float, ...], tuple[float, ...]]:
    """Parse tri-axial gyro samples (``rad/s``) -> (t, x, y, z)."""

    if isinstance(obj, Mapping) and "gyro" in obj and "t_ms" not in obj and "t_session_ms" not in obj:
        obj = obj["gyro"]
    if obj is None:
        return (), (), (), ()
    if hasattr(obj, "t_session_ms") and hasattr(obj, "values"):
        # A02 NativeStream (IMU): values are tuples of axis values.
        axis_names = getattr(obj, "axis_names", ())
        idx = [i for i, name in enumerate(axis_names) if "rad_s" in str(name) and str(name).startswith("g")]
        if len(idx) != 3:
            idx = [3, 4, 5] if getattr(obj, "axes", len(obj.values[0]) if obj.values else 0) >= 6 else [3, 4, 5]
        times = tuple(_num(x, "gyro.t_session_ms") for x in obj.t_session_ms)
        xs = tuple(_num(row[idx[0]], "gyro.x") for row in obj.values)
        ys = tuple(_num(row[idx[1]], "gyro.y") for row in obj.values)
        zs = tuple(_num(row[idx[2]], "gyro.z") for row in obj.values)
        return times, xs, ys, zs
    if isinstance(obj, Mapping):
        if "t_ms" in obj or "t_session_ms" in obj:
            t_raw = obj.get("t_ms", obj.get("t_session_ms"))
            if not _is_sequence_like(t_raw):
                raise CalibrationInputError("MALFORMED_CHANNEL", "gyro.t_ms must be a sequence")
            times = tuple(_num(x, "gyro.t_ms") for x in t_raw)
            x_raw = _gyro_axis(obj, ("x_rad_s", "gx_rad_s", "gx"))
            y_raw = _gyro_axis(obj, ("y_rad_s", "gy_rad_s", "gy"))
            z_raw = _gyro_axis(obj, ("z_rad_s", "gz_rad_s", "gz"))
            if x_raw is not None and y_raw is not None and z_raw is not None:
                xs = tuple(_num(x, "gyro.x") for x in x_raw)
                ys = tuple(_num(x, "gyro.y") for x in y_raw)
                zs = tuple(_num(x, "gyro.z") for x in z_raw)
                if not (len(times) == len(xs) == len(ys) == len(zs)):
                    raise CalibrationInputError("LENGTH_MISMATCH", "gyro axes differ in length")
                return times, xs, ys, zs
            rows = obj.get("values", obj.get("gyro_rad_s", obj.get("samples")))
            if _is_sequence_like(rows):
                xs_l, ys_l, zs_l = [], [], []
                for i, row in enumerate(rows):
                    if isinstance(row, Mapping):
                        x = _gyro_axis(row, ("x_rad_s", "gx_rad_s", "x"))
                        y = _gyro_axis(row, ("y_rad_s", "gy_rad_s", "y"))
                        z = _gyro_axis(row, ("z_rad_s", "gz_rad_s", "z"))
                        xs_l.append(_num(x, f"gyro[{i}].x"))
                        ys_l.append(_num(y, f"gyro[{i}].y"))
                        zs_l.append(_num(z, f"gyro[{i}].z"))
                    elif _is_sequence_like(row) and len(row) >= 3:
                        xs_l.append(_num(row[0], f"gyro[{i}][0]"))
                        ys_l.append(_num(row[1], f"gyro[{i}][1]"))
                        zs_l.append(_num(row[2], f"gyro[{i}][2]"))
                    else:
                        raise CalibrationInputError("MALFORMED_CHANNEL", f"gyro[{i}] is not a tri-axis sample")
                if len(times) != len(xs_l):
                    raise CalibrationInputError("LENGTH_MISMATCH", "gyro times/values differ in length")
                return times, tuple(xs_l), tuple(ys_l), tuple(zs_l)
        raise CalibrationInputError("MALFORMED_CHANNEL", "gyro needs t_ms + x/y/z_rad_s or values")
    if _is_sequence_like(obj) and len(obj) == 4 and all(_is_sequence_like(x) for x in obj):
        # (t, x, y, z) tuple form
        times, xs, ys, zs = (tuple(_num(v, "gyro") for v in arr) for arr in obj)
        if not (len(times) == len(xs) == len(ys) == len(zs)):
            raise CalibrationInputError("LENGTH_MISMATCH", "gyro tuple arrays differ in length")
        return times, xs, ys, zs
    raise CalibrationInputError("MALFORMED_CHANNEL", "unsupported gyro shape")


def parse_interval(interval: Any) -> tuple[float, float]:
    """Parse a half-open ``[start_ms, end_ms)`` interval from tuple/mapping."""

    if isinstance(interval, Mapping):
        start = interval.get("start_ms", interval.get("start"))
        end = interval.get("end_ms", interval.get("end"))
    elif _is_sequence_like(interval) and len(interval) == 2:
        start, end = interval[0], interval[1]
    else:
        start = getattr(interval, "start_ms", None)
        end = getattr(interval, "end_ms", None)
    if start is None or end is None:
        raise FlexInputError("INVALID_INTERVAL", "interval must be (start_ms, end_ms) or {start_ms, end_ms}")
    start_f = _num(start, "interval.start_ms")
    end_f = _num(end, "interval.end_ms")
    if end_f <= start_f:
        raise FlexInputError("INVALID_INTERVAL", f"interval end_ms={end_f} must be > start_ms={start_f}")
    if start_f < 0:
        raise FlexInputError("INVALID_INTERVAL", "interval start_ms must be >= 0 (session timeline)")
    return start_f, end_f


def percentile(values: Sequence[float], q: float) -> float | None:
    """Linear-interpolated percentile (numpy default method) without numpy."""

    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (float(q) / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    weight = pos - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def median(values: Sequence[float]) -> float | None:
    return percentile(values, 50.0)


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return math.fsum(values) / len(values)


def stdev(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = mean(values)
    assert m is not None
    var = math.fsum((x - m) ** 2 for x in values) / (len(values) - 1)
    return math.sqrt(max(var, 0.0))


def robust_sigma(values: Sequence[float], center: float | None = None) -> float:
    """MAD-based sigma (1.4826 * MAD), falling back to sample std if MAD is 0."""

    if not values:
        return 0.0
    med = median(values) if center is None else center
    assert med is not None
    mad = median([abs(x - med) for x in values])
    assert mad is not None
    sigma = 1.4826 * mad
    if sigma <= 0.0:
        sigma = stdev(values)
    return float(sigma)
