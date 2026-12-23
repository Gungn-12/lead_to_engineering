"""A02 必交用例 1/2：有状态接入 —— 重复、乱序、缺块、重启、时钟回退、断流、切换场次。

合成块由本目录 ``_smb1_fixture.py`` 按 SMB1 v1 实际偏移构造，再走真正的
``decode_block`` → ``push_block`` 路径。
"""

from __future__ import annotations

import pytest

from smartmuscle.acquisition import ClockFit, IngestConfig, IngestState, decode_block, expire_pending, push_block
from smartmuscle.acquisition.protocol import BlockDiagnostic

from _smb1_fixture import decoded_at, make_line


def new_state(**cfg) -> IngestState:
    return IngestState(session_id="sess-test", clock=ClockFit.identity(), config=IngestConfig(**cfg))


def cov(st: IngestState, ch: str) -> float | None:
    c = st.current_coverage(ch)
    return None if c is None else c.coverage_right_ms


# ---------------------------------------------------------------------------
# 1. 全通道块的样本数与覆盖右界；覆盖是 N 个样本的右开边界
# ---------------------------------------------------------------------------


def test_first_full_block_expands_and_sets_coverage_right():
    st = new_state()
    r = st.push_block(decoded_at(0))
    assert r.status == "accepted"
    assert set(r.channel_status) == {"emg", "imu", "flex"}
    assert all(v == "accepted" for v in r.channel_status.values())
    assert len(r.accepted) == 3
    by = {c.channel: c for c in r.accepted}
    assert (by["emg"].sample_count, by["imu"].sample_count, by["flex"].sample_count) == (40, 8, 4)
    # 首样本同为 0；末样本偏移 78/70/60 ms
    assert by["emg"].t_session_ms[0] == by["imu"].t_session_ms[0] == by["flex"].t_session_ms[0] == 0.0
    assert by["emg"].t_session_ms[-1] == 78.0
    assert by["imu"].t_session_ms[-1] == 70.0
    assert by["flex"].t_session_ms[-1] == 60.0
    # 覆盖右界是 N/fs（不是末样本 78 / available）
    assert cov(st, "emg") == pytest.approx(80.0)
    assert cov(st, "imu") == pytest.approx(80.0)
    assert cov(st, "flex") == pytest.approx(80.0)
    assert all(not w for w in by["emg"].warmup)
    # 第一块无 reset / gap
    assert r.gaps == () and r.resets == ()


# ---------------------------------------------------------------------------
# 2. 重复消息、乱序补齐、重包不推进
# ---------------------------------------------------------------------------


def test_duplicate_does_not_advance_cursor_or_coverage():
    st = new_state()
    st.push_block(decoded_at(0))
    before = st.snapshot()
    r = st.push_block(decoded_at(0))  # 字节相同的重包
    assert r.status == "duplicate"
    assert r.accepted == () and r.gaps == () and r.resets == ()
    assert all(v == "duplicate" for v in r.channel_status.values())
    after = st.snapshot()
    after["channels"]["emg"]["duplicates"] = before["channels"]["emg"]["duplicates"]  # 仅诊断计数变
    after["channels"]["imu"]["duplicates"] = before["channels"]["imu"]["duplicates"]
    after["channels"]["flex"]["duplicates"] = before["channels"]["flex"]["duplicates"]
    assert after["channels"] == before["channels"]
    assert cov(st, "emg") == 80.0
    assert st.channel_state("emg").next_sample_index == 40
    # 之后正常块照常接受
    assert st.push_block(decoded_at(1)).status == "accepted"
    assert cov(st, "emg") == 160.0


