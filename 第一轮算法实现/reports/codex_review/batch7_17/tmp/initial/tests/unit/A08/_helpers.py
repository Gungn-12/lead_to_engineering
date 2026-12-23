"""A08 单元测试用合成输入/模型替身（只在本测试目录，不伪装真实性能）。"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from smartmuscle.detection import (
    CAUSAL_STREAMING,
    MODE_COMPONENTS,
    PERIOD_MS,
    SAMPLES_PER_BIN,
    DetectorModel,
    RestReference,
    feature_columns,
)


class SequenceEstimator:
    """按调用顺序返回预设活动概率的 sklearn 形状替身。"""

    classes_ = np.array([0, 1])

    def __init__(self, probabilities: Sequence[float]):
        self.probabilities = [float(x) for x in probabilities]
        self.calls = 0

    def predict_proba(self, X):
        a = np.asarray(X)
        n = a.shape[0]
        out = []
        for _ in range(n):
            if self.calls >= len(self.probabilities):
                raise AssertionError(f"SequenceEstimator ran out at call {self.calls}")
            p = self.probabilities[self.calls]
            self.calls += 1
            out.append([1.0 - p, p])
        return np.asarray(out, dtype=np.float64)


class FirstFeatureEstimator:
    """稳定可重复的 logistic(第一列) 替身；只用于联通性测试，不是检测模型。"""

    classes_ = np.array([0, 1])

    def predict_proba(self, X):
        z = np.asarray(X, dtype=np.float64)[:, 0]
        p = 1.0 / (1.0 + np.exp(-z))
        return np.column_stack([1.0 - p, p])


def fake_rest() -> RestReference:
    return RestReference(1.0, (0.0, 0.0, 0.0), 1000.0)


def make_detector_model(
    mode: str = "emg",
    probabilities: Sequence[float] | None = None,
    *,
    estimator: Any | None = None,
    enter: float = 0.8,
    exit: float = 0.3,
    confirm_frames: int = 2,
    warmup_bins: int = 0,
) -> DetectorModel:
    cols = feature_columns(CAUSAL_STREAMING, mode)
    if estimator is None:
        estimator = SequenceEstimator(probabilities if probabilities is not None else [])
    return DetectorModel(
        mode=mode,
        profile=CAUSAL_STREAMING,
        estimator=estimator,
        feature_version="a08.causal_trailing5.v1.0.0",
        feature_names=tuple(c.name for c in cols),
        feature_units=tuple(c.unit for c in cols),
        model_id=f"test-{mode}",
        model_version="1.0.0",
        fold_id="fold-test",
        seed=20261130,
        thresholds={"enter": float(enter), "exit": float(exit),
                    "confirm_frames": int(confirm_frames), "source": "test_fixture"},
        training={"warmup_bins": int(warmup_bins)},
    )


def make_bin_chunk(
    k: int,
    mode: str = "emg_imu_flex",
    *,
    session_id: str = "sess-test",
    arrival_ms: float | None = None,
    coverage_right_ms: float | None = None,
    continuity_id: str = "c1",
    sample_index_start: int | None = None,
    message_id: str | None = None,
    values_by_channel: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一个 100 ms 箱的完整样本块（每通道计数/时刻符合标称网格）。"""

    chans: dict[str, Any] = {}
    cov = float((k + 1) * 100.0 if coverage_right_ms is None else coverage_right_ms)
    arr = float((k + 1) * 100.0 if arrival_ms is None else arrival_ms)
    for ch in MODE_COMPONENTS[mode]:
        n = int(SAMPLES_PER_BIN[ch])
        t = k * 100.0 + np.arange(n, dtype=np.float64) * PERIOD_MS[ch]
        if values_by_channel is not None and ch in values_by_channel:
            v = np.asarray(values_by_channel[ch])
        elif ch == "imu":
            v = np.zeros((n, 9), dtype=np.float64)
        elif ch == "flex":
            v = np.full(n, 1000.0, dtype=np.float64)
        else:
            v = np.ones(n, dtype=np.float64)
        chans[ch] = {
            "t_ms": t,
            "values": v,
            "coverage_right_ms": cov,
            "available_at_ms": arr,
            "sample_index_start": (k * n if sample_index_start is None else sample_index_start),
            "continuity_id": continuity_id,
            "grid_known": False,
        }
    chunk: dict[str, Any] = {
        "session_id": session_id,
        "channels": chans,
        "arrival_ms": arr,
    }
    if message_id is not None:
        chunk["message_id"] = message_id
    return chunk


def make_packet_chunk(
    i: int,
    *,
    n_packets: int = 5,
    session_id: str = "sess-test",
    coverage_right_ms: float | None = None,
    arrival_ms: float | None = None,
    message_id: str | None = None,
) -> dict[str, Any]:
    """A08-02：第 i 个 80 ms 全通道完整包（40/8/4 样本）。"""

    start = i * 80.0
    cov = float((i + 1) * 80.0 if coverage_right_ms is None else coverage_right_ms)
    arr = float((i + 1) * 80.0 if arrival_ms is None else arrival_ms)
    chans: dict[str, Any] = {}
    for ch in ("emg", "imu", "flex"):
        n = {"emg": 40, "imu": 8, "flex": 4}[ch]
        t = start + np.arange(n, dtype=np.float64) * PERIOD_MS[ch]
        if ch == "imu":
            v = np.zeros((n, 9), dtype=np.float64)
        elif ch == "flex":
            v = np.full(n, 1000.0, dtype=np.float64)
        else:
            v = np.ones(n, dtype=np.float64)
        chans[ch] = {
            "t_ms": t,
            "values": v,
            "coverage_right_ms": cov,
            "available_at_ms": arr,
            "sample_index_start": i * n,
            "continuity_id": "c1",
            "grid_known": False,
        }
    out: dict[str, Any] = {"session_id": session_id, "channels": chans, "arrival_ms": arr}
    if message_id is not None:
        out["message_id"] = message_id
    return out


__all__ = [
    "FirstFeatureEstimator", "SequenceEstimator", "fake_rest", "make_bin_chunk",
    "make_detector_model", "make_packet_chunk",
]
