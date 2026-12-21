"""A02 必交用例 4/5：SIM01 三路点数、全变道核对、半 LSB 误差、标签剥离。"""

from __future__ import annotations

import json

import pytest

from smartmuscle.acquisition import (
    CSV_HEADERS,
    SessionFormatError,
    load_index,
    load_session,
)
from smartmuscle.acquisition.loader import _csv_grid_info
from smartmuscle.acquisition.protocol import (
    ACCEL_SCALE_M_S2_PER_LSB,
    EMG_SCALE_UV_PER_LSB,
    GYRO_SCALE_RAD_S_PER_LSB,
    MAG_SCALE_UT_PER_LSB,
)

HALF = {
    "emg_uV": EMG_SCALE_UV_PER_LSB / 2,
    "ax_m_s2": ACCEL_SCALE_M_S2_PER_LSB / 2,
    "ay_m_s2": ACCEL_SCALE_M_S2_PER_LSB / 2,
    "az_m_s2": ACCEL_SCALE_M_S2_PER_LSB / 2,
    "gx_rad_s": GYRO_SCALE_RAD_S_PER_LSB / 2,
    "gy_rad_s": GYRO_SCALE_RAD_S_PER_LSB / 2,
    "gz_rad_s": GYRO_SCALE_RAD_S_PER_LSB / 2,
    "mx_uT": MAG_SCALE_UT_PER_LSB / 2,
    "my_uT": MAG_SCALE_UT_PER_LSB / 2,
    "mz_uT": MAG_SCALE_UT_PER_LSB / 2,
}


def test_index_inventory_and_paths(index_sources, data_root):
    assert len(index_sources) == 100
    assert len({s.subject for s in index_sources}) == 20
    from collections import Counter

    c = Counter(s.exercise for s in index_sources)
    assert c == {"curl": 20, "fly": 20, "bench": 20, "lateral_raise": 20, "shoulder_press": 20}
    assert [s.index_row for s in index_sources] == list(range(100))
    assert sum(int(s.index_meta["sets"]) for s in index_sources) == 300
    assert sum(int(s.index_meta["reps"]) for s in index_sources) == 3173
    assert sum(int(s.index_meta["flagged_reps"]) for s in index_sources) == 57
    for s in index_sources:
        for p in (s.raw_emg, s.raw_imu, s.raw_flex, s.device_reencoded, s.replay):
            assert p is not None and p.is_file(), p
        assert s.index_meta["duration_s"] == "360"
    # 100 场三路原始 CSV + log + replay = 500 个存在路径（另加 2 个派生输出略）


def test_sim01_csv_counts_times_units(sim01_csv):
    s = sim01_csv
    assert s.source_kind == "csv"
    assert s.sample_counts == {"emg": 180000, "imu": 36000, "flex": 18000}
    assert s.gaps == ()
    assert s.clock is None and s.clock_segments == ()
    e = s.streams["emg"]
    i = s.streams["imu"]
    f = s.streams["flex"]
    assert e.sample_rate_hz == 500.0 and i.sample_rate_hz == 100.0 and f.sample_rate_hz == 50.0
    assert e.t_session_ms[0] == 0.0 and e.t_session_ms[-1] == 359998.0
    assert i.t_session_ms[0] == 0.0 and i.t_session_ms[-1] == 359990.0
    assert f.t_session_ms[0] == 0.0 and f.t_session_ms[-1] == 359980.0
    assert e.t_device_us is None and e.raw is None  # CSV 没有设备 µs / 原码
    assert e.seq[:3] == (0, 1, 2) and e.seq_source == "csv_ordinal"
    assert e.units == ("uV",) and f.units == ("ADC",)
    assert i.units == ("m/s^2",) * 3 + ("rad/s",) * 3 + ("uT",) * 3
    assert e.values[0] == -5.905
    assert i.values[0][0] == 3.11986
    assert f.values[0] == 26883
    # CSV FLEX 是整数 ADC，没有被换算成毫米
    assert all(isinstance(v, int) for v in f.values[:1000])
    # 覆盖右界都是 360000 ms 的覆盖约定
    assert s.coverage["emg"].coverage_right_ms == 360000.0
    assert s.coverage["imu"].coverage_right_ms == 360000.0
    assert s.coverage["flex"].coverage_right_ms == 360000.0
    # 原始肌电（CSV 物理量）始终未滤波
    assert e.filtered is False


def test_sim01_log_counts_clock_gaps_and_alignment(sim01_csv, sim01_source):
    s = load_session(sim01_source, mode="log")
    assert s.source_kind == "log"
    assert s.sample_counts == {"emg": 180000, "imu": 36000, "flex": 18000}
    assert s.gaps == ()
    assert s.diagnostics == ()
    assert s.clock is not None
    assert s.clock.rate == pytest.approx(1.0, abs=1e-12)
    assert s.clock.session_time_origin_ms == pytest.approx(0.0, abs=1e-9)
    assert s.clock.fit_residual_bound_ms == pytest.approx(0.0, abs=1e-9)
    assert s.clock.validation_error_bound_ms == pytest.approx(0.0, abs=1e-9)
    assert s.clock.validation_pair_count == 2250 and s.clock.pair_count == 2250
    assert s.clock.device_max_us == 359_840_000
    assert len(s.clock_segments) == 1
    assert s.coverage["emg"].coverage_right_ms == 360000.0
    # 三路 session 时间与 CSV t_ms 完全一致（全量）
    for ch in ("emg", "imu", "flex"):
        assert len(s.streams[ch].t_session_ms) == len(sim01_csv.streams[ch].t_session_ms)
        assert s.streams[ch].t_session_ms == sim01_csv.streams[ch].t_session_ms
    assert s.streams["emg"].t_device_us[0] == 0
    assert s.streams["emg"].t_device_us[-1] == 359_998_000
    assert s.streams["imu"].t_device_us[-1] == 359_990_000
    assert s.streams["flex"].t_device_us[-1] == 359_980_000
    # SMB1 路径保存了 raw 原码；原始肌电旁路（未滤波）
    assert s.streams["emg"].raw is not None and s.streams["emg"].filtered is False
    assert len(s.streams["emg"].raw) == 180000


