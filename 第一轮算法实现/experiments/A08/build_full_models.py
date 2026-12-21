#!/usr/bin/env python3
"""A08 全量部署模型（全 100 场拟合；不参与任何 LOSO 评估）。
"""
from __future__ import annotations
import sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.detection import (
    CAUSAL_STREAMING, MODES, OFFLINE_BASELINE, MODE_COMPONENTS, MODEL_VERSION,
    MODEL_SEED, MODULE_VERSION, RestReference, DetectorModel, feature_columns,
    feature_version, global_sample_indices, load_or_build_dataset, model_rel_dir,
    save_detector_model, table_digest, table_summary, select_causal_thresholds,
)
from smartmuscle.detection.model import _fit_estimator_for_indices
from smartmuscle.detection.config import REST_BINS


def main():
    ds = load_or_build_dataset()
    table = global_sample_indices()
    all_idx = list(range(100))
    out_root = ROOT / "models" / "A08"
    for profile in (OFFLINE_BASELINE, CAUSAL_STREAMING):
        t0 = time.time()
        for mode in MODES:
            if profile == CAUSAL_STREAMING:
                thresholds = select_causal_thresholds(
                    ds, all_idx, mode, sample_table=table, n_jobs=-1, warmup_bins=REST_BINS
                )
                thresholds["deployment_note"] = (
                    "thresholds selected on inner subject holdout within all 100 training sessions; "
                    "full model refit on all 100; no holdout evaluation of deployment_full"
                )
            else:
                thresholds = {
                    "decision_rule": "sklearn RandomForestClassifier.predict argmax",
                    "decision_threshold": 0.5, "decision_operator": ">",
                    "source": "historical_replication_hard_label",
                }
            est, n_samples = _fit_estimator_for_indices(
                ds, profile, mode, all_idx, table, n_jobs=-1
            )
            cols = feature_columns(profile, mode)
            fold_id = "deployment_full"
            training = {
                "training_id": f"a08.{profile}.{mode}.{fold_id}.v{MODEL_VERSION}",
                "fold_id": fold_id, "fold_index": None,
                "deployment_only": True, "evaluated_on_holdout": False,
                "train_rows_csv_line": list(range(2, 102)),
                "test_rows_csv_line": [],
                "train_session_count": 100, "test_session_count": 0,
                "train_sampled_rows": int(n_samples),
                "data_manifest_digest": getattr(ds, "manifest_digest", None),
                "dataset_content_digest": getattr(ds, "content_digest", None),
                "sampling": table_summary(table),
                "feature_version": feature_version(profile),
                "warmup_bins": 50 if profile == CAUSAL_STREAMING else None,
                "selection_used_test_rows": False,
                "sampling_table_consumed_all_sessions": True,
                "not_for_loso_metrics": True,
            }
            model = DetectorModel(
                mode=mode, profile=profile, estimator=est,
                feature_version=feature_version(profile),
                feature_names=tuple(c.name for c in cols),
                feature_units=tuple(c.unit for c in cols),
                model_id=f"a08.{profile}.{mode}.{fold_id}.v{MODEL_VERSION}",
                model_version=MODEL_VERSION, fold_id=fold_id,
                seed=MODEL_SEED, thresholds=thresholds, training=training,
            )
            d = ROOT / model_rel_dir(profile, fold_id, mode, kind="deployment_full")
            card = save_detector_model(model, d)
            print(f"[full] {profile} {mode} n={n_samples} saved {d.relative_to(ROOT)} "
                  f"size={Path(d/'model.joblib').stat().st_size}", flush=True)
        print(f"[full] {profile} done in {time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
