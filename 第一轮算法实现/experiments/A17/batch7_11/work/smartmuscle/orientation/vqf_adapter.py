"""Independent adapter around the official VQF implementation (Laidig & Seel 2023).

Why an adapter and not a re-implementation
------------------------------------------
VQF is a specific published filter (Information Fusion 2023, DOI
10.1016/j.inffus.2022.10.014) whose exact behaviour depends on its published
coefficients and rest/magnetic-disturbance logic.  A41-style hand-written
quaternion integration is **not** VQF and is never used here as a fallback.

This module therefore:

* dynamically imports the optional official ``vqf`` package (the Python/C++
  reference implementation by the authors) and maps our SI quantities to it:
  gyroscope **rad/s**, acceleration **m/s^2**, magnetic field **µT**, sample
  period **s** (taken from the session ``t_ms`` delta, not assumed);
* reports a structured ``unavailable`` result with reason
  ``vqf_backend_unavailable`` when the optional package is not installed
  (this is the case in the current local environment);
* lets tests inject a *labelled test double* backend through the same
  interface to exercise the A06 state machine without pretending it is VQF.

Conventions assumed for the official package (documented as an assumption
because it cannot be exercised locally without installing the dependency):

* ``vqf.VQF(gyrTs, accTs=..., magTs=...)`` — sampling periods in seconds;
* ``updateGyro(gyro, gyrTs)``, ``updateAcc(acc, accTs)``, ``updateMag(mag, magTs)``;
* ``getQuat6D()`` / ``getQuat9D()`` return ``(w, x, y, z)`` describing the
  rotation from sensor to earth frame (active rotation, z up);
* ``getBiasEstimate()`` returns the gyroscope bias estimate (rad/s; the first
  three components are used when the returned array is longer).
"""

from __future__ import annotations

import importlib
import importlib.metadata
import math
from dataclasses import dataclass
from typing import Any, Mapping

from .config import resolve_config

BACKEND_NAME_OFFICIAL = "vqf_python"
BACKEND_NAME_TEST_DOUBLE = "test_double_not_vqf"
VQF_PAPER = "Laidig & Seel, Information Fusion 2023, DOI 10.1016/j.inffus.2022.10.014"


@dataclass(frozen=True)
class BackendSelection:
    """Result of an attempt to create a VQF backend for one segment."""

    backend: Any | None
    available: bool
    backend_name: str
    backend_version: str | None = None
    reason: str | None = None
    bias_estimation_controllable: bool = False
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "backend_name": self.backend_name,
            "backend_version": self.backend_version,
            "reason": self.reason,
            "bias_estimation_controllable": self.bias_estimation_controllable,
            "notes": list(self.notes),
        }


def _package_version(name: str = "vqf") -> str | None:
    try:
        return importlib.metadata.version(name)
    except Exception:  # pragma: no cover - metadata backend differences
        return None


def vqf_availability() -> dict[str, Any]:
    """Report whether the optional official ``vqf`` package can be imported.

    No state is modified.  This is the diagnostic A00 / the handoff report can
    call before enabling the 9-axis quaternion path.
    """

    try:
        module = importlib.import_module("vqf")
    except Exception as exc:  # ImportError or a broken dependency
        return {
            "available": False,
            "backend": BACKEND_NAME_OFFICIAL,
            "version": None,
            "reason": "vqf_backend_unavailable",
            "detail": f"{type(exc).__name__}: {exc}",
            "paper": VQF_PAPER,
        }
    vqf_cls = getattr(module, "VQF", None)
    if vqf_cls is None:
        return {
            "available": False,
            "backend": BACKEND_NAME_OFFICIAL,
            "version": _package_version(),
            "reason": "vqf_backend_incompatible",
            "detail": "module 'vqf' has no attribute 'VQF'",
            "paper": VQF_PAPER,
        }
    return {
        "available": True,
        "backend": BACKEND_NAME_OFFICIAL,
        "version": _package_version(),
        "reason": None,
        "detail": None,
        "paper": VQF_PAPER,
    }


def _extract_bias(value: Any) -> tuple[float, float, float] | None:
    if value is None:
        return None
    try:
        items = [float(x) for x in list(value)[:3]]
    except (TypeError, ValueError):
        return None
    if len(items) != 3 or not all(math.isfinite(x) for x in items):
        return None
    return (items[0], items[1], items[2])


