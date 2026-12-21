"""A02 必交用例 1/2/5 的协议层部分：SMB1 解码、CRC、6/9 轴、三路回放重组。"""

from __future__ import annotations

import base64
import math

import pytest

from smartmuscle.acquisition.protocol import (
    ACCEL_SCALE_M_S2_PER_LSB,
    EMG_SCALE_UV_PER_LSB,
    FLEX_UNIT,
    GYRO_SCALE_RAD_S_PER_LSB,
    MAG_SCALE_UT_PER_LSB,
    BlockDiagnostic,
    decode_block,
    decode_replay_fragments,
    decode_serial_log,
    read_replay_fragments,
    sample_time_us,
    try_decode_block,
)

from _smb1_fixture import line_of, make_line, pack_block


# ---------------------------------------------------------------------------
# 1. 单个全通道 80 ms 包：40/8/4 点，首样本同逻辑起点，最后偏移 78/70/60 ms
# ---------------------------------------------------------------------------


def test_crc16_ccitt_known_vector():
    from smartmuscle.acquisition.protocol import crc16_ccitt

    assert crc16_ccitt(b"123456789") == 0x29B1  # CRC-16/XMODEM 标准向量


def test_single_full_block_counts_offsets_from_real_sim01(sim01_source):
    line = open(sim01_source.device_reencoded, "rb").readline()
    b = decode_block(line)
    assert b.counts == {"emg": 40, "imu": 8, "flex": 4}
    assert b.rates_hz == {"emg": 500, "imu": 100, "flex": 50}
    assert b.seq == {"emg": 0, "imu": 0, "flex": 0}
    assert b.t0_us == 0
    assert b.mag_valid is True and b.imu_axes == 9

    emg, imu, flex = b.channels["emg"], b.channels["imu"], b.channels["flex"]
    # 首样本同逻辑起点
    assert emg.sample_time_us(0) == imu.sample_time_us(0) == flex.sample_time_us(0) == 0
    # 最后偏移 = (N-1)/fs
    assert emg.sample_time_us(39) - b.t0_us == 78_000   # 78 ms
    assert imu.sample_time_us(7) - b.t0_us == 70_000    # 70 ms
    assert flex.sample_time_us(3) - b.t0_us == 60_000   # 60 ms
    assert (emg.sample_time_us(39), imu.sample_time_us(7), flex.sample_time_us(3)) == (78000, 70000, 60000)
    # 覆盖右界约定 = t0 + N/fs（不是末样本时间）
    assert sample_time_us(b.t0_us, 40, 500) == 80_000
    assert sample_time_us(b.t0_us, 8, 100) == 80_000
    assert sample_time_us(b.t0_us, 4, 50) == 80_000


def test_single_synthetic_full_block_counts_offsets():
    b = decode_block(make_line(t0_us=0))
    assert b.counts == {"emg": 40, "imu": 8, "flex": 4}
    assert [b.channels[c].sample_time_us(b.channels[c].sample_count - 1) for c in ("emg", "imu", "flex")] == [
        78000,
        70000,
        60000,
    ]


def test_physical_conversions_from_raw_values():
    b = decode_block(make_line(t0_us=0))
    emg = b.channels["emg"]
    assert emg.values[0] == pytest.approx(emg.raw[0] * 400000 / 8388607, rel=0, abs=1e-12)

    imu = b.channels["imu"]
    r0 = imu.raw[:9]
    v0 = imu.sample_values(0)
    assert v0[0] == pytest.approx(r0[0] * ACCEL_SCALE_M_S2_PER_LSB, abs=1e-15)
    assert v0[3] == pytest.approx(r0[3] * GYRO_SCALE_RAD_S_PER_LSB, abs=1e-15)
    assert v0[6] == pytest.approx(r0[6] * MAG_SCALE_UT_PER_LSB, abs=1e-15)

    flex = b.channels["flex"]
    assert flex.values == flex.raw  # FLEX 保留原始 ADC 码，不做 mm 换算
    assert flex.units == (FLEX_UNIT,)


