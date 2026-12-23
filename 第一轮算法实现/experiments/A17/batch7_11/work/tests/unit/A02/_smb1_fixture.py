"""A02 测试用 SMB1 v1 块构造器（只写在本测试目录；不修改真实数据）。

构造完全按 W/SMB1_PROTOCOL.md 的偏移表；测试的错误帧是**有意**构造的。
"""

from __future__ import annotations

import base64
import struct
from typing import Sequence

from smartmuscle.acquisition.protocol import crc16_ccitt


def _emu_raw(seq: int, count: int) -> list[int]:
    return [((seq + k) * 37) % 4001 - 2000 for k in range(count)]


def _imu_raw(seq: int, count: int, axes: int) -> list[int]:
    return [((seq * 7 + k * 13 + j * 11) % 401) - 200 for k in range(count) for j in range(axes)]


def _flex_raw(seq: int, count: int) -> list[int]:
    return [(seq + k * 3) % 30000 + 100 for k in range(count)]


def pack_block(
    *,
    t0_us: int = 0,
    emg_seq: int = 0,
    imu_seq: int = 0,
    flex_seq: int = 0,
    emg_count: int = 40,
    imu_count: int = 8,
    flex_count: int = 4,
    emg_fs: int = 500,
    imu_fs: int = 100,
    flex_fs: int = 50,
    flags: int | None = None,
    mag: bool = True,
    emg_raw: Sequence[int] | None = None,
    imu_raw: Sequence[int] | None = None,
    flex_raw: Sequence[int] | None = None,
    spi_errors: int = 0,
    imu_errors: int = 0,
    dropped_blocks: int = 0,
    reserved: int = 0,
    version: int = 1,
    stored_crc: int | None = None,
    truncate_bytes: int = 0,
    count_override: tuple[int, int, int] | None = None,
) -> bytes:
    """按协议构造 SMB1 v1 二进制块（含 CRC）。默认 40/8/4@500/100/50、九轴。"""

    if count_override is not None:
        emg_count, imu_count, flex_count = count_override
    if flags is None:
        flags = 0
        if emg_count:
            flags |= 1
        if imu_count:
            flags |= 2
            if mag:
                flags |= 8
        if flex_count:
            flags |= 4
    axes = 9 if (flags & 8) else 6

    if emg_raw is None:
        emg_raw = _emu_raw(emg_seq, emg_count)
    if imu_raw is None:
        imu_raw = _imu_raw(imu_seq, imu_count, axes)
    if flex_raw is None:
        flex_raw = _flex_raw(flex_seq, flex_count)

    header = struct.pack(
        "<BBHHHHHHHIIIQIII",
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
    )
    payload = b""
    if emg_count:
        payload += struct.pack(f"<{emg_count}i", *emg_raw[:emg_count])
    if imu_count:
        payload += struct.pack(f"<{imu_count * axes}h", *imu_raw[: imu_count * axes])
    if flex_count:
        payload += struct.pack(f"<{flex_count}i", *flex_raw[:flex_count])
    body = header + payload
    crc = crc16_ccitt(body) if stored_crc is None else stored_crc
    blob = body + struct.pack("<H", crc & 0xFFFF)
    if truncate_bytes:
        blob = blob[:-truncate_bytes]
    return blob


def line_of(blob: bytes) -> str:
    return "SMB1:" + base64.b64encode(blob).decode("ascii")


def make_line(**kwargs) -> str:
    return line_of(pack_block(**kwargs))


def block_at(i: int, **overrides) -> str:
    """第 i 个标准 80ms 全通道块（20 Hz/100 Hz/50 Hz 网格）。"""

    kwargs = dict(
        t0_us=i * 80_000,
        emg_seq=i * 40,
        imu_seq=i * 8,
        flex_seq=i * 4,
    )
    kwargs.update(overrides)
    return make_line(**kwargs)


def decoded_at(i: int, **overrides):
    from smartmuscle.acquisition.protocol import decode_block

    return decode_block(block_at(i, **overrides))
