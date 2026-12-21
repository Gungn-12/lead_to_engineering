"""SMB1 v1 串口块解码：文本行 → 字段 → 原码 / 物理量。

边界
----
* 只解码与校验，**不**做缺口判定、滤波、重采样或时间同步；这些在
  :mod:`smartmuscle.acquisition.state` / :mod:`smartmuscle.acquisition.clock`。
* 物理换算严格按 W/SMB1_PROTOCOL.md 与任务书 §6 的常数；
  FLEX 只保留 ADS1294 原始 ADC 码，**不**换算成毫米/围度。
* CRC16-CCITT：初值 0xFFFF，多项式 0x1021，覆盖末尾 CRC 前的所有字节；
  存放顺序为小端 u16（与上游 JS 实现一致）。
* 坏帧抛 :class:`SMB1DecodeError`（``decode_block``）或返回
  :class:`BlockDiagnostic`（``try_decode_block``）；不会返回半个块。
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import struct
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .errors import SMB1DecodeError

SMB1_PREFIX = "SMB1:"
HEADER_BYTES = 48
CRC_BYTES = 2
FLAG_EMG = 1
FLAG_IMU = 2
FLAG_FLEX = 4
FLAG_MAG = 8
KNOWN_FLAGS = FLAG_EMG | FLAG_IMU | FLAG_FLEX | FLAG_MAG
MAX_CHANNEL_SAMPLES = 1000
SUPPORTED_VERSION = 1

#: 物理量换算常数（与 W/SMB1_PROTOCOL.md 一致）
EMG_SCALE_UV_PER_LSB = 400000.0 / 8388607.0
ACCEL_SCALE_M_S2_PER_LSB = 9.80665 / 16384.0
GYRO_SCALE_RAD_S_PER_LSB = math.pi / (131.0 * 180.0)
MAG_SCALE_UT_PER_LSB = 0.15

EMG_UNIT = "uV"
ACCEL_UNIT = "m/s^2"
GYRO_UNIT = "rad/s"
MAG_UNIT = "uT"
FLEX_UNIT = "ADC"

#: 半最低有效位容差：CSV（物理量）与 SMB1 解码值的允许偏差。
EMG_HALF_LSB_UV = EMG_SCALE_UV_PER_LSB / 2.0
ACCEL_HALF_LSB_M_S2 = ACCEL_SCALE_M_S2_PER_LSB / 2.0
GYRO_HALF_LSB_RAD_S = GYRO_SCALE_RAD_S_PER_LSB / 2.0
MAG_HALF_LSB_UT = MAG_SCALE_UT_PER_LSB / 2.0
FLEX_HALF_LSB_ADC = 0.5  # FLEX 无换算；CSV 与解码值应逐点相等

IMU_AXIS_NAMES_9 = (
    "ax_m_s2",
    "ay_m_s2",
    "az_m_s2",
    "gx_rad_s",
    "gy_rad_s",
    "gz_rad_s",
    "mx_uT",
    "my_uT",
    "mz_uT",
)
IMU_AXIS_NAMES_6 = IMU_AXIS_NAMES_9[:6]
IMU_UNITS_9 = (ACCEL_UNIT,) * 3 + (GYRO_UNIT,) * 3 + (MAG_UNIT,) * 3
IMU_UNITS_6 = IMU_UNITS_9[:6]

CHANNEL_ORDER = ("emg", "imu", "flex")
CHANNEL_FLAGS = {"emg": FLAG_EMG, "imu": FLAG_IMU, "flex": FLAG_FLEX}


# ---------------------------------------------------------------------------
# CRC
# ---------------------------------------------------------------------------


def crc16_ccitt(data: bytes | bytearray | memoryview, *, init: int = 0xFFFF, poly: int = 0x1021) -> int:
    """CRC16-CCITT（非反射），逐字节与 W/assets/studio/smartmuscle-protocol.js 同式。"""

    crc = init & 0xFFFF
    for byte in bytes(data):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ poly) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


# ---------------------------------------------------------------------------
# 数据对象
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChannelBlock:
    """一个块中某一个通道的样本。

    ``raw``/``values`` 都是**展平**的：单轴通道按样本顺序；IMU 为
    ``sample_count * axes``。用 :meth:`sample_raw` / :meth:`sample_values`
    取第 k 个样本。
    """

    channel: str
    seq_start: int
    fs_hz: int
    t0_us: int
    sample_count: int
    axes: int
    raw: tuple[int, ...]
    values: tuple[float | int, ...]
    units: tuple[str, ...]

    def sample_raw(self, k: int) -> int | tuple[int, ...]:
        if not 0 <= k < self.sample_count:
            raise IndexError(k)
        if self.axes == 1:
            return self.raw[k]
        return tuple(self.raw[k * self.axes : (k + 1) * self.axes])

    def sample_values(self, k: int) -> float | int | tuple[float | int, ...]:
        if not 0 <= k < self.sample_count:
            raise IndexError(k)
        if self.axes == 1:
            return self.values[k]
        return tuple(self.values[k * self.axes : (k + 1) * self.axes])

    def sample_time_us(self, k: int) -> int | float:
        """逻辑采样时刻（µs）。``fs`` 整除 1e6 时返回 int，否则 float。"""

        if not 0 <= k < self.sample_count:
            raise IndexError(k)
        return sample_time_us(self.t0_us, k, self.fs_hz)

    def sample_times_us(self) -> tuple[int | float, ...]:
        return tuple(sample_time_us(self.t0_us, k, self.fs_hz) for k in range(self.sample_count))


@dataclass(frozen=True)
class DecodedBlock:
    """一条通过全部校验的 SMB1 v1 块。"""

    version: int
    flags: int
    counts: Mapping[str, int]
    rates_hz: Mapping[str, int]
    seq: Mapping[str, int]
    t0_us: int
    spi_errors: int
    imu_errors: int
    dropped_blocks: int
    reserved: int
    mag_valid: bool
    imu_axes: int
    channels: Mapping[str, ChannelBlock]
    crc16: int
    byte_length: int
    warnings: tuple[str, ...] = ()

    @property
    def present_channels(self) -> tuple[str, ...]:
        return tuple(name for name in CHANNEL_ORDER if name in self.channels)

    def channel(self, name: str) -> ChannelBlock | None:
        return self.channels.get(name)

    @property
    def has_mag(self) -> bool:
        return self.mag_valid

    def summary(self) -> dict[str, Any]:
        return {
            "flags": self.flags,
            "counts": dict(self.counts),
            "rates_hz": dict(self.rates_hz),
            "seq": dict(self.seq),
            "t0_us": self.t0_us,
            "spi_errors": self.spi_errors,
            "imu_errors": self.imu_errors,
            "dropped_blocks": self.dropped_blocks,
            "mag_valid": self.mag_valid,
            "imu_axes": self.imu_axes,
            "crc16": self.crc16,
            "byte_length": self.byte_length,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class BlockDiagnostic:
    """一条**没有**通过解码/校验的输入行的诊断；不携带任何样本。"""

    code: str
    detail: str
    line_index: int | None = None
    preview: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "detail": self.detail,
            "line_index": self.line_index,
            "preview": self.preview,
        }


def sample_time_us(t0_us: int, k: int, fs_hz: int) -> int | float:
    """块内第 k 点的**逻辑**采样时刻：``t0_us + k*1e6/fs``。

    采样率为 500/100/50 Hz 时整除 1e6，返回精确 int。其他频率保留
    float（仅逻辑时间，不代表 ADC 实际转换时刻）。
    """

    if fs_hz <= 0:
        raise ValueError(f"fs_hz must be > 0, got {fs_hz}")
    if 1_000_000 % fs_hz == 0:
        return int(t0_us) + k * (1_000_000 // fs_hz)
    return int(t0_us) + k * 1_000_000 / fs_hz


# ---------------------------------------------------------------------------
# 解码
# ---------------------------------------------------------------------------

_HEADER = struct.Struct("<BBHHHHHHHIIIQIII")


def _preview(raw: bytes, limit: int = 96) -> str:
    return raw[:limit].decode("ascii", "replace")


def _unpack_ints(fmt: str, buf: bytes, offset: int) -> tuple[int, ...]:
    size = struct.calcsize(fmt)
    if offset + size > len(buf) - CRC_BYTES:
        raise SMB1DecodeError("payload_length_mismatch", "payload ends before declared sample counts")
    return struct.unpack_from(fmt, buf, offset)


def decode_block(line: str | bytes | bytearray | memoryview) -> DecodedBlock:
    """严格解码一条 ``SMB1:<base64>`` 文本行；任何异常都抛 :class:`SMB1DecodeError`。

    该函数**无状态**。通过校验后返回 :class:`DecodedBlock`；调用方可以把
    损坏行交给 :func:`try_decode_block` 得到 :class:`BlockDiagnostic`，
    再交给 ``push_block(state, diagnostic)`` 计诊断（不推进游标）。
    """

    if isinstance(line, str):
        raw = line.encode("utf-8")
    elif isinstance(line, (bytes, bytearray, memoryview)):
        raw = bytes(line)
    else:
        raise TypeError(f"line must be str or bytes, got {type(line).__name__}")
    preview = _preview(raw)
    stripped = raw.strip()
    if not stripped:
        raise SMB1DecodeError("empty_line", "empty SMB1 line", preview=preview)
    if not stripped.startswith(SMB1_PREFIX.encode("ascii")):
        raise SMB1DecodeError("bad_prefix", "line does not start with ASCII 'SMB1:'", preview=preview)
    payload_text = stripped[len(SMB1_PREFIX) :].strip()
    if not payload_text:
        raise SMB1DecodeError("empty_payload", "SMB1 line has no base64 payload", preview=preview)

    try:
        buf = base64.b64decode(payload_text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SMB1DecodeError("bad_base64", f"payload is not valid base64: {exc}", preview=preview) from exc

    if len(buf) < HEADER_BYTES + CRC_BYTES:
        raise SMB1DecodeError(
            "too_short",
            f"SMB1 binary is {len(buf)} bytes; need at least {HEADER_BYTES + CRC_BYTES}",
            preview=preview,
        )

    (
        version,
        flags,
        emg_count,
        imu_count,
        flex_count,
        emg_fs,
        imu_fs,
        flex_fs,
        reserved,
        emg_seq,
        imu_seq,
        flex_seq,
        t0_us,
        spi_errors,
        imu_errors,
        dropped_blocks,
    ) = _HEADER.unpack_from(buf, 0)

    if version != SUPPORTED_VERSION:
        raise SMB1DecodeError(
            "unsupported_version",
            f"SMB1 version {version} is not supported (only v{SUPPORTED_VERSION})",
            preview=preview,
        )
    unknown_flags = flags & ~KNOWN_FLAGS
    if unknown_flags:
        raise SMB1DecodeError(
            "unknown_flag_bits",
            f"SMB1 flags has unknown bits 0x{unknown_flags:02x} (known mask 0x{KNOWN_FLAGS:02x})",
            preview=preview,
        )

    counts = {"emg": emg_count, "imu": imu_count, "flex": flex_count}
    rates = {"emg": emg_fs, "imu": imu_fs, "flex": flex_fs}
    seqs = {"emg": emg_seq, "imu": imu_seq, "flex": flex_seq}
    warnings: list[str] = []

    for name, count in counts.items():
        if count > MAX_CHANNEL_SAMPLES:
            raise SMB1DecodeError(
                "sample_count_limit",
                f"{name} sample count {count} exceeds limit {MAX_CHANNEL_SAMPLES}",
                preview=preview,
            )
        flag_set = bool(flags & CHANNEL_FLAGS[name])
        if count > 0 and not flag_set:
            raise SMB1DecodeError(
                "flag_count_mismatch",
                f"{name} has {count} samples but its channel flag is not set",
                preview=preview,
            )
        if count == 0 and flag_set:
            warnings.append(f"flag_without_samples:{name}")
        if count > 0 and rates[name] == 0:
            raise SMB1DecodeError(
                "zero_sample_rate",
                f"{name} declares {count} samples but sample rate 0",
                preview=preview,
            )

    imu_axes = 9 if (flags & FLAG_MAG) else 6
    expected_length = (
        HEADER_BYTES + emg_count * 4 + imu_count * imu_axes * 2 + flex_count * 4 + CRC_BYTES
    )
    if len(buf) != expected_length:
        raise SMB1DecodeError(
            "length_mismatch",
            f"SMB1 length {len(buf)} does not match declared counts (expected {expected_length})",
            preview=preview,
        )

    stored_crc = int.from_bytes(buf[-CRC_BYTES:], "little")
    computed_crc = crc16_ccitt(buf[:-CRC_BYTES])
    if stored_crc != computed_crc:
        raise SMB1DecodeError(
            "crc_mismatch",
            f"SMB1 CRC mismatch: stored 0x{stored_crc:04x} != computed 0x{computed_crc:04x}",
            preview=preview,
        )

    if reserved != 0:
        warnings.append("reserved_nonzero")

    offset = HEADER_BYTES
    channels: dict[str, ChannelBlock] = {}

    if emg_count:
        raws = _unpack_ints(f"<{emg_count}i", buf, offset)
        offset += emg_count * 4
        values = tuple(int(v) * EMG_SCALE_UV_PER_LSB for v in raws)
        channels["emg"] = ChannelBlock(
            channel="emg",
            seq_start=emg_seq,
            fs_hz=emg_fs,
            t0_us=t0_us,
            sample_count=emg_count,
            axes=1,
            raw=tuple(raws),
            values=values,
            units=(EMG_UNIT,),
        )

    if imu_count:
        n_raw = imu_count * imu_axes
        flat = _unpack_ints(f"<{n_raw}h", buf, offset)
        offset += n_raw * 2
        values_imu: list[float] = []
        for k in range(imu_count):
            base = k * imu_axes
            ax, ay, az = flat[base], flat[base + 1], flat[base + 2]
            gx, gy, gz = flat[base + 3], flat[base + 4], flat[base + 5]
            values_imu.extend(
                (
                    ax * ACCEL_SCALE_M_S2_PER_LSB,
                    ay * ACCEL_SCALE_M_S2_PER_LSB,
                    az * ACCEL_SCALE_M_S2_PER_LSB,
                    gx * GYRO_SCALE_RAD_S_PER_LSB,
                    gy * GYRO_SCALE_RAD_S_PER_LSB,
                    gz * GYRO_SCALE_RAD_S_PER_LSB,
                )
            )
            if imu_axes == 9:
                values_imu.extend(
                    (
                        flat[base + 6] * MAG_SCALE_UT_PER_LSB,
                        flat[base + 7] * MAG_SCALE_UT_PER_LSB,
                        flat[base + 8] * MAG_SCALE_UT_PER_LSB,
                    )
                )
        channels["imu"] = ChannelBlock(
            channel="imu",
            seq_start=imu_seq,
            fs_hz=imu_fs,
            t0_us=t0_us,
            sample_count=imu_count,
            axes=imu_axes,
            raw=tuple(flat),
            values=tuple(values_imu),
            units=IMU_UNITS_9 if imu_axes == 9 else IMU_UNITS_6,
        )

    if flex_count:
        raws = _unpack_ints(f"<{flex_count}i", buf, offset)
        offset += flex_count * 4
        channels["flex"] = ChannelBlock(
            channel="flex",
            seq_start=flex_seq,
            fs_hz=flex_fs,
            t0_us=t0_us,
            sample_count=flex_count,
            axes=1,
            raw=tuple(raws),
            values=tuple(raws),  # 保留 ADC 原码，不做 mm 换算
            units=(FLEX_UNIT,),
        )

    if offset != len(buf) - CRC_BYTES:  # pragma: no cover - length check above guarantees
        raise SMB1DecodeError(
            "payload_length_mismatch",
            f"decoded payload ends at {offset}, expected {len(buf) - CRC_BYTES}",
            preview=preview,
        )

    # 同一块中同时出现的通道，名义块时长应一致（不一致时记 warning）。
    durations = {
        name: Fraction(ch.sample_count * 1_000_000, ch.fs_hz)
        for name, ch in channels.items()
    }
    if len(set(durations.values())) > 1:
        warnings.append("block_duration_mismatch")

    return DecodedBlock(
        version=version,
        flags=flags,
        counts=counts,
        rates_hz=rates,
        seq=seqs,
        t0_us=t0_us,
        spi_errors=spi_errors,
        imu_errors=imu_errors,
        dropped_blocks=dropped_blocks,
        reserved=reserved,
        mag_valid=bool(flags & FLAG_MAG),
        imu_axes=imu_axes,
        channels=channels,
        crc16=stored_crc,
        byte_length=len(buf),
        warnings=tuple(warnings),
    )


def try_decode_block(line: str | bytes | bytearray | memoryview, *, line_index: int | None = None) -> DecodedBlock | BlockDiagnostic:
    """非抛出版本：坏行变成 :class:`BlockDiagnostic`（**不含**样本）。"""

    try:
        return decode_block(line)
    except SMB1DecodeError as exc:
        return BlockDiagnostic(
            code=exc.code,
            detail=exc.message,
            line_index=line_index,
            preview=exc.preview or "",
        )


# ---------------------------------------------------------------------------
# replay.json → 串口文本字节流 → 完整 SMB1 行 → blocks
# ---------------------------------------------------------------------------


class ReplayLineSplitter:
    """跨片段的字节流按 ``\\n`` 切行；不假定片段边界在行边界上。

    ``feed`` 只返回**完整**的行；末尾没有换行的余量留在缓冲区里，由
    ``finish`` 报告为 ``trailing_residual``。空行被忽略但仍计入
    ``line_count``。
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.fragment_count = 0
        self.line_count = 0
        self.complete_lines = 0

    def feed(self, chunk: bytes | bytearray | memoryview) -> list[bytes]:
        self.fragment_count += 1
        self._buffer.extend(chunk)
        lines: list[bytes] = []
        while True:
            idx = self._buffer.find(b"\n")
            if idx < 0:
                break
            line = bytes(self._buffer[:idx])
            del self._buffer[: idx + 1]
            self.line_count += 1
            line = line.rstrip(b"\r")
            if line.strip():
                self.complete_lines += 1
                lines.append(line)
        return lines

    def finish(self) -> bytes:
        residual = bytes(self._buffer)
        self._buffer.clear()
        return residual

    @property
    def buffered_bytes(self) -> int:
        return len(self._buffer)


