"""A18 独立参考算术：覆盖右界、分箱闭合、MDF 兼容性与支撑期望值。

这些是**验收 oracle 的期望值算术**，不是业务实现，也不替代 A02/A07/A19。
分数运算使用 ``Fraction(str(x))``，以保留 JSON 十进制字面量的精确含义；
尤其不是把设备 µs 时间先转成 float 再加采样周期。

所有时间输入除非特别注明均为会话毫秒（ms）；设备时间字段为微秒整数或十进制字符串。
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Mapping, Sequence

DEVICE_US_PER_MS = 1000


def exact(value: Any) -> Fraction:
    """把 JSON 数值字面量转成精确分数；bool 拒绝。"""

    if isinstance(value, bool):
        raise ValueError("bool is not a numeric time")
    if isinstance(value, Fraction):
        return value
    return Fraction(str(value))


def device_us_to_int(value: Any) -> int:
    """设备时间 µs：非负整数或规范十进制字符串。"""

    if isinstance(value, bool):
        raise ValueError("device microseconds must not be a bool")
    if isinstance(value, int):
        if value < 0:
            raise ValueError("device microseconds must be >= 0")
        return int(value)
    if isinstance(value, str) and value and value.isdigit() and (len(value) == 1 or value[0] != "0"):
        return int(value)
    raise ValueError(f"invalid device microsecond value: {value!r}")


def map_device_time_us_to_ms(clock_segment: Mapping[str, Any], t_device_us: Any) -> Fraction:
    """会话 ms = session_time_origin_ms + (t_us - device_time_origin_us) * rate / 1000."""

    device_us = exact(t_device_us)
    origin_us = Fraction(device_us_to_int(clock_segment["device_time_origin_us"]))
    origin_ms = exact(clock_segment["session_time_origin_ms"])
    rate = exact(clock_segment["rate"])
    if rate <= 0:
        raise ValueError("clock_segment.rate must be > 0")
    return origin_ms + (device_us - origin_us) * rate / DEVICE_US_PER_MS


def coverage_right_ms(stream: Mapping[str, Any], clock_segment: Mapping[str, Any], *,
                      first_sample_index: int = 0, sample_count: int) -> Fraction:
    """N 个连续样本的覆盖区间右界：先在设备时间加 N 个周期，再映射到会话时间。

    ``map_time(t0_us + (first_sample_index + sample_count) * 1_000_000 / fs)``
    不含任何四舍五入到浮点的中间步骤；不是末样本时间 ``(N-1)`` 个周期，也不是
    接收时刻。
    """

    if isinstance(first_sample_index, bool) or not isinstance(first_sample_index, int) or first_sample_index < 0:
        raise ValueError("first_sample_index must be a non-negative int")
    if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count < 0:
        raise ValueError("sample_count must be a non-negative int")
    fs = exact(stream["sample_rate_hz"])
    if fs <= 0:
        raise ValueError("sample_rate_hz must be > 0")
    grid_origin = Fraction(device_us_to_int(stream["grid_origin_device_us"]))
    boundary_us = grid_origin + Fraction(first_sample_index + sample_count) * 1_000_000 / fs
    return map_device_time_us_to_ms(clock_segment, boundary_us)


def last_sample_time_ms(stream: Mapping[str, Any], clock_segment: Mapping[str, Any], *,
                        first_sample_index: int = 0, sample_count: int) -> Fraction:
    """最后一个样本的采样时刻（诊断用；绝不是覆盖右界）。"""

    if sample_count < 1:
        raise ValueError("sample_count must be >= 1")
    grid_origin = Fraction(device_us_to_int(stream["grid_origin_device_us"]))
    fs = exact(stream["sample_rate_hz"])
    last_us = grid_origin + Fraction(first_sample_index + sample_count - 1) * 1_000_000 / fs
    return map_device_time_us_to_ms(clock_segment, last_us)


def box_closed(
    watermark_ms: Any,
    box_end_ms: Any,
    *,
    components_complete: bool = True,
    available_at_ms: Any | None = None,
    as_of_ms: Any | None = None,
) -> bool:
    """100 ms 箱 [s,e) 的闭合谓词：水位 ≥ e、所需样本完整，且证据在 as_of 可见。"""

    if not components_complete:
        return False
    if as_of_ms is not None:
        if available_at_ms is None:
            return False
        if exact(as_of_ms) < exact(available_at_ms):
            return False
    return exact(watermark_ms) >= exact(box_end_ms)


def four_corner_cop(
    loads_n: Sequence[Any],
    x_mm: Sequence[Any],
    y_mm: Sequence[Any],
) -> dict[str, Any]:
    """四角共板：Fz = ΣFi；p = Σ(Fi·ri)/Fz，Fi 必须齐全且非负。"""

    if not (len(loads_n) == len(x_mm) == len(y_mm) == 4):
        raise ValueError("exactly four corners are required; missing corner cannot be zero-filled")
    loads = [exact(v) for v in loads_n]
    xs = [exact(v) for v in x_mm]
    ys = [exact(v) for v in y_mm]
    if any(v < 0 for v in loads):
        raise ValueError("loads must be >= 0")
    total = sum(loads, Fraction(0))
    if total <= 0:
        raise ValueError("total load must be > 0 for CoP")
    return {
        "total_n": float(total),
        "cop_x_mm": float(sum(f * x for f, x in zip(loads, xs)) / total),
        "cop_y_mm": float(sum(f * y for f, y in zip(loads, ys)) / total),
        "total_n_exact": str(total),
    }


def foot_load_indices(left_n: Any, right_n: Any) -> dict[str, float | str]:
    """独立分脚：s_L = FL/(FL+FR)；A = 100*(FL-FR)/(FL+FR) 百分点。"""

    left, right = exact(left_n), exact(right_n)
    total = left + right
    if total <= 0:
        raise ValueError("total load must be > 0")
    return {
        "total_n": float(total),
        "left_share": float(left / total),
        "left_share_pct": float(left / total * 100),
        "left_minus_right_pct_points": float(100 * (left - right) / total),
        "left_share_exact": str(left / total),
    }


def contracted_phase_window(
    phase_start_ms: Any,
    phase_end_ms: Any,
    start_error_ms: Any,
    end_error_ms: Any,
    contact_valid_start_ms: Any,
    contact_valid_end_ms: Any,
) -> dict[str, Any]:
    """阶段窗按两端误差收缩后，再与有效接触窗求交；覆盖率分母为原阶段时长。"""

    p0, p1 = exact(phase_start_ms), exact(phase_end_ms)
    if p1 <= p0:
        raise ValueError("phase window must be non-empty")
    c0, c1 = exact(contact_valid_start_ms), exact(contact_valid_end_ms)
    left = max(p0 + exact(start_error_ms), c0)
    right = min(p1 - exact(end_error_ms), c1)
    if right <= left:
        return {
            "window_ms": None,
            "duration_ms": 0.0,
            "coverage": 0.0,
            "status": "unavailable",
            "reason": "error_contraction_empty",
        }
    duration = right - left
    return {
        "window_ms": [float(left), float(right)],
        "duration_ms": float(duration),
        "coverage": float(duration / (p1 - p0)),
        "status": "available",
        "reason": None,
    }


def cop_path_speed_mm_per_s(points: Sequence[Mapping[str, Any]]) -> float:
    """连续窗内的 CoP 平均速度：Σ相邻欧氏距离 / (t_n - t_1)，时间戳用 ms。"""

    if len(points) < 2:
        raise ValueError("at least two points are required")
    times = [exact(p["t_ms"]) for p in points]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("timestamps must be strictly increasing within one continuous window")
    total = Fraction(0)
    for a, b in zip(points, points[1:]):
        dx = exact(b["x_mm"]) - exact(a["x_mm"])
        dy = exact(b["y_mm"]) - exact(a["y_mm"])
        total += (dx * dx + dy * dy) ** Fraction(1, 2)
    seconds = (times[-1] - times[0]) / 1000
    if seconds <= 0:
        raise ValueError("time span must be > 0")
    return float(total / seconds)


def largest_power_of_two_window(input_length: int) -> int | None:
    """app_legacy：n 为不超过输入长度的最大 2 的幂，上限 512，低于 64 无结果。"""

    if isinstance(input_length, bool) or not isinstance(input_length, int) or input_length < 0:
        raise ValueError("input_length must be a non-negative int")
    if input_length < 64:
        return None
    n = 1
    while n * 2 <= input_length and n * 2 <= 512:
        n *= 2
    return n


def app_legacy_band_upper_hz(sample_rate_hz: Any) -> float:
    """app_legacy 频带上限 min(450, 0.45·fs)；500 Hz 时 225 Hz。"""

    fs = exact(sample_rate_hz)
    if fs <= 0:
        raise ValueError("sample_rate_hz must be > 0")
    return float(min(Fraction(450), Fraction(45, 100) * fs))


__all__ = [
    "app_legacy_band_upper_hz",
    "box_closed",
    "contracted_phase_window",
    "cop_path_speed_mm_per_s",
    "coverage_right_ms",
    "device_us_to_int",
    "exact",
    "foot_load_indices",
    "four_corner_cop",
    "largest_power_of_two_window",
    "last_sample_time_ms",
    "map_device_time_us_to_ms",
]
