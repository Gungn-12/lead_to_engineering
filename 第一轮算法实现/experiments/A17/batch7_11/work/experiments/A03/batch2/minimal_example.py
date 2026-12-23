#!/usr/bin/env python3
"""A03 最小调用：从 E 直接运行，固定输入 -> 预期 = 实际。

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A03/batch2/minimal_example.py

输出写到同目录 minimal_example_output.json（stdout 也打印）。
读取本地真实 D 的 manifest / 折清单；事件示例为最小合成数组（不是实测结果）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from datasets import (  # noqa: E402
    build_inference_manifest,
    build_manifest,
    iter_sessions,
    loso_splits,
    reference_events,
)
from evaluation import match_events, score_predictions  # noqa: E402

D = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"


def main() -> int:
    ref = [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"}]
    pred = [{"prediction_id": "p", "start_ms": 1500, "end_ms": 2500, "predicted_class": "curl"}]
    m = match_events(ref, pred)
    score = score_predictions(m)["overall"]["event"]

    manifest = build_manifest(D)
    entries = list(iter_sessions(D))
    splits = loso_splits(manifest)
    refs = reference_events(manifest)
    im = build_inference_manifest(manifest)
    out = {
        "inputs": "[synth] ref 1000..2000, pred 1500..2500, both class=curl; local D manifest",
        "match_counts": {
            "n_ref": m.counts["n_ref"],
            "n_pred": m.counts["n_pred"],
            "start_matched": m.counts["start_matched"],
            "double_boundary_tp": m.counts["double_boundary_tp"],
            "joint_tp": m.counts["joint_tp"],
            "tail": m.counts["tail"],
        },
        "row": {
            "status": m.rows[0]["status"],
            "start_error_ms": m.rows[0]["start_error_ms"],
            "end_error_ms": m.rows[0]["end_error_ms"],
            "boundary_ok": m.rows[0]["boundary_ok"],
            "class_correct": m.rows[0]["class_correct"],
            "joint_success": m.rows[0]["joint_success"],
        },
        "f1": {
            "start": score["start"]["f1"],
            "double_boundary": score["double_boundary"]["f1"],
            "joint": score["joint"]["f1"],
            "denominator": score["double_boundary"]["f1_denominator"],
        },
        "manifest": {
            "session_count": len(manifest),
            "first_sessions_csv_line": entries[0].sessions_csv_line,
            "first_session_id": entries[0].session_id,
            "manifest_digest": manifest.manifest_digest,
            "reference_event_count": len(refs),
            "reference_end_is_pause_start": refs[0]["end_ms"] == 32000.0 or refs[0]["end_ms"] < refs[0]["raw_end_ms"],
            "inference_input_count": im["input_count"],
        },
        "loso": {
            "fold_count": splits.fold_count,
            "fold0_id": splits.folds[0]["fold_id"],
            "fold0_train_count": splits.folds[0]["train_count"],
            "fold0_test_count": splits.folds[0]["test_count"],
            "fold0_test_rows": splits.folds[0]["test_rows"],
        },
        "expected": {
            "status": "tp", "start_error_ms": 500.0, "end_error_ms": 500.0,
            "double_boundary_tp": 1, "joint_tp": 1, "tail": 0,
            "double_boundary_f1": 1.0, "joint_f1": 1.0,
            "session_count": 100, "first_sessions_csv_line": 2,
            "reference_event_count": 3173, "fold_count": 20,
            "fold0_train_count": 95, "fold0_test_count": 5,
            "fold0_test_rows": [2, 22, 42, 62, 82],
        },
        "actual_matches_expected": {
            "status": m.rows[0]["status"] == "tp",
            "errors": m.rows[0]["start_error_ms"] == 500.0 and m.rows[0]["end_error_ms"] == 500.0,
            "counts": m.counts["double_boundary_tp"] == 1 and m.counts["joint_tp"] == 1 and m.counts["tail"] == 0,
            "f1": score["double_boundary"]["f1"] == 1.0 and score["joint"]["f1"] == 1.0,
            "manifest": len(manifest) == 100 and entries[0].sessions_csv_line == 2,
            "refs": len(refs) == 3173,
            "splits": splits.fold_count == 20 and splits.folds[0]["train_count"] == 95
            and splits.folds[0]["test_count"] == 5 and splits.folds[0]["test_rows"] == [2, 22, 42, 62, 82],
        },
    }
    out_path = HERE / "minimal_example_output.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if all(out["actual_matches_expected"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
