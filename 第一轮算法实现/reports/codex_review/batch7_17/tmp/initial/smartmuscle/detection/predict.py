"""A08 离线入口 ``predict_offline``：历史前瞻复现 与 因果回放。

两者返回同一种 :class:`OfflinePrediction` 容器，但 ``profile`` /
``streaming_eligible`` / 可用时间字段严格区分：

* ``offline_baseline``：用未来 ±4 箱窗口的随机森林硬标签 + ``detect`` 后处理；
  只许离线对照，``available_at_ms`` 为 None，不可进入 T1 状态机；
* ``causal_streaming``：只用 -8..0 箱尾部特征、前 50 箱预热、双阈滞回候选；
  按每 100 ms 箱的覆盖右界给出乐观 ``available_at_ms``（CSV 无真实到达
  日志时是 coverage_right 下限，不是实测延迟）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
import math

import numpy as np

from .config import (
    BIN_MS,
    CAUSAL_STREAMING,
    MODE_COMPONENTS,
    OFFLINE_BASELINE,
    PERIOD_MS,
    PROFILES,
    REST_BINS,
    SAMPLES_PER_BIN,
    DetectorConfigError,
)
from .features import (
    build_window_features,
    emg_base_from_bins,
    flex_base_from_bins,
    imu_base_from_bins,
    rest_reference_from_available,
)
from .model import DetectorModel, DetectorModelError
from .segmentation import (
    historical_postprocess,
    hysteresis_segments,
    mask_to_intervals,
)
from .state import Candidate
from .config import load_config


class OfflineInputError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


@dataclass
class OfflinePrediction:
    profile: str
    mode: str
    model_id: str | None
    n_bins: int
    probabilities: np.ndarray
    active_mask: np.ndarray
    candidates: tuple[Candidate, ...]
    available_at_ms: np.ndarray | None
    warmup_bins: int
    coverage: dict[str, Any]
    streaming_eligible: bool
    complete: bool

    def summary(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "mode": self.mode,
            "model_id": self.model_id,
            "n_bins": int(self.n_bins),
            "n_candidates": len(self.candidates),
            "n_active_bins": int(np.sum(self.active_mask)),
            "warmup_bins": int(self.warmup_bins),
            "streaming_eligible": bool(self.streaming_eligible),
            "complete": bool(self.complete),
            "coverage": dict(self.coverage),
            "candidate_complete_count": sum(1 for c in self.candidates if c.complete),
            "candidate_incomplete_count": sum(1 for c in self.candidates if not c.complete),
        }


def _stream_mapping(streams: Any) -> tuple[Mapping[str, Any], str | None]:
    sid = getattr(streams, "session_id", None)
    if hasattr(streams, "streams") and not isinstance(streams, Mapping):
        return streams.streams, sid
    if isinstance(streams, Mapping) and "streams" in streams and isinstance(streams["streams"], Mapping):
        return streams["streams"], streams.get("session_id", sid)
    if isinstance(streams, Mapping):
        return streams, sid
    raise OfflineInputError("invalid_streams", "streams must be InferenceView/LoadedSession or mapping")


def _extract_values(streams: Any, channel: str) -> np.ndarray:
    obj = streams[channel]
    if isinstance(obj, Mapping):
        if "values" in obj:
            obj = obj["values"]
        elif "samples" in obj:
            obj = obj["samples"]
    if hasattr(obj, "values"):
        obj = obj.values
    return np.asarray(obj, dtype=np.float64)


def _base_for_components(
    streams: Mapping[str, Any], components: Sequence[str], *, flex_polarity: int = 1
) -> tuple[dict[str, np.ndarray], int]:
    """只从路径必需模态算基础特征；不要求当前路径不用的模态存在。"""

    if flex_polarity not in (-1, 1):
        raise OfflineInputError(
            "invalid_flex_polarity",
            "flex_polarity must be +1 or -1 from A04 Calibration.flex_polarity; unknown -> no-FLEX path",
        )
    raws: dict[str, np.ndarray] = {}
    n: int | None = None
    for ch in components:
        if ch not in streams:
            raise OfflineInputError("missing_modality", f"streams lack required modality {ch!r}")
        a = _extract_values(streams, ch)
        if ch == "emg":
            if a.ndim == 1:
                if len(a) % SAMPLES_PER_BIN["emg"]:
                    raise OfflineInputError("incomplete_grid", "EMG length not divisible by 50")
                a = a.reshape(-1, SAMPLES_PER_BIN["emg"])
            elif a.ndim != 2 or a.shape[1] != SAMPLES_PER_BIN["emg"]:
                raise OfflineInputError("invalid_shape", f"EMG shape {a.shape}")
        elif ch == "flex":
            if a.ndim == 1:
                if len(a) % SAMPLES_PER_BIN["flex"]:
                    raise OfflineInputError("incomplete_grid", "FLEX length not divisible by 5")
                a = a.reshape(-1, SAMPLES_PER_BIN["flex"])
            elif a.ndim != 2 or a.shape[1] != SAMPLES_PER_BIN["flex"]:
                raise OfflineInputError("invalid_shape", f"FLEX shape {a.shape}")
        elif ch == "imu":
            if a.ndim == 1:
                if len(a) % SAMPLES_PER_BIN["imu"]:
                    raise OfflineInputError("incomplete_grid", "IMU length not divisible by 10")
                if a.shape[0] == 0:
                    raise OfflineInputError("invalid_shape", "empty IMU")
                raise OfflineInputError("invalid_shape", "flat IMU lacks axis count")
            if a.ndim == 2:
                if a.shape[1] not in (6, 9) or len(a) % SAMPLES_PER_BIN["imu"]:
                    raise OfflineInputError("invalid_shape", f"IMU shape {a.shape}")
                a = a.reshape(-1, SAMPLES_PER_BIN["imu"], a.shape[1])
            elif a.ndim != 3 or a.shape[1] != SAMPLES_PER_BIN["imu"] or a.shape[2] not in (6, 9):
                raise OfflineInputError("invalid_shape", f"IMU shape {a.shape}")
            a = a[:, :, :6]
        else:
            raise OfflineInputError("unknown_modality", ch)
        if ch == "flex" and flex_polarity == -1:
            a = a * -1.0
        if not np.isfinite(a).all():
            raise OfflineInputError("non_finite", f"{ch} contains NaN/Inf")
        if n is None:
            n = a.shape[0]
        elif a.shape[0] != n:
            raise OfflineInputError("bin_count_mismatch", f"{ch} bins {a.shape[0]} != {n}")
        raws[ch] = a
    assert n is not None
    if n < REST_BINS:
        raise OfflineInputError("rest_window_incomplete", f"need >= {REST_BINS} bins, got {n}")
    rest = rest_reference_from_available(
        emg_bins=(raws["emg"].reshape(-1) if "emg" in raws else None),
        imu_bins=(raws["imu"] if "imu" in raws else None),
        flex_bins=(raws["flex"].reshape(-1) if "flex" in raws else None),
    )
    base: dict[str, np.ndarray] = {}
    if "emg" in raws:
        base["emg"] = emg_base_from_bins(raws["emg"], rest)
    if "imu" in raws:
        base["imu"] = imu_base_from_bins(raws["imu"], rest)
    if "flex" in raws:
        base["flex"] = flex_base_from_bins(raws["flex"], rest)
    return base, int(n)


def _default_available(n_bins: int) -> np.ndarray:
    # CSV path has no real arrival log: optimistic floor = coverage right (bin end).
    return (np.arange(n_bins, dtype=np.float64) + 1.0) * BIN_MS


def causal_candidates_from_probabilities(
    probabilities: Sequence[float] | np.ndarray,
    thresholds: Mapping[str, Any],
    *,
    mode: str,
    warmup_bins: int = REST_BINS,
    availability_ms: Sequence[float] | np.ndarray | None = None,
    session_id: str | None = None,
    model_id: str | None = None,
    candidate_prefix: str = "a08-causal",
) -> tuple[np.ndarray, tuple[Candidate, ...]]:
    """从一维每箱概率用**同一**滞回状态机生成 causal 候选。

    ``availability_ms[k]`` 是第 k 箱闭合证据真正可见的 session ms（缺省用
    覆盖右界 (k+1)*100 的乐观下限）。返回 ``(active_mask, candidates)``；
    ``active_mask`` 含被冲刷的尾段，但后续 ``probabilities[:warmup_bins]``
    的 warmup 箱不在候选内。
    """

    p = np.asarray(probabilities, dtype=np.float64)
    if p.ndim != 1:
        raise OfflineInputError("invalid_probabilities", "probabilities must be 1-D")
    n = len(p)
    if warmup_bins < 0 or warmup_bins > n:
        raise OfflineInputError("invalid_warmup", f"warmup_bins {warmup_bins} out of [0,{n}]")
    if not np.isfinite(p).all():
        raise OfflineInputError("non_finite_probability", "probabilities contain NaN/Inf")
    p_eval = p.copy()
    p_eval[:warmup_bins] = 0.0
    try:
        enter = float(thresholds["enter"]); exit_ = float(thresholds["exit"]); confirm = int(thresholds["confirm_frames"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OfflineInputError("missing_thresholds", "causal thresholds missing") from exc
    segs = hysteresis_segments(p_eval, enter=enter, exit=exit_, confirm_frames=confirm)
    if availability_ms is None:
        avail = _default_available(n)
    else:
        avail = np.asarray(availability_ms, dtype=np.float64).reshape(-1)
        if avail.shape[0] != n:
            raise OfflineInputError("invalid_availability", f"availability length {avail.shape[0]} != {n}")
        if not np.isfinite(avail).all():
            raise OfflineInputError("invalid_availability", "availability contains NaN/Inf")
    active = np.zeros(n, dtype=bool)
    cands: list[Candidate] = []
    for i, seg in enumerate(segs):
        active[seg.start_index:seg.end_index] = True
        if seg.complete and seg.exit_confirm_index is not None:
            a_at = float(avail[seg.exit_confirm_index])
        else:
            a_at = float(avail[n - 1]) if n > 0 else None
        cands.append(
            Candidate(
                candidate_id=f"{candidate_prefix}-{mode}-{i:04d}",
                path_id=f"a08:{CAUSAL_STREAMING}:{mode}",
                mode=mode,
                profile=CAUSAL_STREAMING,
                source_path=f"a08:{CAUSAL_STREAMING}:{mode}",
                start_ms=float(seg.start_index * BIN_MS),
                end_ms=float(seg.end_index * BIN_MS),
                score=float(seg.max_probability),
                status=("closed" if seg.complete else "flushed"),
                complete=bool(seg.complete),
                reason=("hysteresis_exit_confirmed" if seg.complete else "stream_flushed_before_exit_confirmation"),
                event_time_ms=float(seg.start_index * BIN_MS),
                available_at_ms=a_at,
                onset_available_at_ms=float(avail[seg.enter_confirm_index]),
                n_bins=int(seg.end_index - seg.start_index),
                segment_id=0,
                session_id=session_id,
                source_ids=(f"a08:{CAUSAL_STREAMING}:{mode}",),
                model_id=model_id,
            )
        )
    return active, tuple(cands)


def predict_offline(
    streams: Any,
    detector: DetectorModel,
    *,
    availability_ms: Sequence[float] | np.ndarray | None = None,
    warmup_bins: int | None = None,
    flex_polarity: int = 1,
) -> OfflinePrediction:
    """按模型 profile 对一场完整 3600 箱三路流做离线预测/回放。

    ``streams``：A02 ``InferenceView`` / ``LoadedSession`` 或带所需模态数组的
    mapping（只读数值，无 subject/exercise/路径）。历史 profile 只看
    ``detector.mode`` 选中的模态；因果 profile 只构造该路径的后向特征。
    """

    if not isinstance(detector, DetectorModel):
        raise OfflineInputError("invalid_detector", "detector must be a DetectorModel")
    if detector.profile not in PROFILES:
        raise OfflineInputError("unknown_profile", detector.profile)
    if detector.mode not in MODE_COMPONENTS:
        raise OfflineInputError("unknown_mode", detector.mode)
    mapping, session_id = _stream_mapping(streams)
    components = MODE_COMPONENTS[detector.mode]
    base, n = _base_for_components(mapping, components, flex_polarity=flex_polarity)
    F = build_window_features(base, detector.mode, detector.profile)
    if F.shape[1] != len(detector.feature_names):
        raise OfflineInputError(
            "feature_dimension_mismatch",
            f"{detector.mode}/{detector.profile}: built {F.shape[1]} cols, model expects {len(detector.feature_names)}",
        )
    p = np.asarray(detector.positive_probability(F), dtype=np.float64)
    if not np.isfinite(p).all():
        raise OfflineInputError("non_finite_probability", "model returned NaN/Inf")

    if detector.profile == OFFLINE_BASELINE:
        hard = np.asarray(detector.predict_hard(F), dtype=bool)
        cfg = load_config()["parameters"].get("historical_postprocess", {})
        active = historical_postprocess(
            hard,
            bridge_max_internal_negative_bins=int(cfg.get("bridge_max_internal_negative_bins", 1)),
            min_positive_bins=int(cfg.get("min_positive_bins", 5)),
        )
        cands: list[Candidate] = []
        for i, (a, b) in enumerate(mask_to_intervals(active)):
            cands.append(
                Candidate(
                    candidate_id=f"a08-offline-{detector.mode}-{i:04d}",
                    path_id=f"a08:{OFFLINE_BASELINE}:{detector.mode}",
                    mode=detector.mode,
                    profile=OFFLINE_BASELINE,
                    source_path=f"a08:{OFFLINE_BASELINE}:{detector.mode}",
                    start_ms=float(a),
                    end_ms=float(b),
                    score=float(np.max(p[a // 100 : b // 100])) if b > a else 0.0,
                    status="closed",
                    complete=True,
                    reason="historical_offline_baseline_future_window",
                    event_time_ms=float(a),
                    available_at_ms=None,
                    onset_available_at_ms=None,
                    n_bins=int((b - a) / BIN_MS),
                    segment_id=0,
                    session_id=session_id,
                    source_ids=("a08:offline_baseline:future_window",),
                    model_id=detector.model_id,
                )
            )
        return OfflinePrediction(
            profile=OFFLINE_BASELINE,
            mode=detector.mode,
            model_id=detector.model_id,
            n_bins=n,
            probabilities=p,
            active_mask=active,
            candidates=tuple(cands),
            available_at_ms=None,
            warmup_bins=0,
            coverage={"n_bins": n, "probability_bins": n, "fraction": 1.0,
                      "future_window_bins": 4, "streaming_eligible": False},
            streaming_eligible=False,
            complete=True,
        )

    # causal_streaming: 尾部特征 + 前 50 箱 warmup + 双阈滞回；不搞旧 detect。
    wu = int(warmup_bins if warmup_bins is not None else (detector.training.get("warmup_bins") or REST_BINS))
    if wu < 0 or wu > n:
        raise OfflineInputError("invalid_warmup", f"warmup_bins {wu} out of [0,{n}]")
    if availability_ms is None:
        avail = _default_available(n)
    else:
        avail = np.asarray(availability_ms, dtype=np.float64).reshape(-1)
        if avail.shape[0] != n:
            raise OfflineInputError("invalid_availability", f"availability length {avail.shape[0]} != {n}")
        if not np.isfinite(avail).all():
            raise OfflineInputError("invalid_availability", "availability contains NaN/Inf")
    active, cands_tuple = causal_candidates_from_probabilities(
        p,
        detector.thresholds or {},
        mode=detector.mode,
        warmup_bins=wu,
        availability_ms=avail,
        session_id=session_id,
        model_id=detector.model_id,
    )
    cands = list(cands_tuple)
    p_visible = p.copy()
    p_visible[:wu] = np.nan
    return OfflinePrediction(
        profile=CAUSAL_STREAMING,
        mode=detector.mode,
        model_id=detector.model_id,
        n_bins=n,
        probabilities=p_visible,
        active_mask=active,
        candidates=tuple(cands),
        available_at_ms=avail,
        warmup_bins=wu,
        coverage={
            "n_bins": n,
            "warmup_bins": wu,
            "probability_bins": max(0, n - wu),
            "fraction": float(max(0, n - wu) / n) if n else None,
            "availability_basis": "caller" if availability_ms is not None else "coverage_right_assumed",
        },
        streaming_eligible=True,
        complete=all(c.complete for c in cands),
    )


__all__ = [
    "OfflineInputError", "OfflinePrediction",
    "causal_candidates_from_probabilities", "predict_offline",
]