@dataclass(frozen=True)
class ReplayDecodeResult:
    """一整份 replay.json / 串口日志解码后的结果（只含通过校验的块）。"""

    blocks: tuple[DecodedBlock, ...]
    diagnostics: tuple[BlockDiagnostic, ...]
    fragment_count: int
    line_count: int
    trailing_residual_bytes: int
    reconstructed_bytes: bytes
    warnings: tuple[str, ...] = ()

    @property
    def block_count(self) -> int:
        return len(self.blocks)

    def to_summary(self) -> dict[str, Any]:
        return {
            "fragment_count": self.fragment_count,
            "line_count": self.line_count,
            "block_count": self.block_count,
            "diagnostic_count": len(self.diagnostics),
            "diagnostic_codes": sorted({d.code for d in self.diagnostics}),
            "trailing_residual_bytes": self.trailing_residual_bytes,
            "reconstructed_byte_length": len(self.reconstructed_bytes),
        }


def decode_replay_fragments(fragments: Iterable[str | bytes]) -> ReplayDecodeResult:
    """依序把 replay packets 的 ``base64`` 文本解成串口字节流并逐行解 SMB1。

    每一片段是 “smartmuscle.raw.v1” 的 ``packets[i].base64``；它先解成 ASCII
    串口文本字节（内含多行 ``SMB1:...``），随后才做第二层 Base64 解码。
    片段边界可以落在行中间（余量跨片段保留）。
    """

    splitter = ReplayLineSplitter()
    blocks: list[DecodedBlock] = []
    diagnostics: list[BlockDiagnostic] = []
    chunks: list[bytes] = []
    line_index = 0

    def _consume(line: bytes) -> None:
        nonlocal line_index
        outcome = try_decode_block(line, line_index=line_index)
        line_index += 1
        if isinstance(outcome, BlockDiagnostic):
            diagnostics.append(outcome)
        else:
            blocks.append(outcome)

    for frag_i, frag in enumerate(fragments):
        if isinstance(frag, str):
            b64 = frag.encode("ascii", "strict")
        else:
            b64 = bytes(frag)
        try:
            chunk = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            diagnostics.append(
                BlockDiagnostic(
                    code="fragment_base64",
                    detail=f"replay fragment {frag_i} is not valid base64: {exc}",
                    line_index=None,
                    preview=b64[:96].decode("ascii", "replace"),
                )
            )
            continue
        chunks.append(chunk)
        for line in splitter.feed(chunk):
            _consume(line)

    residual = splitter.finish()
    warnings: list[str] = []
    if residual.strip():
        # 尾部没有换行：若它其实是一条完整且通过 CRC 的 SMB1 行，仍接受但记警告；
        # 否则作为残帧诊断，不产生半个块。
        outcome = try_decode_block(residual, line_index=line_index)
        if isinstance(outcome, BlockDiagnostic):
            diagnostics.append(
                BlockDiagnostic(
                    code="trailing_residual",
                    detail=f"trailing bytes without newline cannot be decoded: {outcome.detail}",
                    line_index=line_index,
                    preview=outcome.preview,
                )
            )
        else:
            blocks.append(outcome)
            warnings.append("missing_final_newline")
            diagnostics.append(
                BlockDiagnostic(
                    code="missing_final_newline",
                    detail="final SMB1 line had no trailing newline; block accepted after full validation",
                    line_index=line_index,
                    preview="",
                )
            )
        line_index += 1

    return ReplayDecodeResult(
        blocks=tuple(blocks),
        diagnostics=tuple(diagnostics),
        fragment_count=splitter.fragment_count,
        line_count=splitter.line_count,
        trailing_residual_bytes=len(residual),
        reconstructed_bytes=b"".join(chunks),
        warnings=tuple(warnings),
    )


