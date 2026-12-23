"""Aggregate fold-level segmentation runs into OOF tables and summaries."""

from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from . import config as C
from .data import Cache
from .metrics import (
    bootstrap_subject_metric,
    classification_from_cm,
    evaluate_oof,
    per_fold_rows,
)
from .train_seg import FOLD_DIR, PRED_DIR, RUN_SPECS


SEG_DIR = C.RESULTS_DIR / "segmentation"
ORDER = ["tiny", "residual", "mstcn", "early_aug", "cross_aug", "qca", "qca_sup"]


def aggregate_run(run: str, cache: Cache):
    fold_files = [FOLD_DIR / f"{run}_fold{k}.json" for k in range(C.N_FOLDS)]
    missing = [str(p) for p in fold_files if not p.exists()]
    if missing:
        raise FileNotFoundError(f"missing folds for {run}: {missing}")
    fold_js = [json.loads(p.read_text("utf-8")) for p in fold_files]
    oof = np.full(cache.label.shape, -1, dtype=np.int8)
    for fold in range(C.N_FOLDS):
        _, test = cache.fold_indices(fold)
        pred = np.load(PRED_DIR / f"{run}_fold{fold}_clean.npy")
        assert pred.shape == (len(test), C.N_STEPS)
        oof[test] = pred
    assert (oof >= 0).all()
    overall, subjects = evaluate_oof(cache, oof)
    folds = per_fold_rows(cache, oof)
    overall["run"] = run
    overall["parameters"] = int(fold_js[0]["parameters"])
    overall["epochs"] = int(fold_js[0]["epochs"])
    overall["elapsed_train_s"] = float(sum(x["elapsed_train_s"] for x in fold_js))
    overall["device"] = fold_js[0]["device"]
    overall["seed"] = int(C.SEED)
    overall["first_loss_mean"] = float(np.mean([x["first_loss"] for x in fold_js]))
    overall["last_loss_mean"] = float(np.mean([x["last_loss"] for x in fold_js]))
    overall["subject_macro_f1_bootstrap"] = bootstrap_subject_metric(subjects.macro_f1)
    overall["subject_accuracy_bootstrap"] = bootstrap_subject_metric(subjects.accuracy)
    overall["clean_test_macro_f1_folds"] = folds.macro_f1.tolist()

    # Pool confusion matrices over the five held-out folds for each stress condition.
    stress_rows = []
    if "stress" in fold_js[0] and fold_js[0]["stress"]:
        for cond in fold_js[0]["stress"]:
            cm = sum(np.asarray(j["stress"][cond]["cm"], dtype=np.int64) for j in fold_js)
            m = classification_from_cm(cm)
            gate = None
            if fold_js[0]["stress"][cond].get("gate_mean") is not None:
                gate = np.mean([j["stress"][cond]["gate_mean"] for j in fold_js], axis=0)
            row = {"run": run, "condition": cond, **m}
            if gate is not None:
                row["gate_emg"] = float(gate[0])
                row["gate_imu"] = float(gate[1])
                row["gate_flex"] = float(gate[2])
            stress_rows.append(row)
    stress = pd.DataFrame(stress_rows)

    outdir = SEG_DIR
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / f"{run}_summary.json").write_text(
        json.dumps(overall, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    subjects.assign(run=run).to_csv(outdir / f"{run}_subjects.csv", index=False, encoding="utf-8")
    folds.assign(run=run).to_csv(outdir / f"{run}_folds.csv", index=False, encoding="utf-8")
    if not stress.empty:
        stress.to_csv(outdir / f"{run}_stress.csv", index=False, encoding="utf-8")
    np.save(PRED_DIR / f"{run}_oof_clean.npy", oof)
    print(run, "macroF1", round(overall["macro_f1"], 4),
          "boundaryF1@100ms", round(overall.get("boundary_f1_100ms", float("nan")), 4),
          "acc", round(overall["accuracy"], 4))
    return overall, stress


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=",".join(ORDER))
    args = ap.parse_args()
    cache = Cache()
    rows = []
    stress_all = []
    for run in [x.strip() for x in args.runs.split(",") if x.strip()]:
        if not all((FOLD_DIR / f"{run}_fold{k}.json").exists() for k in range(C.N_FOLDS)):
            print("incomplete, skipping", run)
            continue
        overall, stress = aggregate_run(run, cache)
        rows.append(overall)
        if not stress.empty:
            stress_all.append(stress)
    if rows:
        # Single scalar columns plus a few notable metrics for a compact table.
        cols = ["run", "macro_f1", "accuracy", "f1_rest", "f1_concentric", "f1_eccentric",
                "boundary_f1_100ms", "boundary_f1_500ms", "boundary_mae_500ms",
                "precision_macro", "recall_macro", "parameters", "epochs", "elapsed_train_s"]
        tbl = pd.DataFrame(rows)[[c for c in cols if c in pd.DataFrame(rows).columns]]
        tbl.to_csv(SEG_DIR / "segmentation_summary.csv", index=False, encoding="utf-8")
        print(tbl.to_string(index=False))
    if stress_all:
        pd.concat(stress_all, ignore_index=True).to_csv(
            SEG_DIR / "stress_summary.csv", index=False, encoding="utf-8"
        )


if __name__ == "__main__":
    main()