def test_out_of_order_is_buffered_then_filled_without_gap():
    st = new_state(reorder_window_blocks=4)
    r0 = st.push_block(decoded_at(0))
    assert r0.status == "accepted"
    # block 2 先到（超前 40 个 EMG 样本）→ 只缓冲，不推进水位
    r2 = st.push_block(decoded_at(2))
    assert r2.status == "buffered_out_of_order"
    assert r2.accepted == () and r2.gaps == ()
    assert cov(st, "emg") == 80.0
    assert st.pending_block_count("emg") == 1
    # 同样的 pending 块重复 → duplicate
    r2dup = st.push_block(decoded_at(2))
    assert r2dup.status == "duplicate"
    assert st.pending_block_count("emg") == 1
    # block 1 补齐了缺口 → 连续接受 block1 + 之前缓冲的 block2
    r1 = st.push_block(decoded_at(1))
    assert r1.status == "accepted"
    assert r1.gaps == ()  # 已补齐，无缺口
    assert st.gaps == ()
    emg_chunks = [c for c in r1.accepted if c.channel == "emg"]
    assert [c.seq_start for c in emg_chunks] == [40, 80]  # block1, 后 drain block2
    assert [c.sample_index_start for c in emg_chunks] == [40, 80]
    assert cov(st, "emg") == 240.0
    assert st.pending_block_count("emg") == 0
    assert st.channel_state("emg").next_sample_index == 120


def test_expire_pending_confirms_gap_but_flush_never_fills_samples():
    st = new_state(reorder_window_blocks=10, warmup_ms=50)
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(2))  # buffered
    assert st.gaps == ()
    r = expire_pending(st, now_ms=999.0)
    assert r.status == "gap_confirmed"
    assert len(r.gaps) == 3  # 三路各自确认
    by = {g.channel: g for g in r.gaps}
    assert (by["emg"].start_sample_index, by["emg"].end_sample_index) == (40, 80)
    assert (by["imu"].start_sample_index, by["imu"].end_sample_index) == (8, 16)
    assert (by["flex"].start_sample_index, by["flex"].end_sample_index) == (4, 8)
    assert by["emg"].start_ms == pytest.approx(80.0) and by["emg"].end_ms == pytest.approx(160.0)
    assert cov(st, "emg") == 240.0
    # 再次 expire 没有 pending → 不补样、不改变覆盖
    snap = st.snapshot()
    r_empty = st.expire_pending()
    assert r_empty.status == "empty" and r_empty.accepted == ()
    assert st.snapshot() == snap


# ---------------------------------------------------------------------------
# 2. 中间缺块 → 缺口切段 + 预热；晚到包不改已发事件
# ---------------------------------------------------------------------------


def test_missing_block_creates_gap_new_continuity_and_warmup_mask():
    st = new_state(reorder_window_blocks=1, warmup_ms=100)  # window=1 → 立即确认
    st.push_block(decoded_at(0))
    old_cont = st.channel_state("emg").continuity_id
    old_stream = st.channel_state("emg").stream_id
    r = st.push_block(decoded_at(2))  # block1 缺失
    assert r.status == "accepted"
    assert len(r.gaps) == 3
    gap = next(g for g in r.gaps if g.channel == "emg")
    assert gap.continuity_id == old_cont
    assert gap.next_continuity_id == st.channel_state("emg").continuity_id
    assert gap.continuity_id != gap.next_continuity_id  # 缺口两端不共享 continuity/滤波状态
    assert (gap.start_sample_index, gap.end_sample_index) == (40, 80)
    assert (gap.start_ms, gap.end_ms) == (pytest.approx(80.0), pytest.approx(160.0))
    assert gap.confirmed is True
    assert st.channel_state("emg").stream_id == old_stream  # 序号缺口在同一 grid/clock 段内
    # 缺口后：新 continuity 起点 160 ms，coverage 240 ms
    assert st.current_coverage("emg").first_sample_index == 80
    assert st.current_coverage("emg").sample_count == 40
    assert cov(st, "emg") == 240.0
    # 预热：t < 160+100=260 的样本为 True
    emg_chunk = next(c for c in r.accepted if c.channel == "emg")
    assert all(emg_chunk.warmup)  # 160..238 全部 < 260
    # reset 通知存在，含 warmup_until
    rs = [x for x in r.resets if x.channel == "emg"]
    assert len(rs) == 1 and rs[0].reason == "gap"
    assert rs[0].warmup_until_ms == pytest.approx(260.0)
    assert rs[0].old_continuity_id == old_cont

    r3 = st.push_block(decoded_at(3))  # 240..318 ms
    c3 = next(c for c in r3.accepted if c.channel == "emg")
    assert sum(c3.warmup) == 10  # 240,242,...258：10 个样本 <260
    r4 = st.push_block(decoded_at(4))
    c4 = next(c for c in r4.accepted if c.channel == "emg")
    assert not any(c4.warmup)
    assert cov(st, "emg") == 400.0