class OfficialVqfBackend:
    """Thin wrapper over ``vqf.VQF`` (the authors' reference implementation).

    ``bias_estimation_enabled=False`` is attempted by setting the documented
    VQF bias-estimation parameters on the object; if the installed package
    does not expose such a control, ``bias_estimation_controllable`` stays
    False and the state machine will **not** pre-subtract the A04 bias (avoiding
    double subtraction).
    """

    backend_name = BACKEND_NAME_OFFICIAL

    def __init__(
        self,
        config: Mapping[str, Any],
        *,
        bias_estimation_enabled: bool,
        vqf_module: Any | None = None,
    ) -> None:
        cfg = resolve_config(config)
        self._period_s = float(cfg["timing"]["sample_period_ms"]) / 1000.0
        self._bias_estimation_enabled = bool(bias_estimation_enabled)
        module = vqf_module if vqf_module is not None else importlib.import_module("vqf")
        vqf_cls = getattr(module, "VQF")
        self._obj: Any = None
        self.bias_estimation_controllable = False
        self.notes: list[str] = []
        self._create(vqf_cls)
        self._apply_bias_setting()
        self._mag_ever_updated = False

    # -- construction -----------------------------------------------------
    def _create(self, vqf_cls: Any) -> None:
        p = self._period_s
        attempts = [
            lambda: vqf_cls(gyrTs=p, accTs=p, magTs=p),
            lambda: vqf_cls(p, accTs=p, magTs=p),
            lambda: vqf_cls(p),
            lambda: vqf_cls(gyrTs=p),
        ]
        last_exc: Exception | None = None
        for attempt in attempts:
            try:
                self._obj = attempt()
                return
            except Exception as exc:  # try the next documented call shape
                last_exc = exc
        raise RuntimeError(f"cannot construct vqf.VQF: {last_exc!r}")

    def _apply_bias_setting(self) -> None:
        """Try to disable the internal bias estimator for the A04-static mode."""

        if self._bias_estimation_enabled:
            # Internal estimation requested: the VQF defaults enable it.
            self.bias_estimation_controllable = True
            return
        obj = self._obj
        for attr in (
            "biasEstimationEnabled",
            "bias_estimation_enabled",
            "motionBiasEstEnabled",
            "motion_bias_est_enabled",
        ):
            if hasattr(obj, attr):
                try:
                    setattr(obj, attr, False)
                    self.bias_estimation_controllable = True
                    return
                except Exception:
                    pass
        for meth in ("setBiasEstimationEnabled", "set_bias_estimation_enabled"):
            fn = getattr(obj, meth, None)
            if callable(fn):
                try:
                    fn(False)
                    self.bias_estimation_controllable = True
                    return
                except Exception:
                    pass
        for meth in ("setBiasEstimationEnabled", "setBiasEstimation"):
            fn = getattr(obj, meth, None)
            if callable(fn):
                try:
                    fn(False)
                    self.bias_estimation_controllable = True
                    return
                except Exception:
                    pass
        self.notes.append("vqf_bias_estimation_control_not_found")
        self.bias_estimation_controllable = False

    # -- update interface --------------------------------------------------
    def update_gyro(self, gyro_rad_s: tuple[float, float, float], dt_s: float) -> None:
        self._obj.updateGyro(list(gyro_rad_s), float(dt_s))

    def update_acc(self, acc_m_s2: tuple[float, float, float], dt_s: float) -> None:
        self._obj.updateAcc(list(acc_m_s2), float(dt_s))

    def update_mag(self, mag_uT: tuple[float, float, float], dt_s: float) -> None:
        self._obj.updateMag(list(mag_uT), float(dt_s))
        self._mag_ever_updated = True

    def get_quaternion(self) -> tuple[float, float, float, float] | None:
        fn = None
        if self._mag_ever_updated:
            fn = getattr(self._obj, "getQuat9D", None) or getattr(self._obj, "getQuat6D", None)
        else:
            fn = getattr(self._obj, "getQuat6D", None)
        if fn is None:
            return None
        q = fn()
        try:
            vals = [float(x) for x in list(q)]
        except (TypeError, ValueError):
            return None
        if len(vals) != 4 or not all(math.isfinite(x) for x in vals):
            return None
        return (vals[0], vals[1], vals[2], vals[3])

    def get_bias_estimate(self) -> tuple[float, float, float] | None:
        fn = getattr(self._obj, "getBiasEstimate", None)
        if fn is None:
            return None
        try:
            return _extract_bias(fn())
        except Exception:
            return None

    def reset(self) -> None:
        fn = getattr(self._obj, "resetState", None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
        self._mag_ever_updated = False


def create_official_vqf_backend(
    config: Mapping[str, Any] | None = None,
    *,
    bias_estimation_enabled: bool = True,
) -> BackendSelection:
    """Attempt to build the official VQF backend; never raises.

    Returns a :class:`BackendSelection` whose ``available`` is False with a
    stable ``reason`` when the optional dependency is missing or incompatible.
    """

    cfg = resolve_config(config)
    avail = vqf_availability()
    if not avail["available"]:
        return BackendSelection(
            backend=None,
            available=False,
            backend_name=BACKEND_NAME_OFFICIAL,
            backend_version=None,
            reason=avail["reason"],
            bias_estimation_controllable=False,
            notes=(avail.get("detail") or "",),
        )
    try:
        backend = OfficialVqfBackend(cfg, bias_estimation_enabled=bias_estimation_enabled)
    except Exception as exc:
        return BackendSelection(
            backend=None,
            available=False,
            backend_name=BACKEND_NAME_OFFICIAL,
            backend_version=avail.get("version"),
            reason="vqf_backend_init_failed",
            bias_estimation_controllable=False,
            notes=(f"{type(exc).__name__}: {exc}",),
        )
    return BackendSelection(
        backend=backend,
        available=True,
        backend_name=BACKEND_NAME_OFFICIAL,
        backend_version=avail.get("version"),
        reason=None,
        bias_estimation_controllable=bool(backend.bias_estimation_controllable),
        notes=tuple(backend.notes),
    )


# The factory signature used by ``OrientationState``.
official_backend_factory = create_official_vqf_backend

__all__ = [
    "BACKEND_NAME_OFFICIAL",
    "BACKEND_NAME_TEST_DOUBLE",
    "BackendSelection",
    "OfficialVqfBackend",
    "VQF_PAPER",
    "create_official_vqf_backend",
    "official_backend_factory",
    "vqf_availability",
]
