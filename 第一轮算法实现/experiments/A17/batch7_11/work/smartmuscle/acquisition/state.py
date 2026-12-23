"""A02 有状态接入：序列/时间连续性、缺口、重置、预热掩码与覆盖右界。

本模块**不**滤波、不重采样、不改写样本；它只决定：

* 一个 ``DecodedBlock`` 的某通道是否被接受（逐通道独立序号）；
* 接受后该通道连续覆盖的右界（A01 的覆盖约定，见 :func:`coverage_right`）；
* 序号跳变 → 缺口（GapEvent）+ 新 continuity；
* 设备重启 / 时钟回退 / 相邻块首时间超限 → 新 stream + 新 clock segment；
* 恢复后的预热掩码（per-sample 布尔）与 reset 通知；
* 重包不推进、乱序留待补齐、超时确认缺口、晚到包只进 T4 补传区。

状态所有者
----------
``IngestState`` 实例拥有：每通道的 stream/continuity/expected_seq/coverage、
clock segment 列表与 gap/reset/诊断日志。重置：
* :meth:`IngestState.switch_session` —— 新场次，全部丢弃；
* :meth:`IngestState.reset_stream` —— 断流重置，新 continuity + 预热；
* :meth:`IngestState.set_clock` / 设备重启自动检测 —— 新 clock segment。

A01 冻结契约里的字段名对应用户可见的 :class:`CoverageBoundary` / ``GapEvent``
（由 :mod:`smartmuscle.acquisition.records` 转成 ``coverage_boundary`` /
``gap`` 记录）；本模块**不**产 path 级 ``watermark`` 记录（A08 决定路径取
必需通道最小值），只提供 ``path_watermark`` 与 ``box_closure`` 便捷投影。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any, Iterable, Mapping, Sequence

from .clock import ClockFit
from .errors import IngestContractError, IngestStateError
from .protocol import BlockDiagnostic, ChannelBlock, DecodedBlock, sample_time_us

_U32 = 0xFFFFFFFF
_HALF = 0x80000000

#: 缺口的 reason 枚举取 A01 gap.reason 合法值。
GAP_REASONS = {
    "missing_device",
    "packet_loss",
    "clock_reset",
    "quality_reject",
    "stream_end",
    "other",
}


@dataclass(frozen=True)
class IngestConfig:
    """版本化可配置参数（单位写明；默认值是**示例**不是已冻结生理阈值）。

    * ``warmup_ms``：缺口/重启/断流恢复后的预热窗口长度（会话 ms）。
      示例默认 1000.0 ms，**没有**声称这是任何滤波器的已标定稳定时间。
    * ``reorder_window_blocks``：一个通道最多缓冲多少个乱序块；达到该数
      仍缺的序号在下一个块到来时确认缺口（超时由调用方 ``expire_pending``）。
    * ``t0_tolerance_us``：相邻块首逻辑时间与 ``上一块 t0 + 上一块时长``
      之差的允许范围；超过即时间不连续 → 新 stream。
    * ``box_ms``：A08 路径分箱的箱宽参考（100 ms）；本模块的
      ``box_closure`` 只按调用方传入的 [s,e) 判定，不依赖此值。
    """

    warmup_ms: float = 1000.0
    reorder_window_blocks: int = 4
    t0_tolerance_us: int = 1000
    box_ms: float = 100.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "warmup_ms": self.warmup_ms,
            "reorder_window_blocks": self.reorder_window_blocks,
            "t0_tolerance_us": self.t0_tolerance_us,
            "box_ms": self.box_ms,
        }


# ---------------------------------------------------------------------------
# 输入/输出值对象
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AcceptedChunk:
    """一次 ``push_block`` 中被接受的一个通道样本块（已按名义采样网格展开）。"""

    channel: str
    stream_id: str
    clock_segment_id: str
    continuity_id: str
    seq_start: int
    sample_count: int
    fs_hz: int
    t0_us: int
    sample_index_start: int
    t_device_us: tuple[int | float, ...]
    t_session_ms: tuple[float, ...]
    values: tuple[float | int, ...]
    raw: tuple[int, ...]
    axes: int
    units: tuple[str, ...]
    warmup: tuple[bool, ...]
    coverage_right_ms: float
    available_at_ms: float
    arrival_ms: float | None = None

    def sample_values(self, k: int) -> float | int | tuple[float | int, ...]:
        if not 0 <= k < self.sample_count:
            raise IndexError(k)
        if self.axes == 1:
            return self.values[k]
        return tuple(self.values[k * self.axes : (k + 1) * self.axes])

    def sample_raw(self, k: int) -> int | tuple[int, ...]:
        if not 0 <= k < self.sample_count:
            raise IndexError(k)
        if self.axes == 1:
            return self.raw[k]
        return tuple(self.raw[k * self.axes : (k + 1) * self.axes])


@dataclass(frozen=True)
class CoverageBoundary:
    """A01 ``coverage_boundary`` 的 A02 内部投影（不含记录 id/来源，由 records 补）。"""

    channel: str
    stream_id: str
    clock_segment_id: str
    continuity_id: str
    first_sample_index: int
    sample_count: int
    coverage_right_ms: float
    available_at_ms: float
    availability_basis: str = "coverage_right_assumed"


@dataclass(frozen=True)
class GapEvent:
    """确认的样本缺口；``continuity_id`` 是缺口**之前**的 continuity。

    缺口之后的下一个新 continuity 通过 :attr:`next_continuity_id` 给出；
    缺口两端不共享 continuity，因此不能在同一窗口里共用滤波状态。
    """

    channel: str
    stream_id: str
    clock_segment_id: str
    continuity_id: str
    next_continuity_id: str
    start_ms: float
    end_ms: float
    start_sample_index: int
    end_sample_index: int
    reason: str
    confirmed: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "stream_id": self.stream_id,
            "clock_segment_id": self.clock_segment_id,
            "continuity_id": self.continuity_id,
            "next_continuity_id": self.next_continuity_id,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "start_sample_index": self.start_sample_index,
            "end_sample_index": self.end_sample_index,
            "reason": self.reason,
            "confirmed": self.confirmed,
        }


@dataclass(frozen=True)
class ResetNotice:
    """一次恢复/切换的 reset 通知 + 预热窗口。

    ``warmup_until_ms`` 之后的样本预热位为 False；此前（含起点）为 True。
    """

    channel: str
    reason: str
    at_ms: float
    old_stream_id: str | None
    new_stream_id: str
    old_clock_segment_id: str | None
    new_clock_segment_id: str
    old_continuity_id: str | None
    new_continuity_id: str
    warmup_until_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "reason": self.reason,
            "at_ms": self.at_ms,
            "old_stream_id": self.old_stream_id,
            "new_stream_id": self.new_stream_id,
            "old_clock_segment_id": self.old_clock_segment_id,
            "new_clock_segment_id": self.new_clock_segment_id,
            "old_continuity_id": self.old_continuity_id,
            "new_continuity_id": self.new_continuity_id,
            "warmup_until_ms": self.warmup_until_ms,
        }


@dataclass(frozen=True)
class PathWatermark:
    """A08 路径水位的 A02 便捷投影：必需通道 coverage 右界的**最小值**。

    ``available_at_ms`` 取各分量可用时刻的**最大值**（A01 waterMark 校验）。
    真正的 path_id/记录 id/回执由 A08 拥有；这里只是数据。
    """

    required_channels: tuple[str, ...]
    watermark_ms: float
    available_at_ms: float
    components: Mapping[str, CoverageBoundary]

    def as_watermark_like(self) -> dict[str, Any]:
        """可直接传入 ``smartmuscle.core.box_closed`` 的最小 Mapping。"""

        return {"watermark_ms": self.watermark_ms, "available_at_ms": self.available_at_ms}


@dataclass(frozen=True)
class BoxClosure:
    """单个 100 ms（或调用方指定）箱的闭合判定（不确认 A09 拆分）。"""

    box_start_ms: float
    box_end_ms: float
    closed: bool
    reason: str
    watermark_ms: float | None
    available_at_ms: float | None
    required_channels: tuple[str, ...]
    as_of_ms: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_start_ms": self.box_start_ms,
            "box_end_ms": self.box_end_ms,
            "closed": self.closed,
            "reason": self.reason,
            "watermark_ms": self.watermark_ms,
            "available_at_ms": self.available_at_ms,
            "required_channels": list(self.required_channels),
            "as_of_ms": self.as_of_ms,
        }


@dataclass(frozen=True)
class PushResult:
    """一次 ``push_block`` / ``expire_pending`` 的结果（可序列化）。"""

    status: str
    channel_status: Mapping[str, str]
    accepted: tuple[AcceptedChunk, ...]
    gaps: tuple[GapEvent, ...]
    resets: tuple[ResetNotice, ...]
    coverages: tuple[CoverageBoundary, ...]
    diagnostics: tuple[str, ...]
    error_counter_deltas: Mapping[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "channel_status": dict(self.channel_status),
            "accepted": [
                {
                    "channel": c.channel,
                    "seq_start": c.seq_start,
                    "sample_count": c.sample_count,
                    "t0_us": c.t0_us,
                    "sample_index_start": c.sample_index_start,
                    "coverage_right_ms": c.coverage_right_ms,
                    "available_at_ms": c.available_at_ms,
                    "arrival_ms": c.arrival_ms,
                    "warmup_true": sum(c.warmup),
                }
                for c in self.accepted
            ],
            "gaps": [g.to_dict() for g in self.gaps],
            "resets": [r.to_dict() for r in self.resets],
            "coverages": [
                {
                    "channel": c.channel,
                    "continuity_id": c.continuity_id,
                    "first_sample_index": c.first_sample_index,
                    "sample_count": c.sample_count,
                    "coverage_right_ms": c.coverage_right_ms,
                    "available_at_ms": c.available_at_ms,
                }
                for c in self.coverages
            ],
            "diagnostics": list(self.diagnostics),
            "error_counter_deltas": dict(self.error_counter_deltas),
        }


@dataclass
class _PendingBlock:
    channel_block: ChannelBlock
    arrival_ms: float | None


@dataclass
class _SeenBlock:
    t0_us: int
    count: int
    digest: int


@dataclass
class ClockSegmentState:
    clock_segment_id: str
    sequence: int
    clock: ClockFit
    valid_from_ms: float | None = None
    valid_to_ms: float | None = None
    closed: bool = False


@dataclass
class ChannelState:
    channel: str
    fs_hz: int | None = None
    axes: int = 1
    units: tuple[str, ...] = ()
    stream_id: str | None = None
    clock_segment_id: str | None = None
    continuity_id: str | None = None
    stream_seq: int = 0
    continuity_seq: int = 0
    grid_origin_us: int | None = None
    grid_origin_seq: int | None = None
    expected_seq: int | None = None
    expected_t0_us: int | None = None
    last_t0_us: int | None = None
    last_count: int = 0
    next_sample_index: int = 0
    continuity_start_index: int = 0
    continuity_start_ms: float | None = None
    coverage_right_ms: float | None = None
    coverage_available_at_ms: float | None = None
    coverage_available_basis: str | None = None
    coverage_sample_count: int = 0
    warmup_until_ms: float | None = None
    accepted_blocks: int = 0
    accepted_samples: int = 0
    duplicates: int = 0
    late_blocks: int = 0
    conflicts: int = 0
    pending: list[_PendingBlock] = field(default_factory=list)
    seen: dict[int, _SeenBlock] = field(default_factory=dict)
    gap_index_ranges: list[tuple[int, int]] = field(default_factory=list)
    needs_new_stream: str | None = None


class _Accumulator:
    def __init__(self) -> None:
        self.accepted: list[AcceptedChunk] = []
        self.gaps: list[GapEvent] = []
        self.resets: list[ResetNotice] = []
        self.coverages: list[CoverageBoundary] = []
        self.channel_status: dict[str, str] = {}
        self.diagnostics: list[str] = []
        self.error_counter_deltas: dict[str, int] = {}

    def build(self, *, status_override: str | None = None) -> PushResult:
        if status_override is not None:
            status = status_override
        elif self.accepted:
            status = "accepted"
        elif not self.channel_status:
            status = "empty"
        else:
            values = set(self.channel_status.values())
            if values == {"duplicate"}:
                status = "duplicate"
            elif values == {"buffered_out_of_order"}:
                status = "buffered_out_of_order"
            elif values <= {"late_backfill", "duplicate"}:
                status = "late_backfill"
            elif values <= {"conflict"}:
                status = "conflict"
            else:
                status = "rejected"
        return PushResult(
            status=status,
            channel_status=dict(self.channel_status),
            accepted=tuple(self.accepted),
            gaps=tuple(self.gaps),
            resets=tuple(self.resets),
            coverages=tuple(self.coverages),
            diagnostics=tuple(self.diagnostics),
            error_counter_deltas=dict(self.error_counter_deltas),
        )


def _signed_delta(seq: int, expected: int) -> int:
    """u32 序号差的带符号解释（正值=超前/缺样，负值=落后）。"""

    raw = (int(seq) - int(expected)) & _U32
    return raw if raw < _HALF else raw - (1 << 32)


def _block_digest(block: ChannelBlock) -> int:
    """用于“重包相同/冲突”判断的轻量内容指纹（不跨进程保证稳定）。"""

    return hash((block.t0_us, block.sample_count, block.raw))


def _same_block(a: ChannelBlock, b: ChannelBlock) -> bool:
    return (
        a.seq_start == b.seq_start
        and a.t0_us == b.t0_us
        and a.sample_count == b.sample_count
        and a.raw == b.raw
    )


# ---------------------------------------------------------------------------
# IngestState
# ---------------------------------------------------------------------------


class IngestState:
    """一台设备一个场次的接入状态机（见模块 docstring 的状态所有者）。"""

    def __init__(
        self,
        *,
        session_id: str,
        device_id: str = "device:0",
        clock: ClockFit | None = None,
        config: IngestConfig | None = None,
    ) -> None:
        if not isinstance(session_id, str) or not session_id:
            raise IngestContractError("session_id must be a non-empty string")
        self.session_id = session_id
        self.device_id = device_id
        self.config = config or IngestConfig()
        self._clock: ClockFit = clock if clock is not None else ClockFit.identity()
        self._clock_segment_seq: int = 0
        self._clock_segment_id: str = f"{session_id}:clock:0"
        self._clock_segments: list[ClockSegmentState] = [
            ClockSegmentState(
                clock_segment_id=self._clock_segment_id,
                sequence=0,
                clock=self._clock,
                valid_from_ms=0.0,
            )
        ]
        self._channels: dict[str, ChannelState] = {}
        self._gaps: list[GapEvent] = []
        self._resets: list[ResetNotice] = []
        self._late_blocks: list[dict[str, Any]] = []
        self._late_seen: set[tuple[str, int, int]] = set()
        self._diagnostics: list[dict[str, Any]] = []
        self._diagnostic_counts: dict[str, int] = {}
        self._last_error_counters: dict[str, int] = {}
        self._events: int = 0

    # ------------------------------------------------------------------
    # 只读查询
    # ------------------------------------------------------------------
    @property
    def clock(self) -> ClockFit:
        return self._clock

    @property
    def clock_segment_id(self) -> str:
        return self._clock_segment_id

    @property
    def clock_segments(self) -> tuple[ClockSegmentState, ...]:
        return tuple(self._clock_segments)

    @property
    def gaps(self) -> tuple[GapEvent, ...]:
        return tuple(self._gaps)

    @property
    def reset_notices(self) -> tuple[ResetNotice, ...]:
        return tuple(self._resets)

    @property
    def late_blocks(self) -> tuple[dict[str, Any], ...]:
        """已确认缺口后补传的晚到块：只给 T4 复盘，不能回灌 live 状态。"""

        return tuple(self._late_blocks)

    @property
    def diagnostics(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._diagnostics)

    @property
    def channels(self) -> tuple[str, ...]:
        return tuple(self._channels)

    def channel_state(self, channel: str) -> ChannelState | None:
        return self._channels.get(channel)

    def pending_block_count(self, channel: str) -> int:
        cs = self._channels.get(channel)
        return len(cs.pending) if cs else 0

    def current_coverage(self, channel: str) -> CoverageBoundary | None:
        cs = self._channels.get(channel)
        if cs is None or cs.coverage_right_ms is None or cs.stream_id is None:
            return None
        assert cs.continuity_id is not None and cs.clock_segment_id is not None
        return CoverageBoundary(
            channel=channel,
            stream_id=cs.stream_id,
            clock_segment_id=cs.clock_segment_id,
            continuity_id=cs.continuity_id,
            first_sample_index=cs.continuity_start_index,
            sample_count=cs.coverage_sample_count,
            coverage_right_ms=cs.coverage_right_ms,
            available_at_ms=cs.coverage_available_at_ms
            if cs.coverage_available_at_ms is not None
            else cs.coverage_right_ms,
            availability_basis=cs.coverage_available_basis or "coverage_right_assumed",
        )

    # ------------------------------------------------------------------
    # push_block / expire_pending
    # ------------------------------------------------------------------
    def push_block(
        self,
        block: DecodedBlock | BlockDiagnostic,
        *,
        arrival_ms: float | None = None,
        session_id: str | None = None,
    ) -> PushResult:
        """推入一个已解码块（或一条坏帧诊断）；返回本次实际产生的新增事件。

        ``arrival_ms`` 是调用方提供的**到达会话时刻**（ms）。没有真实到达
        时钟时可省略：此时 ``available_at_ms`` 用 coverage 右界并在
        ``availability_basis`` 标注 ``coverage_right_assumed``，不得当实测。
        ``session_id`` 可选：若给了且与当前场次不符 → ``session_mismatch``，
        不修改状态（场次切换后旧消息不会串入新场次）。
        """

        if session_id is not None and session_id != self.session_id:
            return PushResult("session_mismatch", {}, (), (), (), (), ("session_mismatch",), {})
        if isinstance(block, BlockDiagnostic):
            self._record_diagnostic(block.code, block.detail)
            return PushResult(
                "rejected", {}, (), (), (), (), (f"{block.code}: {block.detail}",), {}
            )
        if not isinstance(block, DecodedBlock):
            raise IngestContractError(
                "push_block expects a DecodedBlock or BlockDiagnostic, got %s" % type(block).__name__
            )
        if arrival_ms is not None and (
            isinstance(arrival_ms, bool)
            or not isinstance(arrival_ms, (int, float))
            or not math.isfinite(float(arrival_ms))
            or float(arrival_ms) < 0
        ):
            raise IngestContractError("arrival_ms must be a finite non-negative session-ms number")

        self._events += 1
        acc = _Accumulator()
        for name in block.present_channels:
            self._ingest_channel(name, block.channels[name], arrival_ms, acc)
        self._track_error_counters(block, acc)
        return acc.build()

    def expire_pending(self, *, now_ms: float | None = None) -> PushResult:
        """调用方认定等待超时：确认当前所有 pending 缺口的缺口并切段。

        普通 flush **不会**补样；本入口只把“仍缺的样本”正式确认为缺口，
        然后接受已经缓冲的后续块。``now_ms`` 仅记入诊断，不参与计算
        （调用方拥有超时时钟）。
        """

        acc = _Accumulator()
        for name, cs in self._channels.items():
            guard = 0
            while cs.pending:
                # 如果最早的 pending 正好接上（通常不会，乱序补齐已 accept 会 drain）
                p0 = self._sorted_pending(cs)[0]
                if p0.channel_block.seq_start == cs.expected_seq:
                    self._drain_pending(cs, acc)
                    if not cs.pending:
                        break
                self._confirm_next_gap(cs, acc)
                self._drain_pending(cs, acc)
                guard += 1
                if guard > 10000:  # pragma: no cover - 防御死循环
                    raise IngestStateError("expire_pending drained too many pending gaps")
            cs.pending.sort(key=lambda p: self._pending_key(cs, p))
        if now_ms is not None:
            acc.diagnostics.append(f"expire_pending@{float(now_ms)}")
        if acc.gaps or acc.accepted:
            return acc.build(status_override="gap_confirmed")
        return acc.build()

    # ------------------------------------------------------------------
    # 会话/断流/时钟切换
    # ------------------------------------------------------------------
    def switch_session(
        self,
        new_session_id: str,
        *,
        device_id: str | None = None,
        clock: ClockFit | None = None,
    ) -> dict[str, Any]:
        """切换到新场次：丢弃旧场次全部游标/缺口/预热状态（不跨场次复用）。"""

        if not isinstance(new_session_id, str) or not new_session_id:
            raise IngestContractError("new_session_id must be a non-empty string")
        closed = {
            ch: cs.continuity_id for ch, cs in self._channels.items() if cs.continuity_id is not None
        }
        old_session = self.session_id
        self.session_id = new_session_id
        self.device_id = device_id or self.device_id
        self._clock = clock if clock is not None else ClockFit.identity()
        self._clock_segment_seq = 0
        self._clock_segment_id = f"{new_session_id}:clock:0"
        self._clock_segments = [
            ClockSegmentState(
                clock_segment_id=self._clock_segment_id,
                sequence=0,
                clock=self._clock,
                valid_from_ms=0.0,
            )
        ]
        self._channels = {}
        self._gaps = []
        self._resets = []
        self._late_blocks = []
        self._late_seen = set()
        self._diagnostics = []
        self._diagnostic_counts = {}
        self._last_error_counters = {}
        self._events = 0
        return {
            "old_session_id": old_session,
            "new_session_id": new_session_id,
            "closed_continuities": closed,
            "clock_segment_id": self._clock_segment_id,
            "reason": "session_switch",
        }

    def reset_stream(self, reason: str = "stream_end") -> tuple[ResetNotice, ...]:
        """断流重置：立即关闭当前 continuity、水位清空、下次样本起预热。"""

        if reason not in GAP_REASONS:
            raise IngestContractError(f"reset_stream reason must be one of {sorted(GAP_REASONS)}")
        notices: list[ResetNotice] = []
        for name, cs in self._channels.items():
            if cs.stream_id is None:
                continue
            boundary = cs.coverage_right_ms
            if boundary is None:
                boundary = cs.continuity_start_ms if cs.continuity_start_ms is not None else 0.0
            old_cont = cs.continuity_id
            new_cont = self._alloc_continuity_id(cs)
            cs.continuity_id = new_cont
            cs.continuity_start_index = cs.next_sample_index
            cs.continuity_start_ms = float(boundary)
            cs.coverage_sample_count = 0
            cs.coverage_right_ms = None
            cs.coverage_available_at_ms = None
            cs.coverage_available_basis = None
            cs.warmup_until_ms = float(boundary) + self.config.warmup_ms
            cs.pending.clear()
            notice = ResetNotice(
                channel=name,
                reason=reason,
                at_ms=float(boundary),
                old_stream_id=cs.stream_id,
                new_stream_id=cs.stream_id,
                old_clock_segment_id=cs.clock_segment_id,
                new_clock_segment_id=cs.clock_segment_id,
                old_continuity_id=old_cont,
                new_continuity_id=new_cont,
                warmup_until_ms=cs.warmup_until_ms,
            )
            notices.append(notice)
            self._resets.append(notice)
        return tuple(notices)

    def set_clock(self, clock: ClockFit, *, reason: str = "clock_update") -> None:
        """显式切换时钟段（新 clock_segment；所有通道下次块起新 stream/continuity）。"""

        if not isinstance(clock, ClockFit):
            raise IngestContractError("set_clock expects a ClockFit")
        boundary = self._latest_boundary_ms()
        self._rotate_clock(clock, reason=reason, close_at_ms=boundary)

    # ------------------------------------------------------------------
    # 便捷水位/箱闭合投影（A08 拥有正式 watermark）
    # ------------------------------------------------------------------
    def path_watermark(self, required_channels: Sequence[str]) -> PathWatermark | None:
        """按给定必需通道取 coverage 右界最小值；任何一路无覆盖 → None。

        这不是 A08 的正式 watermark 记录（没有 path_id / coverage_ids），只是
        冻结契约 §4.2 的算术投影，供 A08 建路径水位时直接使用。
        """

        comps: dict[str, CoverageBoundary] = {}
        for channel in required_channels:
            cov = self.current_coverage(channel)
            if cov is None:
                return None
            comps[channel] = cov
        if not comps:
            return None
        return PathWatermark(
            required_channels=tuple(required_channels),
            watermark_ms=min(c.coverage_right_ms for c in comps.values()),
            available_at_ms=max(c.available_at_ms for c in comps.values()),
            components=comps,
        )

    def box_closure(
        self,
        box_start_ms: float,
        box_end_ms: float,
        required_channels: Sequence[str],
        *,
        as_of_ms: float | None = None,
    ) -> BoxClosure:
        """判断箱 ``[box_start_ms, box_end_ms)`` 是否可在 ``as_of_ms`` 正常闭合。

        条件：所有必需通道有可见 coverage；路径水位 ≥ 箱右界；每一路的当前
        continuity 从箱起点之前就开始（否则就是跨缺口的残箱，不可用）。
        闭合**不**等于 A09 的拆分确认。``as_of_ms`` 给定时只看其之前可见的证据。
        """

        if not box_end_ms > box_start_ms:
            raise ValueError("box_end_ms must be > box_start_ms")
        channels = tuple(required_channels)
        pw = self.path_watermark(channels)
        if pw is None:
            return BoxClosure(
                float(box_start_ms), float(box_end_ms), False, "missing_coverage", None, None, channels, as_of_ms
            )
        if as_of_ms is not None and pw.available_at_ms > float(as_of_ms):
            return BoxClosure(
                float(box_start_ms), float(box_end_ms), False, "not_yet_visible",
                pw.watermark_ms, pw.available_at_ms, channels, as_of_ms,
            )
        if pw.watermark_ms + 1e-9 < float(box_end_ms):
            return BoxClosure(
                float(box_start_ms), float(box_end_ms), False, "watermark_below_box_end",
                pw.watermark_ms, pw.available_at_ms, channels, as_of_ms,
            )
        for channel in channels:
            cs = self._channels.get(channel)
            if cs is None or cs.continuity_start_ms is None:
                return BoxClosure(
                    float(box_start_ms), float(box_end_ms), False, "missing_coverage",
                    pw.watermark_ms, pw.available_at_ms, channels, as_of_ms,
                )
            if cs.continuity_start_ms > float(box_start_ms) + 1e-9:
                # 箱起点在本次 continuity 开始之前 → 跨缺口的残箱不可用
                return BoxClosure(
                    float(box_start_ms), float(box_end_ms), False, "residual_box",
                    pw.watermark_ms, pw.available_at_ms, channels, as_of_ms,
                )
        return BoxClosure(
            float(box_start_ms), float(box_end_ms), True, "closed",
            pw.watermark_ms, pw.available_at_ms, channels, as_of_ms,
        )

    def snapshot(self) -> dict[str, Any]:
        channels: dict[str, Any] = {}
        for name, cs in self._channels.items():
            channels[name] = {
                "stream_id": cs.stream_id,
                "clock_segment_id": cs.clock_segment_id,
                "continuity_id": cs.continuity_id,
                "expected_seq": cs.expected_seq,
                "next_sample_index": cs.next_sample_index,
                "continuity_start_index": cs.continuity_start_index,
                "continuity_start_ms": cs.continuity_start_ms,
                "coverage_right_ms": cs.coverage_right_ms,
                "coverage_available_at_ms": cs.coverage_available_at_ms,
                "coverage_available_basis": cs.coverage_available_basis,
                "coverage_sample_count": cs.coverage_sample_count,
                "warmup_until_ms": cs.warmup_until_ms,
                "accepted_blocks": cs.accepted_blocks,
                "accepted_samples": cs.accepted_samples,
                "duplicates": cs.duplicates,
                "late_blocks": cs.late_blocks,
                "conflicts": cs.conflicts,
                "pending_blocks": len(cs.pending),
            }
        return {
            "session_id": self.session_id,
            "device_id": self.device_id,
            "clock_segment_id": self._clock_segment_id,
            "clock": self._clock.to_dict(),
            "config": self.config.to_dict(),
            "channels": channels,
            "gap_count": len(self._gaps),
            "reset_count": len(self._resets),
            "late_block_count": len(self._late_blocks),
            "diagnostic_count": len(self._diagnostics),
            "clock_segment_count": len(self._clock_segments),
        }

    # ------------------------------------------------------------------
    # 内部：通道处理
    # ------------------------------------------------------------------
    def _channel_state(self, name: str) -> ChannelState:
        cs = self._channels.get(name)
        if cs is None:
            cs = ChannelState(channel=name)
            self._channels[name] = cs
        return cs

    def _pending_key(self, cs: ChannelState, p: _PendingBlock) -> int:
        assert cs.expected_seq is not None
        return (p.channel_block.seq_start - cs.expected_seq) & _U32

    def _sorted_pending(self, cs: ChannelState) -> list[_PendingBlock]:
        return sorted(cs.pending, key=lambda p: self._pending_key(cs, p))

    def _ingest_channel(self, name: str, cb: ChannelBlock, arrival_ms: float | None, acc: _Accumulator) -> None:
        cs = self._channel_state(name)

        if cs.stream_id is None or cs.needs_new_stream:
            reason = cs.needs_new_stream or ("first_block" if cs.stream_id is None else "new_stream")
            cs.needs_new_stream = None
            self._start_new_stream(cs, cb, arrival_ms, acc, reason=reason)
            return

        # 采样率变化：另起 stream（同一 device 名义上不该变）。
        if cs.fs_hz is not None and cb.fs_hz != cs.fs_hz:
            acc.diagnostics.append(
                f"{name}: sample_rate_changed {cs.fs_hz}->{cb.fs_hz} at seq {cb.seq_start}"
            )
            self._start_new_stream(cs, cb, arrival_ms, acc, reason="sample_rate_changed")
            return

        assert cs.expected_seq is not None
        d = _signed_delta(cb.seq_start, cs.expected_seq)

        if d == 0:
            diff = cb.t0_us - int(cs.expected_t0_us)  # type: ignore[arg-type]
            if abs(diff) <= self.config.t0_tolerance_us:
                self._accept(cs, cb, arrival_ms, acc, status_label="accepted")
                self._drain_pending(cs, acc)
                return
            if diff < 0:
                # 时钟回退（序号接续但设备时间比网格预期早）
                self._handle_clock_regression(cs, cb, arrival_ms, acc)
                return
            # t0 向前跳：同 clock 段内时间网格不连续 → 新 stream/continuity。
            self._start_new_stream(cs, cb, arrival_ms, acc, reason="time_jump")
            return

        if d > 0:
            # 乱序/缺样：先缓冲，等补齐或超时确认。
            for p in cs.pending:
                if p.channel_block.seq_start == cb.seq_start:
                    if _same_block(p.channel_block, cb):
                        acc.channel_status[name] = "duplicate"
                        cs.duplicates += 1
                        return
                    cs.conflicts += 1
                    acc.diagnostics.append(f"{name}: pending_conflict seq {cb.seq_start}")
                    acc.channel_status[name] = "conflict"
                    return
            cs.pending.append(_PendingBlock(cb, arrival_ms))
            cs.pending.sort(key=lambda p: self._pending_key(cs, p))
            if len(cs.pending) >= max(1, self.config.reorder_window_blocks):
                self._confirm_next_gap(cs, acc)
                self._drain_pending(cs, acc)
            else:
                acc.channel_status[name] = "buffered_out_of_order"
                acc.diagnostics.append(
                    f"{name}: buffered seq {cb.seq_start} waiting for expected {cs.expected_seq}"
                )
            return

        # d < 0：落后的序号。可能是重包、补传晚到、或设备重启。
        self._handle_behind(cs, cb, arrival_ms, acc)

    def _handle_behind(self, cs: ChannelState, cb: ChannelBlock, arrival_ms: float | None, acc: _Accumulator) -> None:
        name = cs.channel
        seq = cb.seq_start
        seen = cs.seen.get(seq)
        if seen is not None:
            if seen.t0_us == cb.t0_us and seen.count == cb.sample_count and seen.digest == _block_digest(cb):
                cs.duplicates += 1
                acc.channel_status[name] = "duplicate"
                return
            # 同一 seq/t0 位置内容不同：不能静默当重包；按设备重启处理（保留旧段/不推进旧水位）。
            self._handle_restart(cs, cb, arrival_ms, acc)
            return

        # 已确认缺口的区间内补传到齐：只入 T4 复盘区，不回灌 live 水位/事件。
        if cs.grid_origin_seq is not None:
            idx = (seq - cs.grid_origin_seq) & _U32
            for a, b in cs.gap_index_ranges:
                if a <= idx < b:
                    if not self._record_late(chs=name, cb=cb, arrival_ms=arrival_ms, reason="late_backfill"):
                        cs.duplicates += 1
                        acc.channel_status[name] = "duplicate"
                        return
                    cs.late_blocks += 1
                    acc.channel_status[name] = "late_backfill"
                    return

        # 更早的旧块（非已知缺口/非已见重包）：也不得推进状态。
        # 设备时间明显倒退且不是已见包 → 设备重启；否则按晚到补传处理。
        if cs.last_t0_us is not None and cb.t0_us < cs.last_t0_us:
            self._handle_restart(cs, cb, arrival_ms, acc)
            return
        if not self._record_late(chs=name, cb=cb, arrival_ms=arrival_ms, reason="late_behind"):
            cs.duplicates += 1
            acc.channel_status[name] = "duplicate"
            return
        cs.late_blocks += 1
        acc.channel_status[name] = "late_backfill"

    def _record_late(self, *, chs: str, cb: ChannelBlock, arrival_ms: float | None, reason: str) -> bool:
        """把晚到块放入 T4 补传区；同一来源/序号/内容只记一次（返回是否新记）。"""

        key = (chs, cb.seq_start, cb.t0_us)
        if key in self._late_seen:
            return False
        self._late_seen.add(key)
        self._late_blocks.append(
            {
                "session_id": self.session_id,
                "device_id": self.device_id,
                "channel": chs,
                "seq_start": cb.seq_start,
                "t0_us": cb.t0_us,
                "sample_count": cb.sample_count,
                "arrival_ms": arrival_ms,
                "reason": reason,
                "note": "T4 backfill only; live cursors/watermark unchanged",
            }
        )
        return True

    def _record_diagnostic(self, code: str, detail: str) -> None:
        self._diagnostics.append({"code": code, "detail": detail})
        self._diagnostic_counts[code] = self._diagnostic_counts.get(code, 0) + 1

    # ------------------------------------------------------------------
    # 内部：stream / continuity / accept
    # ------------------------------------------------------------------
    def _alloc_stream_id(self, cs: ChannelState) -> str:
        cs.stream_seq += 1
        return f"{self.session_id}:{cs.channel}:s{cs.stream_seq}"

    def _alloc_continuity_id(self, cs: ChannelState) -> str:
        cs.continuity_seq += 1
        return f"{self.session_id}:{cs.channel}:c{cs.continuity_seq}"

    def _start_new_stream(
        self,
        cs: ChannelState,
        cb: ChannelBlock,
        arrival_ms: float | None,
        acc: _Accumulator,
        *,
        reason: str,
    ) -> None:
        old_stream = cs.stream_id
        old_cont = cs.continuity_id
        old_clock_id = cs.clock_segment_id

        cs.stream_id = self._alloc_stream_id(cs)
        cs.clock_segment_id = self._clock_segment_id
        cs.grid_origin_us = cb.t0_us
        cs.grid_origin_seq = cb.seq_start
        cs.next_sample_index = 0
        cs.expected_seq = cb.seq_start
        cs.expected_t0_us = cb.t0_us
        cs.last_t0_us = None
        cs.last_count = 0
        cs.pending.clear()
        cs.seen = {}
        cs.gap_index_ranges = []
        cs.fs_hz = cb.fs_hz
        cs.axes = cb.axes
        cs.units = cb.units

        cs.continuity_id = self._alloc_continuity_id(cs)
        cs.continuity_start_index = 0
        cs.continuity_start_ms = self._clock.map_time(cb.t0_us)
        cs.coverage_right_ms = None
        cs.coverage_available_at_ms = None
        cs.coverage_available_basis = None
        cs.coverage_sample_count = 0
        cs.warmup_until_ms = (
            None if reason in ("first_block", "new_stream") else cs.continuity_start_ms + self.config.warmup_ms
        )

        if old_stream is not None:
            notice = ResetNotice(
                channel=cs.channel,
                reason=reason,
                at_ms=cs.continuity_start_ms,
                old_stream_id=old_stream,
                new_stream_id=cs.stream_id,
                old_clock_segment_id=old_clock_id,
                new_clock_segment_id=cs.clock_segment_id,
                old_continuity_id=old_cont,
                new_continuity_id=cs.continuity_id,
                warmup_until_ms=cs.warmup_until_ms
                if cs.warmup_until_ms is not None
                else cs.continuity_start_ms,
            )
            acc.resets.append(notice)
            self._resets.append(notice)

        self._accept(
            cs,
            cb,
            arrival_ms,
            acc,
            status_label="accepted_after_reset" if old_stream is not None else "accepted",
        )

    def _accept(
        self,
        cs: ChannelState,
        cb: ChannelBlock,
        arrival_ms: float | None,
        acc: _Accumulator,
        *,
        status_label: str = "accepted",
    ) -> None:
        if cs.fs_hz is None:
            cs.fs_hz = cb.fs_hz
        if cb.fs_hz != cs.fs_hz:
            raise IngestStateError(
                f"{cs.channel}: cannot accept block fs {cb.fs_hz} into stream fs {cs.fs_hz}"
            )
        count = cb.sample_count
        fs = cb.fs_hz

        t_device = tuple(sample_time_us(cb.t0_us, k, fs) for k in range(count))
        t_session = tuple(self._clock.map_time(t) for t in t_device)
        if cs.warmup_until_ms is not None:
            warmup = tuple(t < cs.warmup_until_ms for t in t_session)
        else:
            warmup = (False,) * count

        start_index = cs.next_sample_index
        cs.next_sample_index += count
        cs.coverage_sample_count = cs.next_sample_index - cs.continuity_start_index

        # A01 覆盖约定：先在设备时间算 N 个样本的右开边界，再映射会话 ms。
        boundary_us = Fraction(cs.grid_origin_us) + Fraction(  # type: ignore[arg-type]
            (cs.continuity_start_index + cs.coverage_sample_count) * 1_000_000, fs
        )
        coverage_right_ms = self._clock.map_time(boundary_us)
        if arrival_ms is not None and float(arrival_ms) >= coverage_right_ms:
            available = float(arrival_ms)
            basis = "arrival_ms"
        elif arrival_ms is not None:
            available = coverage_right_ms
            basis = "coverage_right_floor"
        else:
            available = coverage_right_ms
            basis = "coverage_right_assumed"

        cs.coverage_right_ms = coverage_right_ms
        cs.coverage_available_at_ms = available
        cs.coverage_available_basis = basis

        chunk = AcceptedChunk(
            channel=cs.channel,
            stream_id=cs.stream_id or "",
            clock_segment_id=cs.clock_segment_id or "",
            continuity_id=cs.continuity_id or "",
            seq_start=cb.seq_start,
            sample_count=count,
            fs_hz=fs,
            t0_us=cb.t0_us,
            sample_index_start=start_index,
            t_device_us=t_device,
            t_session_ms=t_session,
            values=cb.values,
            raw=cb.raw,
            axes=cb.axes,
            units=cb.units,
            warmup=warmup,
            coverage_right_ms=coverage_right_ms,
            available_at_ms=available,
            arrival_ms=None if arrival_ms is None else float(arrival_ms),
        )
        acc.accepted.append(chunk)
        assert cs.continuity_id is not None and cs.stream_id is not None and cs.clock_segment_id is not None
        acc.coverages.append(
            CoverageBoundary(
                channel=cs.channel,
                stream_id=cs.stream_id,
                clock_segment_id=cs.clock_segment_id,
                continuity_id=cs.continuity_id,
                first_sample_index=cs.continuity_start_index,
                sample_count=cs.coverage_sample_count,
                coverage_right_ms=coverage_right_ms,
                available_at_ms=available,
                availability_basis=basis,
            )
        )
        acc.channel_status[cs.channel] = status_label

        cs.expected_seq = (cb.seq_start + count) & _U32
        cs.expected_t0_us = int(sample_time_us(cb.t0_us, count, fs))
        cs.last_t0_us = cb.t0_us
        cs.last_count = count
        cs.axes = cb.axes
        cs.units = cb.units
        cs.accepted_blocks += 1
        cs.accepted_samples += count
        cs.seen[cb.seq_start] = _SeenBlock(cb.t0_us, count, _block_digest(cb))

    def _rotate_continuity_after_gap(
        self,
        cs: ChannelState,
        new_cont: str,
        start_index: int,
        start_ms: float,
    ) -> None:
        cs.continuity_id = new_cont
        cs.continuity_start_index = start_index
        cs.continuity_start_ms = start_ms
        cs.coverage_sample_count = 0
        cs.coverage_right_ms = None
        cs.coverage_available_at_ms = None
        cs.coverage_available_basis = None
        cs.warmup_until_ms = start_ms + self.config.warmup_ms

    def _confirm_next_gap(self, cs: ChannelState, acc: _Accumulator) -> None:
        """确认 earliest pending 之前的缺样为缺口，切新 continuity 并接受该块。"""

        if not cs.pending:
            return
        cs.pending.sort(key=lambda p: self._pending_key(cs, p))
        p0 = cs.pending.pop(0)
        cb0 = p0.channel_block
        assert cs.expected_seq is not None and cs.expected_t0_us is not None
        missing = (cb0.seq_start - cs.expected_seq) & _U32
        if missing == 0 or missing >= _HALF:
            # 不应发生：earliest pending 必须在 expected 之前。
            raise IngestStateError(
                f"{cs.channel}: pending seq {cb0.seq_start} not ahead of expected {cs.expected_seq}"
            )

        gap_start_index = cs.next_sample_index
        gap_end_index = gap_start_index + missing
        start_ms = self._clock.map_time(cs.expected_t0_us)
        end_ms = self._clock.map_time(cb0.t0_us)
        if end_ms <= start_ms:
            # 设备时间异常（端点在时间轴上没有前进）；仍以设备网格计算右界。
            end_ms = self._clock.map_time(
                Fraction(cs.grid_origin_us) + Fraction(gap_end_index * 1_000_000, cs.fs_hz or 1)  # type: ignore[arg-type]
            )

        old_cont = cs.continuity_id or ""
        new_cont = self._alloc_continuity_id(cs)
        gap = GapEvent(
            channel=cs.channel,
            stream_id=cs.stream_id or "",
            clock_segment_id=cs.clock_segment_id or "",
            continuity_id=old_cont,
            next_continuity_id=new_cont,
            start_ms=float(start_ms),
            end_ms=float(end_ms),
            start_sample_index=gap_start_index,
            end_sample_index=gap_end_index,
            reason="packet_loss",
            confirmed=True,
        )
        acc.gaps.append(gap)
        self._gaps.append(gap)
        cs.gap_index_ranges.append((gap_start_index, gap_end_index))
        cs.next_sample_index = gap_end_index
        self._rotate_continuity_after_gap(cs, new_cont, gap_end_index, float(end_ms))
        cs.expected_seq = cb0.seq_start
        cs.expected_t0_us = cb0.t0_us

        notice = ResetNotice(
            channel=cs.channel,
            reason="gap",
            at_ms=float(end_ms),
            old_stream_id=cs.stream_id,
            new_stream_id=cs.stream_id or "",
            old_clock_segment_id=cs.clock_segment_id,
            new_clock_segment_id=cs.clock_segment_id or "",
            old_continuity_id=old_cont,
            new_continuity_id=new_cont,
            warmup_until_ms=cs.warmup_until_ms if cs.warmup_until_ms is not None else float(end_ms),
        )
        acc.resets.append(notice)
        self._resets.append(notice)

        self._accept(cs, cb0, p0.arrival_ms, acc, status_label="accepted_after_gap")

    def _drain_pending(self, cs: ChannelState, acc: _Accumulator) -> None:
        """接受所有已与 expected 连续的 pending 块；不连续则停。"""

        while cs.pending:
            cs.pending.sort(key=lambda p: self._pending_key(cs, p))
            p0 = cs.pending[0]
            if p0.channel_block.seq_start != cs.expected_seq:
                break
            assert cs.expected_t0_us is not None
            diff = p0.channel_block.t0_us - cs.expected_t0_us
            if abs(diff) > self.config.t0_tolerance_us:
                # 时间不连续：交给下一块重入正常流程（先保留 pending）。
                break
            cs.pending.pop(0)
            self._accept(cs, p0.channel_block, p0.arrival_ms, acc, status_label="accepted_from_pending")

    # ------------------------------------------------------------------
    # 内部：时钟段 / 重启
    # ------------------------------------------------------------------
    def _latest_boundary_ms(self) -> float:
        rights = [cs.coverage_right_ms for cs in self._channels.values() if cs.coverage_right_ms is not None]
        if rights:
            return float(max(rights))
        return 0.0

    def _rotate_clock(self, new_clock: ClockFit, *, reason: str, close_at_ms: float | None) -> None:
        old_seg = self._clock_segments[-1]
        if close_at_ms is not None:
            old_seg.valid_to_ms = float(close_at_ms)
        old_seg.closed = True
        self._clock_segment_seq += 1
        self._clock_segment_id = f"{self.session_id}:clock:{self._clock_segment_seq}"
        self._clock = new_clock
        self._clock_segments.append(
            ClockSegmentState(
                clock_segment_id=self._clock_segment_id,
                sequence=self._clock_segment_seq,
                clock=new_clock,
                valid_from_ms=close_at_ms,
            )
        )
        for channel, cs in self._channels.items():
            if cs.stream_id is not None:
                if cs.needs_new_stream is None:
                    cs.needs_new_stream = reason
                cs.coverage_right_ms = None
                cs.coverage_available_at_ms = None
                cs.coverage_available_basis = None
                cs.coverage_sample_count = 0

    def _handle_restart(self, cs: ChannelState, cb: ChannelBlock, arrival_ms: float | None, acc: _Accumulator) -> None:
        """设备重启：新 clock segment（平移锚点）、新 stream、新 continuity、预热。"""

        boundary = self._latest_boundary_ms()
        if boundary <= 0.0 and cs.coverage_right_ms is not None:
            boundary = cs.coverage_right_ms
        new_clock = replace(
            self._clock,
            device_time_origin_us=cb.t0_us,
            session_time_origin_ms=float(boundary),
            valid_from_ms=float(boundary),
            valid_to_ms=None,
        )
        self._rotate_clock(new_clock, reason="device_restart", close_at_ms=float(boundary))
        acc.diagnostics.append(
            f"{cs.channel}: device_restart detected at seq {cb.seq_start} t0 {cb.t0_us}"
        )
        # 其它通道已被标 needs_new_stream；本通道立即开始新 stream（先清标记）。
        cs.needs_new_stream = None
        self._start_new_stream(cs, cb, arrival_ms, acc, reason="device_restart")

    def _handle_clock_regression(
        self, cs: ChannelState, cb: ChannelBlock, arrival_ms: float | None, acc: _Accumulator
    ) -> None:
        boundary = cs.coverage_right_ms if cs.coverage_right_ms is not None else self._latest_boundary_ms()
        new_clock = replace(
            self._clock,
            device_time_origin_us=cb.t0_us,
            session_time_origin_ms=float(boundary),
            valid_from_ms=float(boundary),
            valid_to_ms=None,
        )
        self._rotate_clock(new_clock, reason="clock_regression", close_at_ms=float(boundary))
        acc.diagnostics.append(
            f"{cs.channel}: clock_regression detected at seq {cb.seq_start} t0 {cb.t0_us}"
        )
        cs.needs_new_stream = None
        self._start_new_stream(cs, cb, arrival_ms, acc, reason="clock_regression")

    def _track_error_counters(self, block: DecodedBlock, acc: _Accumulator) -> None:
        current = {
            "spi_errors": block.spi_errors,
            "imu_errors": block.imu_errors,
            "dropped_blocks": block.dropped_blocks,
        }
        for key, value in current.items():
            prev = self._last_error_counters.get(key)
            if prev is not None:
                if value >= prev:
                    if value > prev:
                        acc.error_counter_deltas[key] = acc.error_counter_deltas.get(key, 0) + (value - prev)
                else:
                    # 计数器下降 = 设备复位迹象；记诊断，不改水位（水位由样本连续性决定）。
                    acc.diagnostics.append(f"error_counter_reset:{key}:{prev}->{value}")
            self._last_error_counters[key] = value


# ---------------------------------------------------------------------------
# 模块级公开入口（与任务书名字一致）
# ---------------------------------------------------------------------------


def push_block(
    state: IngestState,
    block: DecodedBlock | BlockDiagnostic,
    *,
    arrival_ms: float | None = None,
    session_id: str | None = None,
) -> PushResult:
    """``push_block(state, block)`` —— 把解码块推入状态机；见 :meth:`IngestState.push_block`。"""

    if not isinstance(state, IngestState):
        raise IngestContractError("push_block(state, block): state must be an IngestState")
    return state.push_block(block, arrival_ms=arrival_ms, session_id=session_id)


__all__ = [
    "AcceptedChunk",
    "BoxClosure",
    "ChannelState",
    "ClockSegmentState",
    "CoverageBoundary",
    "GapEvent",
    "IngestConfig",
    "IngestState",
    "PathWatermark",
    "PushResult",
    "ResetNotice",
    "expire_pending",
    "push_block",
]


def expire_pending(state: IngestState, *, now_ms: float | None = None) -> PushResult:
    """``expire_pending(state)`` 的模块级别名。"""

    if not isinstance(state, IngestState):
        raise IngestContractError("expire_pending(state): state must be an IngestState")
    return state.expire_pending(now_ms=now_ms)
