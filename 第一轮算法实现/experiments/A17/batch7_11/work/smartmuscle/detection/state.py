"""A08 因果流式状态机：100 ms 分箱、路径水位、概率、滞回候选与 pending。

重要时间语义（与 A01/A02 统一）：

* 一个 100 ms 箱 ``[s,e)`` 只在**当前路径**全部必需通道
  ``watermark_ms >= e`` 且每通道本箱所需样本完整时闭合；
* ``watermark_ms`` 是必需通道 ``coverage_right_ms`` 的**最小值**，不是末样本
  时间、不是接收时刻；
* 输出箱另记 ``available_at_ms``（本箱样本/覆盖证据真正到达可见的时刻），
  绝不用回填时间伪装过去；
* 重包不推进；乱序按 sample_index 留待补齐；确认缺口/重启/换路清空并另开
  连续段，重建水位与静息预热，不跨缺口拼箱；
* 普通 ``flush`` 不补样。尾部仍在活动的候选按真实最后闭合箱结束、标
  ``complete=False``；正常滞回退出的才 ``complete=True``。箱闭合不等于
  A09 的拆分确认，A08 从不写最终计数。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence
import hashlib
import json
import math

import numpy as np

from .config import (
    BIN_MS,
    CAUSAL_STREAMING,
    FS_HZ,
    MODE_COMPONENTS,
    MODES,
    PERIOD_MS,
    REST_BINS,
    SAMPLES_PER_BIN,
    DetectorConfigError,
    load_config,
)
from .features import (
    RestReference,
    base_features_from_bins,
    build_base_features,
    causal_row_from_history,
    emg_base_from_bins,
    feature_version,
    flex_base_from_bins,
    imu_base_from_bins,
    rest_reference_from_available,
)
from .model import DetectorModel, DetectorModelError


class DetectorStateError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


@dataclass(frozen=True)
class BoxOutput:
    """一个已闭合 100 ms 箱的 T1 输出（不可改写的过去消息）。"""

    box_index: int
    start_ms: float
    end_ms: float
    probability: float | None
    state: str
    status: str
    reason: str | None
    available_at_ms: float | None
    watermark_ms: float | None
    segment_id: int
    path_id: str
    mode: str
    profile: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_index": int(self.box_index),
            "start_ms": float(self.start_ms),
            "end_ms": float(self.end_ms),
            "probability": None if self.probability is None else float(self.probability),
            "state": self.state,
            "status": self.status,
            "reason": self.reason,
            "available_at_ms": None if self.available_at_ms is None else float(self.available_at_ms),
            "watermark_ms": None if self.watermark_ms is None else float(self.watermark_ms),
            "segment_id": int(self.segment_id),
            "path_id": self.path_id,
            "mode": self.mode,
            "profile": self.profile,
        }


@dataclass(frozen=True)
class Candidate:
    """A08 活动候选区间：只交候选，不算最终次数/拆分确认。"""

    candidate_id: str
    path_id: str
    mode: str
    profile: str
    source_path: str
    start_ms: float
    end_ms: float
    score: float
    status: str                 # closed | pending | interrupted | flushed
    complete: bool
    reason: str
    event_time_ms: float
    available_at_ms: float | None
    onset_available_at_ms: float | None
    n_bins: int
    segment_id: int
    session_id: str | None = None
    source_ids: tuple[str, ...] = ()
    model_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "path_id": self.path_id,
            "mode": self.mode,
            "profile": self.profile,
            "source_path": self.source_path,
            "start_ms": float(self.start_ms),
            "end_ms": float(self.end_ms),
            "score": float(self.score),
            "status": self.status,
            "complete": bool(self.complete),
            "reason": self.reason,
            "event_time_ms": float(self.event_time_ms),
            "available_at_ms": None if self.available_at_ms is None else float(self.available_at_ms),
            "onset_available_at_ms": None if self.onset_available_at_ms is None else float(self.onset_available_at_ms),
            "n_bins": int(self.n_bins),
            "segment_id": int(self.segment_id),
            "session_id": self.session_id,
            "source_ids": list(self.source_ids),
            "model_id": self.model_id,
        }


@dataclass
class PushOutcome:
    """一次 ``push_samples`` / ``flush`` 的返回（只含本次新增消息）。"""

    accepted: bool = False
    duplicate: bool = False
    reset: bool = False
    reset_reason: str | None = None
    boxes: tuple[BoxOutput, ...] = ()
    candidates: tuple[Candidate, ...] = ()
    pending: dict[str, Any] | None = None
    state: str = "prep"
    watermark_ms: float | None = None
    available_at_ms: float | None = None
    mode: str | None = None
    diagnostics: tuple[str, ...] = ()
    flushed: bool = False
    complete: bool | None = None
    coverage_complete: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "duplicate": self.duplicate,
            "reset": self.reset,
            "reset_reason": self.reset_reason,
            "boxes": [b.to_dict() for b in self.boxes],
            "candidates": [c.to_dict() for c in self.candidates],
            "pending": self.pending,
            "state": self.state,
            "watermark_ms": self.watermark_ms,
            "available_at_ms": self.available_at_ms,
            "mode": self.mode,
            "diagnostics": list(self.diagnostics),
            "flushed": self.flushed,
            "complete": self.complete,
            "coverage_complete": self.coverage_complete,
        }


def _hash_bytes(parts: Iterable[bytes]) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.hexdigest()


class DetectorState:
    """一个 (mode, causal model) 路径的流式状态（调用方拥有并负责重置/丢弃）。

    一个 state 只服务一个 session/路径/连续段。``push_samples`` 的输入支持：

    * 规范化 mapping：``session_id``、``message_id``、``arrival_ms``、
      ``clock_segment_id``、``channels:{emg/imu/flex:{t_ms,values,
      coverage_right_ms?,available_at_ms?,sample_index_start?,
      continuity_id?,grid_known?}}``；也允许某通道只有 ``coverage_right_ms``
      的覆盖结束证据（``t_ms`` 为空）；
    * 真实 A02 ``DecodedBlock``，或 ``{"block": DecodedBlock, "arrival_ms":...}``；
    * 真实 A02 ``PushResult``（其 ``accepted`` Coverage/样本直接进入本状态）。

    没有模型也可用于测试纯分箱；有模型仅允许 ``causal_streaming``（历史
    前瞻模型必须被拒）。
    """

    def __init__(
        self,
        *,
        mode: str = "emg_imu_flex",
        model: DetectorModel | None = None,
        session_id: str | None = None,
        profile: str = CAUSAL_STREAMING,
        warmup_bins: int = REST_BINS,
        rest_reference: RestReference | Mapping[str, Any] | None = None,
        path_id: str | None = None,
        source_ids: Sequence[str] = (),
        side: str = "right",
        retention_bins: int = 9,
        flex_polarity: int = 1,
    ) -> None:
        if model is not None:
            if model.profile != CAUSAL_STREAMING:
                raise DetectorStateError(
                    "offline_model_not_streamable",
                    f"{model.model_id}: offline_baseline uses future features; not a T1 model",
                )
            profile = model.profile
            mode = model.mode
        if profile != CAUSAL_STREAMING:
            raise DetectorStateError("unsupported_state_profile", "DetectorState is causal_streaming only")
        if mode not in MODE_COMPONENTS:
            raise DetectorStateError("unknown_mode", f"unknown mode {mode!r}")
        if flex_polarity not in (-1, 1):
            raise DetectorStateError(
                "invalid_flex_polarity",
                "flex_polarity must be +1 or -1 from A04 Calibration.flex_polarity; "
                "unknown polarity must use a no-FLEX path",
            )
        if warmup_bins < 0:
            raise DetectorStateError("invalid_warmup", "warmup_bins must be >= 0")
        if warmup_bins not in (0, REST_BINS):
            raise DetectorStateError("invalid_warmup", "warmup_bins supports 0 (with external rest) or 50")
        if warmup_bins == 0 and model is not None and rest_reference is None:
            raise DetectorStateError("missing_rest_reference", "warmup_bins=0 with model needs rest_reference")
        self.mode = mode
        self.profile = profile
        self.model = model
        self.session_id = session_id
        self.path_id = path_id or f"a08:{profile}:{mode}"
        self.side = side
        self.flex_polarity = int(flex_polarity)
        self.source_ids = tuple(source_ids)
        self.warmup_bins = int(warmup_bins)
        self.retention_bins = int(retention_bins)
        self._configured_warmup = int(warmup_bins)
        self._initial_rest = (
            rest_reference
            if isinstance(rest_reference, RestReference)
            else (RestReference.from_mapping(rest_reference) if rest_reference is not None else None)
        )
        self._deps = None
        self._ingest = None
        self._last_ingest_service = None
        self._init_runtime_state()
        self._initialize_rest()

    # ------------------------------------------------------------------
    # 初始化/重置
    # ------------------------------------------------------------------
    def _init_runtime_state(self) -> None:
        self.flushed: bool = False
        self._diagnostics: list[str] = []
        self._severity: list[str] = []
        self._message_seen: dict[str, str] = {}
        self._clock_segment_id: str | None = None
        self._continuity: dict[str, str | None] = {ch: None for ch in ("emg", "imu", "flex")}
        self._coverage: dict[str, float | None] = {ch: None for ch in ("emg", "imu", "flex")}
        self._coverage_avail: dict[str, float | None] = {ch: None for ch in ("emg", "imu", "flex")}
        self._next_sample_index: dict[str, int | None] = {ch: 0 for ch in ("emg", "imu", "flex")}
        self._last_t: dict[str, float | None] = {ch: None for ch in ("emg", "imu", "flex")}
        self._pending_indices: dict[str, dict[int, dict[str, Any]]] = {ch: {} for ch in ("emg", "imu", "flex")}
        self._bin_samples: dict[int, dict[str, list[Any]]] = {}
        self._next_box_index: int = 0
        self._needs_start_boundary: bool = False
        self._last_closed_box_index: int | None = None
        self._segment_id: int = 0
        self._last_available_at_ms: float | None = None
        self._candidate_seq: int = 0
        self._machine_state: str = "prep"
        self._high_count: int = 0
        self._high_start_box: int | None = None
        self._high_max_prob: float = 0.0
        self._low_count: int = 0
        self._active: dict[str, Any] | None = None
        self._current_boxes: list[BoxOutput] = []
        self._current_candidates: list[Candidate] = []
        self._base_history: dict[str, list[np.ndarray]] = {"emg": [], "imu": [], "flex": []}
        self._last_flex_scaled: float | None = None
        self._warm_emg: list[np.ndarray] = []
        self._warm_imu: list[np.ndarray] = []
        self._warm_flex: list[np.ndarray] = []
        self._rest_ready: bool = False
        self.rest_reference: RestReference | None = None

    def _initialize_rest(self) -> None:
        if self._initial_rest is not None:
            self.rest_reference = self._initial_rest
            self._rest_ready = True
        if self._initial_rest is None and self._configured_warmup == 0:
            self._rest_ready = False

    def _soft_reset_path(self, reason: str, new_start_ms: float | None = None,
                         reset_rest: bool = True) -> None:
        """清空当前连续段的证据/状态；不重置 session/message 去重历史。"""

        self._diagnostics.append(f"reset:{reason}")
        self._finish_active_interrupted(reason)
        self._segment_id += 1
        for ch in ("emg", "imu", "flex"):
            self._coverage[ch] = None
            self._coverage_avail[ch] = None
            self._last_t[ch] = None
            self._pending_indices[ch].clear()
            # After a continuity break the next A02 sample_index is global and may
            # not restart at 0.  Mark it unknown until the next ordered chunk sets it.
            self._next_sample_index[ch] = None
            self._continuity[ch] = None
        self._bin_samples.clear()
        if new_start_ms is not None and math.isfinite(new_start_ms):
            self._next_box_index = max(0, int(math.ceil((float(new_start_ms) - 1e-9) / BIN_MS)))
            self._needs_start_boundary = False
        else:
            self._next_box_index = 0
            self._needs_start_boundary = True
        self._last_closed_box_index = None
        self._last_available_at_ms = None
        self._base_history = {"emg": [], "imu": [], "flex": []}
        self._last_flex_scaled = None
        self._high_count = 0
        self._high_start_box = None
        self._high_max_prob = 0.0
        self._low_count = 0
        self._machine_state = "prep"
        if reset_rest:
            self._warm_emg.clear()
            self._warm_imu.clear()
            self._warm_flex.clear()
            self._rest_ready = False
            self.rest_reference = None
        # after reset, do not revive old coverage/boxes

    def _reset_session(self, new_session_id: str, reason: str = "session_switch") -> None:
        self._finish_active_interrupted(reason)
        old_segment = self._segment_id
        self.session_id = new_session_id
        self._init_runtime_state()
        self._segment_id = old_segment + 1
        self._initialize_rest()
        # reattach an ingest engine lazily for the new session
        self._ingest = None
        self._last_ingest_service = None

    # ------------------------------------------------------------------
    # 查询属性
    # ------------------------------------------------------------------
    @property
    def required_channels(self) -> tuple[str, ...]:
        return MODE_COMPONENTS[self.mode]

    @property
    def watermark_ms(self) -> float | None:
        vals = [self._coverage[ch] for ch in self.required_channels]
        if any(v is None for v in vals):
            return None
        return float(min(v for v in vals if v is not None))

    @property
    def available_at_ms(self) -> float | None:
        vals = [self._coverage_avail[ch] for ch in self.required_channels]
        if any(v is None for v in vals):
            return None
        return float(max(v for v in vals if v is not None))

    @property
    def has_partial_samples(self) -> bool:
        return any(len(v) > 0 for box in self._bin_samples.values() for v in box.values())

    @property
    def pending(self) -> dict[str, Any] | None:
        if self._active is not None:
            a = self._active
            end_idx = int(a["last_active_box_index"]) + 1
            return {
                "kind": "active_candidate",
                "state": self._machine_state,
                "start_ms": float(a["start_box_index"]) * BIN_MS,
                "current_end_ms": float(end_idx) * BIN_MS,
                "max_probability": float(a["max_probability"]),
                "confirmed": True,
            }
        if self._high_count > 0:
            return {
                "kind": "enter_confirmation",
                "state": self._machine_state,
                "candidate_start_ms": float(self._high_start_box or 0) * BIN_MS,
                "high_streak": int(self._high_count),
                "confirmed": False,
            }
        return None

    # ------------------------------------------------------------------
    # 分箱/覆盖的内部小工具
    # ------------------------------------------------------------------
    def _channel_expect(self, ch: str) -> int:
        return int(SAMPLES_PER_BIN[ch])

    def _apply_coverage(self, ch: str, coverage_right_ms: float | None,
                        available_at_ms: float | None) -> None:
        if coverage_right_ms is None:
            return
        cov = float(coverage_right_ms)
        if not math.isfinite(cov):
            raise DetectorStateError("non_finite_time", f"{ch}: non-finite coverage_right_ms")
        old = self._coverage[ch]
        if old is None or cov > old + 1e-9:
            self._coverage[ch] = cov
            avail = float(available_at_ms) if available_at_ms is not None else cov
            old_avail = self._coverage_avail[ch]
            self._coverage_avail[ch] = avail if old_avail is None else max(old_avail, avail)
        elif cov >= old - 1e-9 and available_at_ms is not None:
            # same coverage: no progression; availability cannot become earlier
            self._coverage_avail[ch] = max(
                self._coverage_avail[ch] if self._coverage_avail[ch] is not None else float("-inf"),
                float(available_at_ms),
            ) if self._coverage_avail[ch] is not None else float(available_at_ms)
        # lower coverage is a duplicate/old replay; do not rewind

    def _normalized_channel_entry(self, ch: str, raw: Any, chunk: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(raw, Mapping):
            if hasattr(raw, "values") and hasattr(raw, "t_session_ms"):
                # NativeStream convenience (only its values/times are read)
                raw = {
                    "t_ms": list(raw.t_session_ms),
                    "values": list(raw.values),
                    "grid_known": True,
                }
            else:
                raise DetectorStateError("invalid_channel_chunk", f"channel {ch} must be a mapping")
        arr_t = raw.get("t_ms", raw.get("times_ms"))
        t = np.asarray(list(arr_t) if arr_t is not None else [], dtype=np.float64)
        if t.ndim != 1:
            raise DetectorStateError("invalid_time_array", f"{ch}: t_ms must be 1-D")
        if len(t) and not np.isfinite(t).all():
            raise DetectorStateError("non_finite_time", f"{ch}: t_ms contains NaN/Inf")
        if len(t) > 1 and not np.all(np.diff(t) > 0):
            raise DetectorStateError("non_increasing_time", f"{ch}: t_ms must strictly increase")
        vals = raw.get("values", raw.get("samples"))
        if len(t) == 0:
            values_arr = np.empty((0,), dtype=np.float64)
        else:
            if vals is None:
                raise DetectorStateError("missing_values", f"{ch}: values missing for {len(t)} samples")
            a = np.asarray(vals)
            if ch == "imu":
                if a.ndim == 1:
                    if len(a) % len(t) != 0:
                        raise DetectorStateError("invalid_values", "IMU flat values not divisible by n")
                    axes = len(a) // len(t)
                    if axes not in (6, 9):
                        raise DetectorStateError("invalid_values", f"IMU axes {axes} not 6/9")
                    a = a.reshape(len(t), axes)
                elif a.ndim == 2 and len(a) == len(t) and a.shape[1] in (6, 9):
                    pass
                else:
                    raise DetectorStateError("invalid_values", f"IMU values shape {a.shape}")
                if not np.isfinite(a.astype(np.float64)).all():
                    raise DetectorStateError("non_finite_values", "IMU contains NaN/Inf")
                values_arr = a.astype(np.float64)
            else:
                a = a.reshape(-1)
                if len(a) != len(t):
                    raise DetectorStateError("invalid_values", f"{ch}: {len(a)} values != {len(t)} times")
                if not np.isfinite(a.astype(np.float64)).all():
                    raise DetectorStateError("non_finite_values", f"{ch} contains NaN/Inf")
                values_arr = a.astype(np.float64)
        avail = raw.get("available_at_ms", chunk.get("arrival_ms"))
        if avail is not None:
            avail = float(avail)
            if not math.isfinite(avail):
                raise DetectorStateError("non_finite_time", "available_at_ms non-finite")
        coverage = raw.get("coverage_right_ms")
        grid_known = bool(raw.get("grid_known", False))
        if coverage is None and len(t) and grid_known:
            coverage = float(t[-1]) + PERIOD_MS[ch]
        idx_start = raw.get("sample_index_start")
        if idx_start is None and len(t):
            idx_start = self._next_sample_index[ch]  # may be None after a reset
        if idx_start is not None:
            idx_start = int(idx_start)
        if ch == "flex" and self.flex_polarity == -1:
            # A04 calibration gives the physical loading direction. Training used
            # the dataset's canonical +1 orientation; flip raw FLEX on the copy so
            # a -1-polarity binding lands in the same feature orientation. Only
            # callers must do this after A04's flex_gate() allows the FLEX path.
            values_arr = values_arr * -1.0
        return {
            "t_ms": t,
            "values": values_arr,
            "coverage_right_ms": None if coverage is None else float(coverage),
            "available_at_ms": avail,
            "sample_index_start": idx_start,
            "continuity_id": raw.get("continuity_id"),
            "grid_known": grid_known,
            "warmup": raw.get("warmup"),
        }

    def _chunk_digest(self, chunk: Mapping[str, Any]) -> str:
        h = hashlib.sha256()
        h.update(str(chunk.get("session_id")).encode())
        h.update(str(chunk.get("clock_segment_id")).encode())
        for ch in ("emg", "imu", "flex"):
            raw = chunk.get("channels", {}).get(ch)
            if raw is None:
                continue
            if isinstance(raw, Mapping):
                t = raw.get("t_ms", raw.get("times_ms"))
                v = raw.get("values", raw.get("samples"))
                if t is not None:
                    h.update(np.asarray(t, dtype=np.float64).tobytes())
                if v is not None:
                    h.update(np.asarray(v, dtype=np.float64).tobytes())
                h.update(str(raw.get("coverage_right_ms")).encode())
            else:
                h.update(repr(raw).encode())
        return h.hexdigest()

    # ------------------------------------------------------------------
    # 核心推进：覆盖/样本接纳、补齐、闭合箱
    # ------------------------------------------------------------------
    def _accept_channel_entry(self, ch: str, entry: dict[str, Any]) -> None:
        """按 sample_index 排序接受一个通道块（可能先进入 pending）。"""

        t = entry["t_ms"]
        vals = entry["values"]
        n = len(t)
        # coverage-only or zero-sample coverage-end evidence
        if n == 0:
            self._apply_coverage(ch, entry.get("coverage_right_ms"), entry.get("available_at_ms"))
            return
        start = entry.get("sample_index_start")
        exp = self._next_sample_index[ch]
        if start is None:
            start = exp
        if start is None:
            start = 0
        start = int(start)
        if exp is not None and start < exp:
            trim = exp - start
            if trim >= n:
                return  # fully old duplicate
            t = t[trim:]
            vals = vals[trim:]
            start = exp
            n = len(t)
            entry = dict(entry)
            entry["t_ms"], entry["values"] = t, vals
            entry["sample_index_start"] = start
        if exp is not None and start > exp:
            self._pending_indices[ch][start] = entry
            self._diagnostics.append(f"out_of_order_buffered:{ch}:{start}>{exp}")
            return
        # start == exp: accept sample-by-sample into bins
        last_t = self._last_t[ch]
        if last_t is not None and float(t[0]) <= last_t + 1e-12:
            # time went backwards while seq says next: conservative continuity break
            self._soft_reset_path("time_regression", float(t[0]))
            start = int(entry.get("sample_index_start", start))
        for i in range(n):
            ti = float(t[i])
            bi = int(math.floor(ti / BIN_MS + 1e-9))
            if bi < self._next_box_index:
                # old-bin sample after reset/advance cannot be used
                continue
            box = self._bin_samples.setdefault(bi, {})
            box.setdefault(ch, []).append(vals[i] if ch != "imu" else np.asarray(vals[i], dtype=np.float64))
        self._last_t[ch] = float(t[-1])
        self._next_sample_index[ch] = start + n
        self._apply_coverage(ch, entry.get("coverage_right_ms"), entry.get("available_at_ms"))
        # drain pending chunks that become in-order
        while True:
            nxt = self._next_sample_index[ch]
            if nxt is None:
                break
            pending = self._pending_indices[ch].pop(nxt, None)
            if pending is None:
                break
            self._diagnostics.append(f"out_of_order_filled:{ch}:{nxt}")
            self._accept_channel_entry(ch, pending)

    def _box_ready(self, k: int) -> bool:
        end = (k + 1) * BIN_MS
        for ch in self.required_channels:
            cov = self._coverage[ch]
            if cov is None or cov + 1e-9 < end:
                return False
            n = len(self._bin_samples.get(k, {}).get(ch, ()))
            if n != self._channel_expect(ch):
                return False
        return True

    def _raw_box(self, k: int) -> dict[str, Any]:
        b = self._bin_samples.get(k, {})
        out: dict[str, Any] = {}
        for ch in ("emg", "imu", "flex"):
            if ch in self.required_channels and ch in b:
                out[ch] = np.asarray(b[ch], dtype=np.float64)
        return out

    def _close_ready_boxes(self) -> None:
        while True:
            k = self._next_box_index
            if self._box_ready(k):
                raw = self._raw_box(k)
                self._bin_samples.pop(k, None)
                self._next_box_index += 1
                self._last_closed_box_index = k
                self._process_closed_box(k, raw)
                continue
            # A confirmed gap/skip (all required channels coverage already >= end
            # but this bin lacks a complete sample set) is an unavailable residual
            # box: emit it as such and advance; never fabricate/mix it as normal.
            end = (k + 1) * BIN_MS
            all_cov_past = all(
                self._coverage[ch] is not None and self._coverage[ch] + 1e-9 >= end
                for ch in self.required_channels
            )
            has_any = bool(self._bin_samples.get(k))
            if all_cov_past:
                # Coverage is already past this bin but this bin lacks a complete
                # required sample set -> confirmed residual gap; mark unavailable
                # and never let it block all later boxes.
                missing = any(
                    len(self._bin_samples.get(k, {}).get(ch, ())) != self._channel_expect(ch)
                    for ch in self.required_channels
                )
                if missing:
                    self._bin_samples.pop(k, None)
                    self._next_box_index += 1
                    self._last_closed_box_index = k
                    self._emit_box(k, None, "unavailable", "unavailable", "residual_or_gap_box")
                    continue
            break

    def _box_watermark(self) -> float | None:
        return self.watermark_ms

    def _box_available(self) -> float | None:
        vals = [self._coverage_avail[ch] for ch in self.required_channels]
        if any(v is None for v in vals):
            return None
        return float(max(v for v in vals if v is not None))

    def _emit_box(self, k: int, probability: float | None, state: str, status: str,
                  reason: str | None) -> None:
        avail = self._box_available()
        if avail is not None:
            self._last_available_at_ms = max(self._last_available_at_ms or avail, avail)
        self._current_boxes.append(
            BoxOutput(
                box_index=int(k),
                start_ms=float(k * BIN_MS),
                end_ms=float((k + 1) * BIN_MS),
                probability=None if probability is None else float(probability),
                state=state,
                status=status,
                reason=reason,
                available_at_ms=avail,
                watermark_ms=self._box_watermark(),
                segment_id=self._segment_id,
                path_id=self.path_id,
                mode=self.mode,
                profile=self.profile,
            )
        )

    def _process_closed_box(self, k: int, raw: Mapping[str, np.ndarray]) -> None:
        # pure binning tests may use model=None: still emit a closed box.
        if self.model is None and not self._rest_ready:
            self._emit_box(k, None, "prep", "closed", "no_model_probability")
            return

        if not self._rest_ready:
            if "emg" in self.required_channels:
                self._warm_emg.append(np.asarray(raw["emg"], dtype=np.float64).reshape(-1))
            if "imu" in self.required_channels:
                self._warm_imu.append(np.asarray(raw["imu"], dtype=np.float64))
            if "flex" in self.required_channels:
                self._warm_flex.append(np.asarray(raw["flex"], dtype=np.float64).reshape(-1))
            n_warm = max(len(self._warm_emg), len(self._warm_imu), len(self._warm_flex))
            if n_warm < self.warmup_bins:
                self._emit_box(k, None, "warmup", "warmup", "rest_reference_learning")
                return
            # warmup_bins==50: compute rest & base for the full warmup segment
            emg_flat = np.concatenate(self._warm_emg, axis=0) if self._warm_emg else None
            imu_flat = np.concatenate(self._warm_imu, axis=0) if self._warm_imu else None
            flex_flat = np.concatenate(self._warm_flex, axis=0) if self._warm_flex else None
            rest = rest_reference_from_available(
                emg_bins=emg_flat if emg_flat is not None else None,
                imu_bins=imu_flat if imu_flat is not None else None,
                flex_bins=flex_flat if flex_flat is not None else None,
            )
            base: dict[str, np.ndarray] = {}
            if emg_flat is not None:
                base["emg"] = emg_base_from_bins(emg_flat, rest)
            if imu_flat is not None:
                base["imu"] = imu_base_from_bins(imu_flat, rest)
            if flex_flat is not None:
                base["flex"] = flex_base_from_bins(flex_flat, rest)
            self.rest_reference = rest
            self._rest_ready = True
            self._base_history = {
                m: ([np.asarray(x, dtype=np.float64) for x in base[m][-self.retention_bins:]]
                    if m in base else [])
                for m in ("emg", "imu", "flex")
            }
            self._last_flex_scaled = float(base["flex"][-1, 0]) if "flex" in base else None
            self._warm_emg.clear()
            self._warm_imu.clear()
            self._warm_flex.clear()
            self._emit_box(k, None, "warmup", "warmup", "rest_reference_ready")
            return

        # rest ready: compute one-bin base features incrementally
        if self.model is None:
            self._emit_box(k, None, "prep", "closed", "no_model_probability")
            return
        assert self.rest_reference is not None
        base_one: dict[str, np.ndarray] = {}
        if "emg" in self.required_channels:
            base_one["emg"] = emg_base_from_bins(raw["emg"].reshape(1, -1), self.rest_reference)
        if "imu" in self.required_channels:
            base_one["imu"] = imu_base_from_bins(raw["imu"], self.rest_reference)
        if "flex" in self.required_channels:
            f = raw["flex"].reshape(1, -1)
            fb = flex_base_from_bins(f, self.rest_reference)
            cur_scaled = float(fb[0, 0])
            prev_scaled = self._last_flex_scaled
            fb[0, 1] = 0.0 if prev_scaled is None else (cur_scaled - prev_scaled)
            self._last_flex_scaled = cur_scaled
            base_one["flex"] = fb
        for m in ("emg", "imu", "flex"):
            if m not in base_one:
                continue
            h = self._base_history[m]
            h.append(np.asarray(base_one[m][0], dtype=np.float64))
            if len(h) > max(self.retention_bins, 9):
                del h[: len(h) - max(self.retention_bins, 9)]
        x = causal_row_from_history(self._base_history, self.mode)
        try:
            p = float(self.model.positive_probability(x.reshape(1, -1))[0])
        except DetectorModelError:
            raise
        if not math.isfinite(p) or not (0.0 <= p <= 1.0):
            raise DetectorStateError("invalid_probability", f"model returned {p!r}")
        st, reason = self._update_machine(k, p)
        avail = self._box_available()
        self._emit_box(k, p, st, "closed", reason)

    # ------------------------------------------------------------------
    # 因果双阈状态机
    # ------------------------------------------------------------------
    def _thresholds(self) -> tuple[float, float, int]:
        if self.model is None:
            return (0.6, 0.3, 2)
        t = self.model.thresholds or {}
        try:
            enter = float(t["enter"])
            exit_ = float(t["exit"])
            confirm = int(t["confirm_frames"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DetectorStateError("missing_thresholds", "causal model lacks enter/exit/confirm_frames") from exc
        return enter, exit_, confirm

    def _update_machine(self, k: int, p: float) -> tuple[str, str | None]:
        enter, exit_, confirm = self._thresholds()
        if self.model is None:
            return "prep", "no_model_probability"
        if self._active is not None:
            a = self._active
            if p < exit_:
                self._low_count += 1
            else:
                self._low_count = 0
                a["last_active_box_index"] = k
                a["max_probability"] = max(float(a["max_probability"]), p)
            if self._low_count >= confirm:
                end_idx = k - self._low_count + 1
                self._finish_active(
                    end_index=end_idx,
                    max_probability=float(a["max_probability"]),
                    complete=True,
                    status="closed",
                    reason="hysteresis_exit_confirmed",
                    available_at_ms=self._box_available(),
                    exit_confirm_index=k,
                )
                self._low_count = 0
                self._machine_state = "rest"
                return "rest", "exit_confirmed"
            return "active", None
        # inactive -> high streak
        if p >= enter:
            if self._high_count == 0:
                self._high_start_box = k
                self._high_max_prob = p
            else:
                self._high_max_prob = max(self._high_max_prob, p)
            self._high_count += 1
            if self._high_count >= confirm:
                start_idx = int(self._high_start_box if self._high_start_box is not None else k - confirm + 1)
                self._active = {
                    "start_box_index": start_idx,
                    "last_active_box_index": k,
                    "enter_confirm_index": k,
                    "enter_confirm_available_at_ms": self._box_available(),
                    "max_probability": float(self._high_max_prob),
                }
                self._high_count = 0
                self._high_start_box = None
                self._high_max_prob = 0.0
                self._low_count = 0
                self._machine_state = "active"
                return "active", "enter_confirmed"
        else:
            self._high_count = 0
            self._high_start_box = None
            self._high_max_prob = 0.0
        return self._machine_state, None

    def _next_candidate_id(self) -> str:
        self._candidate_seq += 1
        sess = self.session_id or "nosession"
        safe = "".join(c if (c.isalnum() or c in "._:-") else "_" for c in str(sess))
        return f"a08:{self.mode}:{safe}:c{self._candidate_seq}"

    def _finish_active(self, *, end_index: int, max_probability: float, complete: bool,
                       status: str, reason: str, available_at_ms: float | None,
                       exit_confirm_index: int | None = None) -> None:
        if self._active is None:
            return
        a = self._active
        start_idx = int(a["start_box_index"])
        end_idx = int(end_index)
        if end_idx <= start_idx:
            end_idx = start_idx + 1
        cand = Candidate(
            candidate_id=self._next_candidate_id(),
            path_id=self.path_id,
            mode=self.mode,
            profile=self.profile,
            source_path=self.path_id,
            start_ms=float(start_idx * BIN_MS),
            end_ms=float(end_idx * BIN_MS),
            score=float(max(0.0, min(1.0, max_probability))),
            status=status,
            complete=complete,
            reason=reason,
            event_time_ms=float(start_idx * BIN_MS),
            available_at_ms=available_at_ms,
            onset_available_at_ms=a.get("enter_confirm_available_at_ms"),
            n_bins=int(end_idx - start_idx),
            segment_id=self._segment_id,
            session_id=self.session_id,
            source_ids=self.source_ids,
            model_id=self.model.model_id if self.model is not None else None,
        )
        self._current_candidates.append(cand)
        self._active = None

    def _finish_active_interrupted(self, reason: str) -> None:
        if self._active is None:
            return
        a = self._active
        last_idx = int(a["last_active_box_index"])
        self._finish_active(
            end_index=last_idx + 1,
            max_probability=float(a["max_probability"]),
            complete=False,
            status="interrupted",
            reason=reason,
            available_at_ms=self._last_available_at_ms,
        )
        self._machine_state = "prep"
        self._low_count = 0
        self._high_count = 0
        self._high_start_box = None
        self._high_max_prob = 0.0

    # ------------------------------------------------------------------
    # 公共推进入口
    # ------------------------------------------------------------------
    def _own_ingest(self):
        from smartmuscle.acquisition import ClockFit, IngestConfig, IngestState

        if self._ingest is None:
            self._ingest = IngestState(
                session_id=self.session_id or "a08-state-session",
                clock=ClockFit.identity(),
                config=IngestConfig(warmup_ms=0, box_ms=BIN_MS),
            )
        return self._ingest

    def _push_decoded_block(self, block: Any, arrival_ms: float | None) -> None:
        from smartmuscle.acquisition import push_block

        st = self._own_ingest()
        res = push_block(st, block, arrival_ms=arrival_ms, session_id=self.session_id)
        self._consume_ingest_result(res, arrival_ms=arrival_ms)

    def _consume_ingest_result(self, res: Any, *, arrival_ms: float | None = None) -> None:
        # A02 的 accepted chunks 已按通道/连续性整理；按块级 session/clock/continuity
        # 变化重置 A08 的路径证据（不把旧段拼接）。
        if not getattr(res, "accepted", ()):
            if getattr(res, "gaps", ()) or getattr(res, "resets", ()):
                self._diagnostics.append("a02_reset_without_accepted")
            return
        # Group by (continuity, clock) enough to construct one normalized chunk per push.
        by_ch: dict[str, list[dict[str, Any]]] = {"emg": [], "imu": [], "flex": []}
        for c in res.accepted:
            values = c.values
            if c.axes == 1:
                v = np.asarray(values, dtype=np.float64)
            else:
                v = np.asarray(values, dtype=np.float64).reshape(c.sample_count, c.axes)
            by_ch[c.channel].append({
                "t_ms": np.asarray(c.t_session_ms, dtype=np.float64),
                "values": v,
                "coverage_right_ms": float(c.coverage_right_ms),
                "available_at_ms": float(c.available_at_ms),
                "sample_index_start": int(c.sample_index_start),
                "continuity_id": c.continuity_id,
                "grid_known": True,
            })
        # continuity change / clock change handling happens in _process_mapping_chunk
        chan_payload: dict[str, Any] = {}
        for ch in ("emg", "imu", "flex"):
            entries = by_ch[ch]
            if not entries:
                continue
            if len(entries) == 1:
                chan_payload[ch] = entries[0]
            else:
                chan_payload[ch] = {
                    "t_ms": np.concatenate([e["t_ms"] for e in entries]),
                    "values": (
                        np.concatenate([e["values"] for e in entries], axis=0)
                        if ch == "imu" else np.concatenate([e["values"] for e in entries], axis=0)
                    ),
                    "coverage_right_ms": max(float(e["coverage_right_ms"]) for e in entries),
                    "available_at_ms": max(
                        e["available_at_ms"] for e in entries if e["available_at_ms"] is not None
                    ),
                    "sample_index_start": int(entries[0]["sample_index_start"]),
                    "continuity_id": entries[0]["continuity_id"],
                    "grid_known": True,
                }
        self._process_mapping_chunk({
            "session_id": self.session_id,
            "channels": chan_payload,
            "arrival_ms": arrival_ms,
        })

    def _process_mapping_chunk(self, chunk: Mapping[str, Any]) -> None:
        if not isinstance(chunk, Mapping):
            raise DetectorStateError("invalid_chunk", "chunk must be a Mapping / DecodedBlock / PushResult")
        # session switch
        sid = chunk.get("session_id")
        if sid is not None:
            sid = str(sid)
            if self.session_id is None:
                self.session_id = sid
            elif sid != self.session_id:
                self._reset_session(sid, "session_switch")
                self._diagnostics.append(f"reset:session_switch:{sid}")
        # explicit event
        ev = chunk.get("event")
        if ev in ("gap", "stream_lost", "stream_reset", "reset"):
            self._soft_reset_path(str(ev), None)
            return
        # message duplicate
        mid = chunk.get("message_id")
        digest = None
        if mid is not None:
            mid = str(mid)
            digest = self._chunk_digest(chunk)
            if mid in self._message_seen:
                if self._message_seen[mid] != digest:
                    raise DetectorStateError("message_conflict", f"message_id {mid!r} replay differs")
                self._diagnostics.append(f"duplicate:{mid}")
                self._duplicate_flag = True
                return
        # clock segment change
        csid = chunk.get("clock_segment_id")
        if csid is not None:
            csid = str(csid)
            if self._clock_segment_id is not None and csid != self._clock_segment_id:
                self._soft_reset_path("clock_segment_changed", None)
            self._clock_segment_id = csid
        channels_raw = chunk.get("channels") or {}
        if not isinstance(channels_raw, Mapping):
            raise DetectorStateError("invalid_chunk", "channels must be a mapping")
        # normalize entries (before any reset)
        entries: dict[str, dict[str, Any]] = {}
        for ch in ("emg", "imu", "flex"):
            if ch in channels_raw:
                entries[ch] = self._normalized_channel_entry(ch, channels_raw[ch], chunk)
        # detect continuity changes / time gaps before accepting this chunk
        reasons: list[str] = []
        for ch, ent in entries.items():
            cid = ent.get("continuity_id")
            if cid is not None and self._continuity[ch] is not None and cid != self._continuity[ch]:
                reasons.append(f"continuity_changed:{ch}")
        # continuity/time reset only if there is actual data to continue
        any_samples = any(len(ent["t_ms"]) > 0 for ent in entries.values())
        new_start = None
        if any_samples:
            starts = [float(ent["t_ms"][0]) for ent in entries.values() if len(ent["t_ms"]) > 0]
            new_start = min(starts)
        if reasons:
            self._soft_reset_path(";".join(reasons), new_start)
            # after reset accept new continuity ids on this chunk
            for ch, ent in entries.items():
                if ent.get("continuity_id") is not None:
                    self._continuity[ch] = str(ent["continuity_id"])
        # time-jump detection per channel (when continuity id did not change)
        if not reasons and any_samples:
            jump = False
            for ch, ent in entries.items():
                t = ent["t_ms"]
                if len(t) == 0:
                    continue
                last = self._last_t[ch]
                period = PERIOD_MS[ch]
                if last is not None and (t[0] < last - 1e-9 or t[0] - (last + period) > max(1.5 * period, 1e-6)):
                    jump = True
                    break
            if jump:
                self._soft_reset_path("time_gap_or_regression", new_start)
                for ch, ent in entries.items():
                    if ent.get("continuity_id") is not None:
                        self._continuity[ch] = str(ent["continuity_id"])
        if self._needs_start_boundary and any_samples and new_start is not None:
            self._next_box_index = max(0, int(math.ceil((float(new_start) - 1e-9) / BIN_MS)))
            self._last_closed_box_index = None
            self._needs_start_boundary = False
        # update continuity ids (if no reset but maybe initial)
        for ch, ent in entries.items():
            if ent.get("continuity_id") is not None:
                self._continuity[ch] = str(ent["continuity_id"])
        # accept in stable channel order: emg, imu, flex
        for ch in ("emg", "imu", "flex"):
            if ch in entries:
                self._accept_channel_entry(ch, entries[ch])
        self._close_ready_boxes()
        if mid is not None and self._duplicate_flag:
            self._message_seen[mid] = digest  # not reached for duplicate because we returned
        if mid is not None and digest is not None:
            self._message_seen[mid] = digest
        if chunk.get("arrival_ms") is not None:
            self._last_available_at_ms = max(
                self._last_available_at_ms if self._last_available_at_ms is not None else float(chunk["arrival_ms"]),
                float(chunk["arrival_ms"]),
            )

    # Holds the duplicate flag transiently for the current call.
    _duplicate_flag: bool = False

    def push_samples(self, chunk: Any) -> PushOutcome:
        if self.flushed:
            raise DetectorStateError("state_flushed", "cannot push after flush; create a new state")
        self._current_boxes = []
        self._current_candidates = []
        self._diagnostics = []
        self._duplicate_flag = False
        accepted = False
        reset_before = self._segment_id
        # A02 DecodedBlock
        try:
            from smartmuscle.acquisition import DecodedBlock
        except Exception:  # pragma: no cover - A02 present in this repo
            DecodedBlock = ()  # type: ignore
        if DecodedBlock and isinstance(chunk, DecodedBlock):
            self._push_decoded_block(chunk, None)
            accepted = True
        elif isinstance(chunk, Mapping) and "block" in chunk:
            self._push_decoded_block(chunk["block"], chunk.get("arrival_ms"))
            accepted = True
        elif hasattr(chunk, "accepted") and hasattr(chunk, "coverages") and not isinstance(chunk, Mapping):
            self._consume_ingest_result(chunk, arrival_ms=None)
            accepted = True
        elif isinstance(chunk, Mapping):
            self._process_mapping_chunk(chunk)
            accepted = not self._duplicate_flag
        else:
            raise DetectorStateError("invalid_chunk", f"unsupported chunk type {type(chunk).__name__}")
        return PushOutcome(
            accepted=accepted,
            duplicate=bool(self._duplicate_flag),
            reset=self._segment_id != reset_before,
            reset_reason=None,
            boxes=tuple(self._current_boxes),
            candidates=tuple(self._current_candidates),
            pending=self.pending,
            state=self._machine_state,
            watermark_ms=self.watermark_ms,
            available_at_ms=self.available_at_ms,
            mode=self.mode,
            diagnostics=tuple(self._diagnostics),
            flushed=False,
        )

    def switch_mode(self, new_mode: str, new_model: DetectorModel | None = None) -> list[Candidate]:
        """切路：立即中断旧候选/旧特征，不把两段不兼容证据拼在一起。

        返回中断的候选列表；之后此 state 以新 mode/model 重新预热（保留 session
        与 message 去重记录）。真正的路由应优先用独立 state 或在 A00 门控下调用。
        """

        if new_mode not in MODE_COMPONENTS:
            raise DetectorStateError("unknown_mode", f"unknown mode {new_mode!r}")
        if new_model is not None:
            if new_model.profile != CAUSAL_STREAMING or new_model.mode != new_mode:
                raise DetectorStateError("incompatible_model", "switch_mode model/profile mismatch")
        self._current_candidates = []
        self._current_boxes = []
        self._diagnostics = []
        self._finish_active_interrupted("path_switch")
        candidates = list(self._current_candidates)
        if new_mode != self.mode:
            self.mode = new_mode
            self.model = new_model
            self.path_id = f"a08:{self.profile}:{new_mode}"
            self._soft_reset_path("path_switch", None)
            self._initialize_rest()
        elif new_model is not None:
            self.model = new_model
        return candidates

    def flush(self) -> PushOutcome:
        self._current_boxes = []
        self._current_candidates = []
        self._diagnostics = []
        if self.flushed:
            return PushOutcome(duplicate=True, flushed=True, state=self._machine_state,
                              mode=self.mode, complete=not self.has_partial_samples,
                              coverage_complete=not self.has_partial_samples)
        tail = None
        pending_before = self.pending
        if self._active is not None:
            a = self._active
            last_idx = int(a["last_active_box_index"])
            avail = self._last_available_at_ms
            self._finish_active(
                end_index=last_idx + 1,
                max_probability=float(a["max_probability"]),
                complete=False,
                status="flushed",
                reason="stream_flushed_before_exit_confirmation",
                available_at_ms=avail,
            )
            tail = self._current_candidates[-1] if self._current_candidates else None
        # A pending high streak without a candidate is not a countable activity, but
        # record it in pending_before (outcome.pending) rather than fabricating one.
        coverage_complete = not self.has_partial_samples
        complete = coverage_complete and tail is None
        self._high_count = 0
        self._high_start_box = None
        self._high_max_prob = 0.0
        self._low_count = 0
        self.flushed = True
        return PushOutcome(
            accepted=False,
            duplicate=False,
            reset=False,
            boxes=(),
            candidates=tuple(self._current_candidates),
            pending=None,
            state=self._machine_state,
            watermark_ms=self.watermark_ms,
            available_at_ms=self.available_at_ms,
            mode=self.mode,
            diagnostics=tuple(self._diagnostics),
            flushed=True,
            complete=bool(complete),
            coverage_complete=bool(coverage_complete),
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "profile": self.profile,
            "flex_polarity": self.flex_polarity,
            "session_id": self.session_id,
            "segment_id": self._segment_id,
            "machine_state": self._machine_state,
            "watermark_ms": self.watermark_ms,
            "available_at_ms": self.available_at_ms,
            "next_box_index": self._next_box_index,
            "last_closed_box_index": self._last_closed_box_index,
            "rest_ready": self._rest_ready,
            "rest_reference": None if self.rest_reference is None else self.rest_reference.to_dict(),
            "coverage": dict(self._coverage),
            "coverage_available": dict(self._coverage_avail),
            "pending": self.pending,
            "flushed": self.flushed,
            "has_partial_samples": self.has_partial_samples,
            "pending_out_of_order_chunks": {k: sorted(v) for k, v in self._pending_indices.items()},
            "candidate_seq": self._candidate_seq,
        }


def push_samples(chunk: Any, state: DetectorState) -> PushOutcome:
    """公开入口：向调用方拥有的 ``DetectorState`` 推入一块/一包/一个 A02 事件。"""

    if not isinstance(state, DetectorState):
        raise DetectorStateError("invalid_state", "state must be a DetectorState")
    return state.push_samples(chunk)


def flush(state: DetectorState) -> PushOutcome:
    """公开入口：冲刷尾部（不补样、不造未来箱），记录是否完整。"""

    if not isinstance(state, DetectorState):
        raise DetectorStateError("invalid_state", "state must be a DetectorState")
    return state.flush()


__all__ = [
    "BoxOutput", "Candidate", "DetectorState", "DetectorStateError", "PushOutcome",
    "flush", "push_samples",
]
