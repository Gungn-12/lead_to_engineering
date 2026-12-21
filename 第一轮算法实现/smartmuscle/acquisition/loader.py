"""A02 数据接入：``load_session(source)`` 与三路输入 (CSV / 串口日志 / replay JSON)。

数据实物（D = ``05_训练数据与评估/五动作成品数据与评估``）:

* ``D/场次索引.csv``：utf-8-sig；``subject, exercise, ... raw_emg, raw_imu,
  raw_flex, device_reencoded, replay`` 相对 D 定位 100 场。
* 三路 CSV 的表头固定（见本模块 ``CSV_HEADERS``）；时间列都是 ``t_ms``，
  是**会话毫秒**，不是设备 µs。
* ``device_reencoded.log``：每行一条 ``SMB1:<base64>`` 文本，**只**解一层。
* ``replay.json``：``schema="smartmuscle.raw.v1"``；``packets[i].base64`` 解成
  串口文本**字节流**，再按换行切完整 SMB1 行，然后才做第二层 Base64。

三个入口都返回同一种 :class:`LoadedSession`（``streams`` 是原生、未滤波的
物理量；SMB1 路径同时保存 ``raw`` 原码）。``load_session(..., mode="csv")``
只有会话时间，没有设备 µs/clock（如实为 ``None``，不伪造设备时间）。
"""

from __future__ import annotations

import csv
import hashlib
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .clock import ClockFit, fit_clock
from .errors import SessionFormatError
from .protocol import (
    ACCEL_UNIT,
    EMG_UNIT,
    FLEX_UNIT,
    GYRO_UNIT,
    IMU_AXIS_NAMES_9,
    IMU_UNITS_9,
    MAG_UNIT,
    BlockDiagnostic,
    DecodedBlock,
    decode_replay_file,
    decode_serial_log,
)
from .state import CoverageBoundary, GapEvent, IngestConfig, IngestState

CSV_HEADERS: dict[str, tuple[str, ...]] = {
    "emg": ("t_ms", "emg_uV"),
    "imu": ("t_ms", "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s", "mx_uT", "my_uT", "mz_uT"),
    "flex": ("t_ms", "flex_adc"),
}
CSV_UNITS: dict[str, tuple[str, ...]] = {
    "emg": (EMG_UNIT,),
    "imu": IMU_UNITS_9,
    "flex": (FLEX_UNIT,),
}
CSV_AXIS_NAMES: dict[str, tuple[str, ...]] = {
    "emg": ("emg_uV",),
    "imu": IMU_AXIS_NAMES_9,
    "flex": ("flex_adc",),
}
CSV_NOMINAL_FS_HZ: dict[str, float] = {"emg": 500.0, "imu": 100.0, "flex": 50.0}
CHANNEL_MODALITY = {"emg": "emg", "imu": "imu", "flex": "flex"}
INDEX_REQUIRED_COLUMNS = (
    "subject",
    "exercise",
    "raw_emg",
    "raw_imu",
    "raw_flex",
    "device_reencoded",
    "replay",
)


@dataclass(frozen=True)
class SessionSource:
    """一个场次的来源路径（来自 ``场次索引.csv`` 一行或其等价 Mapping）。"""

    subject: str
    exercise: str
    raw_emg: Path
    raw_imu: Path
    raw_flex: Path
    device_reencoded: Path | None = None
    replay: Path | None = None
    index_row: int | None = None
    index_meta: Mapping[str, Any] = field(default_factory=dict)

    @property
    def session_id(self) -> str:
        return f"{self.subject}:{self.exercise}"

    def path_map(self) -> dict[str, str]:
        out = {
            "raw_emg": str(self.raw_emg),
            "raw_imu": str(self.raw_imu),
            "raw_flex": str(self.raw_flex),
        }
        if self.device_reencoded is not None:
            out["device_reencoded"] = str(self.device_reencoded)
        if self.replay is not None:
            out["replay"] = str(self.replay)
        return out