def load_replay_json(path: str | Path) -> dict[str, Any]:
    """读 replay.json 并检查顶层 schema（``smartmuscle.raw.v1``）。"""

    p = Path(path)
    with p.open("r", encoding="utf-8") as fh:
        obj = json.load(fh)
    if not isinstance(obj, dict):
        raise ValueError(f"{p}: replay root must be a JSON object")
    if obj.get("schema") != "smartmuscle.raw.v1":
        raise ValueError(f"{p}: unsupported replay schema {obj.get('schema')!r}")
    packets = obj.get("packets")
    if not isinstance(packets, list) or not packets:
        raise ValueError(f"{p}: replay.packets must be a non-empty list")
    for i, packet in enumerate(packets):
        if not isinstance(packet, dict) or not isinstance(packet.get("base64"), str):
            raise ValueError(f"{p}: packets[{i}] must be an object with string 'base64'")
    return obj


def read_replay_fragments(path: str | Path) -> tuple[str, ...]:
    obj = load_replay_json(path)
    return tuple(packet["base64"] for packet in obj["packets"])


def decode_replay_file(path: str | Path) -> ReplayDecodeResult:
    return decode_replay_fragments(read_replay_fragments(path))


def decode_serial_log(path: str | Path) -> ReplayDecodeResult:
    """读整份 ``device_reencoded.log``：每行一条 SMB1 文本（不再多解一层 Base64）。"""

    data = Path(path).read_bytes()
    splitter = ReplayLineSplitter()
    blocks: list[DecodedBlock] = []
    diagnostics: list[BlockDiagnostic] = []
    line_index = 0
    for line in splitter.feed(data):
        outcome = try_decode_block(line, line_index=line_index)
        line_index += 1
        if isinstance(outcome, BlockDiagnostic):
            diagnostics.append(outcome)
        else:
            blocks.append(outcome)
    residual = splitter.finish()
    if residual.strip():
        outcome = try_decode_block(residual, line_index=line_index)
        if isinstance(outcome, BlockDiagnostic):
            diagnostics.append(
                BlockDiagnostic(
                    code="trailing_residual",
                    detail=f"trailing bytes without newline cannot be decoded: {outcome.detail}",
                    line_index=line_index,
                    preview=outcome.preview,
                )
            )
        else:
            blocks.append(outcome)
    return ReplayDecodeResult(
        blocks=tuple(blocks),
        diagnostics=tuple(diagnostics),
        fragment_count=1,
        line_count=splitter.line_count,
        trailing_residual_bytes=len(residual),
        reconstructed_bytes=data,
    )


