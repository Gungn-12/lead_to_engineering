#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""Materialise the no-IMU EMG+FLEX saved prediction segments through A09's rule.

This is a saved-prediction replay, not online A09 output.  It reads the A08
saved event detail (mode EMG+FLEX and helper FLEX) and invokes A09's actual
historical splitting functions.  It writes only experiments/A10/batch5/.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from smartmuscle.repetitions.historical import read_event_detail, replay_historical_split
from smartmuscle.repetitions.splitting import flex_gaps_from_intervals, historical_split_interval

BATCH = ROOT / "experiments" / "A10" / "batch5"
EVENTS = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估" / "评估" / "事件匹配明细.csv"
SESSIONS = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估" / "右大臂五动作训练记录" / "五动作_时序与标签" / "sessions.csv"
OUTPUT = BATCH / "a09_no_imu_emg_flex_segments.json"


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            d.update(block)
    return d.hexdigest()


def main() -> dict:
    sessions = pd.read_csv(SESSIONS)
    rows = read_event_detail(EVENTS)
    replay = replay_historical_split(rows, main_mode="EMG+FLEX", helper_modes=("FLEX",), tolerance_ms=500, min_subsegment_ms=500.0)
    predictions: dict[tuple[str, str], dict[str, set[tuple[int, int]]]] = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if row.get("pred_on_ms") and row.get("pred_off_ms"):
            key = (row["subject"], row["exercise"])
            predictions[key][row["mode"]].add((int(float(row["pred_on_ms"])), int(float(row["pred_off_ms"]))))

    sessions_out = []
    raw_count = split_count = 0
    for session in sessions.itertuples(index=False):
        key = (str(session.subject), str(session.exercise))
        main = sorted(predictions[key].get("EMG+FLEX", set()))
        flex = sorted(predictions[key].get("FLEX", set()))
        gaps = flex_gaps_from_intervals(flex)
        split_rows = []
        for a, b in main:
            split = historical_split_interval(a, b, gaps, min_subsegment_ms=500.0)
            for index, (start, end) in enumerate(split.segments):
                split_rows.append(
                    {
                        "start_ms": int(start),
                        "end_ms": int(end),
                        "parent_start_ms": int(a),
                        "parent_end_ms": int(b),
                        "parent_segment_index": index,
                        "cuts": [[int(u), int(v)] for u, v in split.cuts],
                    }
                )
        split_rows.sort(key=lambda item: (item["start_ms"], item["end_ms"], item["parent_start_ms"]))
        raw_count += len(main)
        split_count += len(split_rows)
        sessions_out.append(
            {
                "subject": key[0],
                "exercise": key[1],
                "emg_flex_raw_intervals": [[int(a), int(b)] for a, b in main],
                "flex_helper_intervals": [[int(a), int(b)] for a, b in flex],
                "a09_no_imu_segments": split_rows,
            }
        )
    assert raw_count == 3085 and split_count == 3125
    assert replay["before"]["n_pred"] == raw_count and replay["after"]["n_pred"] == split_count
    payload = {
        "schema_version": "a10.a09_no_imu_prediction_segments.v1",
        "module_version": "A10-B5-R1",
        "evidence_level": "saved_prediction_replay_through_A09_historical_rule_no_retraining",
        "note": (
            "No-IMU path assumption: A08 saved EMG+FLEX candidates, with FLEX predicted intervals as gap helpers; "
            "A09's actual historical splitting functions materialise the per-repetition intervals. "
            "The delivered A09 batch-4 file was only for the three-path main detector; this file is a batch-5 "
            "derived no-IMU counterpart and is not claimed as online A09 output."
        ),
        "source_csv": str(EVENTS.relative_to(ROOT.parent)),
        "source_csv_sha256": sha256(EVENTS),
        "sessions_csv_sha256": sha256(SESSIONS),
        "a09_functions": [
            "smartmuscle.repetitions.splitting.flex_gaps_from_intervals",
            "smartmuscle.repetitions.splitting.historical_split_interval",
        ],
        "config": {"main_mode": "EMG+FLEX", "helper_mode": "FLEX", "tolerance_ms": 500, "min_subsegment_ms": 500.0},
        "counts": {
            "emg_flex_raw_intervals": raw_count,
            "flex_helper_intervals": sum(len(v.get("FLEX", ())) for v in predictions.values()),
            "split_segments": split_count,
        },
        "a09_replay_before": replay["before"],
        "a09_replay_after": replay["after"],
        "sessions": sessions_out,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"counts": payload["counts"], "before_double": replay["before"]["double_boundary_tp"], "after_double": replay["after"]["double_boundary_tp"], "output": str(OUTPUT.relative_to(ROOT))}, ensure_ascii=False))
    return payload


if __name__ == "__main__":
    main()
