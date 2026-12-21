#!/usr/bin/env python3
"""历史「首 5 秒」统计单独留存，仅用于复现/对照，**不**接入 calibrate。

读取只读数据包 D 中 SIM01 / curl 的原始三路 CSV，按“每场起始静息段”的
历史口径取前 5 秒（FLEX 50 Hz → 250 点；EMG 500 Hz → 2500 点；IMU 100 Hz
→ 500 点），计算中位数 / 稳健 σ / RMS / 三轴零偏；并记录它与
``场次索引.csv`` 中 ``rest_median_adc`` 列的差异。

注意：这是**历史复现路径**，不是部署标准（静息 3–5 s + 3 次可信试做）。
calibrate() 不读取本脚本输出；它只接受显式的 rest + trials 输入。
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]
DATA = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"


def _robust_sigma(values: list[float]) -> float:
    med = statistics.median(values)
    mad = statistics.median([abs(v - med) for v in values])
    return 1.4826 * mad


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    rows = list(csv.DictReader((DATA / "场次索引.csv").open(encoding="utf-8-sig", newline="")))
    row = next(r for r in rows if r["subject"] == "SIM01" and r["exercise"] == "curl")
    files = {"flex": DATA / row["raw_flex"], "emg": DATA / row["raw_emg"], "imu": DATA / row["raw_imu"]}

    # FLEX first 5 s
    flex_vals = []
    with files["flex"].open(newline="") as f:
        for r in csv.DictReader(f):
            if float(r["t_ms"]) < 5000.0:
                flex_vals.append(float(r["flex_adc"]))
    # EMG first 5 s
    emg_vals = []
    with files["emg"].open(newline="") as f:
        for r in csv.DictReader(f):
            if float(r["t_ms"]) < 5000.0:
                emg_vals.append(float(r["emg_uV"]))
    # IMU gyro first 5 s
    gx, gy, gz = [], [], []
    with files["imu"].open(newline="") as f:
        for r in csv.DictReader(f):
            if float(r["t_ms"]) < 5000.0:
                gx.append(float(r["gx_rad_s"]))
                gy.append(float(r["gy_rad_s"]))
                gz.append(float(r["gz_rad_s"]))

    flex_med = statistics.median(flex_vals)
    index_rest = float(row["rest_median_adc"])
    summary = {
        "evidence_level": "historical_first5s_reproduction_only",
        "not_for_deployment_calibration": True,
        "session": {"subject": "SIM01", "exercise": "curl"},
        "window": {"start_ms": 0.0, "end_ms": 5000.0, "rule": "t_ms < 5000 from raw CSV"},
        "source_files": {k: {"path": str(v.relative_to(E.parent)), "sha256": _sha256(v)} for k, v in files.items()},
        "flex": {
            "n": len(flex_vals),
            "median_adc": flex_med,
            "robust_sigma_adc": _robust_sigma(flex_vals),
            "min_adc": min(flex_vals),
            "max_adc": max(flex_vals),
        },
        "index_row_rest_median_adc": index_rest,
        "index_vs_first250_median_abs_diff_adc": abs(index_rest - flex_med),
        "emg": {
            "n": len(emg_vals),
            "mean_uV": statistics.fmean(emg_vals),
            "rms_uV": math.sqrt(statistics.fmean(v * v for v in emg_vals)),
            "sigma_uV": statistics.stdev(emg_vals),
        },
        "gyro": {
            "n": len(gx),
            "bias_rad_s": [statistics.fmean(gx), statistics.fmean(gy), statistics.fmean(gz)],
            "sigma_rad_s": [statistics.stdev(gx), statistics.stdev(gy), statistics.stdev(gz)],
        },
        "conclusion": (
            "历史首 5 秒统计与场次索引的 rest_median_adc 不一致；它只保留用于复现，"
            "不能替代部署标准（显式 3–5 s 静息 + 3 次方向可信试做）。calibrate 不读取本文件。"
        ),
    }
    out = HERE / "historical_first5s_reproduction.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "source_files"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