__all__ = [
    "ACCEL_SCALE_M_S2_PER_LSB",
    "ACCEL_UNIT",
    "BlockDiagnostic",
    "CHANNEL_FLAGS",
    "CHANNEL_ORDER",
    "ChannelBlock",
    "CRC_BYTES",
    "DecodedBlock",
    "EMG_SCALE_UV_PER_LSB",
    "EMG_UNIT",
    "FLEX_UNIT",
    "FLAG_EMG",
    "FLAG_FLEX",
    "FLAG_IMU",
    "FLAG_MAG",
    "GYRO_SCALE_RAD_S_PER_LSB",
    "GYRO_UNIT",
    "HEADER_BYTES",
    "IMU_AXIS_NAMES_9",
    "IMU_AXIS_NAMES_6",
    "IMU_UNITS_9",
    "IMU_UNITS_6",
    "MAG_SCALE_UT_PER_LSB",
    "MAG_UNIT",
    "ReplayDecodeResult",
    "ReplayLineSplitter",
    "SMB1_PREFIX",
    "crc16_ccitt",
    "decode_block",
    "decode_replay_file",
    "decode_replay_fragments",
    "decode_serial_log",
    "load_replay_json",
    "read_replay_fragments",
    "sample_time_us",
    "try_decode_block",
]
