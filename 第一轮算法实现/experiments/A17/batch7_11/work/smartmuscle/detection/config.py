"""A08 多路径活动检测的版本化常量与配置。

这里定义的名称/单位/顺序是 A08-B3-R1 的**提案接口**（A01 只冻结了入口
名称）。历史离线基线与因果流式版是两套完全分开的模型与特征：

``offline_baseline``
    与 ``D/评估/复算.py`` 的 ``prepare`` / ``run_models`` 对齐；每个中心箱
    使用 -4/-2/0/+2/+4 箱（前瞻 400 ms），只用于离线复现与对照。

``causal_streaming``
    用仅回看已闭合箱的尾部特征（-8/-6/-4/-2/0 箱），从第 51 个完整箱
    （前 50 箱为静息参考/预热）起逐箱输出概率。绝不复用前瞻模型。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
import copy
import json

MODULE_VERSION = "A08-B3-R1"
CONTRACT_VERSION = "1.0.0"

OFFLINE_BASELINE = "offline_baseline"
CAUSAL_STREAMING = "causal_streaming"
PROFILES = (OFFLINE_BASELINE, CAUSAL_STREAMING)

MODE_EMG = "emg"
MODE_IMU = "imu"
MODE_FLEX = "flex"
MODE_EMG_IMU = "emg_imu"
MODE_EMG_FLEX = "emg_flex"
MODE_IMU_FLEX = "imu_flex"
MODE_THREE = "emg_imu_flex"

#: 规范顺序（与历史 ``itertools.combinations`` 的 EMG→IMU→FLEX 顺序一致）。
MODES = (MODE_EMG, MODE_IMU, MODE_FLEX,
         MODE_EMG_IMU, MODE_EMG_FLEX, MODE_IMU_FLEX, MODE_THREE)

#: 任务书点名的五条部署路径（其余两条是历史七模态复现补全）。
REQUIRED_MODES = (MODE_IMU, MODE_EMG_IMU, MODE_THREE, MODE_FLEX, MODE_EMG_FLEX)

#: 一条路径里模态的固定拼接顺序永远是 EMG → IMU → FLEX，与 mode 字符串里
#: 各 token 的书写顺序无关。
MODE_COMPONENTS: dict[str, tuple[str, ...]] = {
    MODE_EMG: ("emg",),
    MODE_IMU: ("imu",),
    MODE_FLEX: ("flex",),
    MODE_EMG_IMU: ("emg", "imu"),
    MODE_EMG_FLEX: ("emg", "flex"),
    MODE_IMU_FLEX: ("imu", "flex"),
    MODE_THREE: ("emg", "imu", "flex"),
}

FS_HZ: dict[str, int] = {"emg": 500, "imu": 100, "flex": 50}
PERIOD_MS: dict[str, float] = {"emg": 2.0, "imu": 10.0, "flex": 20.0}
SAMPLES_PER_BIN: dict[str, int] = {"emg": 50, "imu": 10, "flex": 5}
BIN_MS = 100.0
N_BINS = 3600
N_SESSIONS = 100

#: 历史与因果共用的全局 100×240 抽样表种子/数量（只依赖样本数量与种子）。
SAMPLING_SEED = 20261130
SAMPLES_PER_SESSION = 240

MODEL_SEED = 20261130

BASELINE_OFFSETS = (-4, -2, 0, 2, 4)
CAUSAL_OFFSETS = (-8, -6, -4, -2, 0)
REST_BINS = 50
REST_FLEX_RAW_POINTS = 250

#: 历史基线后处理（复算.py 的 detect）：先桥接内部 1 箱负洞，再移除 <5 箱正段。
BRIDGE_MAX_INTERNAL_NEGATIVE_BINS = 1
MIN_HISTORICAL_POSITIVE_BINS = 5

FEATURE_VERSION_BASELINE = "a08.baseline_window.v1.0.0"
FEATURE_VERSION_CAUSAL = "a08.causal_trailing5.v1.0.0"
MODEL_VERSION = "1.0.0"

#: 因果状态机的训练侧选择网格（示例提案，未在真人/真机上独立验证）。
DEFAULT_THRESHOLD_GRID = {
    "enter": [0.30, 0.40, 0.50, 0.60, 0.70, 0.80],
    "exit": [0.05, 0.10, 0.20, 0.30, 0.40],
    "confirm_frames": [1, 2, 3, 4],
}

#: 在没有训练侧选择结果时的保守回退（明确标记未验证，不用于报告结果）。
DEFAULT_CAUSAL_THRESHOLDS = {
    "enter": 0.60,
    "exit": 0.30,
    "confirm_frames": 2,
    "source": "unvalidated_example_default",
}


class DetectorConfigError(ValueError):
    """A08 配置/输入形状错误。"""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


BUILTIN_CONFIG: dict[str, Any] = {
    "schema_version": "a08.detector_config.v1",
    "module_version": MODULE_VERSION,
    "contract_version": CONTRACT_VERSION,
    "parameters": {
        "bin_ms": BIN_MS,
        "n_bins": N_BINS,
        "n_sessions": N_SESSIONS,
        "fs_hz": FS_HZ,
        "samples_per_bin": SAMPLES_PER_BIN,
        "rest_bins": REST_BINS,
        "rest_flex_raw_points": REST_FLEX_RAW_POINTS,
        "baseline_offsets_bins": list(BASELINE_OFFSETS),
        "causal_offsets_bins": list(CAUSAL_OFFSETS),
        "sampling_seed": SAMPLING_SEED,
        "samples_per_session": SAMPLES_PER_SESSION,
        "model": {
            "n_estimators": 36,
            "max_depth": 11,
            "min_samples_leaf": 5,
            "max_features": "sqrt",
            "random_state": MODEL_SEED,
        },
        "historical_postprocess": {
            "bridge_max_internal_negative_bins": BRIDGE_MAX_INTERNAL_NEGATIVE_BINS,
            "min_positive_bins": MIN_HISTORICAL_POSITIVE_BINS,
        },
        "causal_threshold_grid": DEFAULT_THRESHOLD_GRID,
        "causal_threshold_fallback": DEFAULT_CAUSAL_THRESHOLDS,
        "warmup_bins": REST_BINS,
    },
}


def default_config_path() -> Path:
    """E/configs/A08/detector.v1.json（若不存在则返回规范路径）。"""

    return Path(__file__).resolve().parents[2] / "configs" / "A08" / "detector.v1.json"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """读版本化配置；缺失文件时回退到内置同值默认（不写盘）。"""

    if path is None:
        p = default_config_path()
        if not p.exists():
            return copy.deepcopy(BUILTIN_CONFIG)
        path = p
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DetectorConfigError("invalid_config", f"cannot read {p}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("parameters"), dict):
        raise DetectorConfigError("invalid_config", f"{p} lacks parameters mapping")
    return data


def config_summary() -> dict[str, Any]:
    """无文件依赖的稳定配置摘要（供模型卡片/清单）。"""

    cfg = load_config()
    blob = json.dumps(cfg, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    import hashlib

    return {
        "config_version": cfg.get("module_version", MODULE_VERSION),
        "config_sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
        "parameters": cfg["parameters"],
    }


@dataclass(frozen=True)
class FoldSpec:
    """把 A03 fold dict（或最小替身）规整成 A08 使用的只读规约。"""

    fold_id: str
    fold_index: int
    train_rows: tuple[int, ...]
    test_rows: tuple[int, ...]

    @classmethod
    def from_mapping(cls, fold: Mapping[str, Any]) -> "FoldSpec":
        try:
            rows_train = tuple(int(x) for x in fold["train_rows"])
            rows_test = tuple(int(x) for x in fold["test_rows"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DetectorConfigError("invalid_fold", "fold needs integer train_rows/test_rows") from exc
        if not rows_train or not rows_test:
            raise DetectorConfigError("invalid_fold", "train_rows and test_rows must be non-empty")
        if set(rows_train) & set(rows_test):
            raise DetectorConfigError("invalid_fold", "train_rows and test_rows overlap")
        fold_id = str(fold.get("fold_id") or fold.get("fold_index", "fold"))
        fold_index = int(fold.get("fold_index", 0))
        return cls(fold_id, fold_index, rows_train, rows_test)


__all__ = [
    "BASELINE_OFFSETS", "BUILTIN_CONFIG", "CAUSAL_OFFSETS", "CAUSAL_STREAMING",
    "CONTRACT_VERSION", "DEFAULT_CAUSAL_THRESHOLDS", "DEFAULT_THRESHOLD_GRID",
    "DetectorConfigError", "FEATURE_VERSION_BASELINE", "FEATURE_VERSION_CAUSAL",
    "FoldSpec", "FS_HZ", "MODE_COMPONENTS", "MODES", "MODEL_SEED", "MODEL_VERSION",
    "MODULE_VERSION", "N_BINS", "N_SESSIONS", "OFFLINE_BASELINE", "PERIOD_MS",
    "PROFILES", "REQUIRED_MODES", "REST_BINS", "REST_FLEX_RAW_POINTS",
    "SAMPLES_PER_BIN", "SAMPLES_PER_SESSION", "SAMPLING_SEED", "BIN_MS",
    "config_summary", "default_config_path", "load_config",
]
