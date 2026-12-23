"""A12 versioned configuration.

Every numeric detection threshold is an *engineering proposal* with an explicit
unit, source and ``validation_status``.  None of them has been frozen on an
independent annotated data set yet; results therefore always carry
``parameters_frozen=False`` plus the list of unfrozen parameter names.  The
only design-fixed value is ``template_rep_count = 3`` (task book 5.3: "first
three qualified repetitions").
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from .errors import AlignmentConfigError

MODULE_VERSION = "A12-B5-R1"
CONFIG_VERSION = "A12-CFG-B5-R1"
CONTRACT_VERSION = "1.0.0"
SCHEMA_VERSION = "a12.v1"
ALGORITHM_VERSION = "A12-B5-R1"

DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "configs" / "A12" / "alignment.v1.json"
)


@dataclass(frozen=True)
class AlignmentConfig:
    """Detection proposals (unfrozen) plus the design-fixed template size."""

    # --- sustained-threshold EMG onset baseline (algorithm 07) -------------
    emg_envelope_window_ms: float = 50.0
    emg_threshold_uv: float = 20.0
    emg_baseline_k_sigma: float = 3.0
    emg_sustain_ms: float = 30.0
    # --- IMU angular-speed magnitude onset --------------------------------
    imu_threshold_rad_s: float = 0.2
    imu_baseline_k_sigma: float = 3.0
    imu_sustain_ms: float = 30.0
    # --- calibrated FLEX slope onset --------------------------------------
    flex_slope_threshold_adc_per_s: float = 50.0
    flex_baseline_k_sigma: float = 3.0
    flex_sustain_ms: float = 40.0
    # --- pre-boundary rest context ----------------------------------------
    rest_context_ms: float = 200.0
    min_rest_context_ms: float = 50.0
    # --- explicit *experimental* GARCH(1,1) LCH-proxy path -----------------
    garch_omega_uv2: float = 1.0
    garch_alpha: float = 0.02
    garch_beta: float = 0.90
    garch_variance_floor_uv2: float = 1e-6
    garch_warmup_samples: int = 100
    garch_lch_threshold: float = 3.0
    garch_sustain_samples: int = 15
    # --- algorithm 08 template size (design-fixed: first three qualified) ---
    template_rep_count: int = 3


PARAMETER_REGISTRY: dict[str, dict[str, str]] = {
    "emg_envelope_window_ms": {
        "unit": "ms",
        "source": "A12 engineering proposal: trailing RMS, 25 samples at 500 Hz",
        "validation_status": "unfrozen_proposal",
    },
    "emg_threshold_uv": {
        "unit": "uV",
        "source": "A12 engineering proposal; absolute amplitude floor on the RMS envelope",
        "validation_status": "unfrozen_proposal",
    },
    "emg_baseline_k_sigma": {
        "unit": "1",
        "source": "A12 engineering proposal: rest median + k * 1.4826*MAD",
        "validation_status": "unfrozen_proposal",
    },
    "emg_sustain_ms": {
        "unit": "ms",
        "source": "A12 engineering proposal: consecutive above-threshold duration",
        "validation_status": "unfrozen_proposal",
    },
    "imu_threshold_rad_s": {
        "unit": "rad/s",
        "source": "A12 engineering proposal: absolute floor on ||gyro||",
        "validation_status": "unfrozen_proposal",
    },
    "imu_baseline_k_sigma": {
        "unit": "1",
        "source": "A12 engineering proposal: rest median + k * 1.4826*MAD",
        "validation_status": "unfrozen_proposal",
    },
    "imu_sustain_ms": {
        "unit": "ms",
        "source": "A12 engineering proposal: consecutive above-threshold duration",
        "validation_status": "unfrozen_proposal",
    },
    "flex_slope_threshold_adc_per_s": {
        "unit": "ADC/s",
        "source": "A12 engineering proposal: backward-difference slope of polarity-corrected FLEX",
        "validation_status": "unfrozen_proposal",
    },
    "flex_baseline_k_sigma": {
        "unit": "1",
        "source": "A12 engineering proposal: rest median + k * 1.4826*MAD",
        "validation_status": "unfrozen_proposal",
    },
    "flex_sustain_ms": {
        "unit": "ms",
        "source": "A12 engineering proposal: consecutive above-threshold duration",
        "validation_status": "unfrozen_proposal",
    },
    "rest_context_ms": {
        "unit": "ms",
        "source": "A12 engineering proposal: preferred pre-boundary baseline span",
        "validation_status": "unfrozen_proposal",
    },
    "min_rest_context_ms": {
        "unit": "ms",
        "source": "A12 engineering proposal: refuse onset without this much rest context",
        "validation_status": "unfrozen_proposal",
    },
    "garch_omega_uv2": {
        "unit": "uV^2",
        "source": "A12 example GARCH(1,1) constant (experimental LCH proxy only)",
        "validation_status": "unfrozen_proposal",
    },
    "garch_alpha": {
        "unit": "1",
        "source": "A12 example GARCH(1,1) ARCH coefficient (experimental only)",
        "validation_status": "unfrozen_proposal",
    },
    "garch_beta": {
        "unit": "1",
        "source": "A12 example GARCH(1,1) GARCH coefficient (experimental only)",
        "validation_status": "unfrozen_proposal",
    },
    "garch_variance_floor_uv2": {
        "unit": "uV^2",
        "source": "A12 proposal: lower clamp of the conditional variance recursion",
        "validation_status": "unfrozen_proposal",
    },
    "garch_warmup_samples": {
        "unit": "count",
        "source": "A12 proposal: fixed-parameter recursion warmup, excluded from onset search",
        "validation_status": "unfrozen_proposal",
    },
    "garch_lch_threshold": {
        "unit": "1",
        "source": "A12 proposal: threshold on squared standardised residual x^2/sigma^2",
        "validation_status": "unfrozen_proposal",
    },
    "garch_sustain_samples": {
        "unit": "count",
        "source": "A12 proposal: consecutive exceedance length for the experimental path",
        "validation_status": "unfrozen_proposal",
    },
    "template_rep_count": {
        "unit": "count",
        "source": "task book 5.3: template from the first three qualified repetitions",
        "validation_status": "design_defined",
    },
}

_FIELD_TYPES: dict[str, type] = {
    f.name: type(getattr(AlignmentConfig(), f.name)) for f in fields(AlignmentConfig)
}


def _coerce(name: str, value: Any) -> Any:
    target = _FIELD_TYPES[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AlignmentConfigError(
            "invalid_config_value", f"A12 config field {name!r} must be a finite number"
        )
    if target is int:
        if float(value) != int(value):
            raise AlignmentConfigError(
                "invalid_config_value", f"A12 config field {name!r} must be an integer"
            )
        return int(value)
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise AlignmentConfigError(
            "invalid_config_value", f"A12 config field {name!r} must be finite"
        )
    return number


def _validate(cfg: AlignmentConfig) -> None:
    for name in (
        "emg_envelope_window_ms",
        "emg_threshold_uv",
        "imu_threshold_rad_s",
        "flex_slope_threshold_adc_per_s",
        "garch_omega_uv2",
        "garch_variance_floor_uv2",
        "garch_lch_threshold",
    ):
        if getattr(cfg, name) <= 0.0:
            raise AlignmentConfigError("invalid_config_value", f"{name} must be > 0")
    for name in ("emg_baseline_k_sigma", "imu_baseline_k_sigma", "flex_baseline_k_sigma"):
        if getattr(cfg, name) < 0.0:
            raise AlignmentConfigError("invalid_config_value", f"{name} must be >= 0")
    for name in (
        "emg_sustain_ms",
        "imu_sustain_ms",
        "flex_sustain_ms",
        "garch_alpha",
        "garch_beta",
    ):
        if getattr(cfg, name) < 0.0:
            raise AlignmentConfigError("invalid_config_value", f"{name} must be >= 0")
    if cfg.rest_context_ms <= 0.0 or cfg.min_rest_context_ms <= 0.0:
        raise AlignmentConfigError(
            "invalid_config_value", "rest_context_ms and min_rest_context_ms must be > 0"
        )
    if cfg.min_rest_context_ms > cfg.rest_context_ms:
        raise AlignmentConfigError(
            "invalid_config_value",
            "min_rest_context_ms must not exceed rest_context_ms",
        )
    if cfg.garch_alpha + cfg.garch_beta >= 1.0:
        raise AlignmentConfigError(
            "garch_not_stationary", "GARCH(1,1) requires alpha + beta < 1"
        )
    if cfg.garch_warmup_samples < 1 or cfg.garch_sustain_samples < 1:
        raise AlignmentConfigError(
            "invalid_config_value", "GARCH warmup/sustain counts must be >= 1"
        )
    if cfg.template_rep_count != 3:
        raise AlignmentConfigError(
            "invalid_config_value",
            "template_rep_count is design-fixed to 3 by task book 5.3",
        )


def config_from_mapping(data: Mapping[str, Any] | None) -> AlignmentConfig:
    """Build a config from a full JSON mapping or a flat ``{field: value}`` map."""

    if data is None:
        return AlignmentConfig()
    if not isinstance(data, Mapping):
        raise AlignmentConfigError("invalid_config", "A12 config must be a mapping")
    values = data.get("values")
    if not isinstance(values, Mapping):
        values = data
    known = set(_FIELD_TYPES)
    unknown = set(values) - known
    if unknown:
        raise AlignmentConfigError(
            "unknown_config_field", f"unknown A12 config fields: {sorted(unknown)}"
        )
    kwargs = {name: _coerce(name, values[name]) for name in values}
    cfg = AlignmentConfig(**kwargs)
    _validate(cfg)
    return cfg


def replace_config(cfg: AlignmentConfig, **changes: Any) -> AlignmentConfig:
    """``dataclasses.replace`` that re-runs validation."""

    coerced = {name: _coerce(name, value) for name, value in changes.items()}
    out = replace(cfg, **coerced)
    _validate(out)
    return out


@lru_cache(maxsize=1)
def _load_cached(path_text: str, mtime_ns: int) -> AlignmentConfig:
    data = json.loads(Path(path_text).read_text(encoding="utf-8"))
    return config_from_mapping(data)


def load_config(path: str | Path | None = None) -> AlignmentConfig:
    """Load the versioned A12 config (default falls back to in-code values)."""

    target = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if target.exists():
        stat = target.stat()
        return _load_cached(str(target), stat.st_mtime_ns)
    return AlignmentConfig()


def config_to_dict() -> dict[str, Any]:
    """The canonical JSON representation (also written to configs/A12)."""

    return {
        "config_version": CONFIG_VERSION,
        "module_version": MODULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "values": {name: getattr(AlignmentConfig(), name) for name in _FIELD_TYPES},
        "parameters": PARAMETER_REGISTRY,
    }


def unfrozen_parameters(cfg: AlignmentConfig | None = None) -> tuple[str, ...]:
    """Names of parameters whose validation_status is not frozen/design-fixed."""

    names = []
    for name in _FIELD_TYPES:
        status = PARAMETER_REGISTRY[name]["validation_status"]
        if status not in ("frozen", "design_defined"):
            names.append(name)
    return tuple(names)


def parameters_frozen(cfg: AlignmentConfig | None = None) -> bool:
    return not unfrozen_parameters(cfg)


__all__ = [
    "ALGORITHM_VERSION",
    "AlignmentConfig",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG_PATH",
    "MODULE_VERSION",
    "PARAMETER_REGISTRY",
    "SCHEMA_VERSION",
    "config_from_mapping",
    "config_to_dict",
    "load_config",
    "parameters_frozen",
    "replace_config",
    "unfrozen_parameters",
]
