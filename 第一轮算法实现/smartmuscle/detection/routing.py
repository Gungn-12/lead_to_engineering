"""A08 多路径路由：A04 标定门控 → 允许的路径集合（绝不向三路模型填零）。

主用路由顺序（按证据充分度）：三路（标定通过） > EMG+IMU > IMU > EMG。
独立 FLEX 与 EMG+FLEX 是拆分辅助/无 IMU 备用，不因缺 FLEX 就伪造数据；
FLEX 未标定/极性冲突时全部 FLEX 路径关闭（reason 取自 A04 ``flex_gate``）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .config import (
    MODE_COMPONENTS,
    MODES,
    REQUIRED_MODES,
    MODE_EMG,
    MODE_EMG_FLEX,
    MODE_EMG_IMU,
    MODE_FLEX,
    MODE_IMU,
    MODE_IMU_FLEX,
    MODE_THREE,
)

#: 证据充分度优先顺序；只有 available & gate 允许的才被选择。
PRIMARY_ORDER = (MODE_THREE, MODE_EMG_IMU, MODE_IMU, MODE_EMG, MODE_IMU_FLEX,
                 MODE_EMG_FLEX, MODE_FLEX)


@dataclass(frozen=True)
class RoutingDecision:
    allowed_modes: tuple[str, ...]
    disabled_reasons: Mapping[str, str]
    flex_gate: Mapping[str, Any]
    primary: str | None
    independent_flex: str | None
    flex_fallback_modes: tuple[str, ...]
    available_modalities: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed_modes": list(self.allowed_modes),
            "disabled_reasons": dict(self.disabled_reasons),
            "flex_gate": dict(self.flex_gate),
            "primary": self.primary,
            "independent_flex": self.independent_flex,
            "flex_fallback_modes": list(self.flex_fallback_modes),
            "available_modalities": list(self.available_modalities),
        }


def _flex_gate(calibration: Any) -> dict[str, Any]:
    if calibration is None:
        return {"use_flex": False, "reason": "calibration_missing"}
    gate = getattr(calibration, "flex_gate", None)
    if callable(gate):
        try:
            g = dict(gate())
            return {"use_flex": bool(g.get("use_flex", False)), "reason": g.get("reason")}
        except Exception as exc:  # malformed upstream => disable, never fake
            return {"use_flex": False, "reason": f"flex_gate_error:{type(exc).__name__}"}
    if isinstance(calibration, Mapping):
        g = calibration.get("flex_gate")
        if isinstance(g, Mapping):
            return {"use_flex": bool(g.get("use_flex", False)), "reason": g.get("reason")}
        if "use_flex" in calibration:
            return {"use_flex": bool(calibration.get("use_flex")), "reason": calibration.get("reason")}
    return {"use_flex": False, "reason": "calibration_unreadable"}


def route_paths(
    calibration: Any = None,
    *,
    available_modalities: Iterable[str] = ("emg", "imu", "flex"),
    requested_modes: Sequence[str] = REQUIRED_MODES,
) -> RoutingDecision:
    """根据 A04 标定门控与当前可用模态给出允许路径/禁用原因。"""

    avail = set(available_modalities)
    gate = _flex_gate(calibration)
    disabled: dict[str, str] = {}
    allowed: list[str] = []
    for mode in requested_modes:
        if mode not in MODE_COMPONENTS:
            disabled[str(mode)] = "unknown_mode"
            continue
        comps = MODE_COMPONENTS[mode]
        miss = [c for c in comps if c not in avail]
        if miss:
            disabled[mode] = "missing_modality:" + "+".join(miss)
            continue
        if "flex" in comps and not gate["use_flex"]:
            disabled[mode] = f"flex_gate_closed:{gate.get('reason') or 'flex_uncalibrated'}"
            continue
        allowed.append(mode)
    primary = next((m for m in PRIMARY_ORDER if m in allowed), None)
    independent_flex = MODE_FLEX if MODE_FLEX in allowed else None
    flex_fallback = tuple(m for m in (MODE_EMG_FLEX, MODE_FLEX) if m in allowed)
    return RoutingDecision(
        allowed_modes=tuple(allowed),
        disabled_reasons=disabled,
        flex_gate=gate,
        primary=primary,
        independent_flex=independent_flex,
        flex_fallback_modes=flex_fallback,
        available_modalities=tuple(sorted(avail)),
    )


def no_flex_fallback(allowed_modes: Iterable[str]) -> tuple[str, ...]:
    """从允许集合取无 FLEX 的路径（优先 IMU/EMG+IMU），供未标定时明确降级。"""

    aset = set(allowed_modes)
    return tuple(m for m in (MODE_EMG_IMU, MODE_IMU, MODE_EMG) if m in aset)


__all__ = [
    "PRIMARY_ORDER", "RoutingDecision", "no_flex_fallback", "route_paths",
]