def _resolve(path_text: str | Path, root: Path | None) -> Path:
    p = Path(path_text)
    if not p.is_absolute() and root is not None:
        p = root / p
    return p


def load_index(index_csv: str | Path, *, data_root: str | Path | None = None) -> tuple[SessionSource, ...]:
    """读 ``场次索引.csv``（utf-8-sig），按原行序返回 :class:`SessionSource`。

    ``data_root`` 缺省为索引文件所在目录（索引里的相对路径相对 D）。
    不做网络、不改文件；不检查文件存在性（由 :func:`load_session` / audit 报）。
    """

    index_path = Path(index_csv)
    root = Path(data_root) if data_root is not None else index_path.parent
    with index_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise SessionFormatError("index_empty", f"{index_path} has no header")
        missing = [c for c in INDEX_REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing:
            raise SessionFormatError(
                "index_missing_columns", f"{index_path} missing columns: {missing}"
            )
        out: list[SessionSource] = []
        for i, row in enumerate(reader):
            out.append(
                SessionSource(
                    subject=row["subject"],
                    exercise=row["exercise"],
                    raw_emg=_resolve(row["raw_emg"], root),
                    raw_imu=_resolve(row["raw_imu"], root),
                    raw_flex=_resolve(row["raw_flex"], root),
                    device_reencoded=_resolve(row["device_reencoded"], root),
                    replay=_resolve(row["replay"], root),
                    index_row=i,
                    index_meta=dict(row),
                )
            )
    return tuple(out)


def _coerce_source(source: Any, data_root: str | Path | None) -> SessionSource:
    if isinstance(source, SessionSource):
        return source
    root = Path(data_root) if data_root is not None else None
    if isinstance(source, Mapping):
        for key in ("raw_emg", "raw_imu", "raw_flex"):
            if key not in source:
                raise SessionFormatError("source_missing_path", f"source mapping lacks {key!r}")
        subject = str(source.get("subject", "unknown"))
        exercise = str(source.get("exercise", "unknown"))
        rec = source.get("device_reencoded")
        rp = source.get("replay")
        meta = {k: v for k, v in source.items() if k not in {"raw_emg", "raw_imu", "raw_flex", "device_reencoded", "replay"}}
        return SessionSource(
            subject=subject,
            exercise=exercise,
            raw_emg=_resolve(source["raw_emg"], root),
            raw_imu=_resolve(source["raw_imu"], root),
            raw_flex=_resolve(source["raw_flex"], root),
            device_reencoded=_resolve(rec, root) if rec else None,
            replay=_resolve(rp, root) if rp else None,
            index_row=None,
            index_meta=meta,
        )
    if isinstance(source, (str, Path)):
        p = Path(source)
        if p.is_dir():
            emg = p / "emg.csv"
            imu = p / "imu.csv"
            flex = p / "flex.csv"
            if emg.exists() and imu.exists() and flex.exists():
                log = p / "device_reencoded.log"
                replay = p / "replay.json"
                return SessionSource(
                    subject="unknown",
                    exercise="unknown",
                    raw_emg=emg,
                    raw_imu=imu,
                    raw_flex=flex,
                    device_reencoded=log if log.exists() else None,
                    replay=replay if replay.exists() else None,
                )
        raise SessionFormatError(
            "unsupported_source",
            "load_session(source) accepts a SessionSource, an index row mapping, "
            "or a directory containing emg.csv/imu.csv/flex.csv",
        )
    raise SessionFormatError(
        "unsupported_source", f"unsupported source type {type(source).__name__}"
    )


# ---------------------------------------------------------------------------
# Native stream
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NativeStream:
    """一个通道的**原生、未滤波**样本（物理量 + 可选原码）。

    * ``values``：emg/flex 为数值元组；imu 为每样本一个元组（6 或 9 轴，按
      实际块）。``raw`` 同形（CSV 路径为 ``None``，不做反推原码）。
    * ``seq``：设备序号（SMB1 路径）；CSV 路径没有设备序号，用占位 ordinal
      （= ``sample_index``），不得当设备 sequence。``sample_index`` 为该
      stream grid 从 0 开始的样本下标（A01 SignalSlice/Gap 语义）。
    * ``continuity_ids``：每样本所属 continuity（缺口/重置后换 id）。
    * ``warmup``：每样本预热掩码（恢复后为 True；无恢复证据时全 False）。
    * 不包含动作名、目录、计划值；推理请用 ``LoadedSession.inference_view()``。
    """

    channel: str
    sample_rate_hz: float
    axes: int
    axis_names: tuple[str, ...]
    units: tuple[str, ...]
    seq: tuple[int, ...]
    sample_index: tuple[int, ...]
    t_device_us: tuple[int, ...] | None
    t_session_ms: tuple[float, ...]
    values: tuple
    raw: tuple | None
    continuity_ids: tuple[str, ...]
    warmup: tuple[bool, ...]
    stream_id: str
    clock_segment_id: str | None
    filtered: bool = False
    seq_source: str = "smb1_sequence"

    def __len__(self) -> int:
        return len(self.t_session_ms)

    def sample_values(self, k: int) -> Any:
        v = self.values[k]
        return v

    def sample_raw(self, k: int) -> Any:
        if self.raw is None:
            return None
        return self.raw[k]

    def slice_arrays(self, start: int, end: int) -> dict[str, Any]:
        """半开样本切片（不复制含义不明的数据之外的东西）。"""

        if not (0 <= start <= end <= len(self)):
            raise ValueError("invalid sample slice")
        return {
            "seq": self.seq[start:end],
            "sample_index": self.sample_index[start:end],
            "t_session_ms": self.t_session_ms[start:end],
            "values": self.values[start:end],
            "raw": None if self.raw is None else self.raw[start:end],
            "continuity_ids": self.continuity_ids[start:end],
            "warmup": self.warmup[start:end],
        }


@dataclass(frozen=True)
class InferenceView:
    """给推理器的去标签视图：无 subject/exercise/路径/计划字段，session_id 匿名。

    匿名 token 是 (subject, exercise) 的 SHA-256 截断——它不是强隐私保证
    （100 个组合可被枚举），只是把文本类别/目录从推理输入里拿掉。
    """

    session_id: str
    streams: Mapping[str, NativeStream]
    clock: ClockFit | None

    def summary(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "streams": {k: len(v) for k, v in self.streams.items()},
            "clock": self.clock.to_dict() if self.clock is not None else None,
        }


def opaque_session_id(subject: str, exercise: str) -> str:
    digest = hashlib.sha256(f"smartmuscle.a02.session:{subject}:{exercise}".encode("utf-8")).hexdigest()
    return "sess-" + digest[:16]


@dataclass(frozen=True)
class LoadedSession:
    """``load_session`` 的返回对象（单场、一个模式）。

    ``clock``：CSV 路径为 None（只有会话 t_ms）；log/replay 路径为拟合出的
    :class:`ClockFit`（device µs ↔ session ms）。``clock_segments`` 是摘要一致。
    ``sources`` / ``index_meta`` 含目录与标签，**仅**给数据管理/评估使用；推理
    请调用 :meth:`inference_view`。
    """

    session_id: str
    subject: str
    exercise: str
    source_kind: str
    streams: Mapping[str, NativeStream]
    clock: ClockFit | None
    clock_segments: tuple[dict[str, Any], ...]
    gaps: tuple[GapEvent, ...]
    diagnostics: tuple[str, ...]
    coverage: Mapping[str, CoverageBoundary]
    source_paths: Mapping[str, str] = field(default_factory=dict)
    index_meta: Mapping[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    block_count: int | None = None

    def channel(self, name: str) -> NativeStream:
        return self.streams[name]

    @property
    def sample_counts(self) -> dict[str, int]:
        return {k: len(v) for k, v in self.streams.items()}

    def summary(self) -> dict[str, Any]:
        streams: dict[str, Any] = {}
        for name, s in self.streams.items():
            streams[name] = {
                "samples": len(s),
                "sample_rate_hz": s.sample_rate_hz,
                "axes": s.axes,
                "units": list(s.units),
                "first_t_ms": s.t_session_ms[0] if len(s) else None,
                "last_t_ms": s.t_session_ms[-1] if len(s) else None,
                "first_t_device_us": (s.t_device_us[0] if s.t_device_us is not None and len(s) else None),
                "last_t_device_us": (s.t_device_us[-1] if s.t_device_us is not None and len(s) else None),
                "first_seq": s.seq[0] if len(s) else None,
                "last_seq": s.seq[-1] if len(s) else None,
                "continuities": sorted(set(s.continuity_ids)),
                "warmup_true": int(sum(s.warmup)),
                "raw_present": s.raw is not None,
                "stream_id": s.stream_id,
            }
        return {
            "session_id": self.session_id,
            "subject": self.subject,
            "exercise": self.exercise,
            "source_kind": self.source_kind,
            "sample_counts": self.sample_counts,
            "block_count": self.block_count,
            "streams": streams,
            "clock": self.clock.to_dict() if self.clock is not None else None,
            "clock_segments": list(self.clock_segments),
            "gap_count": len(self.gaps),
            "gaps": [g.to_dict() for g in self.gaps],
            "diagnostic_count": len(self.diagnostics),
            "diagnostics": list(self.diagnostics[:50]),
            "coverage": {
                k: {
                    "coverage_right_ms": v.coverage_right_ms,
                    "available_at_ms": v.available_at_ms,
                    "continuity_id": v.continuity_id,
                    "first_sample_index": v.first_sample_index,
                    "sample_count": v.sample_count,
                }
                for k, v in self.coverage.items()
            },
            "notes": list(self.notes),
        }

    def inference_view(self) -> InferenceView:
        """返回去标签的推理视图（匿名 session_id、匿名 stream/continuity id）。

        不含 subject/exercise、源文件路径、index_meta（set/rep/RPE 等计划或
        标签）或任何 ``windows.csv`` 计划边界。原始数值/时间/warmup 原样保留。
        """

        token = opaque_session_id(self.subject, self.exercise)
        old_to_new: dict[str, str] = {}
        for name, s in self.streams.items():
            for cid in s.continuity_ids:
                if cid not in old_to_new:
                    old_to_new[cid] = f"{token}:{name}:c{len(old_to_new)}"
        remapped: dict[str, NativeStream] = {}
        for name, s in self.streams.items():
            remapped[name] = replace(
                s,
                stream_id=f"{token}:{name}:s",
                clock_segment_id=None if s.clock_segment_id is None else f"{token}:clock",
                continuity_ids=tuple(old_to_new[c] for c in s.continuity_ids),
            )
        return InferenceView(session_id=token, streams=remapped, clock=self.clock)


# ---------------------------------------------------------------------------
# CSV 读取
# ---------------------------------------------------------------------------


def _read_csv_channel(path: Path, channel: str) -> tuple[tuple[float, ...], tuple]:
    expected = CSV_HEADERS[channel]
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            try:
                header = next(reader)
            except StopIteration:
                raise SessionFormatError("empty_csv", f"{path} has no header") from None
            if tuple(h.strip() for h in header) != expected:
                raise SessionFormatError(
                    "csv_header_mismatch",
                    f"{path}: expected header {expected}, got {tuple(header)}",
                )
            times: list[float] = []
            rows: list = []
            for lineno, row in enumerate(reader, start=2):
                if not row or all(not c.strip() for c in row):
                    continue
                if len(row) != len(expected):
                    raise SessionFormatError(
                        "csv_row_width", f"{path}:{lineno}: expected {len(expected)} columns, got {len(row)}"
                    )
                try:
                    t = float(row[0])
                except ValueError as exc:
                    raise SessionFormatError(
                        "csv_bad_time", f"{path}:{lineno}: t_ms is not numeric: {row[0]!r}"
                    ) from exc
                if not math.isfinite(t):
                    raise SessionFormatError("csv_non_finite", f"{path}:{lineno}: non-finite t_ms")
                times.append(t)
                nums = []
                for cell in row[1:]:
                    try:
                        v = float(cell)
                    except ValueError as exc:
                        raise SessionFormatError(
                            "csv_bad_number", f"{path}:{lineno}: not numeric: {cell!r}"
                        ) from exc
                    if not math.isfinite(v):
                        raise SessionFormatError("csv_non_finite", f"{path}:{lineno}: non-finite value")
                    nums.append(v)
                if channel == "imu":
                    rows.append(tuple(nums))
                elif channel == "flex":
                    # FLEX 原始 ADC 是整数；不接受被粉饰成小数的 ADC。
                    iv = int(nums[0])
                    if float(iv) != nums[0]:
                        raise SessionFormatError(
                            "flex_non_integer", f"{path}:{lineno}: flex_adc must be an integer ADC code"
                        )
                    rows.append(iv)
                else:
                    rows.append(nums[0])
    except FileNotFoundError as exc:
        raise SessionFormatError("csv_missing", f"missing CSV file: {path}") from exc
    return tuple(times), tuple(rows)


def _csv_grid_info(t_ms: Sequence[float], channel: str) -> dict[str, Any]:
    """验证网格/实测频率，返回每相邻点周期与异常。

    返回 ``{"ok","fs_nominal","fs_measured","period_ms","dt_issues":[...]}``。
    只接受严格递增且间距为标称周期的网格；否则抛 SessionFormatError。
    """

    nominal = CSV_NOMINAL_FS_HZ[channel]
    period = 1000.0 / nominal
    n = len(t_ms)
    if n < 2:
        return {
            "ok": True,
            "fs_nominal": nominal,
            "fs_measured": None,
            "period_ms": period,
            "issues": [],
        }
    span = t_ms[-1] - t_ms[0]
    fs_measured = (n - 1) * 1000.0 / span if span > 0 else None
    issues: list[tuple[int, float]] = []
    for i in range(1, n):
        d = t_ms[i] - t_ms[i - 1]
        if abs(d - period) > 1e-6:
            issues.append((i, d))
    if issues:
        raise SessionFormatError(
            "csv_time_grid",
            f"{channel}: t_ms grid has {len(issues)} spacing violations (first at index "
            f"{issues[0][0]}, dt={issues[0][1]} ms; expected {period} ms)",
        )
    if fs_measured is None or abs(fs_measured - nominal) / nominal > 1e-6:
        raise SessionFormatError(
            "csv_fs_mismatch",
            f"{channel}: measured fs {fs_measured!r} Hz does not match nominal {nominal} Hz",
        )
    return {
        "ok": True,
        "fs_nominal": nominal,
        "fs_measured": fs_measured,
        "period_ms": period,
        "issues": issues,
    }


def _load_csv_session(source: SessionSource, config: IngestConfig) -> LoadedSession:
    streams: dict[str, NativeStream] = {}
    coverage: dict[str, CoverageBoundary] = {}
    notes = [
        "CSV path: t_ms is session time directly; no device microseconds and no clock_segment.",
        "CSV path has no raw ADC codes for EMG/IMU; raw=None (physical CSV is authoritative).",
        "CSV path has no filter state/warmup evidence; warmup flags are all False.",
    ]
    for channel in ("emg", "imu", "flex"):
        path = {"emg": source.raw_emg, "imu": source.raw_imu, "flex": source.raw_flex}[channel]
        t_ms, values = _read_csv_channel(path, channel)
        info = _csv_grid_info(t_ms, channel)
        n = len(t_ms)
        sid = f"{source.session_id}:{channel}:csv"
        cid = f"{source.session_id}:{channel}:csv-c1"
        streams[channel] = NativeStream(
            channel=channel,
            sample_rate_hz=float(info["fs_measured"] or CSV_NOMINAL_FS_HZ[channel]),
            axes=1 if channel != "imu" else 9,
            axis_names=CSV_AXIS_NAMES[channel],
            units=CSV_UNITS[channel],
            seq=tuple(range(n)),
            sample_index=tuple(range(n)),
            t_device_us=None,
            t_session_ms=t_ms,
            values=values,
            raw=None,
            continuity_ids=(cid,) * n,
            warmup=(False,) * n,
            stream_id=sid,
            clock_segment_id=None,
            filtered=False,
            seq_source="csv_ordinal",
        )
        # 覆盖右界：CSV 只有会话网格。按同一“N 个样本的右开边界”约定：
        right = (t_ms[0] + n * 1000.0 / CSV_NOMINAL_FS_HZ[channel]) if n else None
        coverage[channel] = CoverageBoundary(
            channel=channel,
            stream_id=sid,
            clock_segment_id="",
            continuity_id=cid,
            first_sample_index=0,
            sample_count=n,
            coverage_right_ms=float(right) if right is not None else float("nan"),
            available_at_ms=float(right) if right is not None else float("nan"),
            availability_basis="session_grid_csv_no_device_clock",
        )
        if n != (CSV_NOMINAL_FS_HZ[channel] * 360.0):
            notes.append(f"{channel}: sample_count {n} != nominal 360s grid")

    return LoadedSession(
        session_id=source.session_id,
        subject=source.subject,
        exercise=source.exercise,
        source_kind="csv",
        streams=streams,
        clock=None,
        clock_segments=(),
        gaps=(),
        diagnostics=(),
        coverage=coverage,
        source_paths=source.path_map(),
        index_meta=dict(source.index_meta),
        notes=tuple(notes),
        block_count=None,
    )


# ---------------------------------------------------------------------------
# 线路径（log/replay）→ 统一 aggregation
# ---------------------------------------------------------------------------


def _read_emg_time_column(source: SessionSource) -> tuple[float, ...]:
    """只读 EMG CSV 的 t_ms 列（用于给 wire 路径拟合 session 时间）。"""

    t, _ = _read_csv_channel(source.raw_emg, "emg")
    return t


def _fit_wire_clock(
    blocks: Sequence[DecodedBlock],
    emg_times: Sequence[float],
) -> tuple[ClockFit, str]:
    """用 EMG 块首序号 ↔ CSV t_ms 配对拟合；逐块奇偶做拟合/独立验证分割。

    这些是同一场重编码数据的**留出时间戳**，不是独立物理同步实验，
    所以返回 note 明确这一点（不把它冒充同步精度实测）。
    """

    pairs: list[tuple[int, float]] = []
    validation: list[tuple[int, float]] = []
    emg_blocks = [b for b in blocks if b.channel("emg") is not None]
    for i, b in enumerate(emg_blocks):
        ch = b.channels["emg"]
        if ch.seq_start + ch.sample_count > len(emg_times):
            continue
        pair = (int(ch.t0_us), float(emg_times[ch.seq_start]))
        if i % 2 == 0:
            pairs.append(pair)
        else:
            validation.append(pair)
    if len(pairs) < 2:
        raise SessionFormatError(
            "clock_fit_insufficient",
            f"need >=2 emg block-start pairs to fit clock, got {len(pairs)}",
        )
    fit = fit_clock(
        pairs,
        t_device_unit="us",
        t_session_unit="ms",
        validation_pairs=validation if validation else None,
    )
    note = (
        "Clock fitted on even EMG block starts vs CSV t_ms; odd block starts held out as "
        "validation. These are re-encoded timestamps from the same recording, NOT an "
        "independent physical clock-synchronisation measurement."
    )
    return fit, note


def _aggregate_native_stream(channel: str, chunks: Sequence[Any], *, notes: list[str]) -> NativeStream | None:
    if not chunks:
        return None
    # 展开为逐样本数组。
    seq: list[int] = []
    sample_index: list[int] = []
    t_dev: list[int] = []
    t_ses: list[float] = []
    values: list = []
    raw: list = []
    cont: list[str] = []
    warm: list[bool] = []
    stream_ids: list[str] = []
    units_first = tuple(chunks[0].units)
    axes_first = int(chunks[0].axes)
    mixed_axes = False
    for c in chunks:
        cnt = c.sample_count
        seq.extend((c.seq_start + k) & 0xFFFFFFFF for k in range(cnt))
        sample_index.extend(range(c.sample_index_start, c.sample_index_start + cnt))
        t_dev.extend(int(x) for x in c.t_device_us)
        t_ses.extend(float(x) for x in c.t_session_ms)
        if channel == "imu":
            ax = c.axes
            if ax != axes_first:
                mixed_axes = True
            for k in range(cnt):
                values.append(tuple(c.values[k * ax : (k + 1) * ax]))
                raw.append(tuple(c.raw[k * ax : (k + 1) * ax]))
        else:
            values.extend(c.values)
            raw.extend(c.raw)
        cont.extend([c.continuity_id] * cnt)
        warm.extend(c.warmup)
        stream_ids.extend([c.stream_id] * cnt)

    if mixed_axes:
        notes.append(f"{channel}: mixed IMU axes across blocks; per-sample tuples kept as-is")
    unique_streams = list(dict.fromkeys(stream_ids))
    units = units_first if not mixed_axes else tuple(chunks[0].units)

    return NativeStream(
        channel=channel,
        sample_rate_hz=float(chunks[0].fs_hz),
        axes=axes_first,
        axis_names=CSV_AXIS_NAMES[channel][:axes_first] if channel == "imu" else CSV_AXIS_NAMES[channel],
        units=units,
        seq=tuple(seq),
        sample_index=tuple(sample_index),
        t_device_us=tuple(t_dev),
        t_session_ms=tuple(t_ses),
        values=tuple(values),
        raw=tuple(raw),
        continuity_ids=tuple(cont),
        warmup=tuple(warm),
        stream_id=unique_streams[0],
        clock_segment_id=chunks[0].clock_segment_id,
        filtered=False,
        seq_source="smb1_sequence",
    )


def _load_wire_session(
    source: SessionSource,
    *,
    mode: str,
    config: IngestConfig,
    prefitted_clock: ClockFit | None,
) -> LoadedSession:
    if mode == "log":
        if source.device_reencoded is None:
            raise SessionFormatError("missing_log", f"{source.session_id}: no device_reencoded path")
        decoded = decode_serial_log(source.device_reencoded)
    else:
        if source.replay is None:
            raise SessionFormatError("missing_replay", f"{source.session_id}: no replay path")
        decoded = decode_replay_file(source.replay)

    notes: list[str] = []
    if mode == "replay":
        notes.append(
            "Replay: packets[].base64 -> serial text bytes -> newline split (residual kept across "
            "fragments) -> SMB1 line -> second base64 -> CRC/binary fields."
        )
    diags: list[str] = [f"{d.code}: {d.detail}" for d in decoded.diagnostics]
    if decoded.trailing_residual_bytes:
        diags.append(f"trailing_residual_bytes={decoded.trailing_residual_bytes}")

    blocks = list(decoded.blocks)
    if prefitted_clock is None:
        emg_times = _read_emg_time_column(source)
        clock, note = _fit_wire_clock(blocks, emg_times)
        notes.append(note)
    else:
        clock = prefitted_clock
        notes.append("Clock supplied by caller; no fit performed.")
    if not clock.sync_accuracy_known:
        notes.append(
            "No independent validation points -> validation_error_bound_ms=None; "
            "can_order() returns indeterminate by design."
        )

    state = IngestState(
        session_id=source.session_id,
        device_id=f"{source.session_id}:device",
        clock=clock,
        config=config,
    )
    chunks_by_channel: dict[str, list[Any]] = {"emg": [], "imu": [], "flex": []}
    for b in blocks:
        res = state.push_block(b)
        for c in res.accepted:
            chunks_by_channel[c.channel].append(c)
    # validated clock range: whole-session session-time span
    streams: dict[str, NativeStream] = {}
    for channel in ("emg", "imu", "flex"):
        ns = _aggregate_native_stream(channel, chunks_by_channel[channel], notes=notes)
        if ns is not None:
            streams[channel] = ns

    coverage = {}
    for ch in streams:
        cov = state.current_coverage(ch)
        if cov is not None:
            coverage[ch] = cov

    # clock segments summary (usually exactly one)
    clock_segments = []
    for seg in state.clock_segments:
        clock_segments.append(
            {
                "clock_segment_id": seg.clock_segment_id,
                "sequence": seg.sequence,
                "valid_from_ms": seg.valid_from_ms,
                "valid_to_ms": seg.valid_to_ms,
                "closed": seg.closed,
                "clock": seg.clock.to_dict(),
            }
        )
    diagnostics = tuple(diags) + tuple(state.diagnostics)
    return LoadedSession(
        session_id=source.session_id,
        subject=source.subject,
        exercise=source.exercise,
        source_kind=mode,
        streams=streams,
        clock=clock,
        clock_segments=tuple(clock_segments),
        gaps=state.gaps,
        diagnostics=diagnostics,
        coverage=coverage,
        source_paths=source.path_map(),
        index_meta=dict(source.index_meta),
        notes=tuple(notes),
        block_count=len(blocks),
    )


def load_session(
    source: Any,
    *,
    mode: str = "csv",
    data_root: str | Path | None = None,
    config: IngestConfig | None = None,
    clock: ClockFit | None = None,
) -> LoadedSession:
    """读取一场的**原生**三路流（不滤波、不换算 FLEX 毫米、不去伪迹）。

    参数
    ----
    source
        :class:`SessionSource`（``load_index`` 产生）、含路径字段的 Mapping
        （``场次索引.csv`` 的一行，相对 ``data_root``），或含 emg/imu/flex.csv 的目录。
    mode
        ``"csv"``（默认；精确物理量，会话 t_ms，无设备时钟）|
        ``"log"``（``device_reencoded.log`` 文本行）|
        ``"replay"``（``replay.json`` 的 smartmuscle.raw.v1）。
    data_root
        解析 Mapping 相对路径的根（CSV 索引行默认相对 D）。
    config
        :class:`IngestConfig`（warmup_ms / reorder 窗口等，示例默认见 configs/A02）。
    clock
        仅 wire 模式可用的已拟合 ClockFit；不给则用 EMG 块首 ↔ CSV t_ms 留出拟合。

    返回 :class:`LoadedSession`。错误：缺文件/CSV 表头/网格不符/坏 replay
    会抛 :class:`SessionFormatError`；坏 SMB1 行进入 ``diagnostics`` 而不会
    伪装成样本。
    """

    if mode not in ("csv", "log", "replay"):
        raise SessionFormatError("unknown_mode", f"mode must be csv/log/replay, got {mode!r}")
    src = _coerce_source(source, data_root)
    cfg = config or IngestConfig()
    if mode == "csv":
        return _load_csv_session(src, cfg)
    return _load_wire_session(src, mode=mode, config=cfg, prefitted_clock=clock)


__all__ = [
    "CSV_AXIS_NAMES",
    "CSV_HEADERS",
    "CSV_NOMINAL_FS_HZ",
    "CSV_UNITS",
    "InferenceView",
    "LoadedSession",
    "NativeStream",
    "SessionSource",
    "load_index",
    "load_session",
    "opaque_session_id",
]
