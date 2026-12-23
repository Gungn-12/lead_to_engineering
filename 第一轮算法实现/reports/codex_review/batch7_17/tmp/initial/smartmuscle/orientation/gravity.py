"""Accelerometer-only **gravity reference** tracker (2-DOF tilt, no heading).

This is deliberately *not* an attitude filter: it low-passes the acceleration
vector in the sensor frame and normalises it to the "up" direction.  It has no
yaw/heading information and is never reported as a quaternion.  It provides
the 6-axis gravity reference that remains available when the VQF backend is
unavailable or when magnetic information is missing/disturbed.

The specific-force convention: an accelerometer at rest measures
``a_sensor = R(q)^T (0, 0, +g0)``.  ``up_sensor`` is therefore the unit vector
of the direction "up" expressed in the sensor frame.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from .config import resolve_config
from .types import GravityReference


class GravityReferenceTracker:
    """One tracker instance per device / clock segment (owned by state)."""

    def __init__(self, config: Mapping[str, Any] | None = None) -> None:
        self.config = resolve_config(config)
        g = self.config["gravity_reference"]
        self._tau_s = float(g["lowpass_tau_s"])
        self._warmup_ms = float(g["warmup_ms"])
        self._tol = float(g["magnitude_tolerance_frac"])
        self._min_mag = float(g["min_magnitude_m_s2"])
        self._g0 = float(self.config["geometry"]["gravity_m_s2"])
        self._filtered: tuple[float, float, float] | None = None
        self._start_t_ms: float | None = None
        self._samples = 0

    def reset(self) -> None:
        self._filtered = None
        self._start_t_ms = None
        self._samples = 0

    @property
    def samples(self) -> int:
        return self._samples

    def update(
        self,
        acc_m_s2: tuple[float, float, float],
        t_ms: float,
        dt_ms: float | None = None,
    ) -> GravityReference:
        ax, ay, az = float(acc_m_s2[0]), float(acc_m_s2[1]), float(acc_m_s2[2])
        magnitude = math.sqrt(ax * ax + ay * ay + az * az)
        if not math.isfinite(magnitude):
            return GravityReference(
                valid=False,
                warmup=self._start_t_ms is None,
                up_sensor=None,
                magnitude_m_s2=None,
                quality=0.0,
                reason="non_finite_acceleration",
            )
        if self._start_t_ms is None:
            self._start_t_ms = float(t_ms)
            self._filtered = (ax, ay, az)
        else:
            if dt_ms is None:
                dt_ms = float(self.config["timing"]["sample_period_ms"])
            dt_s = max(0.0, float(dt_ms)) / 1000.0
            alpha = dt_s / (self._tau_s + dt_s) if (self._tau_s + dt_s) > 0 else 1.0
            fx, fy, fz = self._filtered
            self._filtered = (fx + alpha * (ax - fx), fy + alpha * (ay - fy), fz + alpha * (az - fz))
        self._samples += 1
        warmup = (float(t_ms) - self._start_t_ms) < self._warmup_ms
        fx, fy, fz = self._filtered
        fn = math.sqrt(fx * fx + fy * fy + fz * fz)
        if fn <= self._min_mag or not math.isfinite(fn):
            return GravityReference(
                valid=False,
                warmup=warmup,
                up_sensor=None,
                magnitude_m_s2=magnitude,
                quality=0.0,
                reason="acc_below_min_magnitude" if not warmup else "gravity_warmup",
                high_dynamic=False,
            )
        up = (fx / fn, fy / fn, fz / fn)
        high_dynamic = abs(magnitude - self._g0) / self._g0 > self._tol
        if warmup:
            return GravityReference(
                valid=False,
                warmup=True,
                up_sensor=up,
                magnitude_m_s2=magnitude,
                quality=0.0,
                reason="gravity_warmup",
                high_dynamic=high_dynamic,
            )
        return GravityReference(
            valid=True,
            warmup=False,
            up_sensor=up,
            magnitude_m_s2=magnitude,
            quality=0.5 if high_dynamic else 1.0,
            reason="high_dynamic_acceleration" if high_dynamic else None,
            high_dynamic=high_dynamic,
        )


__all__ = ["GravityReferenceTracker"]