def test_late_packet_after_gap_only_goes_to_t4_and_never_changes_emitted_events():
    st = new_state(reorder_window_blocks=1, warmup_ms=100)
    st.push_block(decoded_at(0))
    r2 = st.push_block(decoded_at(2))
    emitted_gaps = r2.gaps
    snapshot_before = st.snapshot()
    # 现在补回刚才缺的 block1（seq 40, t0 80000）
    late = st.push_block(decoded_at(1))
    assert late.status == "late_backfill"
    assert late.accepted == () and late.gaps == () and late.resets == ()
    assert all(v == "late_backfill" for v in late.channel_status.values())
    snap_after = st.snapshot()
    # live 游标/覆盖/gap 列表不变
    for ch in ("emg", "imu", "flex"):
        assert snap_after["channels"][ch]["coverage_right_ms"] == snapshot_before["channels"][ch]["coverage_right_ms"]
        assert snap_after["channels"][ch]["expected_seq"] == snapshot_before["channels"][ch]["expected_seq"]
        assert snap_after["channels"][ch]["accepted_samples"] == snapshot_before["channels"][ch]["accepted_samples"]
    assert st.gaps == emitted_gaps  # 之前发出的 gap 对象/内容没被改写
    assert len(st.late_blocks) == 3  # 只进 T4 复盘区（每个通道一条）
    assert all(x["reason"] == "late_backfill" for x in st.late_blocks)
    # 同一补传来源重发只记一次（按来源去重）
    again = st.push_block(decoded_at(1))
    assert again.status == "duplicate"
    assert len(st.late_blocks) == 3
    assert cov(st, "emg") == 240.0
    # 后续块照常
    assert st.push_block(decoded_at(3)).status == "accepted"
    assert cov(st, "emg") == 320.0


def test_reorder_window_overflow_confirms_gap_automatically():
    st = new_state(reorder_window_blocks=4, warmup_ms=10)
    st.push_block(decoded_at(0))
    for i in (2, 3, 4):
        r = st.push_block(decoded_at(i))
        assert r.status == "buffered_out_of_order" and st.gaps == ()
    assert st.pending_block_count("emg") == 3
    r = st.push_block(decoded_at(5))  # 第 4 个 pending → 达到窗口 → 确认缺口并 drain 2..5
    assert len(r.gaps) == 3
    assert cov(st, "emg") == 480.0
    assert st.pending_block_count("emg") == 0
    emg_starts = [c.seq_start for c in r.accepted if c.channel == "emg"]
    assert emg_starts == [80, 120, 160, 200]


# ---------------------------------------------------------------------------
# 1/2. 缺 IMU → 另两路继续；六轴块仍接入
# ---------------------------------------------------------------------------


