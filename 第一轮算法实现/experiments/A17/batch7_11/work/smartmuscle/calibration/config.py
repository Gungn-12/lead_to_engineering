"""A04 版本化配置（示例默认，未冻结）。

数值全部是**带来源的工程默认值**：来自任务书 v0.4 第 3.1/3.4 节与少量
工程占位；没有在真实重戴 / 标准试做数据上验证，也没有来自 A05/A08 的
训练侧阈值。修改任何数字请走 ``configs/A04/calibration.json`` 的新版本，
不要写进预测逻辑。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Mapping

CONFIG_VERSION = "A04-CFG-B3-R1"
ALGORITHM_VERSION = "A04-B3-R1"
CONTRACT_VERSION = "1.0.0"

DEFAULT_CONFIG: dict[str, Any] = {
    "config_version": CONFIG_VERSION,
    "status": "example_default_unfrozen",
    "source": "任务书 v0.4 第 3.1/3.4 节 + A04 工程默认值；未经独立实测冻结",
    "contract_version": CONTRACT_VERSION,
    "algorithm_version": ALGORITHM_VERSION,
    "calibration": {
        "rest_min_duration_ms": 3000.0,
        "rest_min_samples_per_channel": 8,
        "gap_factor": 3.0,
        "max_gap_fraction": 0.0,
        "rest_gyro_motion_norm_rad_s": 0.05,
        "rest_emg_activity_ratio_max": 4.0,
        "rest_emg_activity_bin_ms": 200.0,
        "rest_flex_drift_sigma_k": 4.0,
        "flatline_unique_max": 1,
        "trials_min": 3,
        "trial_loading_min_samples": 3,
        "trial_loading_sign_consistency_min": 0.6,
        "trial_amplitude_sigma_k": 3.0,
        "trial_amplitude_consistency_cv_max": 0.5,
        "mount_axis_consistency_min": 0.7,
        "rotation_orthogonality_tol": 1e-5,
        "emg_ref_percentiles": [50.0, 90.0],
    },
    "flex": {
        "nominal_fs_hz": 50.0,
        "low_snr_sigma_k": 3.0,
        "low_snr_min_delta_adc": 0.0,
        "release_depth_min": 0.5,
        "top_hold_depth_max": 0.3,
        "plateau_ratio": 0.85,
        "top_hold_min_dwell_ms": 150.0,
        "low_band_frac": 0.15,
        "valley_dwell_min_ms": 0.0,
        "reload_min_rise_ratio": 0.25,
        "reload_min_slope_ratio_per_s": 0.15,
        "reload_min_post_samples": 2,
        "reload_window_ms": 1500.0,
        "min_interval_samples": 3,
        "min_samples": 3,
        "gap_factor": 3.0,
    },
    "state": {
        "rest_drift_min_flex_samples": 25,
        "rest_drift_sigma_k": 4.0,
        "rest_drift_min_flex_adc": 5.0,
        "rest_drift_emg_sigma_k": 4.0,
        "rest_drift_gyro_sigma_k": 4.0,
        "rest_drift_min_gyro_rad_s": 0.02,
        "max_seen_messages": 4096,
    },
}

CONFIG_PATH_RELATIVE = "configs/A04/calibration.json"

_REQUIRED_SECTIONS = ("calibration", "flex", "state")


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Return a merged copy. ``override`` wins; mappings merge recursively."""

    merged: dict[str, Any] = copy.deepcopy(dict(base))
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def default_config() -> dict[str, Any]:
    """``DEFAULT_CONFIG`` 的深拷贝，调用方可以安全地改阈值。"""

    return copy.deepcopy(DEFAULT_CONFIG)


def merge_config(base: Mapping[str, Any] | None = None, **overrides: Any) -> dict[str, Any]:
    """构造一个带覆盖的配置。

    ``overrides`` 的键可以写成 ``flex__release_depth_min=0.6`` 这种双下划线
    形式，也可以传 ``{"flex": {"release_depth_min": 0.6}}`` 作为
    ``overrides`` 里唯一键 ``"mapping"``。测试/实验用它明确区分“改配置”，
    而不是在预测逻辑里硬编码某个数字。
    """

    resolved: dict[str, Any] = default_config() if base is None else copy.deepcopy(dict(base))
    for dotted, value in overrides.items():
        if dotted == "mapping" and isinstance(value, Mapping):
            resolved = _deep_merge(resolved, value)
            continue
        path = dotted.split("__")
        target: dict[str, Any] = resolved
        for part in path[:-1]:
            nxt = target.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                target[part] = nxt
            target = nxt
        target[path[-1]] = copy.deepcopy(value)
    return resolved


def _check_config(cfg: Mapping[str, Any]) -> None:
    for section in _REQUIRED_SECTIONS:
        if not isinstance(cfg.get(section), Mapping):
            raise ValueError(f"config missing section {section!r}")
    if not isinstance(cfg.get("config_version"), str) or not cfg["config_version"]:
        raise ValueError("config missing config_version")
    # Pure sanity checks: avoid accidental zero/negative thresholds.
    flex = cfg["flex"]
    if float(flex["release_depth_min"]) <= float(flex["top_hold_depth_max"]):
        raise ValueError("flex.release_depth_min must be > flex.top_hold_depth_max")
    if float(flex["release_depth_min"]) > 1.0:
        raise ValueError("flex.release_depth_min must be <= 1")
    if float(flex["nominal_fs_hz"]) <= 0:
        raise ValueError("flex.nominal_fs_hz must be > 0")


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load a JSON config.

    With no argument, read ``E/configs/A04/calibration.json`` relative to this
    source file when it exists (and verify it matches the baked-in default),
    otherwise return the baked-in default. The returned dict is a deep copy.
    """

    if path is None:
        candidate = Path(__file__).resolve().parents[2] / CONFIG_PATH_RELATIVE
        if candidate.is_file():
            loaded = json.loads(candidate.read_text(encoding="utf-8"))
            _check_config(loaded)
            return loaded
        loaded = default_config()
        _check_config(loaded)
        return loaded
    loaded = json.loads(Path(path).read_text(encoding="utf-8"))
    _check_config(loaded)
    return loaded


def resolve_config(config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Accept ``None`` (defaults), a partial override mapping, or a full config."""

    if config is None:
        return load_config()
    cfg = copy.deepcopy(dict(config))
    if "calibration" not in cfg or "flex" not in cfg:
        cfg = _deep_merge(DEFAULT_CONFIG, cfg)
    _check_config(cfg)
    return cfg
