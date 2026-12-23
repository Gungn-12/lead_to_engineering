#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""Derive per-person and per-action breakdowns from the saved A10 auto predictions.

No retraining, no raw-waveform read: consumes the already generated prediction
CSV + the plan table only for evaluation denominators/labels.  This is still
offline saved-prediction evidence, not online/end-side measurement.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from smartmuscle.classification import CLASSES

EXPERIMENT_DIR = ROOT / "experiments" / "A10"
PRED_CSV = EXPERIMENT_DIR / "historical_auto_predictions.csv"
OUTPUT = EXPERIMENT_DIR / "historical_auto_breakdown.json"
REPS_CSV = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估" / "右大臂五动作训练记录" / "五动作_分析结果" / "逐次动作指标.csv"
DETECTORS = ("三路", "FLEX", "三路加FLEX拆分")
MODES = ("B", "BP", "SP")


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            d.update(block)
    return d.hexdigest()


def main() -> None:
    reps = pd.read_csv(REPS_CSV)
    frame = pd.read_csv(PRED_CSV)
    n_ref_by_subject = reps.groupby("subject").size().to_dict()
    n_ref_by_action = reps.groupby("exercise").size().to_dict()
    assert int(sum(n_ref_by_subject.values())) == 3173 == int(sum(n_ref_by_action.values()))
    out = {
        "schema_version": "a10.historical_auto_breakdown.v1",
        "module_version": "A10-B4-R1",
        "source_csv": str(PRED_CSV.relative_to(ROOT)),
        "source_csv_sha256": sha256(PRED_CSV),
        "plan_reps_csv_sha256": sha256(REPS_CSV),
        "evidence_level": "offline_saved_prediction_breakdown_no_retraining",
        "definition": "Per-subject/action view of B/BP/SP predictions; joint requires both boundary_ok and predicted==exercise. joint_f1=2*joint_correct/(n_ref+n_pred). n_ref denominators are total plan reps for that subject/action (not detector-specific).",
        "per_detector": {},
    }
    for detector in DETECTORS:
        sub = frame[frame["detector"] == detector]
        det_out = {}
        for mode in MODES:
            pred = sub[f"{mode}_pred"].astype(str)
            truth = sub["exercise"].astype(str)
            boundary = sub["boundary_ok"].astype(bool)
            joint = (pred == truth) & boundary
            item = {
                "n_pred": int(len(sub)),
                "n_ref": int(len(reps)),
                "errors_all": int((pred != truth).sum()),
                "accuracy_all": float((pred == truth).mean()),
                "joint_correct": int(joint.sum()),
                "joint_f1": float(2 * int(joint.sum()) / (len(reps) + len(sub))),
                "by_subject": {},
                "by_action": {},
                "confusion_matrix_all_rows_actual_columns_predicted": {
                    actual: {predicted: int(((truth == actual) & (pred == predicted)).sum()) for predicted in CLASSES}
                    for actual in CLASSES
                },
            }
            for subject in sorted(sub["subject"].unique()):
                mask = sub["subject"] == subject
                n_pred = int(mask.sum())
                n_ref = int(n_ref_by_subject[subject])
                joint_c = int(joint[mask].sum())
                item["by_subject"][subject] = {
                    "n_pred": n_pred,
                    "n_ref": n_ref,
                    "errors_all": int((pred[mask] != truth[mask]).sum()),
                    "joint_correct": joint_c,
                    "joint_f1": float(2 * joint_c / (n_ref + n_pred)),
                }
            for action in CLASSES:
                mask = sub["exercise"] == action
                n_pred = int(mask.sum())
                n_ref = int(n_ref_by_action[action])
                joint_c = int(joint[mask].sum())
                item["by_action"][action] = {
                    "n_pred": n_pred,
                    "n_ref": n_ref,
                    "errors_all": int((pred[mask] != truth[mask]).sum()),
                    "joint_correct": joint_c,
                    "joint_f1": float(2 * joint_c / (n_ref + n_pred)),
                }
            det_out[mode] = item
        out["per_detector"][detector] = det_out
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", OUTPUT.relative_to(ROOT), "detectors", len(out["per_detector"]))


if __name__ == "__main__":
    main()