def test_missing_imu_block_other_channels_continue_then_imu_gap_only():
    st = new_state(reorder_window_blocks=1, warmup_ms=100)
    st.push_block(decoded_at(0))
    emg_cont = st.channel_state("emg").continuity_id
    imu_cont = st.channel_state("imu").continuity_id
    # block1 没有 IMU（flags=bit0|bit2），EMG/FLEX 照常
    b1 = decoded_at(1, imu_count=0, flags=1 | 4)
    assert "imu" not in b1.channels
    r1 = st.push_block(b1)
    assert r1.status == "accepted"
    assert set(r1.channel_status) == {"emg", "flex"}
    assert cov(st, "emg") == 160.0 and cov(st, "flex") == 160.0
    assert cov(st, "imu") == 80.0  # IMU 未被推进
    assert st.channel_state("emg").continuity_id == emg_cont
    # block2 的 IMU 序号从 8 跳 16 → 只有 IMU 出现缺口
    r2 = st.push_block(decoded_at(2))
    assert len(r2.gaps) == 1 and r2.gaps[0].channel == "imu"
    g = r2.gaps[0]
    assert (g.start_sample_index, g.end_sample_index) == (8, 16)
    assert st.channel_state("emg").continuity_id == emg_cont  # 其他路 continuity 未变
    assert st.channel_state("imu").continuity_id != imu_cont
    assert cov(st, "emg") == 240.0 and cov(st, "imu") == 240.0


def test_six_axis_block_keeps_stream_and_nine_axis_resumes_without_gap():
    st = new_state()
    st.push_block(decoded_at(0))
    r = st.push_block(decoded_at(1, mag=False))  # flags 自动为 0b0111 → 六轴
    assert r.status == "accepted"
    imu_chunk = next(c for c in r.accepted if c.channel == "imu")
    assert imu_chunk.axes == 6 and len(imu_chunk.units) == 6
    assert st.gaps == ()
    r2 = st.push_block(decoded_at(2))  # 又回九轴，同一 seq 网格
    assert r2.status == "accepted"
    assert next(c for c in r2.accepted if c.channel == "imu").axes == 9
    assert st.gaps == ()
    assert cov(st, "imu") == 240.0


# ---------------------------------------------------------------------------
# 2. 设备重启 / 时钟回退 / 时间跳变
# ---------------------------------------------------------------------------


def _changed_block0() -> object:
    # 与 decoded_at(0) 同 seq/t0 但内容不同 → 不能当重包，只能当重启
    return decoded_at(
        0,
        emg_raw=[i + 1 for i in range(40)],
        imu_raw=[(i * 3) % 100 for i in range(72)],
        flex_raw=[i + 7 for i in range(4)],
    )


def test_device_restart_opens_new_clock_segment_stream_continuity_and_warmup():
    st = new_state(warmup_ms=100, reorder_window_blocks=4)
    for i in range(4):
        st.push_block(decoded_at(i))
    before = st.snapshot()
    old_clock = st.clock_segment_id
    old_stream = st.channel_state("emg").stream_id
    old_cont = st.channel_state("emg").continuity_id
    assert cov(st, "emg") == 320.0

    restart = st.push_block(_changed_block0())  # seq 回到 0, t0 回到 0
    assert restart.status == "accepted"
    assert any("device_restart" in d for d in restart.diagnostics)
    assert len(restart.resets) == 3
    reasons = {r.reason for r in restart.resets}
    assert reasons == {"device_restart"}
    # 新 clock segment（sequence 1，旧段在 320ms 关闭）
    assert st.clock_segment_id != old_clock
    assert len(st.clock_segments) == 2
    assert st.clock_segments[0].closed is True
    assert st.clock_segments[0].valid_to_ms == 320.0
    assert st.clock_segments[1].valid_from_ms == 320.0
    # 新 stream/continuity
    assert st.channel_state("emg").stream_id != old_stream
    assert st.channel_state("emg").continuity_id != old_cont
    for r in restart.resets:
        assert r.old_stream_id is not None and r.new_stream_id != r.old_stream_id
        assert r.old_continuity_id != r.new_continuity_id
    # 重启后的 clock：dev 0 → 320 ms（会话时间接续，不倒流）
    assert st.clock.device_time_origin_us == 0
    assert st.clock.session_time_origin_ms == pytest.approx(320.0)
    emg_chunk = next(c for c in restart.accepted if c.channel == "emg")
    assert emg_chunk.t_session_ms[0] == pytest.approx(320.0)
    assert emg_chunk.t_session_ms[-1] == pytest.approx(398.0)
    assert cov(st, "emg") == pytest.approx(400.0)
    # 预热：320..398 < 320+100
    assert all(emg_chunk.warmup)
    # 重启之后正常下一块接到 480
    r = st.push_block(decoded_at(1))
    assert r.status == "accepted"
    assert cov(st, "emg") == pytest.approx(480.0)
    assert r.gaps == ()
    assert before["clock_segment_id"] != st.clock_segment_id


