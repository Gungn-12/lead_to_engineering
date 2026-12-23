"""Paths and constants shared by the SmartMuscle-Net experiment scripts."""

from __future__ import annotations

import os
from pathlib import Path


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        if (parent / "05_训练数据与评估").is_dir():
            return parent
    env = os.environ.get("SMARTMUSCLE_REPO")
    if env and (Path(env) / "05_训练数据与评估").is_dir():
        return Path(env)
    raise FileNotFoundError("Cannot locate the SmartMuscle repository root")


REPO_ROOT = _find_repo_root()
PKG_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = REPO_ROOT / "05_训练数据与评估" / "五动作成品数据与评估"
RAW_ROOT = DATA_ROOT / "右大臂五动作训练记录"
REP_CSV = RAW_ROOT / "五动作_分析结果" / "逐次动作指标.csv"
GROUP_CSV = RAW_ROOT / "五动作_分析结果" / "逐组指标与前后变化.csv"
EVENT_CSV = DATA_ROOT / "评估" / "事件匹配明细.csv"
CACHE_DIR = PKG_ROOT / "cache"
RESULTS_DIR = PKG_ROOT / "results"
ARTIFACTS_DIR = PKG_ROOT / "artifacts"

SUBJECTS = [f"SIM{i:02d}" for i in range(1, 21)]
EXERCISES = ["curl", "fly", "bench", "shoulder_press", "lateral_raise"]
EXERCISE_ZH = {
    "curl": "坐姿屈肘",
    "fly": "平板哑铃飞鸟",
    "bench": "平板哑铃卧推",
    "shoulder_press": "坐姿哑铃推肩",
    "lateral_raise": "站姿哑铃侧平举",
}

BIN_MS = 100
# 360 s per session at a 100 ms hop gives 3,600 windows per session.
# The earlier 72,000 figure in the repository counts 20 curl sessions only.
N_STEPS = 3600
N_FOLDS = 5
SEED = 20261223

CLASS_NAMES = ["rest", "concentric", "eccentric"]

# Feature groups. All features for a 100 ms bin only use samples in that bin.
EMG_FEATURES = ["emg_log_rms", "emg_log_mav", "emg_zcr"]
IMU_FEATURES = [
    "gyro_x_mean",
    "gyro_y_mean",
    "gyro_z_mean",
    "gyro_vector_norm",
    "gyro_sample_rms_norm",
    "accel_x_mean",
    "accel_y_mean",
    "accel_z_mean",
]
FLEX_FEATURES = ["flex_mean", "flex_delta_per_1e4"]
MODALITY_FEATURES = {
    "emg": EMG_FEATURES,
    "imu": IMU_FEATURES,
    "flex": FLEX_FEATURES,
}
ALL_FEATURES = EMG_FEATURES + IMU_FEATURES + FLEX_FEATURES
MODALITY_SLICES = {
    "emg": slice(0, len(EMG_FEATURES)),
    "imu": slice(len(EMG_FEATURES), len(EMG_FEATURES) + len(IMU_FEATURES)),
    "flex": slice(
        len(EMG_FEATURES) + len(IMU_FEATURES),
        len(EMG_FEATURES) + len(IMU_FEATURES) + len(FLEX_FEATURES),
    ),
}
MODALITIES = ["emg", "imu", "flex"]


def ensure_dirs() -> None:
    for path in (CACHE_DIR, RESULTS_DIR, ARTIFACTS_DIR):
        path.mkdir(parents=True, exist_ok=True)