def test_sim01_replay_equals_log(sim01_source):
    log = load_session(sim01_source, mode="log")
    rep = load_session(sim01_source, mode="replay")
    assert rep.sample_counts == log.sample_counts == {"emg": 180000, "imu": 36000, "flex": 18000}
    assert rep.gaps == () and log.gaps == ()
    assert rep.clock.rate == log.clock.rate
    for ch in ("emg", "imu", "flex"):
        a, b = rep.streams[ch], log.streams[ch]
        assert a.values == b.values
        assert a.raw == b.raw
        assert a.seq == b.seq
        assert a.t_device_us == b.t_device_us
        assert a.t_session_ms == b.t_session_ms
        assert a.continuity_ids == b.continuity_ids
        assert a.warmup == b.warmup


def test_sim01_wire_vs_csv_half_lsb_all_columns(sim01_csv, sim01_source):
    wire = load_session(sim01_source, mode="log")
    # print 每个通道/列的最大绝对差与首个违例位置（超过 tolerance 才算）
    report = {}
    tol = HALF
    # EMG 1 列
    c = sim01_csv.streams["emg"].values
    w = wire.streams["emg"].values
    assert len(c) == len(w) == 180000
    diffs = [abs(a - b) for a, b in zip(c, w)]
    mx = max(diffs)
    first_bad = next((i for i, d in enumerate(diffs) if d > tol["emg_uV"] + 1e-12), None)
    report["emg_uV"] = (mx, first_bad)
    assert mx <= tol["emg_uV"] + 1e-12
    assert first_bad is None

    # IMU 9 轴
    ci = sim01_csv.streams["imu"].values
    wi = wire.streams["imu"].values
    assert len(ci) == len(wi) == 36000
    names = list(CSV_HEADERS["imu"][1:])
    maxima = [0.0] * 9
    first_bad_col = [None] * 9
    for k in range(len(ci)):
        arow, brow = ci[k], wi[k]
        for j in range(9):
            d = abs(arow[j] - brow[j])
            if d > maxima[j]:
                maxima[j] = d
            if first_bad_col[j] is None and d > tol[names[j]] + 1e-12:
                first_bad_col[j] = k
    for j, name in enumerate(names):
        report[name] = (maxima[j], first_bad_col[j])
        assert maxima[j] <= tol[name] + 1e-12, (name, maxima[j])
        assert first_bad_col[j] is None
    # FLEX：整数 ADC 应逐点相等（0 误差，非“半 LSB”）
    cf = sim01_csv.streams["flex"].values
    wf = wire.streams["flex"].values
    assert cf == wf
    report["flex_adc"] = (0.0, None)

    # 至少有一些列因为 re-encode 量化有非零差（否则可能同一路径误比较）
    assert max(report["emg_uV"][0], max(maxima)) > 0.0
    # 半 LSB tolerance 常数本身与任务书/协议表一致（记录在证据里）
    assert tol["emg_uV"] == pytest.approx(400000 / 8388607 / 2, rel=0, abs=1e-18)


def test_inference_view_removes_labels_and_paths(sim01_csv):
    s = sim01_csv
    v = s.inference_view()
    assert not hasattr(v, "exercise") and not hasattr(v, "subject") and not hasattr(v, "index_meta")
    assert v.session_id != s.session_id
    assert "curl" not in v.session_id.lower()
    summary = json.dumps(v.summary()).lower()
    assert "curl" not in summary and "sim01" not in summary and "emg.csv" not in summary
    for ch, st in v.streams.items():
        assert "curl" not in st.stream_id.lower()
        assert all("curl" not in c for c in set(st.continuity_ids))
        assert st.t_session_ms == s.streams[ch].t_session_ms
        assert st.values == s.streams[ch].values
        assert st.warmup == s.streams[ch].warmup
        assert st.filtered is False
    assert v.clock is None
    # 数据集管理视图仍有标签（仅给评估使用）
    assert s.exercise == "curl" and s.subject == "SIM01"


def test_csv_grid_validator_rejects_non_grid_times():
    with pytest.raises(SessionFormatError) as e:
        _csv_grid_info([0.0, 2.0, 5.0], "emg")
    assert e.value.code == "csv_time_grid"
    with pytest.raises(SessionFormatError) as e2:
        _csv_grid_info([0.0, 1.0, 2.0], "emg")
    assert e2.value.code == "csv_time_grid"
    assert _csv_grid_info([0.0, 2.0, 4.0], "emg")["fs_measured"] == 500.0


def test_load_session_accepts_index_row_mapping(data_root, sim01_source):
    row = dict(sim01_source.index_meta)
    s = load_session(row, data_root=data_root, mode="csv")
    assert s.sample_counts == {"emg": 180000, "imu": 36000, "flex": 18000}
    assert s.exercise == "curl" and s.subject == "SIM01"
