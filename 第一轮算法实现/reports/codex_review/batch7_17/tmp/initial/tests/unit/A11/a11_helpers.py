"""Deterministic synthetic helpers for the A11 unit suite.

These arrays are constructed study inputs, not device measurements and not
historical reference boundaries.  Only signal time/phase and explicit
availability are passed to the prediction functions.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from smartmuscle.phase import ElbowTrajectory


def base_rep(
    *,
    end_ms: int = 6000,
    start_ms: int = 0,
    rep_id: str = "rep-1",
    session_id: str = "session-1",
    set_id: str = "set-1",
    revision: int = 1,
    side: str = "right",
) -> dict[str, Any]:
    return {
        "id": rep_id,
        "session_id": session_id,
        "set_id": set_id,
        "revision": revision,
        "side": side,
        "source_ids": ["sensor-1"],
        "start_ms": start_ms,
        "end_ms": end_ms,
    }


def _imu_from_gyro(gyro: np.ndarray) -> np.ndarray:
    return np.column_stack([np.zeros((len(gyro), 3)), gyro])


def asymmetric_signals(*, extra_flex: bool = True) -> dict[str, Any]:
    """1 s up + 5 s down: true turn about 1 s (16.7% of 6 s).

    The down phase uses a smaller angular speed so magnitude-only valleys can
    differ.  FLEX peaks at the turn.  No hold is inserted.
    """

    t = np.arange(0, 6000, 10)
    gyro = np.zeros((len(t), 3))
    gyro[:, 0] = np.where(t < 1000, 1.0, -0.2)
    flex_t = np.arange(0, 6020, 20)
    flex = np.interp(flex_t, [0, 1000, 1800, 6000], [50.0, 100.0, 80.0, 55.0])
    return {"imu": _imu_from_gyro(gyro), "flex": flex}


def hold_signals(
    *,
    up_end: int = 1000,
    hold_end: int = 1600,
    down_end: int = 3600,
    rep_end: int = 4200,
    with_flex: bool = True,
) -> dict[str, Any]:
    """1 s up, 600 ms top hold, 2 s down, then a 600 ms bottom wait.

    ``rep_end`` is the A09 event right boundary.  The next repetition starts
    at 4200 ms and is supplied separately to ``resolve_phases``.
    """

    t = np.arange(0, rep_end, 10)
    gyro = np.zeros((len(t), 3))
    gyro[:, 0] = np.where(
        t < up_end,
        1.0,
        np.where(t < hold_end, 0.0, np.where(t < down_end, -0.5, 0.0)),
    )
    signals: dict[str, Any] = {"imu": _imu_from_gyro(gyro)}
    if with_flex:
        flex_t = np.arange(0, rep_end + 20, 20)
        flex = np.interp(
            flex_t,
            [0, 800, hold_end - 50, max(down_end - 600, hold_end), rep_end],
            [50.0, 100.0, 100.0, 60.0, 60.0],
        )
        signals["flex"] = flex
    return signals


def hold_next_rep(rep_end: int = 4200) -> dict[str, Any]:
    return base_rep(
        rep_id="rep-2",
        start_ms=rep_end,
        end_ms=rep_end + 3000,
    )


def top_hold_evidence(start_ms: float = 1000.0, end_ms: float = 1600.0) -> dict[str, Any]:
    return {
        "decision": "top_hold",
        "status": "available",
        "split_allowed": False,
        "handoff": "A11",
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
    }


def elbow_trajectory(
    *,
    turn_ms: float = 1000.0,
    start_ms: float = 0.0,
    end_ms: float = 3000.0,
    step_ms: float = 25.0,
    qualified: bool = True,
    view: str = "side",
    side: str = "right",
    occlude_range: tuple[float, float] | None = None,
) -> ElbowTrajectory:
    times = np.arange(start_ms, end_ms + step_ms / 2.0, step_ms)
    angles = np.interp(times, [start_ms, turn_ms, end_ms], [140.0, 60.0, 140.0])
    visible = [True] * len(times)
    if occlude_range is not None:
        left, right = occlude_range
        visible = [not (left <= value <= right) for value in times]
        angles = np.asarray(angles, dtype=float)
    return ElbowTrajectory(
        t_ms=tuple(float(value) for value in times),
        elbow_angle_deg=tuple(float(value) for value in angles),
        visible=tuple(visible),
        view=view,
        side=side,
        qualified=qualified,
        source_ids=("video-synthetic-1",),
    )


class LabelGuardRep:
    """Rep proxy that fails if A11 touches plan/reference labels."""

    _allowed = {
        "start_ms",
        "end_ms",
        "id",
        "rep_id",
        "session_id",
        "set_id",
        "revision",
        "side",
        "source_ids",
        "available_at_ms",
        "start_uncertainty_ms",
        "end_uncertainty_ms",
    }
    _forbidden = {
        "eccentric_ms",
        "ecc_start_ms",
        "pause_start_ms",
        "plan_label",
        "exercise",
        "path",
        "label",
    }

    def __init__(self, **values: Any) -> None:
        self._values = dict(values)

    def __getattr__(self, name: str) -> Any:
        if name in self._allowed:
            if name in self._values:
                return self._values[name]
            raise AttributeError(name)
        if name in self._forbidden:
            raise AssertionError(f"A11 read forbidden reference/plan field {name}")
        raise AttributeError(name)
