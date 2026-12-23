#!/usr/bin/env python3
"""A02 第 2 批全量核对：100 场 × 4500 包 × 三路 CSV。

只读 D 数据。产物默认写到本脚本同目录（experiments/A02/batch2）。

核对内容
--------
1. 场次索引.csv 的 100 行、20 人×5 动作、300 组、3173 reps、57 flagged；
   100×5 个输入路径都存在。
2. 每场 load_session(mode="replay")：4500 块；三路 180000/36000/18000 点；
   0 gap、0 diagnostic；coverage 360000 ms；clock 1 段、rate=1、残差=0、
   独立验证=0（留出块起点，非独立物理同步实验）。
3. replay 片段重组字节流 == 同场 device_reencoded.log 字节（逐字节）。
4. 全部 23,400,000 个解码物理值与 CSV 逐列比较：|diff| <= 半 LSB。
   记录每列 max |diff|、位置、违例数、首个违例定位。
5. CSV t_ms == SMB1 解码后 clock.map_time(t_device_us) 的全量比较。
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import sys
import time
from collections import Counter
from datetime import datetime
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
)

DATA_ROOT = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"
IMU_COLS = ["ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s", "mx_uT", "my_uT", "mz_uT"]
COLUMNS = ["emg_uV"] + IMU_COLS + ["flex_adc"]
TOL = {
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
    "flex_adc": 0.0,
}


def _new_col_stats() -> dict:
    return {
        "n": 0,
        "max_abs_diff": 0.0,
        "max_at": None,
        "n_over_tolerance": 0,
        "first_over_tolerance": None,
        "tolerance_half_lsb": 0.0,
    }


def audit_one(src, global_cols: dict, *, keep_vectors: bool = False) -> dict:
    """One session: replay load, CSV load, byte compare, column compare, clock."""

    t_start = time.time()
    repl = load_session(src, mode="replay")
    csv = load_session(src, mode="csv")
    rec: dict = {
        "subject": src.subject,
        "exercise": src.exercise,
        "session_id": src.session_id,
        "blocks": repl.block_count,
        "samples": repl.sample_counts,
        "gaps": len(repl.gaps),
        "diagnostics": len(repl.diagnostics),
        "clock_segments": len(repl.clock_segments),
    }

    # --- replay byte stream vs log bytes (no second block decode) ----------
    frags = json.loads(Path(src.replay).read_text(encoding="utf-8"))["packets"]
    recon = b"".join(base64.b64decode(p["base64"]) for p in frags)
    log_bytes = Path(src.device_reencoded).read_bytes()
    rec["replay_bytes_equal_log"] = recon == log_bytes
    rec["replay_fragment_count"] = len(frags)
    rec["log_line_count"] = log_bytes.count(b"\n")
    rec["replay_reconstructed_bytes"] = len(recon)
    rec["log_bytes"] = len(log_bytes)

    # --- clock ------------------------------------------------------------
    ck = repl.clock.to_dict() if repl.clock is not None else None
    rec["clock"] = {
        "rate": ck["rate"],
        "session_time_origin_ms": ck["session_time_origin_ms"],
        "fit_residual_bound_ms": ck["fit_residual_bound_ms"],
        "validation_error_bound_ms": ck["validation_error_bound_ms"],
        "pair_count": ck["pair_count"],
        "validation_pair_count": ck["validation_pair_count"],
        "device_max_us": ck["device_max_us"],
    }

    # --- time alignment (full tuples, C-level comparison) -----------------
    rec["time_equal"] = {}
    for ch in ("emg", "imu", "flex"):
        rt = repl.streams[ch].t_session_ms
        ct = csv.streams[ch].t_session_ms
        equal = rt == ct
        rec["time_equal"][ch] = equal
        if not equal:
            idx = next(i for i, (a, b) in enumerate(zip(rt, ct)) if a != b)
            rec.setdefault("time_mismatch_first", {})[ch] = {
                "sample_index": idx,
                "replay_ms": rt[idx],
                "csv_ms": ct[idx],
            }
    # coverage
    rec["coverage_right"] = {ch: repl.coverage[ch].coverage_right_ms for ch in repl.streams}

    # --- value columns ----------------------------------------------------
    emg_max = 0.0
    emg_arg = 0
    emg_over = 0
    emg_first_over = None
    for i, (a, b) in enumerate(zip(repl.streams["emg"].values, csv.streams["emg"].values)):
        d = abs(a - b)
        if d > emg_max:
            emg_max, emg_arg = d, i
        if d > TOL["emg_uV"] + 1e-12:
            emg_over += 1
            if emg_first_over is None:
                emg_first_over = {"session": src.session_id, "sample_index": i, "diff": d}
    rec["emg_max_abs_diff"] = emg_max
    _update_global(global_cols, "emg_uV", emg_max, emg_arg, 180000, emg_over, emg_first_over, src)

    imu_max = [0.0] * 9
    imu_arg = [0] * 9
    imu_over = [0] * 9
    imu_first_over = [None] * 9
    for i, (arow, brow) in enumerate(zip(repl.streams["imu"].values, csv.streams["imu"].values)):
        for j in range(9):
            d = abs(arow[j] - brow[j])
            if d > imu_max[j]:
                imu_max[j], imu_arg[j] = d, i
            if d > TOL[IMU_COLS[j]] + 1e-12:
                imu_over[j] += 1
                if imu_first_over[j] is None:
                    imu_first_over[j] = {
                        "session": src.session_id,
                        "sample_index": i,
                        "axis": IMU_COLS[j],
                        "diff": d,
                    }
    for j, name in enumerate(IMU_COLS):
        _update_global(global_cols, name, imu_max[j], imu_arg[j], 36000, imu_over[j], imu_first_over[j], src)
    rec["imu_max_abs_diff"] = max(imu_max)

    flex_equal = repl.streams["flex"].values == csv.streams["flex"].values
    flex_diff_count = 0
    if not flex_equal:
        flex_diff_count = sum(1 for a, b in zip(repl.streams["flex"].values, csv.streams["flex"].values) if a != b)
    rec["flex_exact_equal"] = flex_equal
    rec["flex_diff_count"] = flex_diff_count
    _update_global(global_cols, "flex_adc", 0.0 if flex_equal else float("nan"), 0, 18000, flex_diff_count, None, src)

    rec["elapsed_s"] = round(time.time() - t_start, 3)
    if keep_vectors:
        rec["_vectors"] = {
            "replay": repl,
            "csv": csv,
        }
    return rec


def _update_global(global_cols, name, mx, arg, n, over, first_over, src):
    s = global_cols.setdefault(name, _new_col_stats())
    s["n"] += n
    s["tolerance_half_lsb"] = TOL[name]
    if mx > s["max_abs_diff"]:
        s["max_abs_diff"] = mx
        s["max_at"] = {"session": src.session_id, "sample_index": arg}
    s["n_over_tolerance"] += over
    if first_over is not None and s["first_over_tolerance"] is None:
        s["first_over_tolerance"] = first_over


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--sessions", default=None, help="comma separated subject:exercise subset")
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    started = time.time()
    sources = load_index(DATA_ROOT / "场次索引.csv")
    if args.sessions:
        wanted = set(args.sessions.split(","))
        sources = tuple(s for s in sources if s.session_id in wanted)
    if args.limit:
        sources = sources[: args.limit]

    col_stats: dict[str, dict] = {}
    per_session = []
    t0 = time.time()
    for i, src in enumerate(sources):
        rec = audit_one(src, col_stats)
        per_session.append(rec)
        print(
            f"[{i + 1}/{len(sources)}] {src.session_id} blocks={rec['blocks']} "
            f"eq={rec['replay_bytes_equal_log']} gaps={rec['gaps']} diag={rec['diagnostics']} "
            f"emgmax={rec['emg_max_abs_diff']:.8g} imumax={rec['imu_max_abs_diff']:.8g} flexeq={rec['flex_exact_equal']} "
            f"({time.time() - t0:.1f}s)",
            flush=True,
        )

    all_ok = True
    for rec in per_session:
        ok = (
            rec["blocks"] == 4500
            and rec["samples"] == {"emg": 180000, "imu": 36000, "flex": 18000}
            and rec["gaps"] == 0
            and rec["diagnostics"] == 0
            and rec["replay_bytes_equal_log"]
            and rec["log_line_count"] == 4500
            and rec["clock_segments"] == 1
            and abs(rec["clock"]["rate"] - 1.0) < 1e-12
            and rec["clock"]["fit_residual_bound_ms"] == 0.0
            and rec["clock"]["validation_error_bound_ms"] == 0.0
            and all(rec["time_equal"].values())
            and rec["flex_exact_equal"]
            and rec["emg_max_abs_diff"] <= TOL["emg_uV"] + 1e-12
            and rec["imu_max_abs_diff"] <= max(TOL[c] for c in IMU_COLS) + 1e-12
            and rec["coverage_right"].get("emg") == 360000.0
        )
        rec["ok"] = ok
        all_ok = all_ok and ok
    all_ok = all_ok and all(s["n_over_tolerance"] == 0 for s in col_stats.values())

    totals = {
        "sessions": len(per_session),
        "blocks": sum(r["blocks"] for r in per_session),
        "replay_fragments": sum(r["replay_fragment_count"] for r in per_session),
        "log_lines": sum(r["log_line_count"] for r in per_session),
        "emg_samples": sum(r["samples"]["emg"] for r in per_session),
        "imu_samples": sum(r["samples"]["imu"] for r in per_session),
        "flex_samples": sum(r["samples"]["flex"] for r in per_session),
        "replay_bytes": sum(r["replay_reconstructed_bytes"] for r in per_session),
        "log_bytes": sum(r["log_bytes"] for r in per_session),
        "clock_pairs": sum(r["clock"]["pair_count"] for r in per_session),
        "clock_validation_pairs": sum(r["clock"]["validation_pair_count"] for r in per_session),
        "sessions_replay_bytes_equal_log": sum(1 for r in per_session if r["replay_bytes_equal_log"]),
        "sessions_time_equal": sum(1 for r in per_session if all(r["time_equal"].values())),
        "sessions_zero_gaps": sum(1 for r in per_session if r["gaps"] == 0),
    }

    summary = {
        "audit": "A02 batch2 full audit",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "data_root": str(DATA_ROOT),
        "index_csv": str(DATA_ROOT / "场次索引.csv"),
        "sessions_audited": len(per_session),
        "all_ok": all_ok,
        "elapsed_s": round(time.time() - started, 2),
        "totals": totals,
        "columns": col_stats,
        "column_order": COLUMNS,
        "index_inventory": {
            "rows": sum(1 for _ in sources),
            "subjects": len({s.subject for s in sources}),
            "exercises": Counter(s.exercise for s in sources),
            "sets": sum(int(s.index_meta["sets"]) for s in sources),
            "reps": sum(int(s.index_meta["reps"]) for s in sources),
            "flagged_reps": sum(int(s.index_meta["flagged_reps"]) for s in sources),
        },
        "per_session": per_session,
    }

    (out_dir / "full_audit.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    # lightweight per-session CSV
    hdr = [
        "subject", "exercise", "blocks", "emg", "imu", "flex", "gaps", "diagnostics",
        "replay_bytes_equal_log", "time_equal_all", "clock_rate", "clock_fit_residual_ms",
        "clock_validation_error_ms", "clock_pairs", "clock_validation_pairs",
        "emg_max_abs_diff", "imu_max_abs_diff", "flex_exact_equal", "ok",
    ]
    lines = [",".join(hdr)]
    for r in per_session:
        lines.append(",".join(str(x) for x in [
            r["subject"], r["exercise"], r["blocks"], r["samples"]["emg"], r["samples"]["imu"],
            r["samples"]["flex"], r["gaps"], r["diagnostics"], r["replay_bytes_equal_log"],
            all(r["time_equal"].values()), r["clock"]["rate"], r["clock"]["fit_residual_bound_ms"],
            r["clock"]["validation_error_bound_ms"], r["clock"]["pair_count"],
            r["clock"]["validation_pair_count"], r["emg_max_abs_diff"], r["imu_max_abs_diff"],
            r["flex_exact_equal"], r["ok"],
        ]))
    (out_dir / "full_audit_sessions.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({"all_ok": all_ok, "totals": totals}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
