"""A02 → A04 的只读适配器（可选便利函数，不依赖 A02 导入）。

A02 ``LoadedSession.streams`` 提供 ``emg`` / ``imu`` / ``flex`` 的
``NativeStream``（``t_session_ms``、``values``、``axis_names``）。这里把
半开窗口 ``[start_ms, end_ms)`` 转成 A04 的纯 JSON 输入字典，方便 A08/A09
直接调用 ``calibrate`` / ``analyze_flex``。不修改 A02 对象，不做滤波。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .inputs import parse_emg_series, parse_flex_series, parse_gyro_series


def _mask(times: Any, start_ms: float | None, end_ms: float | None) -> list[int]:
    out = []
    for i, t in enumerate(times):
        if start_ms is not None and t < start_ms:
            continue
        if end_ms is not None and t >= end_ms:
            continue
        out.append(i)
    return out


def flex_window_from_stream(stream: Any, start_ms: float | None = None, end_ms: float | None = None) -> dict[str, Any]:
    """Slice a FLEX stream into ``{"t_ms": [...], "adc": [...]}`` (half-open)."""

    t, v = parse_flex_series(stream)
    idx = _mask(t, start_ms, end_ms)
    return {"t_ms": [float(t[i]) for i in idx], "adc": [float(v[i]) for i in idx]}


def emg_window_from_stream(stream: Any, start_ms: float | None = None, end_ms: float | None = None) -> dict[str, Any]:
    t, v = parse_emg_series(stream)
    idx = _mask(t, start_ms, end_ms)
    return {"t_ms": [float(t[i]) for i in idx], "uV": [float(v[i]) for i in idx]}


def gyro_window_from_stream(stream: Any, start_ms: float | None = None, end_ms: float | None = None) -> dict[str, Any]:
    t, x, y, z = parse_gyro_series(stream)
    idx = _mask(t, start_ms, end_ms)
    return {
        "t_ms": [float(t[i]) for i in idx],
        "x_rad_s": [float(x[i]) for i in idx],
        "y_rad_s": [float(y[i]) for i in idx],
        "z_rad_s": [float(z[i]) for i in idx],
    }


def rest_from_streams(
    streams: Mapping[str, Any],
    start_ms: float,
    end_ms: float,
    *,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Build a ``rest`` input mapping from A02 ``LoadedSession.streams``.

    ``streams`` keys are ``emg`` / ``imu`` / ``flex`` (as in A02). ``imu``
    contributes its gyro axes only. Missing channels are simply omitted.
    """

    rest: dict[str, Any] = {"start_ms": float(start_ms), "end_ms": float(end_ms)}
    if streams.get("emg") is not None:
        rest["emg"] = emg_window_from_stream(streams["emg"], start_ms, end_ms)
    if streams.get("imu") is not None:
        rest["gyro"] = gyro_window_from_stream(streams["imu"], start_ms, end_ms)
    if streams.get("flex") is not None:
        rest["flex"] = flex_window_from_stream(streams["flex"], start_ms, end_ms)
    if source_ids:
        rest["source_ids"] = list(source_ids)
    return rest


def trial_from_streams(
    streams: Mapping[str, Any],
    start_ms: float,
    end_ms: float,
    loading_interval_ms: tuple[float, float],
    *,
    index: int = 1,
    direction_verified: bool = False,
    motion: str | None = None,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Build one standard trial mapping from A02 streams (half-open windows)."""

    trial: dict[str, Any] = {
        "index": index,
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
        "motion": motion,
        "direction_verified": bool(direction_verified),
        "loading_interval_ms": [float(loading_interval_ms[0]), float(loading_interval_ms[1])],
    }
    if streams.get("flex") is not None:
        trial["flex"] = flex_window_from_stream(streams["flex"], start_ms, end_ms)
    if streams.get("emg") is not None:
        trial["emg"] = emg_window_from_stream(streams["emg"], start_ms, end_ms)
    if streams.get("imu") is not None:
        trial["gyro"] = gyro_window_from_stream(streams["imu"], start_ms, end_ms)
    if source_ids:
        trial["source_ids"] = list(source_ids)
    return trial
