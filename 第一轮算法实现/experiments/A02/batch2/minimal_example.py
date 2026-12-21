#!/usr/bin/env python3
"""A02 最小可执行示例（从 E 运行，只读 D 数据）。输出 JSON 到 stdout。

    cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/minimal_example.py \
        > experiments/A02/batch2/minimal_example_output.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.acquisition import (  # noqa: E402
    ClockFit,
    IngestConfig,
    IngestState,
    decode_block,
    fit_clock,
    load_index,
    load_session,
    map_time,
)

D = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"


def main() -> int:
    sources = load_index(D / "场次索引.csv")
    src = next(s for s in sources if s.subject == "SIM01" and s.exercise == "curl")

    out: dict = {}

    # 1) 单个全通道块：40/8/4 点、首样本同起点、最后偏移 78/70/60 ms
    line = open(src.device_reencoded, "rb").readline()
    b = decode_block(line)
    emg, imu, flex = b.channels["emg"], b.channels["imu"], b.channels["flex"]
    out["decode_block"] = {
        "counts": dict(b.counts),
        "rates_hz": dict(b.rates_hz),
        "seq": dict(b.seq),
        "t0_us": b.t0_us,
        "mag_valid": b.mag_valid,
        "imu_axes": b.imu_axes,
        "last_offset_ms": {
            "emg": emg.sample_time_us(emg.sample_count - 1) / 1000.0,
            "imu": imu.sample_time_us(imu.sample_count - 1) / 1000.0,
            "flex": flex.sample_time_us(flex.sample_count - 1) / 1000.0,
        },
        "emg_first_uV": emg.values[0],
        "flex_first_adc": flex.values[0],
    }

    # 2) 已知仿射：t_session = 1.0001*t_device(ms) + 30 ms；独立点验差
    pairs = [(0.0, 30.0), (1000.0, 1030.1), (4000.0, 4030.4), (25000.0, 25032.5)]
    fit = fit_clock(
        pairs,
        t_device_unit="ms",
        t_session_unit="ms",
        validation_pairs=[(1234.5, 1264.62345)],
    )
    out["clock"] = {
        "rate": fit.rate,
        "session_time_origin_ms": fit.session_time_origin_ms,
        "fit_residual_bound_ms": fit.fit_residual_bound_ms,
        "validation_error_bound_ms": fit.validation_error_bound_ms,
        "map_time_us_1234500": map_time(fit, 1_234_500),
        "expected": 1264.62345,
    }

    # 3) load_session：CSV / log 三路点数
    csv_s = load_session(src, mode="csv")
    log_s = load_session(src, mode="log")
    out["load_session"] = {
        "csv_samples": csv_s.sample_counts,
        "csv_last_t_ms": {k: v.t_session_ms[-1] for k, v in csv_s.streams.items()},
        "csv_coverage_right_ms": {k: v.coverage_right_ms for k, v in csv_s.coverage.items()},
        "log_samples": log_s.sample_counts,
        "log_gaps": len(log_s.gaps),
        "log_clock_rate": log_s.clock.rate,
        "log_validation_error_bound_ms": log_s.clock.validation_error_bound_ms,
        "emg_raw_bypass_filtered": csv_s.streams["emg"].filtered,
    }

    # 4) 有状态：跳过第 2 块 → 缺口 + 新 continuity + 预热（示例用 window=1）
    text_lines = src.device_reencoded.read_text(encoding="utf-8", errors="strict").splitlines()
    st = IngestState(
        session_id="demo:SIM01:curl",
        clock=ClockFit.identity(),
        config=IngestConfig(reorder_window_blocks=1, warmup_ms=100),
    )
    st.push_block(decode_block(text_lines[0]))
    r = st.push_block(decode_block(text_lines[2]))
    gap = next(g for g in r.gaps if g.channel == "emg")
    out["gap_demo"] = {
        "gap_channel": gap.channel,
        "start_sample_index": gap.start_sample_index,
        "end_sample_index": gap.end_sample_index,
        "start_ms": gap.start_ms,
        "end_ms": gap.end_ms,
        "continuity_changed": gap.continuity_id != gap.next_continuity_id,
        "warmup_until_ms": r.resets[0].warmup_until_ms,
        "coverage_right_ms_after": st.current_coverage("emg").coverage_right_ms,
    }

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
