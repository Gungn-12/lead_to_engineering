"""A08 历史后处理、因果滞回分段与轻量事件匹配（供训练侧阈值选择）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence
import math

import numpy as np

from .config import (
    BIN_MS,
    BRIDGE_MAX_INTERNAL_NEGATIVE_BINS,
    MIN_HISTORICAL_POSITIVE_BINS,
)


def _bool_runs(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    m = np.asarray(mask, dtype=bool)
    d = np.diff(np.concatenate(([False], m, [False])).astype(np.int8))
    return np.flatnonzero(d == 1), np.flatnonzero(d == -1)


def true_runs(mask: Sequence[bool] | np.ndarray) -> list[tuple[int, int]]:
    s, e = _bool_runs(np.asarray(mask, dtype=bool))
    return [(int(a), int(b)) for a, b in zip(s, e)]


def historical_postprocess(
    active_frames: Sequence[bool] | np.ndarray,
    *,
    bridge_max_internal_negative_bins: int = BRIDGE_MAX_INTERNAL_NEGATIVE_BINS,
    min_positive_bins: int = MIN_HISTORICAL_POSITIVE_BINS,
) -> np.ndarray:
    """复现 ``复算.py`` 的 ``detect``：先前桥接内部单箱负洞，再移除短正段。

    顺序不能变；首尾孤立负箱是 ``a==0``/``b==len`` 的内部判断排除的。
    """

    original = np.asarray(active_frames, dtype=bool)
    active = original.copy()
    n = len(active)
    if bridge_max_internal_negative_bins > 0:
        for a, b in true_runs(~original):
            if a > 0 and b < n and (b - a) <= bridge_max_internal_negative_bins:
                active[a:b] = True
    for a, b in true_runs(active):
        if (b - a) < min_positive_bins:
            active[a:b] = False
    return active


def mask_to_intervals(mask: Sequence[bool] | np.ndarray, *, bin_ms: float = BIN_MS) -> list[tuple[float, float]]:
    return [(a * bin_ms, b * bin_ms) for a, b in true_runs(np.asarray(mask, dtype=bool))]


@dataclass(frozen=True)
class HysteresisSegment:
    start_index: int
    end_index: int                 # exclusive (bins)
    enter_confirm_index: int
    exit_confirm_index: int | None
    complete: bool
    max_probability: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_index": self.start_index,
            "end_index": self.end_index,
            "enter_confirm_index": self.enter_confirm_index,
            "exit_confirm_index": self.exit_confirm_index,
            "complete": self.complete,
            "max_probability": self.max_probability,
        }


def hysteresis_segments(
    probabilities: Sequence[float] | np.ndarray,
    *,
    enter: float,
    exit: float,
    confirm_frames: int,
) -> list[HysteresisSegment]:
    """双阈滞回状态机的向量化离线等价实现（与 DetectorState 逐箱一致）。

    语义（阈值相等也按命中）：
    * 非活动时：连续 ``confirm_frames`` 箱 ``p >= enter`` 后进入活动；活动
      起点估计为这串连续高箱的**第一箱**起始。
    * 活动中：连续 ``confirm_frames`` 箱 ``p < exit`` 后离开活动；终点为这串
      低箱开始前的最后一箱右边界（半开区间终点）。
    * 结束时尚未确认离开（或流末尾仍在活动）的尾段**保留**，``complete=False``
      由调用方 flush 记录；绝不把短活动删掉。

    注意 ``exit`` 的“低于”是严格 ``p < exit``，所以 ``p == exit`` 仍维持活动；
    ``enter`` 用 ``p >= enter``。该等号口径在文档与测试中固定。
    """

    if confirm_frames < 1:
        raise ValueError("confirm_frames must be >= 1")
    if not (0.0 <= exit <= enter <= 1.0):
        raise ValueError("require 0 <= exit <= enter <= 1")
    p = np.asarray(probabilities, dtype=np.float64)
    if p.ndim != 1:
        raise ValueError("probabilities must be 1-D")
    n = len(p)
    if n == 0:
        return []
    if not np.isfinite(p).all():
        raise ValueError("probabilities contain NaN/Inf")
    hi = p >= float(enter)
    lo = p < float(exit)
    hi_s, hi_e = _bool_runs(hi)
    lo_s, lo_e = _bool_runs(lo)
    entries = [int(s) for s, e in zip(hi_s, hi_e) if int(e) - int(s) >= confirm_frames]
    exits = [int(s) for s, e in zip(lo_s, lo_e) if int(e) - int(s) >= confirm_frames]
    out: list[HysteresisSegment] = []
    j = 0
    last_considered = -1
    for start in entries:
        if start <= last_considered:
            continue
        enter_confirm = start + confirm_frames - 1
        if enter_confirm >= n:
            continue
        # next long-low run starting at/after the entry confirmation
        while j < len(exits) and exits[j] < start + confirm_frames:
            j += 1
        if j < len(exits):
            end = exits[j]
            exit_confirm = end + confirm_frames - 1
            complete = True
        else:
            end = n
            exit_confirm = None
            complete = False
        if end <= start:
            continue
        mx = float(np.max(p[start:end]))
        out.append(HysteresisSegment(start, end, enter_confirm, exit_confirm, complete, mx))
        last_considered = end - 1
    return out


def match_starts_arrays(
    ref_starts: Sequence[float],
    pred_starts: Sequence[float],
    *,
    tolerance_ms: float = 500.0,
    ref_ends: Sequence[float] | None = None,
    pred_ends: Sequence[float] | None = None,
) -> dict[str, Any]:
    """与 A03 同排序的起点贪心匹配（轻量、仅用于训练侧阈值选择）。

    返回 start_tp/fp/fn 与（提供 end 时）double_boundary_tp；最终报告仍用
    A03 ``match_events`` / ``score_predictions`` 独立评分，不以此替代。
    """

    rs = [float(x) for x in ref_starts]
    ps = [float(x) for x in pred_starts]
    pairs: list[tuple[float, int, int]] = []
    for i, r in enumerate(rs):
        for j, q in enumerate(ps):
            err = abs(q - r)
            if err <= tolerance_ms:
                pairs.append((err, i, j))
    pairs.sort(key=lambda t: (t[0], t[1], t[2]))
    matched: dict[int, int] = {}
    used: set[int] = set()
    for _, i, j in pairs:
        if i not in matched and j not in used:
            matched[i] = j
            used.add(j)
    tp = len(matched)
    out: dict[str, Any] = {
        "start_tp": tp,
        "start_fp": len(ps) - tp,
        "start_fn": len(rs) - tp,
        "n_ref": len(rs),
        "n_pred": len(ps),
        "start_f1": (2.0 * tp / (len(rs) + len(ps))) if (len(rs) + len(ps)) > 0 else None,
    }
    if ref_ends is not None and pred_ends is not None:
        re = [float(x) for x in ref_ends]
        pe = [float(x) for x in pred_ends]
        dtp = sum(1 for i, j in matched.items() if abs(pe[j] - re[i]) <= tolerance_ms)
        out["double_boundary_tp"] = dtp
        out["double_boundary_f1"] = (
            2.0 * dtp / (len(rs) + len(ps)) if (len(rs) + len(ps)) > 0 else None
        )
    return out


__all__ = [
    "HysteresisSegment", "historical_postprocess", "hysteresis_segments",
    "mask_to_intervals", "match_starts_arrays", "true_runs",
]