def test_physical_conversions_real_block_values(sim01_source):
    line = open(sim01_source.device_reencoded, "rb").readline()
    b = decode_block(line)
    emg, imu, flex = b.channels["emg"], b.channels["imu"], b.channels["flex"]
    assert emg.raw[0] == -124
    assert emg.values[0] == pytest.approx(-124 * EMG_SCALE_UV_PER_LSB, abs=1e-12)
    assert imu.raw[0] == 5212
    assert imu.sample_values(0)[0] == pytest.approx(5212 * ACCEL_SCALE_M_S2_PER_LSB, abs=1e-12)
    assert imu.sample_values(0)[6] == pytest.approx(-243 * 0.15, abs=1e-12)
    assert flex.raw[0] == 26883 and flex.values[0] == 26883


# ---------------------------------------------------------------------------
# 2. 删磁场仍是六轴；缺 IMU 其他通道继续（协议层）
# ---------------------------------------------------------------------------


def test_six_axis_when_mag_flag_clear():
    line = make_line(t0_us=0, mag=False)
    b = decode_block(line)
    assert b.flags & 8 == 0
    assert b.mag_valid is False and b.imu_axes == 6
    imu = b.channels["imu"]
    assert imu.sample_count == 8
    assert imu.axes == 6
    assert len(imu.raw) == 8 * 6 and len(imu.values) == 8 * 6
    assert len(imu.units) == 6 and "uT" not in imu.units
    # 其他通道仍在
    assert b.channels["emg"].sample_count == 40 and b.channels["flex"].sample_count == 4


def test_missing_imu_block_keeps_other_channels():
    line = make_line(t0_us=0, imu_count=0, flags=1 | 4)
    b = decode_block(line)
    assert "imu" not in b.channels
    assert b.channels["emg"].sample_count == 40
    assert b.channels["flex"].sample_count == 4
    assert b.counts["imu"] == 0
    assert b.mag_valid is False


# ---------------------------------------------------------------------------
# 2. 损坏 CRC / 截断 / 各校验诊断
# ---------------------------------------------------------------------------


def test_crc_mismatch_is_diagnostic_not_block():
    blob = bytearray(pack_block(t0_us=0))
    blob[60] ^= 0xFF  # payload 内改一个字节，CRC 不再匹配
    line = line_of(bytes(blob))
    with pytest.raises(Exception) as excinfo:
        decode_block(line)
    assert getattr(excinfo.value, "code", None) == "crc_mismatch"
    diag = try_decode_block(line)
    assert isinstance(diag, BlockDiagnostic)
    assert diag.code == "crc_mismatch" and "CRC" in diag.detail
    assert diag.preview.startswith("SMB1:")


def test_truncated_block_rejected():
    blob = pack_block(t0_us=0, truncate_bytes=3)
    with pytest.raises(Exception) as excinfo:
        decode_block(line_of(blob))
    assert getattr(excinfo.value, "code", None) == "length_mismatch"

    tiny = line_of(pack_block(t0_us=0)[:20])
    assert try_decode_block(tiny).code in {"too_short", "bad_base64"}
    # 截到不足 48+2 字节 → too_short
    short_blob = pack_block(t0_us=0)[:30]
    assert try_decode_block(line_of(short_blob)).code in {"too_short", "length_mismatch"}


def test_prefix_base64_version_flag_rate_errors():
    assert try_decode_block("NOPE:abcd").code == "bad_prefix"
    assert try_decode_block("SMB1:!!!!").code == "bad_base64"
    assert try_decode_block(make_line(version=2)).code == "unsupported_version"
    assert try_decode_block(make_line(flags=16)).code == "unknown_flag_bits"
    assert try_decode_block(make_line(flags=0)).code == "flag_count_mismatch"
    assert try_decode_block(make_line(emg_fs=0)).code == "zero_sample_rate"
    assert try_decode_block("").code == "empty_line"


