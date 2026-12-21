"""A08 特征：静息参考、历史前瞻窗口与因果后向窗口。

数值口径严格对齐 ``D/评估/复算.py`` 的 ``prepare``：

* EMG：500 Hz→每 100 ms 箱 50 点；``RMS=sqrt(mean(x^2))``；两列分别是
  ``log1p(RMS)`` 与 ``log((1+RMS)/(1+median(RMS[0:50])))``。
* IMU：100 Hz→每箱 10×9。**先逐点**对第 3:6 列（gx,gy,gz）取欧氏模长，
  对 10 点取均值再乘 180/π，只有这个标量作 log1p；随后按 gx,gy,gz
  箱均值（rad/s），最后 ax,ay,az 箱均值减前 50 个箱均值的逐轴中位数。
* FLEX：50 Hz→每箱 5 个原始点。静息量是**前 250 个原始点一起**的中位数；
  第一列 ``(bin_mean-rest)/100000``，第二列一阶差分（首差 0）。

历史窗口按各模态先 -4,-2,0,+2,+4 箱拼完整组（边缘端值复制），再按
EMG→IMU→FLEX 顺序拼接；直到所有选中模态拼完才转 float32。因果窗口只用
已闭合的过去/当前箱（-8,-6,-4,-2,0），独立特征版本与独立模型。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
import math

import numpy as np

from .config import (
    BASELINE_OFFSETS,
    CAUSAL_OFFSETS,
    CAUSAL_STREAMING,
    FEATURE_VERSION_BASELINE,
    FEATURE_VERSION_CAUSAL,
    FS_HZ,
    MODE_COMPONENTS,
    MODES,
    N_BINS,
    OFFLINE_BASELINE,
    PERIOD_MS,
    PROFILES,
    REST_BINS,
    REST_FLEX_RAW_POINTS,
    SAMPLES_PER_BIN,
    DetectorConfigError,
)

# ---------------------------------------------------------------------------
# 基础（未拼偏移）特征列。顺序 = 复算.py 的 basic/column_stack 顺序。
# ---------------------------------------------------------------------------

BASE_FEATURES: dict[str, tuple[tuple[str, str], ...]] = {
    "emg": (
        ("emg_log1p_rms_uv", "log1p(uV)"),
        ("emg_log_ratio_to_rest", "1"),
    ),
    "imu": (
        ("imu_log1p_gyro_norm_deg_s", "log1p(deg/s)"),
        ("imu_gx_mean_rad_s", "rad/s"),
        ("imu_gy_mean_rad_s", "rad/s"),
        ("imu_gz_mean_rad_s", "rad/s"),
        ("imu_ax_rest_centered_m_s2", "m/s^2"),
        ("imu_ay_rest_centered_m_s2", "m/s^2"),
        ("imu_az_rest_centered_m_s2", "m/s^2"),
    ),
    "flex": (
        ("flex_delta_scaled_adc", "ADC/100000"),
        ("flex_delta_diff_scaled_adc", "ADC/100000"),
    ),
}

BASE_DIMS: dict[str, int] = {k: len(v) for k, v in BASE_FEATURES.items()}


@dataclass(frozen=True)
class RestReference:
    """一场/一连续段的静息参考；单位分别是 µV、m/s²、ADC。"""

    emg_rms_median_uv: float | None
    imu_accel_median_m_s2: tuple[float, float, float] | None
    flex_median_adc: float | None
    emg_bins: int = REST_BINS
    imu_bins: int = REST_BINS
    flex_raw_points: int = REST_FLEX_RAW_POINTS

    def to_dict(self) -> dict[str, Any]:
        return {
            "emg_rms_median_uv": None if self.emg_rms_median_uv is None else float(self.emg_rms_median_uv),
            "imu_accel_median_m_s2": (
                None if self.imu_accel_median_m_s2 is None
                else [float(x) for x in self.imu_accel_median_m_s2]
            ),
            "flex_median_adc": None if self.flex_median_adc is None else float(self.flex_median_adc),
            "emg_bins": int(self.emg_bins),
            "imu_bins": int(self.imu_bins),
            "flex_raw_points": int(self.flex_raw_points),
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "RestReference":
        try:
            raw_acc = data.get("imu_accel_median_m_s2")
            if raw_acc is None:
                acc = None
            else:
                acc = tuple(float(x) for x in raw_acc)
                if len(acc) != 3:
                    raise ValueError("imu_accel_median_m_s2 must have 3 entries or null")
            def opt_float(v):
                return None if v is None else float(v)
            return cls(
                opt_float(data.get("emg_rms_median_uv")),
                (acc[0], acc[1], acc[2]) if acc is not None else None,
                opt_float(data.get("flex_median_adc")),
                int(data.get("emg_bins", REST_BINS)),
                int(data.get("imu_bins", REST_BINS)),
                int(data.get("flex_raw_points", REST_FLEX_RAW_POINTS)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DetectorConfigError("invalid_rest_reference", str(exc)) from exc


@dataclass(frozen=True)
class FeatureColumn:
    name: str
    unit: str
    modality: str
    base_name: str
    offset_bins: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "unit": self.unit,
            "modality": self.modality,
            "base_name": self.base_name,
            "offset_bins": self.offset_bins,
        }


def offsets_for(profile: str) -> tuple[int, ...]:
    if profile == OFFLINE_BASELINE:
        return BASELINE_OFFSETS
    if profile == CAUSAL_STREAMING:
        return CAUSAL_OFFSETS
    raise DetectorConfigError("unknown_profile", f"unknown profile {profile!r}")


def feature_columns(profile: str, mode: str) -> tuple[FeatureColumn, ...]:
    """按真实数值顺序返回列名/单位/偏移；不按名称重排。"""

    if mode not in MODE_COMPONENTS:
        raise DetectorConfigError("unknown_mode", f"unknown mode {mode!r}")
    offs = offsets_for(profile)
    cols: list[FeatureColumn] = []
    for modality in MODE_COMPONENTS[mode]:
        for off in offs:
            for base_name, unit in BASE_FEATURES[modality]:
                cols.append(
                    FeatureColumn(
                        name=f"{base_name}[offset={off:+d}bin]",
                        unit=unit,
                        modality=modality,
                        base_name=base_name,
                        offset_bins=off,
                    )
                )
    return tuple(cols)


def feature_names_units(profile: str, mode: str) -> tuple[list[str], list[str]]:
    cols = feature_columns(profile, mode)
    return [c.name for c in cols], [c.unit for c in cols]


def feature_version(profile: str) -> str:
    if profile == OFFLINE_BASELINE:
        return FEATURE_VERSION_BASELINE
    if profile == CAUSAL_STREAMING:
        return FEATURE_VERSION_CAUSAL
    raise DetectorConfigError("unknown_profile", f"unknown profile {profile!r}")


def expected_dimension(profile: str, mode: str) -> int:
    return sum(BASE_DIMS[m] * len(offsets_for(profile)) for m in MODE_COMPONENTS[mode])


# ---------------------------------------------------------------------------
# 静息参考与基础特征
# ---------------------------------------------------------------------------


def _as_bins_2d(arr: Any, per_bin: int, name: str) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float64)
    if a.ndim == 1:
        if len(a) % per_bin:
            raise DetectorConfigError(
                "invalid_sample_count", f"{name}: length {len(a)} not divisible by {per_bin}"
            )
        a = a.reshape(-1, per_bin)
    if a.ndim != 2 or a.shape[1] != per_bin:
        raise DetectorConfigError(
            "invalid_bin_shape", f"{name}: expected (n,{per_bin}) or divisible 1-D, got {a.shape}"
        )
    if not np.isfinite(a).all():
        raise DetectorConfigError("non_finite", f"{name}: contains NaN/Inf")
    return a


def _as_imu_bins(arr: Any) -> np.ndarray:
    """返回 (n,10,axes)；只接受 6 或 9 轴（9 轴取前 6 列做 accel+gyro）。"""

    a = np.asarray(arr, dtype=np.float64)
    if a.ndim == 2:
        if a.shape[1] not in (6, 9) or len(a) % 10:
            raise DetectorConfigError("invalid_imu_shape", f"IMU shape {a.shape} is not (n*10,6|9)")
        a = a.reshape(-1, 10, a.shape[1])
    if a.ndim != 3 or a.shape[1] != 10 or a.shape[2] not in (6, 9):
        raise DetectorConfigError("invalid_imu_shape", f"IMU must be (n,10,6|9), got {a.shape}")
    if not np.isfinite(a).all():
        raise DetectorConfigError("non_finite", "IMU contains NaN/Inf")
    return a[:, :, :6]


def emg_bin_rms(emg_bins: np.ndarray) -> np.ndarray:
    """输入 (n,50) µV → (n,) RMS µV（不动原始点，不滤波）。"""

    return np.sqrt(np.mean(np.asarray(emg_bins, dtype=np.float64) ** 2, axis=1))


def emg_base_from_bins(emg_bins: np.ndarray, rest: RestReference) -> np.ndarray:
    e = _as_bins_2d(emg_bins, SAMPLES_PER_BIN["emg"], "emg")
    if rest.emg_rms_median_uv is None:
        raise DetectorConfigError("missing_rest", "EMG rest median is missing")
    rms = emg_bin_rms(e)
    return np.column_stack(
        (
            np.log1p(rms),
            np.log((1.0 + rms) / (1.0 + float(rest.emg_rms_median_uv))),
        )
    )


def imu_base_from_bins(imu_bins: np.ndarray, rest: RestReference) -> np.ndarray:
    b = _as_imu_bins(imu_bins)
    pre = imu_bin_pre_rest(b)
    if rest.imu_accel_median_m_s2 is None:
        raise DetectorConfigError("missing_rest", "IMU accel rest median is missing")
    out = pre.copy()
    out[:, 4:7] -= np.asarray(rest.imu_accel_median_m_s2, dtype=np.float64)
    return out


def flex_base_from_bins(flex_bins: np.ndarray, rest: RestReference) -> np.ndarray:
    f = _as_bins_2d(flex_bins, SAMPLES_PER_BIN["flex"], "flex")
    if rest.flex_median_adc is None:
        raise DetectorConfigError("missing_rest", "FLEX rest median is missing")
    scaled = (flex_bin_mean(f) - float(rest.flex_median_adc)) / 100000.0
    return np.column_stack((scaled, np.concatenate(([0.0], np.diff(scaled)))))


def imu_bin_pre_rest(imu_bins: np.ndarray) -> np.ndarray:
    """输入 (n,10,6|9) → (n,7)：[log1p(gyro_norm_deg_s), gx,gy,gz,ax,ay,az]。

    三点尤其重要：对**每个点**先求三轴角速度模长，再对 10 点取均值，
    最后乘 180/pi。反向等幅角速度因此在模长里保持非负，不会被矢量均值抵消。
    """

    b = _as_imu_bins(imu_bins)
    acc = b[:, :, 0:3]
    gyro = b[:, :, 3:6]
    per_point_norm = np.linalg.norm(gyro, axis=2)  # 逐点模长，绝不先做轴均值
    gyro_deg = per_point_norm.mean(axis=1) * (180.0 / math.pi)
    means = b.mean(axis=1)
    return np.column_stack(
        (np.log1p(gyro_deg), means[:, 3], means[:, 4], means[:, 5],
         means[:, 0], means[:, 1], means[:, 2])
    )


def flex_bin_mean(flex_bins: np.ndarray) -> np.ndarray:
    return np.asarray(flex_bins, dtype=np.float64).mean(axis=1)


def rest_reference_from_parts(
    emg_rms: np.ndarray,
    imu_bins: np.ndarray,
    flex_bins: np.ndarray,
) -> RestReference:
    """由已按时间顺序的箱计算前 50 箱/前250原始点的静息参考。"""

    rms = np.asarray(emg_rms, dtype=np.float64)
    if len(rms) < REST_BINS:
        raise DetectorConfigError("rest_window_incomplete", f"EMG bins {len(rms)} < {REST_BINS}")
    imu_b = _as_imu_bins(imu_bins)
    if len(imu_b) < REST_BINS:
        raise DetectorConfigError("rest_window_incomplete", f"IMU bins {len(imu_b)} < {REST_BINS}")
    flex_b = np.asarray(flex_bins, dtype=np.float64)
    if flex_b.ndim != 2 or flex_b.shape[1] != SAMPLES_PER_BIN["flex"]:
        raise DetectorConfigError("invalid_bin_shape", f"FLEX bins shape {flex_b.shape}")
    if flex_b.shape[0] < REST_BINS:
        raise DetectorConfigError("rest_window_incomplete", f"FLEX bins {flex_b.shape[0]} < {REST_BINS}")
    acc_med = np.median(imu_b[:REST_BINS].mean(axis=1)[:, :3], axis=0)
    # 前 50 箱 × 5 点 = 前 250 个原始点一起求中位数（不是箱均值的逐箱中位数）。
    flex_med = float(np.median(flex_b[:REST_BINS].reshape(-1)))
    return RestReference(
        emg_rms_median_uv=float(np.median(rms[:REST_BINS])),
        imu_accel_median_m_s2=(float(acc_med[0]), float(acc_med[1]), float(acc_med[2])),
        flex_median_adc=flex_med,
        emg_bins=REST_BINS,
        imu_bins=REST_BINS,
        flex_raw_points=int(REST_BINS * SAMPLES_PER_BIN["flex"]),
    )


def rest_reference_from_available(
    *,
    emg_bins: np.ndarray | None = None,
    imu_bins: np.ndarray | None = None,
    flex_bins: np.ndarray | None = None,
) -> RestReference:
    """只对实际提供的模态计算静息参考；缺失模态为 None（绝不填 0 假数据）。

    ``DetectorState`` 的 IMU-only/FLEX-only 路径靠它只读本路径必需通道的
    前 50 箱/前 250 原始点，不要求别的模态也存在。
    """

    emg_med = None
    acc_med = None
    flex_med = None
    if emg_bins is not None:
        e = _as_bins_2d(emg_bins, SAMPLES_PER_BIN["emg"], "emg")
        if len(e) < REST_BINS:
            raise DetectorConfigError("rest_window_incomplete", f"EMG bins {len(e)} < {REST_BINS}")
        emg_med = float(np.median(emg_bin_rms(e)[:REST_BINS]))
    if imu_bins is not None:
        b = _as_imu_bins(imu_bins)
        if len(b) < REST_BINS:
            raise DetectorConfigError("rest_window_incomplete", f"IMU bins {len(b)} < {REST_BINS}")
        acc_med_arr = np.median(b[:REST_BINS].mean(axis=1)[:, :3], axis=0)
        acc_med = (float(acc_med_arr[0]), float(acc_med_arr[1]), float(acc_med_arr[2]))
    if flex_bins is not None:
        f = _as_bins_2d(flex_bins, SAMPLES_PER_BIN["flex"], "flex")
        if len(f) < REST_BINS:
            raise DetectorConfigError("rest_window_incomplete", f"FLEX bins {len(f)} < {REST_BINS}")
        flex_med = float(np.median(f[:REST_BINS].reshape(-1)))
    return RestReference(emg_med, acc_med, flex_med)


def base_features_from_bins(
    emg_bins: np.ndarray,
    imu_bins: np.ndarray,
    flex_bins: np.ndarray,
    rest: RestReference,
) -> dict[str, np.ndarray]:
    """把每箱原始点转换成三组基础特征（float64，保留精度直到偏移拼接后）。"""

    e = _as_bins_2d(emg_bins, SAMPLES_PER_BIN["emg"], "emg")
    imu = _as_imu_bins(imu_bins)
    f = _as_bins_2d(flex_bins, SAMPLES_PER_BIN["flex"], "flex")
    n = len(e)
    if len(imu) != n or len(f) != n:
        raise DetectorConfigError(
            "bin_count_mismatch", f"bin counts differ: emg={n} imu={len(imu)} flex={len(f)}"
        )
    emg = emg_base_from_bins(e, rest)
    imu7 = imu_base_from_bins(imu, rest)
    flex2 = flex_base_from_bins(f, rest)
    if not (np.isfinite(emg).all() and np.isfinite(imu7).all() and np.isfinite(flex2).all()):
        raise DetectorConfigError("non_finite", "derived features contain NaN/Inf")
    return {"emg": emg, "imu": imu7, "flex": flex2}


def build_base_features(
    emg: Any,
    imu: Any,
    flex: Any,
    *,
    rest: RestReference | None = None,
    n_bins: int | None = None,
) -> tuple[dict[str, np.ndarray], RestReference]:
    """从原生数组计算每箱 11 列基础特征与静息参考（全为 float64）。

    ``emg``/``imu``/``flex`` 是 A02 ``NativeStream.values`` 的原样数组；
    IMU 6 轴或 9 轴都可（只用 accel 0:3 + gyro 3:6）。要求等长 3600 箱
    （或显式 n_bins 的合成样例）；不足 50 箱无法算静息参考。
    """

    e = _as_bins_2d(emg, SAMPLES_PER_BIN["emg"], "emg")
    imu_b = _as_imu_bins(imu)
    f = _as_bins_2d(flex, SAMPLES_PER_BIN["flex"], "flex")
    n = len(e)
    if len(imu_b) != n or len(f) != n:
        raise DetectorConfigError(
            "bin_count_mismatch", f"bin counts differ: emg={n} imu={len(imu_b)} flex={len(f)}"
        )
    if n_bins is not None and n != n_bins:
        raise DetectorConfigError("bin_count_mismatch", f"expected {n_bins} bins, got {n}")
    if rest is None:
        if n < REST_BINS:
            raise DetectorConfigError("rest_window_incomplete", f"need >= {REST_BINS} bins, got {n}")
        rest = rest_reference_from_parts(emg_bin_rms(e), imu_b, f)
    return base_features_from_bins(e, imu_b, f, rest), rest


def build_window_features(
    base_by_modality: Mapping[str, np.ndarray], mode: str, profile: str
) -> np.ndarray:
    """把基础特征按偏移拼成模型输入（最后统一转 float32）。

    历史：每个模态先按 -4,-2,0,+2,+4 顺序取 5 个偏移块（边缘复制端值），
    再按 EMG→IMU→FLEX 顺序拼接。因果：偏移改为 -8,-6,-4,-2,0（只回看已
    闭合箱；边缘同样用最早箱填充）。返回 ``(n_bins, feature_dim)`` float32。
    """

    if mode not in MODE_COMPONENTS:
        raise DetectorConfigError("unknown_mode", f"unknown mode {mode!r}")
    offs = offsets_for(profile)
    blocks: list[np.ndarray] = []
    n: int | None = None
    lo = min(offs)
    hi = max(offs)
    for modality in MODE_COMPONENTS[mode]:
        arr = np.asarray(base_by_modality.get(modality), dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != BASE_DIMS[modality]:
            raise DetectorConfigError(
                "invalid_base_shape",
                f"{modality}: expected (n,{BASE_DIMS[modality]}), got {arr.shape}",
            )
        if n is None:
            n = arr.shape[0]
        elif arr.shape[0] != n:
            raise DetectorConfigError("bin_count_mismatch", f"{modality} has {arr.shape[0]} bins != {n}")
        if n == 0:
            raise DetectorConfigError("empty_features", "no bins to build features")
        padded = np.pad(arr, (( -lo, hi), (0, 0)), mode="edge")
        for off in offs:
            blocks.append(padded[-lo + off : -lo + off + n, :])
    out = np.concatenate(blocks, axis=1)
    assert n is not None
    if out.shape != (n, expected_dimension(profile, mode)):
        raise AssertionError((out.shape, n, profile, mode))
    return np.ascontiguousarray(out, dtype=np.float32)


def causal_row_from_history(
    history: Mapping[str, Sequence[np.ndarray]],
    mode: str,
) -> np.ndarray:
    """从每模态按时间升序的（最近 9 箱）基础特征历史构造一行因果 55 维样例。

    这是 ``DetectorState`` 与测试共用的单行口径：offsets -8,-6,-4,-2,0 相对
    当前箱；历史不足时用最早的行复制（与 ``build_window_features`` 的边缘
    端值复制一致）。返回值是 float64 构成后转 float32 的一维行。
    """

    offs = CAUSAL_OFFSETS
    pieces: list[np.ndarray] = []
    for modality in MODE_COMPONENTS[mode]:
        seq = list(history.get(modality, ()))
        if not seq:
            raise DetectorConfigError("empty_history", f"no historical base row for {modality}")
        arr = np.asarray(seq[-9:], dtype=np.float64)
        # Current bin is the last row. Negative offsets index back from it.
        for off in offs:
            idx = len(arr) - 1 + off  # off<=0; e.g. -8 -> second-to-last? see below
            # arr has only up to last 9 bins and offsets are step -2 from current:
            # offset -8 means 8 bins before current -> index len-1-8 = len-9.
            idx = len(arr) - 1 + off
            idx = max(0, idx)
            pieces.append(arr[idx])
    return np.concatenate(pieces, axis=0).astype(np.float32)


def validate_feature_columns(profile: str, mode: str, names: Sequence[str], units: Sequence[str]) -> bool:
    """检查下游模型声明的列序/单位与 A08 规范逐列完全一致。"""

    exp = feature_columns(profile, mode)
    return list(names) == [c.name for c in exp] and list(units) == [c.unit for c in exp]


def feature_spec(profile: str, mode: str) -> dict[str, Any]:
    cols = feature_columns(profile, mode)
    return {
        "profile": profile,
        "mode": mode,
        "feature_version": feature_version(profile),
        "offsets_bins": list(offsets_for(profile)),
        "components": list(MODE_COMPONENTS[mode]),
        "dimension": len(cols),
        "columns": [c.to_dict() for c in cols],
        "ts_convert": "float32_after_all_modalities_and_offsets_concatenated",
    }


__all__ = [
    "BASE_DIMS", "BASE_FEATURES", "FeatureColumn", "RestReference",
    "base_features_from_bins", "build_base_features", "build_window_features",
    "causal_row_from_history", "emg_base_from_bins", "emg_bin_rms",
    "expected_dimension", "flex_base_from_bins", "imu_base_from_bins",
    "feature_columns", "feature_names_units", "feature_spec", "feature_version",
    "flex_bin_mean", "imu_bin_pre_rest", "offsets_for", "rest_reference_from_parts",
    "rest_reference_from_available",
    "validate_feature_columns",
]
