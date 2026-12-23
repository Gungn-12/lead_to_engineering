"""A02 → A01 冻结契约的桥：coverage_boundary / gap / clock_segment 记录有效性。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from smartmuscle.acquisition import (
    ClockFit,
    IngestConfig,
    IngestState,
    clock_segment_record,
    coverage_boundary_record,
    gap_record,
    signal_stream_record,
)
from smartmuscle.core import coverage_right_ms, validate_record

from _smb1_fixture import decoded_at

E = Path(__file__).resolve().parents[3]


def _clock_rec():
    fit = ClockFit.identity()
    return clock_segment_record(
        fit,
        record_id="clock-demo-1",
        session_id="sess-demo",
        device_id="dev-demo",
        sequence=0,
        source_ids=["raw-demo"],
        valid_from_ms=0.0,
        valid_to_ms=360000.0,
        available_at_ms=0.0,
    )


def _stream_rec(unit="uV", channel="emg_raw", modality="emg", fs=500.0):
    return signal_stream_record(
        record_id="stream-demo-1",
        device_id="dev-demo",
        binding_segment_id="bind-demo",
        session_id="sess-demo",
        clock_segment_id="clock-demo-1",
        channel=channel,
        modality=modality,
        unit=unit,
        sample_rate_hz=fs,
        grid_origin_device_us=0,
    )


def test_clock_segment_signal_stream_coverage_boundary_records_validate_and_formula_matches():
    clock = _clock_rec()
    stream = _stream_rec()
    assert validate_record(clock).valid, validate_record(clock).to_dict()
    assert validate_record(stream).valid, validate_record(stream).to_dict()

    st = IngestState(session_id="sess-demo", clock=ClockFit.identity())
    st.push_block(decoded_at(0))
    cov = st.current_coverage("emg")
    assert cov is not None
    assert cov.coverage_right_ms == 80.0
    # A01 冻结的覆盖公式 helper 与 A02 state 产生的 coverage right 一致
    expected = coverage_right_ms(
        stream, clock, first_sample_index=cov.first_sample_index, sample_count=cov.sample_count
    )
    assert expected == pytest.approx(cov.coverage_right_ms, abs=1e-9)

    rec = coverage_boundary_record(cov, record_id="cov-demo-1", source_ids=["stream-demo-1"])
    assert validate_record(rec).valid, validate_record(rec).to_dict()
    assert rec["first_sample_index"] == 0 and rec["sample_count"] == 40
    assert rec["coverage_right_ms"] == 80.0 and rec["available_at_ms"] == 80.0


def test_coverage_boundary_after_gap_uses_new_continuity_and_formula():
    clock = _clock_rec()
    stream = _stream_rec()
    st = IngestState(
        session_id="sess-demo",
        clock=ClockFit.identity(),
        config=IngestConfig(reorder_window_blocks=1, warmup_ms=50),
    )
    st.push_block(decoded_at(0))
    st.push_block(decoded_at(2))  # [80,160) ms gap; new continuity begins at sample index 80
    cov = st.current_coverage("emg")
    assert cov.first_sample_index == 80 and cov.sample_count == 40
    assert cov.coverage_right_ms == 240.0
    expected = coverage_right_ms(
        stream, clock, first_sample_index=cov.first_sample_index, sample_count=cov.sample_count
    )
    assert expected == pytest.approx(cov.coverage_right_ms, abs=1e-9)
    rec = coverage_boundary_record(cov, record_id="cov-demo-2", source_ids=["stream-demo-1"])
    assert validate_record(rec).valid
    # 缺口记录也应是 A01 合法单条
    g = st.gaps[0]
    grec = gap_record(g, record_id="gap-demo-1", source_ids=["stream-demo-1"])
    assert validate_record(grec).valid, validate_record(grec).to_dict()
    assert (grec["start_sample_index"], grec["end_sample_index"]) == (40, 80)
    assert (grec["start_ms"], grec["end_ms"]) == (80.0, 160.0)
    assert grec["confirmed"] is True
    assert grec["reason"] == "packet_loss"


def test_config_json_matches_ingestconfig_defaults():
    cfg = json.loads((E / "configs/A02/acquisition.json").read_text(encoding="utf-8"))
    d = IngestConfig()
    assert cfg["parameters"]["warmup_ms"]["value"] == d.warmup_ms
    assert cfg["parameters"]["reorder_window_blocks"]["value"] == d.reorder_window_blocks
    assert cfg["parameters"]["t0_tolerance_us"]["value"] == d.t0_tolerance_us
    assert cfg["parameters"]["box_ms"]["value"] == d.box_ms
    # 未验证的示例参数要明确标记
    assert cfg["parameters"]["warmup_ms"]["verified"] is False
    assert cfg["parameters"]["warmup_ms"]["status"] == "example"