def test_sample_count_limit():
    emg_raw = [0] * 1001
    blob = pack_block(emg_count=1001, flags=15, emg_raw=emg_raw)
    assert try_decode_block(line_of(blob)).code == "sample_count_limit"


def test_reserved_nonzero_is_warning_only():
    b = decode_block(make_line(reserved=7))
    assert "reserved_nonzero" in b.warnings
    assert b.reserved == 7


def test_crlf_and_whitespace_line_accepted():
    line = make_line()
    assert decode_block(line + "\r\n") == decode_block(line)


# ---------------------------------------------------------------------------
# 5. replay 片段：跨片段保留余行、切片边界任意、与日志字节一致
# ---------------------------------------------------------------------------


def test_replay_slices_mid_line_still_restore_sim01(sim01_source):
    fragments = read_replay_fragments(sim01_source.replay)
    full = decode_replay_fragments(fragments)
    assert full.block_count == 4500
    assert len(full.diagnostics) == 0
    assert full.trailing_residual_bytes == 0
    assert full.fragment_count == len(fragments) == 90

    # 把同一字节流按任意（包括落在行中间）的大小重新切片，仍应完整还原 4500 帧。
    raw = full.reconstructed_bytes
    for chunk_size in (101, 503, 5000):
        resliced = [raw[i : i + chunk_size] for i in range(0, len(raw), chunk_size)]
        # 此处 decode_replay_fragments 接收的 fragments 是 base64 文本 → 再包一层。
        b64_fragments = [base64.b64encode(x) for x in resliced]
        got = decode_replay_fragments(b64_fragments)
        assert got.block_count == 4500, chunk_size
        assert got.diagnostics == ()
        assert got.reconstructed_bytes == raw
        assert got.blocks == full.blocks

    # 显式验证一次“在行中间切”：第一个片段只给第一行的前 100 字节。
    line1 = pack_block(t0_us=0)
    txt = line_of(line1).encode() + b"\n"
    frags = [base64.b64encode(txt[:100]), base64.b64encode(txt[100:])]
    got = decode_replay_fragments(frags)
    assert got.block_count == 1 and got.diagnostics == ()
    assert got.blocks[0] == decode_block(line_of(line1))


def test_replay_bytes_equal_log_bytes_sim01(sim01_source):
    res = decode_replay_fragments(read_replay_fragments(sim01_source.replay))
    log_bytes = open(sim01_source.device_reencoded, "rb").read()
    assert res.reconstructed_bytes == log_bytes
    log = decode_serial_log(sim01_source.device_reencoded)
    assert log.block_count == 4500
    assert log.blocks == res.blocks  # 逐帧对象相等（字段、raw、values、CRC）


def test_replay_trailing_residual_and_bad_fragment_diagnostics():
    line = make_line(t0_us=0).encode()
    # 末行没有换行但自身完整：仍接受并记 missing_final_newline
    res = decode_replay_fragments([base64.b64encode(line)])
    assert res.block_count == 1
    assert res.trailing_residual_bytes == len(line)
    assert [d.code for d in res.diagnostics] == ["missing_final_newline"]
    # 末行残缺：不得产生半个块，记 trailing_residual
    res_bad = decode_replay_fragments([base64.b64encode(line[:100])])
    assert res_bad.block_count == 0
    assert [d.code for d in res_bad.diagnostics] == ["trailing_residual"]

    # 坏片段 base64 不中止后续片段
    good = base64.b64encode(make_line(t0_us=0).encode() + b"\n").decode()
    res2 = decode_replay_fragments(["!!!!", good])
    assert res2.block_count == 1
    assert any(d.code == "fragment_base64" for d in res2.diagnostics)

    # 尾部有换行且是合法帧 → 正常接受
    line2 = make_line(t0_us=0).encode() + b"\n"
    res3 = decode_replay_fragments([base64.b64encode(line2)])
    assert res3.block_count == 1 and res3.trailing_residual_bytes == 0
