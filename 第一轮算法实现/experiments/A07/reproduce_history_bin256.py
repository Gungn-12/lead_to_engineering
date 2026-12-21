"""Read-only historical reproduction check for history_bin256 (H07 table).

Reads the historical per-repetition table and raw EMG CSVs but writes only
the evidence JSON next to this script.

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A07/reproduce_history_bin256.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.emg_features import (  # noqa: E402
    CONFIG_VERSION,
    MODULE_VERSION,
    history_bin256,
    welch_v04,
)

DATA = Path(
    "/Users/huangleran/Desktop/lead_to_engineering/05_训练数据与评估/"
    "五动作成品数据与评估/右大臂五动作训练记录"
)
TABLE = DATA / "五动作_分析结果" / "逐次动作指标.csv"
RAW = DATA / "五动作_时序与标签"
OUT = E / "experiments" / "A07" / "history_bin256_reproduction.v1.json"


def main() -> None:
    started = time.time()
    table = pd.read_csv(TABLE)
    cache: dict[tuple[str, str], np.ndarray] = {}
    mismatches = []
    n_match_rounding = 0
    max_abs_mdf = 0.0
    max_abs_rms = 0.0
    welch_max_mdf = 0.0
    n_welch_available = 0
    tables_sha = hashlib.sha256(TABLE.read_bytes()).hexdigest()
    for row in table.itertuples():
        key = (str(row.exercise), str(row.subject))
        if key not in cache:
            path = RAW / row.exercise / row.subject / "emg.csv"
            cache[key] = pd.read_csv(path, usecols=["emg_uV"])["emg_uV"].to_numpy(dtype=np.float64)
        emg = cache[key]
        a = int(row.start_ms)
        b = int(row.pause_start_ms)
        x = emg[(a + 1) // 2 : (b + 1) // 2]
        result = history_bin256(x, sampling_rate_hz=500.0, scope="rep_historical", branch="raw")
        rms = float(np.sqrt(np.mean(x * x))) if x.size else float("nan")
        d_mdf = abs(float(result.mdf_hz) - float(row.MDF)) if result.mdf_hz is not None else float("inf")
        d_rms = abs(rms - float(row.RMS))
        max_abs_mdf = max(max_abs_mdf, d_mdf)
        max_abs_rms = max(max_abs_rms, d_rms)
        ok = d_mdf <= 5.1e-6 and d_rms <= 5.1e-6
        if ok:
            n_match_rounding += 1
        elif len(mismatches) < 20:
            mismatches.append(
                {
                    "exercise": row.exercise, "subject": row.subject, "set": int(row.set),
                    "rep": int(row.rep), "table_mdf": float(row.MDF),
                    "ours_mdf": result.mdf_hz, "table_rms": float(row.RMS), "ours_rms": rms,
                }
            )
        # Read-only context: how different is the new welch_v04 on the same slice?
        w = welch_v04(x, sampling_rate_hz=500.0, scope="rep_historical", branch="raw")
        if w.mdf_hz is not None:
            welch_max_mdf = max(welch_max_mdf, abs(w.mdf_hz - float(row.MDF)))
            n_welch_available += 1

    summary = {
        "schema_version": "a07.history_bin256_reproduction.v1",
        "module_version": MODULE_VERSION,
        "config_version": CONFIG_VERSION,
        "inputs": {
            "table": str(TABLE),
            "table_sha256": tables_sha,
            "raw_dir": str(RAW),
            "n_sessions_loaded": len(cache),
        },
        "n_rows": int(len(table)),
        "n_match_within_table_5dp_rounding": int(n_match_rounding),
        "max_abs_diff_mdf_hz": float(max_abs_mdf),
        "max_abs_diff_rms_uV": float(max_abs_rms),
        "tolerance": {"abs": 5.1e-6, "note": "historical table stores 5-decimal rounded values"},
        "mismatches": mismatches,
        "read_only_context_not_an_acceptance": {
            "n_rows_welch_available": n_welch_available,
            "max_abs_welch_v04_minus_history_mdf_hz": float(welch_max_mdf),
            "note": "history_bin256 and welch_v04 are different definitions and are not required to agree",
        },
        "elapsed_s": round(time.time() - started, 3),
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "n_rows", "n_match_within_table_5dp_rounding", "max_abs_diff_mdf_hz",
        "max_abs_diff_rms_uV", "elapsed_s")}, ensure_ascii=False))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