def test_clock_regression_starts_new_clock_segment_and_clock_id_changes():
    st = new_state(warmup_ms=50)
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(1))
    old_clock = st.clock_segment_id
    old_cont = st.channel_state("emg").continuity_id
    # seq 接续（80），但设备时间从应有的 160000 回退到 40000
    r = st.push_block(decoded_at(2, t0_us=40_000))
    assert r.status == "accepted"
    assert st.clock_segment_id != old_clock
    assert len(st.clock_segments) == 2
    assert st.clock_segments[0].valid_to_ms == 160.0
    assert st.clock_segments[1].valid_from_ms == 160.0
    assert st.clock.device_time_origin_us == 40_000
    assert st.clock.session_time_origin_ms == pytest.approx(160.0)
    assert st.channel_state("emg").continuity_id != old_cont
    emg_chunk = next(c for c in r.accepted if c.channel == "emg")
    assert emg_chunk.t_session_ms[0] == pytest.approx(160.0)
    assert cov(st, "emg") == pytest.approx(240.0)
    assert any(x.reason == "clock_regression" for x in r.resets)
    assert st.gaps == ()  # 序号没有缺；是时钟段重置


def test_forward_time_jump_breaks_stream_but_keeps_clock_segment():
    st = new_state(warmup_ms=50)
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(1))
    old_clock = st.clock_segment_id
    old_stream = st.channel_state("emg").stream_id
    old_cont = st.channel_state("emg").continuity_id
    # seq 连续（80），但 t0 从期望的 160000 跳到 400000
    r = st.push_block(decoded_at(2, t0_us=400_000))
    assert r.status == "accepted"
    assert st.clock_segment_id == old_clock  # clock 段未变
    assert st.channel_state("emg").stream_id != old_stream  # 但时间网格断了 → 新 stream
    assert st.channel_state("emg").continuity_id != old_cont
    assert any(x.reason == "time_jump" for x in r.resets)
    emg_chunk = next(c for c in r.accepted if c.channel == "emg")
    assert emg_chunk.t_session_ms[0] == pytest.approx(400.0)
    assert cov(st, "emg") == pytest.approx(480.0)
    assert st.gaps == ()
    # warmup=50 ms：400..448（25 个样本）为 True，450 起为 False
    assert sum(emg_chunk.warmup) == 25
    assert emg_chunk.warmup[0] is True and emg_chunk.warmup[-1] is False


# ---------------------------------------------------------------------------
# 序号回绕、错误计数与真实缺口分开
# ---------------------------------------------------------------------------


def test_u32_sequence_wrap_is_contiguous_not_gap():
    st = new_state()
    lines = [
        make_line(t0_us=0, emg_seq=0xFFFFFFD0, imu_count=0, flex_count=0),
        make_line(t0_us=80_000, emg_seq=0xFFFFFFF8, imu_count=0, flex_count=0),
        make_line(t0_us=160_000, emg_seq=0x20, imu_count=0, flex_count=0),
    ]
    starts = []
    for line in lines:
        r = st.push_block(decode_block(line))
        assert r.status == "accepted"
        starts.append(r.accepted[0].sample_index_start)
    assert st.gaps == ()
    assert starts == [0, 40, 80]
    assert st.channel_state("emg").expected_seq == 0x48
    assert cov(st, "emg") == 240.0


