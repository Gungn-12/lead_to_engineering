"""连续时钟段的仿射校时：``t_session_ms = a * t_device_ms + b``。

约定（与 A01 ``INTERFACES.md`` §4.2 及 ``smartmuscle.core.timing`` 完全一致）::

    session_ms = session_time_origin_ms
               + (device_us - device_time_origin_us) * rate / 1000

* ``rate`` 无量纲，> 0；在 A01 的公式与实现中是“会话时间 / 设备时间”的
  比例（本模块 ``rate = 1.0001`` 即会话每 1 个设备毫秒 1.0001 ms）。
  A01 ``OBJECT_DICTIONARY.md`` 的文字 “Device seconds per session second” 与
  其自己的公式/实现方向相反；以 Schema/验证器与公式为准，本模块按公式。
* 设备时间对外一直是整数微秒（Python int；JSON 里是十进制字符串）。
* 只有 >= 2 个不同设备时刻的成对时间戳才能估斜率；单对只能给偏置，
  **不能**估漂移 → :func:`fit_clock` 抛 ``ClockFitError(code='insufficient_pairs')``。
* 没有独立验证点（``validation_pairs``）时，``validation_error_bound_ms``
  为 ``None``；`can_order` 一律返回 ``'indeterminate'``，不生成确定先后。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from typing import Any, Iterable, Mapping, Sequence

from .errors import ClockFitError

_DEVICE_UNIT_TO_US = {
    "us": Fraction(1),
    "ms": Fraction(1000),
    "s": Fraction(1_000_000),
}
_SESSION_UNIT_TO_MS = {
    "us": Fraction(1, 1000),
    "ms": Fraction(1),
    "s": Fraction(1000),
}


@dataclass(frozen=True)
class ClockPair:
    """标准的已统一单位时间对：设备 ``us``，会话 ``ms``。"""

    t_device_us: int
    t_session_ms: float


@dataclass(frozen=True)
class ClockFit:
    """一次连续时钟段的仿射拟合结果（不可变）。

    字段
    ----
    rate
        无量纲斜率（会话 ms / 设备 ms），> 0。
    device_time_origin_us, session_time_origin_ms
        映射锚点：``session = origin_ms + (device_us - origin_us)*rate/1000``。
    pair_count
        参与拟合的成对时间戳数。
    fit_residual_bound_ms, fit_rms_residual_ms
        拟合样本上的最大绝对残差 / 均方根残差（会话 ms）。
    validation_error_bound_ms, validation_rms_residual_ms, validation_pair_count
        独立验证点上的误差界；未提供验证点时前两者为 None、计数 0。
    device_min_us, device_max_us
        拟合区间的设备微秒范围（包含端点）。
    fit_method
        ``"ols"`` 或 ``"theil_sen"``；``"identity"`` 表示明确的合成恒等假设。
    valid_from_ms, valid_to_ms
        可选会话时间半开有效区间；``map_time`` 在越界时抛 ValueError。
    """

    rate: float
    device_time_origin_us: int
    session_time_origin_ms: float
    pair_count: int
    fit_residual_bound_ms: float
    fit_rms_residual_ms: float
    validation_error_bound_ms: float | None
    validation_rms_residual_ms: float | None
    validation_pair_count: int
    device_min_us: int
    device_max_us: int
    fit_method: str = "ols"
    valid_from_ms: float | None = None
    valid_to_ms: float | None = None

    # -- 基本属性 ---------------------------------------------------------
    @property
    def residual_bound_ms(self) -> float:
        """A01 ``clock_segment.residual_bound_ms`` 使用拟合残差界。"""

        return self.fit_residual_bound_ms

    @property
    def sync_accuracy_known(self) -> bool:
        return self.validation_error_bound_ms is not None

    @property
    def error_bound_ms(self) -> float | None:
        """同步误差界：只有提供独立验证点后才不是 None。"""

        return self.validation_error_bound_ms

    @property
    def slope(self) -> float:
        return self.rate

    @property
    def intercept_ms(self) -> float:
        """x=0（device_us=0）处的截距，仅作说明；映射以 origin 为准。"""

        return self.session_time_origin_ms - self.rate * self.device_time_origin_us / 1000.0

    # -- 核心映射 ---------------------------------------------------------
    def map_time(self, t_us: int | float | Fraction, *, enforce_valid: bool = True) -> float:
        """设备微秒 → 会话毫秒。无状态、无舍入（除 float 表示）。"""

        if isinstance(t_us, bool) or not isinstance(t_us, (int, float, Fraction)):
            raise TypeError(f"t_us must be a number of device microseconds, got {type(t_us).__name__}")
        if isinstance(t_us, float) and not math.isfinite(t_us):
            raise ValueError("t_us must be finite")
        if t_us < 0:
            raise ValueError(f"t_us must be >= 0, got {t_us!r}")
        session = self.session_time_origin_ms + (float(t_us) - self.device_time_origin_us) * self.rate / 1000.0
        if enforce_valid:
            if self.valid_from_ms is not None and session < self.valid_from_ms:
                raise ValueError(f"mapped session {session} ms precedes valid_from_ms {self.valid_from_ms} ms")
            if self.valid_to_ms is not None and session >= self.valid_to_ms:
                raise ValueError(f"mapped session {session} ms is outside valid_to_ms {self.valid_to_ms} ms")
        return float(session)

    def map_time_ms(self, t_ms: int | float) -> float:
        """设备毫秒 → 会话毫秒（仅便捷换算，等价于 t_us=t_ms*1000）。"""

        return self.map_time(float(t_ms) * 1000.0, enforce_valid=False)

    def can_order(self, t_a_us: int | float, t_b_us: int | float) -> str:
        """比较两个设备时刻的会话先后：``before|after|indeterminate``。

        没有已知同步误差界（无 validation 点）时永远 ``indeterminate``。
        有验证误差界 E 时，仅当两个映射值之差 > 2E（两边误差最坏相加）才给
        确定先后；否则 ``indeterminate``。这是保守的排序判定，不是算法检测。
        """

        if not self.sync_accuracy_known:
            return "indeterminate"
        bound = float(self.validation_error_bound_ms) * 2.0  # type: ignore[arg-type]
        diff = self.map_time(t_b_us, enforce_valid=False) - self.map_time(t_a_us, enforce_valid=False)
        if abs(diff) <= bound:
            return "indeterminate"
        return "after" if diff > 0 else "before"

    def with_validity(self, valid_from_ms: float | None, valid_to_ms: float | None) -> "ClockFit":
        return replace(self, valid_from_ms=valid_from_ms, valid_to_ms=valid_to_ms)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rate": self.rate,
            "device_time_origin_us": str(self.device_time_origin_us),
            "session_time_origin_ms": self.session_time_origin_ms,
            "pair_count": self.pair_count,
            "fit_residual_bound_ms": self.fit_residual_bound_ms,
            "fit_rms_residual_ms": self.fit_rms_residual_ms,
            "validation_error_bound_ms": self.validation_error_bound_ms,
            "validation_rms_residual_ms": self.validation_rms_residual_ms,
            "validation_pair_count": self.validation_pair_count,
            "device_min_us": str(self.device_min_us),
            "device_max_us": str(self.device_max_us),
            "fit_method": self.fit_method,
            "valid_from_ms": self.valid_from_ms,
            "valid_to_ms": self.valid_to_ms,
            "sync_accuracy_known": self.sync_accuracy_known,
        }

    # -- 便捷构造 ---------------------------------------------------------
    @classmethod
    def identity(
        cls,
        *,
        device_time_origin_us: int = 0,
        session_time_origin_ms: float = 0.0,
        rate: float = 1.0,
    ) -> "ClockFit":
        """显式声明“假设恒等映射”的合成时钟（无验证误差界）。"""

        return cls(
            rate=float(rate),
            device_time_origin_us=int(device_time_origin_us),
            session_time_origin_ms=float(session_time_origin_ms),
            pair_count=0,
            fit_residual_bound_ms=0.0,
            fit_rms_residual_ms=0.0,
            validation_error_bound_ms=None,
            validation_rms_residual_ms=None,
            validation_pair_count=0,
            device_min_us=0,
            device_max_us=0,
            fit_method="identity",
            valid_from_ms=None,
            valid_to_ms=None,
        )


# ---------------------------------------------------------------------------
# 输入归一化
# ---------------------------------------------------------------------------


def _num_to_fraction(value: Any, *, what: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal, Fraction)):
        raise ClockFitError("non_numeric_pair", f"{what} is not numeric: {value!r}")
    if isinstance(value, float) and not math.isfinite(value):
        raise ClockFitError("non_finite_pair", f"{what} is not finite: {value!r}")
    try:
        if isinstance(value, Fraction):
            return value
        if isinstance(value, Decimal):
            return Fraction(value)
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ClockFitError("non_numeric_pair", f"{what} cannot be parsed: {value!r}") from exc


def _normalize_pairs(
    pairs: Iterable[Any],
    *,
    t_device_unit: str,
    t_session_unit: str,
) -> list[tuple[Fraction, Fraction]]:
    if t_device_unit not in _DEVICE_UNIT_TO_US:
        raise ClockFitError("unknown_device_unit", f"unsupported t_device_unit {t_device_unit!r}")
    if t_session_unit not in _SESSION_UNIT_TO_MS:
        raise ClockFitError("unknown_session_unit", f"unsupported t_session_unit {t_session_unit!r}")
    dev_factor = _DEVICE_UNIT_TO_US[t_device_unit]  # -> us
    ses_factor = _SESSION_UNIT_TO_MS[t_session_unit]  # -> ms

    result: list[tuple[Fraction, Fraction]] = []
    for i, item in enumerate(pairs):
        if isinstance(item, ClockPair):
            x_us = _num_to_fraction(item.t_device_us, what=f"pairs[{i}].t_device_us")
            y_ms = _num_to_fraction(item.t_session_ms, what=f"pairs[{i}].t_session_ms")
        elif isinstance(item, Mapping):
            if "t_device_us" in item and "t_session_ms" in item:
                # 标准字段名：已统一单位（us → ms），忽略全局单位参数。
                x_us = _num_to_fraction(item["t_device_us"], what=f"pairs[{i}].t_device_us")
                y_ms = _num_to_fraction(item["t_session_ms"], what=f"pairs[{i}].t_session_ms")
            elif "t_device" in item and "t_session" in item:
                x_us = _num_to_fraction(item["t_device"], what=f"pairs[{i}].t_device") * dev_factor
                y_ms = _num_to_fraction(item["t_session"], what=f"pairs[{i}].t_session") * ses_factor
            else:
                raise ClockFitError(
                    "malformed_pair",
                    f"pairs[{i}] must have t_device/t_session (or t_device_us/t_session_ms)",
                )
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            x_us = _num_to_fraction(item[0], what=f"pairs[{i}][0]") * dev_factor
            y_ms = _num_to_fraction(item[1], what=f"pairs[{i}][1]") * ses_factor
        else:
            raise ClockFitError("malformed_pair", f"pairs[{i}] must be a 2-item pair or mapping")
        if x_us < 0:
            raise ClockFitError("negative_device_time", f"pairs[{i}] device time must be >= 0")
        result.append((x_us, y_ms))
    return result


def _median(sorted_values: Sequence[Fraction]) -> Fraction:
    n = len(sorted_values)
    if n == 0:
        raise ClockFitError("empty_sample", "cannot take median of empty sample")
    mid = n // 2
    if n % 2:
        return sorted_values[mid]
    return (sorted_values[mid - 1] + sorted_values[mid]) / 2


def _ols(xs_ms: Sequence[Fraction], ys_ms: Sequence[Fraction]) -> tuple[Fraction, Fraction]:
    n = len(xs_ms)
    xbar = sum(xs_ms, Fraction(0)) / n
    ybar = sum(ys_ms, Fraction(0)) / n
    sxx = sum(((x - xbar) ** 2 for x in xs_ms), Fraction(0))
    if sxx == 0:
        raise ClockFitError("degenerate_device_times", "all device timestamps are identical; slope is undefined")
    sxy = sum(((x - xbar) * (y - ybar) for x, y in zip(xs_ms, ys_ms)), Fraction(0))
    slope = sxy / sxx
    intercept = ybar - slope * xbar
    return slope, intercept


def _theil_sen(xs_ms: Sequence[Fraction], ys_ms: Sequence[Fraction]) -> tuple[Fraction, Fraction]:
    n = len(xs_ms)
    slopes: list[Fraction] = []
    for i in range(n):
        for j in range(i + 1, n):
            dx = xs_ms[j] - xs_ms[i]
            if dx != 0:
                slopes.append((ys_ms[j] - ys_ms[i]) / dx)
    if not slopes:
        raise ClockFitError("degenerate_device_times", "all device timestamps are identical; slope is undefined")
    slopes.sort()
    slope = _median(slopes)
    intercepts = sorted(y - slope * x for x, y in zip(xs_ms, ys_ms))
    return slope, _median(intercepts)


def _max_abs(values: Sequence[Fraction]) -> Fraction:
    return max((abs(v) for v in values), default=Fraction(0))


def _rms(values: Sequence[Fraction]) -> Fraction:
    if not values:
        return Fraction(0)
    return (sum((v * v for v in values), Fraction(0)) / len(values)) ** Fraction(1, 2)


def fit_clock(
    pairs: Iterable[Any],
    *,
    t_device_unit: str = "us",
    t_session_unit: str = "ms",
    validation_pairs: Iterable[Any] | None = None,
    robust: bool = False,
) -> ClockFit:
    """用同一连续时钟段的成对时间戳拟合 ``t_session = a*t_device + b``。

    参数
    ----
    pairs
        可迭代的 ``(t_device, t_session)`` 二元组或含 ``t_device``/``t_session``
        键的 Mapping（或标准字段 ``t_device_us``/``t_session_ms``，此时按 us/ms
        解释）。前者的单位由 ``t_device_unit``/``t_session_unit`` 给出。
    t_device_unit, t_session_unit
        ``us | ms | s``；内部统一为设备 µs、会话 ms 后再拟合（“单位先统一”）。
    validation_pairs
        独立验证点（同格式）。给定后计算独立验证误差；不参与拟合。
        不给 → ``validation_error_bound_ms=None``，不得生成确定先后。
    robust
        ``False`` = 普通最小二乘（默认）；``True`` = Theil–Sen 中位斜率
        （对离群点稳健，O(n²)，只在少量校时点上用）。

    返回
    ----
    :class:`ClockFit`：含 rate/偏置（以 origin 表示）、拟合区间、残差界、
    独立验证误差界；无状态，不写盘。

    错误
    ----
    ``ClockFitError``：空输入（no_pairs）、只有一对（insufficient_pairs）、
    设备时间全同（degenerate_device_times）、斜率非正（non_positive_rate）、
    非数值/非有限值、未知单位。
    """

    normalized = _normalize_pairs(pairs, t_device_unit=t_device_unit, t_session_unit=t_session_unit)
    n = len(normalized)
    if n == 0:
        raise ClockFitError("no_pairs", "fit_clock needs at least two time pairs")
    if n == 1:
        raise ClockFitError(
            "insufficient_pairs",
            "one time pair cannot estimate clock drift; at least two distinct device times are required",
        )

    xs_us = [p[0] for p in normalized]
    ys_ms = [p[1] for p in normalized]
    xs_ms = [x / 1000 for x in xs_us]

    if robust:
        slope, intercept = _theil_sen(xs_ms, ys_ms)
        method = "theil_sen"
    else:
        slope, intercept = _ols(xs_ms, ys_ms)
        method = "ols"

    if slope <= 0:
        raise ClockFitError("non_positive_rate", f"fitted rate must be > 0, got {float(slope)!r}")

    residuals = [intercept + slope * x - y for x, y in zip(xs_ms, ys_ms)]

    origin_us = int(min(xs_us))
    origin_ms = intercept + slope * Fraction(origin_us) / 1000
    device_max_us = int(max(xs_us))

    validation_error: float | None = None
    validation_rms: float | None = None
    validation_count = 0
    if validation_pairs is not None:
        val = _normalize_pairs(validation_pairs, t_device_unit=t_device_unit, t_session_unit=t_session_unit)
        validation_count = len(val)
        if validation_count:
            vres = [
                intercept + slope * (x / 1000) - y
                for x, y in val
            ]
            validation_error = float(_max_abs(vres))
            validation_rms = float(_rms(vres))

    return ClockFit(
        rate=float(slope),
        device_time_origin_us=origin_us,
        session_time_origin_ms=float(origin_ms),
        pair_count=n,
        fit_residual_bound_ms=float(_max_abs(residuals)),
        fit_rms_residual_ms=float(_rms(residuals)),
        validation_error_bound_ms=validation_error,
        validation_rms_residual_ms=validation_rms,
        validation_pair_count=validation_count,
        device_min_us=int(min(xs_us)),
        device_max_us=device_max_us,
        fit_method=method,
    )


def map_time(clock: ClockFit | Mapping[str, Any], t_us: int | float, *, enforce_valid: bool = True) -> float:
    """``map_time(clock, t_us) -> session_ms``（无状态，单位：设备 µs → 会话 ms）。

    ``clock`` 可以是 :class:`ClockFit`，也可以是 A01 已校验的
    ``clock_segment`` 记录 Mapping（此时委托 ``smartmuscle.core.map_device_time_us``，
    严格执行其 ``[valid_from_ms, valid_to_ms)`` 规则）。

    最小调用::

        result = map_time(fit, 1000000)   # fit 来自 fit_clock(...)
    """

    if isinstance(clock, ClockFit):
        return clock.map_time(t_us, enforce_valid=enforce_valid)
    if isinstance(clock, Mapping):
        from smartmuscle.core import map_device_time_us

        if isinstance(t_us, bool) or not isinstance(t_us, (int, float)):
            raise TypeError("t_us must be numeric device microseconds")
        t_int = int(t_us) if float(t_us).is_integer() else t_us  # type: ignore[arg-type]
        if not isinstance(t_int, int):
            raise ValueError("clock_segment mapping requires integer device microseconds")
        return float(map_device_time_us(clock, t_int, enforce_valid=enforce_valid))
    raise TypeError(f"clock must be ClockFit or clock_segment mapping, got {type(clock).__name__}")


__all__ = [
    "ClockFit",
    "ClockPair",
    "fit_clock",
    "map_time",
]
