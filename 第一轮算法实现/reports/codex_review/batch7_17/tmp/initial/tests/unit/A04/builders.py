"""A04 测试用确定合成输入构造器（只在 tests/unit/A04 内使用）。

所有数值都是**合成**：不是实测、不是历史复算。FLEX 静息中位数严格为
100.0 ADC（±0.4 交替抖动）；试做加载变化默认 ±40 ADC。
"""

from __future__ import annotations

import math
from typing import Any
from pathlib import Path

from smartmuscle.calibration import calibrate

REST_ADC = 100.0
FLEX_DT_MS = 20.0
EMG_DT_MS = 2.0
GYRO_DT_MS = 10.0


def jitter(i: int) -> float:
    # alternating ±0.4 → median exactly 0 over an even length, robust sigma 0.5928
    return 0.4 if i % 2 == 0 else -0.4


def emg_noise(i: int) -> float:
    return 2.0 * math.sin(i * 0.123) + 1.0 * math.sin(i * 0.777)


def gyro_noise(i: int) -> tuple[float, float, float]:
    return (0.002 * math.sin(i), 0.002 * math.cos(i), 0.002 * math.sin(i * 0.31))


def make_rest(
    duration_ms: float = 3200.0,
    *,
    with_emg: bool = True,
    with_gyro: bool = True,
) -> dict[str, Any]:
    n_flex = int(duration_ms // FLEX_DT_MS)
    rest: dict[str, Any] = {
        "start_ms": 0.0,
        "end_ms": float(duration_ms),
        "flex": {
            "t_ms": [i * FLEX_DT_MS for i in range(n_flex)],
            "adc": [REST_ADC + jitter(i) for i in range(n_flex)],
        },
        "source_ids": ["rest-flex-demo"],
    }
    if with_emg:
        n_emg = int(duration_ms // EMG_DT_MS)
        rest["emg"] = {
            "t_ms": [i * EMG_DT_MS for i in range(n_emg)],
            "uV": [emg_noise(i) for i in range(n_emg)],
        }
    if with_gyro:
        n_gyro = int(duration_ms // GYRO_DT_MS)
        gx, gy, gz = [], [], []
        for i in range(n_gyro):
            nx, ny, nz = gyro_noise(i)
            gx.append(0.01 + nx)
            gy.append(-0.02 + ny)
            gz.append(0.005 + nz)
        rest["gyro"] = {
            "t_ms": [i * GYRO_DT_MS for i in range(n_gyro)],
            "x_rad_s": gx,
            "y_rad_s": gy,
            "z_rad_s": gz,
        }
    return rest


def make_trial(
    index: int = 1,
    amplitude: float = 40.0,
    *,
    with_emg: bool = True,
    with_gyro: bool = True,
    direction_verified: bool = True,
    loading_interval_ms: tuple[float, float] | None = None,
    duration_ms: float = 2500.0,
) -> dict[str, Any]:
    start = 3200.0 + (index - 1) * 2500.0
    end = start + duration_ms
    lo, hi = loading_interval_ms if loading_interval_ms is not None else (start + 500.0, start + 1200.0)
    n_flex = int(duration_ms // FLEX_DT_MS)
    ft = [start + i * FLEX_DT_MS for i in range(n_flex)]
    fv = [
        REST_ADC + (amplitude if lo <= t < hi else jitter(i))
        for i, t in enumerate(ft)
    ]
    trial: dict[str, Any] = {
        "index": index,
        "start_ms": start,
        "end_ms": end,
        "motion": "concentric",
        "direction_verified": direction_verified,
        "loading_interval_ms": [lo, hi],
        "flex": {"t_ms": ft, "adc": fv},
        "source_ids": [f"trial-flex-{index}"],
    }
    if with_emg:
        n_emg = int(duration_ms // EMG_DT_MS)
        et = [start + i * EMG_DT_MS for i in range(n_emg)]
        ev = [emg_noise(i) + (100.0 if lo <= t < hi else 0.0) for i, t in enumerate(et)]
        trial["emg"] = {"t_ms": et, "uV": ev}
    if with_gyro:
        n_gyro = int(duration_ms // GYRO_DT_MS)
        gt = [start + i * GYRO_DT_MS for i in range(n_gyro)]
        gx, gy, gz = [], [], []
        for i, t in enumerate(gt):
            nx, ny, nz = gyro_noise(i)
            active = 0.4 if lo <= t < hi else 0.0
            gx.append(0.01 + nx + active)
            gy.append(-0.02 + ny)
            gz.append(0.005 + nz)
        trial["gyro"] = {
            "t_ms": gt,
            "x_rad_s": gx,
            "y_rad_s": gy,
            "z_rad_s": gz,
        }
    return trial


def make_trials(polarity: int = 1, count: int = 3) -> list[dict[str, Any]]:
    amplitude = 40.0 * (1 if polarity > 0 else -1)
    return [make_trial(i, amplitude) for i in range(1, count + 1)]


def make_binding(
    binding_id: str = "bind-a04-1",
    session_id: str = "sess-a04-1",
    device_id: str = "dev-a04-1",
    started_at_ms: float = 0.0,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "record_type": "binding_segment",
        "id": binding_id,
        "revision": 1,
        "device_id": device_id,
        "session_id": session_id,
        "subject_id": "subject-demo",
        "body_site": "right_upper_arm",
        "side": "right",
        "placement_orientation": "proximal_sensor_upright_v1",
        "started_at_ms": started_at_ms,
        "ended_at_ms": None,
        "calibration_id": None,
    }


def make_calibration(polarity: int = 1, **binding_kwargs: Any):
    return calibrate(make_rest(), make_trials(polarity), make_binding(**binding_kwargs))


def make_flex_samples(
    deltas: list[float],
    *,
    polarity: int = 1,
    base: float = REST_ADC,
    dt_ms: float = FLEX_DT_MS,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "t_ms": [i * dt_ms for i in range(len(deltas))],
        "adc": [base + polarity * d for d in deltas],
    }
    if source_ids is not None:
        out["source_ids"] = list(source_ids)
    return out


def bottom_cycle_deltas() -> tuple[list[float], tuple[float, float]]:
    """peak 100 at 400ms, valley 20 on [700,1000), reload to 100 by 1400ms."""

    deltas: list[float] = []
    for i in range(75):
        t = i * 20.0
        if i <= 20:
            d = 5.0 * i
        elif t < 700.0:
            d = 100.0
        elif t < 1000.0:
            d = 20.0
        elif i <= 70:
            d = 20.0 + (t - 1000.0) / 400.0 * 80.0
        else:
            d = 100.0
        deltas.append(min(100.0, d))
    return deltas, (700.0, 1000.0)


def top_hold_deltas() -> tuple[list[float], tuple[440.0, 900.0]]:
    """plateau 100ms→ hold at 100 over interval [440,900), then release."""

    deltas: list[float] = []
    for i in range(75):
        if i <= 20:
            d = 5.0 * i
        elif i <= 60:
            d = 100.0
        else:
            d = max(20.0, 100.0 - (i - 60) * 10.0)
        deltas.append(d)
    return deltas, (440.0, 900.0)


def chunk(
    *,
    message_id: str,
    deltas: list[float] | None = None,
    start_ms: float = 0.0,
    session_id: str = "sess-a04-1",
    binding_segment_id: str = "bind-a04-1",
    stream_id: str = "flex-stream-1",
    continuity_id: str = "cont-1",
    context: str = "active",
    event: str = "samples",
    dt_ms: float = FLEX_DT_MS,
    polarity: int = 1,
    base: float = REST_ADC,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "message_id": message_id,
        "session_id": session_id,
        "binding_segment_id": binding_segment_id,
        "stream_id": stream_id,
        "continuity_id": continuity_id,
        "context": context,
        "event": event,
    }
    if deltas is not None:
        out["samples"] = {
            "flex": {
                "t_ms": [start_ms + i * dt_ms for i in range(len(deltas))],
                "adc": [base + polarity * d for d in deltas],
            }
        }
    return out


def E_root() -> Path:
    return Path(__file__).resolve().parents[3]