def test_error_counter_deltas_are_not_gaps():
    st = new_state()
    st.push_block(decoded_at(0))  # 基线计数 0
    r1 = st.push_block(decoded_at(1, spi_errors=5, imu_errors=2, dropped_blocks=1))
    assert dict(r1.error_counter_deltas) == {"spi_errors": 5, "imu_errors": 2, "dropped_blocks": 1}
    assert st.gaps == ()  # 计数不是真实缺口
    assert cov(st, "emg") == 160.0
    r2 = st.push_block(decoded_at(2, spi_errors=5, imu_errors=2, dropped_blocks=1))
    assert dict(r2.error_counter_deltas) == {}
    # 计数回退 → 诊断（设备复位迹象），但仍不凭计数制造缺口
    r3 = st.push_block(decoded_at(3, spi_errors=1, imu_errors=2, dropped_blocks=1))
    assert any("error_counter_reset" in d for d in r3.diagnostics)
    assert st.gaps == ()
    assert cov(st, "emg") == 320.0


# ---------------------------------------------------------------------------
# 断流重置、切换场次、坏帧诊断不改游标
# ---------------------------------------------------------------------------


def test_reset_stream_closes_continuity_clears_watermark_and_warms_up():
    st = new_state(warmup_ms=100)
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(1))
    old_cont = st.channel_state("emg").continuity_id
    notices = st.reset_stream("stream_end")
    assert len(notices) == 3
    n = next(x for x in notices if x.channel == "emg")
    assert n.reason == "stream_end"
    assert n.old_continuity_id == old_cont and n.new_continuity_id != old_cont
    assert n.at_ms == pytest.approx(160.0)
    assert n.warmup_until_ms == pytest.approx(260.0)
    assert st.current_coverage("emg") is None  # 断流后水位清空
    assert st.path_watermark(("emg", "imu", "flex")) is None
    bc = st.box_closure(160.0, 240.0, ("emg",))
    assert bc.closed is False
    # 重新来一个连续块：新 continuity + 预热
    r = st.push_block(decoded_at(2))
    assert r.status == "accepted"
    assert st.channel_state("emg").continuity_id == n.new_continuity_id
    chunk = next(c for c in r.accepted if c.channel == "emg")
    assert all(chunk.warmup)  # 160..238 < 260
    assert cov(st, "emg") == 240.0


def test_switch_session_discards_old_state_and_rejects_old_session_messages():
    st = new_state(reorder_window_blocks=1, warmup_ms=50)
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(2))
    assert len(st.gaps) == 3
    info = st.switch_session("sess-two", clock=ClockFit.identity())
    assert info["old_session_id"] == "sess-test" and info["new_session_id"] == "sess-two"
    assert st.gaps == () and st.late_blocks == ()
    assert st.channels == ()
    assert st.path_watermark(("emg",)) is None
    # 旧场次标签的迟到消息被明确拒绝，且不修改任何游标
    snap = st.snapshot()
    r = st.push_block(decoded_at(0), session_id="sess-test")
    assert r.status == "session_mismatch"
    assert st.snapshot() == snap
    # 新场次从头开始；ID 前缀属于新场次
    r2 = st.push_block(decoded_at(0), session_id="sess-two")
    assert r2.status == "accepted"
    assert st.channel_state("emg").stream_id.startswith("sess-two:")
    assert cov(st, "emg") == 80.0
    assert st.channel_state("emg").duplicates == 0


def test_diagnostic_frame_does_not_advance_cursor():
    st = new_state()
    st.push_block(decoded_at(0))
    before = st.snapshot()
    r = st.push_block(BlockDiagnostic(code="crc_mismatch", detail="bad crc in test", preview="SMB1:..."))
    assert r.status == "rejected"
    assert r.accepted == () and r.gaps == ()
    after = st.snapshot()
    for ch in before["channels"]:
        assert after["channels"][ch] == before["channels"][ch]
    assert after["diagnostic_count"] == before["diagnostic_count"] + 1
    # 正常下一块不受影响
    assert st.push_block(decoded_at(1)).status == "accepted"
    assert cov(st, "emg") == 160.0


