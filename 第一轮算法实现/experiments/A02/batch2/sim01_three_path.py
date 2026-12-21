#!/usr/bin/env python3
"""SIM01/curl 三条路径（CSV / 串口日志 / 回放 JSON）先核对，并写出 JSON 证据。

    cd E
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/sim01_three_path.py
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.acquisition import load_index, load_session  # noqa: E402
from smartmuscle.acquisition.protocol import (  # noqa: E402
    ACCEL_SCALE_M_S2_PER_LSB,
    EMG_SCALE_UV_PER_LSB,
    GYRO_SCALE_RAD_S_PER_LSB,
    MAG_SCALE_UT_PER_LSB,
    decode_replay_file,
    read_replay_fragments,
)

D = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"
IMU_COLS = ["ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s", "mx_uT", "my_uT", "mz_uT"]
TOL = {
    "emg_uV": EMG_SCALE_UV_PER_LSB / 2,
    **{c: ACCEL_SCALE_M_S2_PER_LSB / 2 for c in IMU_COLS[:3]},
    **{c: GYRO_SCALE_RAD_S_PER_LSB / 2 for c in IMU_COLS[3:6]},
    **{c: MAG_SCALE_UT_PER_LSB / 2 for c in IMU_COLS[6:]},
    "flex_adc": 0.0,
}


def main() -> int:
    src = next(s for s in load_index(D / "场次索引.csv") if s.session_id == "SIM01:curl")
    csv_s = load_session(src, mode="csv")
    log_s = load_session(src, mode="log")
    rep_s = load_session(src, mode="replay")

    # direct replay byte-stream reconstruction
    rep = decode_replay_file(src.replay)
    log_bytes = src.device_reencoded.read_bytes()

    out: dict = {
        "session": "SIM01:curl",
        "counts": {
            "csv": csv_s.sample_counts,
            "log": log_s.sample_counts,
            "replay": rep_s.sample_counts,
        },
        "counts_equal": csv_s.sample_counts == log_s.sample_counts == rep_s.sample_counts,
        "time_equality_csv_vs_wire": {
            ch: (rep_s.streams[ch].t_session_ms == csv_s.streams[ch].t_session_ms) for ch in ("emg", "imu", "flex")
        },
        "replay_vs_log": {
            "block_count": rep.block_count,
            "fragment_count": rep.fragment_count,
            "line_count": rep.line_count,
            "diagnostic_count": len(rep.diagnostics),
            "trailing_residual_bytes": rep.trailing_residual_bytes,
            "reconstructed_bytes_equal_log_bytes": rep.reconstructed_bytes == log_bytes,
            "reconstructed_bytes_len": len(rep.reconstructed_bytes),
            "log_bytes_len": len(log_bytes),
        },
        "clock": {
            "log": {
                "rate": log_s.clock.rate,
                "fit_residual_bound_ms": log_s.clock.fit_residual_bound_ms,
                "validation_error_bound_ms": log_s.clock.validation_error_bound_ms,
                "pair_count": log_s.clock.pair_count,
                "validation_pair_count": log_s.clock.validation_pair_count,
                "clock_segments": len(log_s.clock_segments),
            },
            "replay": {
                "rate": rep_s.clock.rate,
                "fit_residual_bound_ms": rep_s.clock.fit_residual_bound_ms,
                "validation_error_bound_ms": rep_s.clock.validation_error_bound_ms,
                "pair_count": rep_s.clock.pair_count,
                "validation_pair_count": rep_s.clock.validation_pair_count,
                "clock_segments": len(rep_s.clock_segments),
            },
        },
        "gaps": {"csv": len(csv_s.gaps), "log": len(log_s.gaps), "replay": len(rep_s.gaps)},
        "diagnostics": {"log": len(log_s.diagnostics), "replay": len(rep_s.diagnostics)},
        "coverage_right_ms": {
            "csv": {ch: csv_s.coverage[ch].coverage_right_ms for ch in csv_s.coverage},
            "log": {ch: log_s.coverage[ch].coverage_right_ms for ch in log_s.coverage},
            "replay": {ch: rep_s.coverage[ch].coverage_right_ms for ch in rep_s.coverage},
        },
        "columns": {},
    }

    for name in ("emg_uV", "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s", "mx_uT", "my_uT", "mz_uT", "flex_adc"):
        tol = TOL[name]
        mx = 0.0
        arg = None
        over = 0
        first_over = None
        if name == "emg_uV":
            av = rep_s.streams["emg"].values
            bv = csv_s.streams["emg"].values
            it = zip(range(len(av)), av, bv)
            for i, a, b in it:
                d = abs(a - b)
                if d > mx:
                    mx, arg = d, i
                if d > tol + 1e-12:
                    over += 1
                    if first_over is None:
                        first_over = i
        elif name == "flex_adc":
            av = rep_s.streams["flex"].values
            bv = csv_s.streams["flex"].values
            for i, (a, b) in enumerate(zip(av, bv)):
                d = abs(a - b)
                if d > mx:
                    mx, arg = d, i
                if d > 1e-12:
                    over += 1
                    if first_over is None:
                        first_over = i
        else:
            j = IMU_COLS.index(name)
            av = rep_s.streams["imu"].values
            bv = csv_s.streams["imu"].values
            for i, (arow, brow) in enumerate(zip(av, bv)):
                d = abs(arow[j] - brow[j])
                if d > mx:
                    mx, arg = d, i
                if d > tol + 1e-12:
                    over += 1
                    if first_over is None:
                        first_over = i
        out["columns"][name] = {
            "max_abs_diff": mx,
            "max_at_sample_index": arg,
            "tolerance_half_lsb": tol,
            "n_over_tolerance": over,
            "first_over_tolerance_sample_index": first_over,
        }

    out["all_pass"] = (
        out["counts_equal"]
        and all(out["time_equality_csv_vs_wire"].values())
        and out["replay_vs_log"]["reconstructed_bytes_equal_log_bytes"]
        and out["replay_vs_log"]["block_count"] == 4500
        and out["replay_vs_log"]["diagnostic_count"] == 0
        and out["gaps"] == {"csv": 0, "log": 0, "replay": 0}
        and all(v["n_over_tolerance"] == 0 for v in out["columns"].values())
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