# ---------------------------------------------------------------------------
# 水位/分箱闭合投影
# ---------------------------------------------------------------------------


def test_path_watermark_is_min_of_required_channels_and_available_max():
    st = new_state()
    st.push_block(decoded_at(0))
    pw = st.path_watermark(("emg", "imu", "flex"))
    assert pw is not None and pw.watermark_ms == 80.0
    assert pw.available_at_ms == 80.0
    assert set(pw.components) == {"emg", "imu", "flex"}
    assert st.path_watermark(("emg", "camera")) is None
    # 只有 EMG 的块 → 仅 emg 推进；跨路最小仍为未推进通道
    st.push_block(decode_block(make_line(t0_us=80_000, emg_seq=40, imu_count=0, flex_count=0)))
    assert cov(st, "emg") == 160.0
    assert st.path_watermark(("emg", "imu")).watermark_ms == 80.0
    assert st.path_watermark(("emg",)).watermark_ms == 160.0


def test_box_closure_and_available_at_ms_visibility():
    st = new_state()
    st.push_block(decoded_at(0))
    assert st.box_closure(0.0, 100.0, ("emg",)).closed is False
    assert st.box_closure(0.0, 100.0, ("emg",)).reason == "watermark_below_box_end"
    assert st.box_closure(0.0, 80.0, ("emg",)).closed is True
    st.push_block(decoded_at(1))
    assert st.box_closure(0.0, 100.0, ("emg", "imu", "flex")).closed is True
    assert st.box_closure(100.0, 200.0, ("emg",)).closed is False
    assert st.box_closure(100.0, 160.0, ("emg",)).closed is True

    # 到达时间晚于覆盖：available 用 arrival，但水位不变
    r = st.push_block(decoded_at(2), arrival_ms=1000.0)
    assert r.accepted[0].available_at_ms == 1000.0
    assert r.accepted[0].arrival_ms == 1000.0
    pw = st.path_watermark(("emg", "imu", "flex"))
    assert pw.watermark_ms == 240.0 and pw.available_at_ms == 1000.0
    bc_late = st.box_closure(100.0, 200.0, ("emg",), as_of_ms=999.0)
    assert bc_late.closed is False and bc_late.reason == "not_yet_visible"
    assert st.box_closure(100.0, 200.0, ("emg",), as_of_ms=1000.0).closed is True
    # 到达时间早于覆盖右界：不能早于 coverage 可用 → floor 到 coverage
    r3 = st.push_block(decoded_at(3), arrival_ms=0.0)
    c3 = r3.accepted[0]
    assert c3.available_at_ms == c3.coverage_right_ms
    assert c3.coverage_right_ms == 320.0
    assert st.current_coverage("emg").availability_basis == "coverage_right_floor"


def test_box_crossing_gap_is_residual_and_not_closable():
    st = new_state(reorder_window_blocks=1, warmup_ms=50)
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(2))  # gap [80,160) ms
    # 水位已 240 ≥ 100，但 continuity 从 160 起步 → [0,100) 是残箱不可用
    bc = st.box_closure(0.0, 100.0, ("emg",))
    assert bc.closed is False and bc.reason == "residual_box"
    # 新 continuity 内完整的箱可用
    assert st.box_closure(160.0, 240.0, ("emg",)).closed is True
    assert st.box_closure(160.0, 240.0, ("emg",)).watermark_ms == 240.0


def test_module_level_push_block_matches_method():
    st = new_state()
    r = push_block(st, decoded_at(0))
    assert r.status == "accepted" and cov(st, "emg") == 80.0
