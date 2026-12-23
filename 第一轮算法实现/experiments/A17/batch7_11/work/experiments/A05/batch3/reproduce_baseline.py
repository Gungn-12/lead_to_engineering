"""Recompute A05's given-segment baseline from native raw waveforms.

Run from E (or anywhere): python3 -B experiments/A05/batch3/reproduce_baseline.py

Reads (never writes) A03's manifest/labels/LOSO splits and the D raw CSVs plus
the historical saved feature table for an independent parity check.  Writes only
under experiments/A05/batch3/ and models/A05/ in the authorized A05 scope.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import csv
import hashlib
import json
import math
import sys
import time

import numpy as np
from sklearn.metrics import average_precision_score

HERE = Path(__file__).resolve().parent
E = HERE.parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from datasets import build_manifest, load_rep_labels, loso_splits  # noqa: E402
from smartmuscle.emg_quality import (  # noqa: E402
    CONFIG_SHA256,
    FEATURE_NAMES_9,
    FEATURE_UNITS_9,
    FEATURE_VERSION,
    MODEL_VERSION,
    RawRecording,
    RepWindow,
    TrainingFold,
    extract_given_segment_features,
    fit_quality,
    save_quality_model,
)

HIST_DIR = E.parent / "06_算法研究与复算" / "优先级评估"
HIST_FEATURE_CSV = HIST_DIR / "伪迹逐次.csv"
HIST_COMPARE_CSV = HIST_DIR / "伪迹对照.csv"
MODEL_ROOT = E / "models" / "A05" / "given_segment" / MODEL_VERSION


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def json_write(path: Path, object_: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(object_, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def load_csv_float(path: Path) -> np.ndarray:
    return np.loadtxt(path, delimiter=",", skiprows=1, dtype=float)


def load_historical_features() -> tuple[dict[tuple[str, str, int, int], dict[str, Any]], dict[str, dict[str, Any]]]:
    by_key: dict[tuple[str, str, int, int], dict[str, Any]] = {}
    with HIST_FEATURE_CSV.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            key = (row["编号"], row["动作"], int(row["组"]), int(row["次"]))
            by_key[key] = {
                "flag": row["标记"].strip().lower() == "true",
                "values": [float(row[name]) for name in ("峰值", "RMS", "峰均比", "低频最高", "低频中位", "低频差", "加速度变化", "形变变化", "形变跨度")],
            }
    comparisons: dict[str, dict[str, Any]] = {}
    with HIST_COMPARE_CSV.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            comparisons[row["输入"]] = {
                "average_precision": float(row["平均精确率AP"]),
                "detected": int(row["检出"]),
                "false_positives": int(row["误报"]),
                "missed": int(row["漏检"]),
            }
    return by_key, comparisons


def main() -> int:
    t0 = time.time()
    HERE.mkdir(parents=True, exist_ok=True)
    (HERE / "models").mkdir(parents=True, exist_ok=True)
    manifest = build_manifest()
    splits = loso_splits(manifest)
    labels = load_rep_labels(manifest)
    assert len(labels) == 3173
    assert sum(1 for r in labels if r["flag"]) == 57
    by_session: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in labels:
        by_session[r["session_id"]].append(r)
    label_by_key = {(r["subject"], r["exercise"], r["set"], r["rep"]): r for r in labels}
    hist_by_key, historical_compare = load_historical_features()
    assert set(hist_by_key) == set(label_by_key), "historical feature keys differ from A03 labels"

    record_rows: list[dict[str, Any]] = []
    X: list[list[float]] = []
    y: list[int] = []
    row_ids: list[str] = []
    row_fold: list[str] = []
    feature_parity_max_abs = [0.0] * 9
    feature_parity_max_rel = [0.0] * 9
    feature_parity_close_rtol1e6 = 0
    flag_parity = 0
    grid_checks: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    for si, session in enumerate(manifest.sessions):
        session_labels = sorted(by_session[session.session_id], key=lambda r: (r["set"], r["rep"]))
        emg_table = load_csv_float(session.emg_path)
        imu_table = load_csv_float(session.imu_path)
        flex_table = load_csv_float(session.flex_path)
        # Input-grid audit: our integer slicing assumes the documented native grids.
        checks = {
            "session_id": session.session_id,
            "emg_n": int(emg_table.shape[0]), "imu_n": int(imu_table.shape[0]), "flex_n": int(flex_table.shape[0]),
            "emg_grid_ok": bool(emg_table.shape[0] and np.allclose(emg_table[:, 0], np.arange(emg_table.shape[0]) * 2.0, atol=1e-6)),
            "imu_grid_ok": bool(imu_table.shape[0] and np.allclose(imu_table[:, 0], np.arange(imu_table.shape[0]) * 10.0, atol=1e-6)),
            "flex_grid_ok": bool(flex_table.shape[0] and np.allclose(flex_table[:, 0], np.arange(flex_table.shape[0]) * 20.0, atol=1e-6)),
        }
        grid_checks.append(checks)
        raw = RawRecording(
            emg_uv=emg_table[:, 1], emg_start_ms=0.0,
            accel_m_s2=imu_table[:, 1:4], accel_start_ms=0.0,
            flex_adc=flex_table[:, 1], flex_start_ms=0.0,
            source_id=session.session_id, site="right_upper_arm", side="right",
            session_id=session.session_id,
        )
        for lab in session_labels:
            key = (lab["subject"], lab["exercise"], lab["set"], lab["rep"])
            hist = hist_by_key[key]
            rep = RepWindow(
                start_ms=float(lab["start_ms"]), end_ms=float(lab["pause_start_ms"]),
                rep_id=lab["reference_id"], boundary_source="given",
            )
            fv = extract_given_segment_features(raw, rep)
            if fv.status != "available":
                missing.append({"reference_id": lab["reference_id"], "status": fv.status, "reason": str(fv.reason), "missing": ",".join(fv.missing)})
                raise RuntimeError(f"raw feature row unavailable: {lab['reference_id']} {fv.reason} {fv.missing}")
            assert all(v is not None and math.isfinite(float(v)) for v in fv.values)
            vals = [float(v) for v in fv.values]
            for j in range(9):
                d = abs(vals[j] - hist["values"][j])
                feature_parity_max_abs[j] = max(feature_parity_max_abs[j], d)
                feature_parity_max_rel[j] = max(feature_parity_max_rel[j], d / max(abs(hist["values"][j]), 1e-12))
                if math.isclose(vals[j], hist["values"][j], rel_tol=1e-6, abs_tol=1e-9):
                    pass
            if all(math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9) for a, b in zip(vals, hist["values"])):
                feature_parity_close_rtol1e6 += 1
            assert bool(lab["flag"]) == bool(hist["flag"]), f"label parity mismatch {key}"
            flag_parity += 1
            X.append(vals)
            y.append(int(bool(lab["flag"])))
            row_ids.append(lab["reference_id"])
            row_fold.append(splits.fold_for_session_id(session.session_id))
            record_rows.append({
                "row_id": lab["reference_id"], "fold_id": splits.fold_for_session_id(session.session_id),
                "session_id": session.session_id, "subject": lab["subject"], "exercise": lab["exercise"],
                "set": lab["set"], "rep": lab["rep"], "flag": int(bool(lab["flag"])),
                "start_ms": float(lab["start_ms"]), "end_ms": float(lab["pause_start_ms"]),
                "peak_window_index": fv.peak_window_index, "n_samples": fv.n_samples, "n_windows": fv.n_windows,
                **{FEATURE_NAMES_9[j]: vals[j] for j in range(9)},
                "hist_9d_close_rtol1e6": int(all(math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9) for a, b in zip(vals, hist["values"]))),
            })
        print(f"[{si+1:03d}/{len(manifest.sessions)}] {session.subject}/{session.exercise}: {len(session_labels)} reps", flush=True)

    Xa = np.asarray(X, dtype=float)
    ya = np.asarray(y, dtype=np.int64)
    assert Xa.shape == (3173, 9), Xa.shape
    assert int(ya.sum()) == 57
    assert len(row_ids) == len(set(row_ids)) == 3173
    fold_ids = [f["fold_id"] for f in splits.folds]
    assert all(f in fold_ids for f in row_fold)
    all_grid_ok = all(g["emg_grid_ok"] and g["imu_grid_ok"] and g["flex_grid_ok"] for g in grid_checks)

    # Audit data frame (only A05 evidence area; includes saved flags for audit,
    # never passed to assess_rep/T1 inference).
    feature_csv = HERE / "given_features_audit.csv"
    fieldnames = list(record_rows[0].keys())
    with feature_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(record_rows)

    parity = {
        "schema_version": "a05.feature_parity.v1",
        "source": str(HIST_FEATURE_CSV),
        "n_rows": len(record_rows),
        "tolerance": {"rtol": 1e-6, "atol": 1e-9},
        "n_rows_close_rtol1e6": feature_parity_close_rtol1e6,
        "n_flag_equal": flag_parity,
        "max_abs_diff_by_column": {FEATURE_NAMES_9[i]: feature_parity_max_abs[i] for i in range(9)},
        "max_relative_diff_by_column": {FEATURE_NAMES_9[i]: feature_parity_max_rel[i] for i in range(9)},
        "all_rows_close_rtol1e6": feature_parity_close_rtol1e6 == 3173,
        "max_abs_global": max(feature_parity_max_abs),
        "n_input_sessions": len(grid_checks),
        "input_grid_all_ok": all_grid_ok,
        "input_grid_failures": [g for g in grid_checks if not (g["emg_grid_ok"] and g["imu_grid_ok"] and g["flex_grid_ok"])],
        "missing_feature_rows": missing,
    }
    json_write(HERE / "feature_parity.json", parity)
    json_write(HERE / "input_grid_audit.json", {"schema_version": "a05.input_grid_audit.v1", "all_ok": all_grid_ok, "checks": grid_checks})

    predictions_rows: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {
        "schema_version": "a05.given_segment_loso_metrics.v1", "module_version": "A05-B3-R1",
        "evidence_level": "raw_waveform_retraining_from_saved_reference_boundaries",
        "threshold": 0.5, "n": 3173, "n_positive": 57, "n_fold": 20, "feature_sets": {},
    }
    model_entries: list[dict[str, Any]] = []
    for fs in (2, 6, 9):
        probs = np.full(3173, np.nan, dtype=float)
        per_fold: list[dict[str, Any]] = []
        for fold in splits.folds:
            # Map from the saved A03 session id to each row's fold directly.
            test_mask = np.asarray([row_fold[i] == fold["fold_id"] for i in range(3173)], dtype=bool)
            train_mask = ~test_mask
            train_ids = [row_ids[i] for i in range(3173) if train_mask[i]]
            test_ids = [row_ids[i] for i in range(3173) if test_mask[i]]
            training_id = f"A05-B3-GIVEN-{fold['fold_id']}-D{fs:02d}"
            tf = TrainingFold(
                fold_id=fold["fold_id"], features=Xa[train_mask], labels=ya[train_mask],
                train_row_ids=train_ids, boundary_source="given", held_out_row_ids=test_ids,
                data_version=f"A03:{manifest.manifest_digest}", training_id=training_id,
            )
            model = fit_quality(tf, fs)
            out_dir = MODEL_ROOT / "loso" / f"fold-{fold['fold_index']:02d}" / f"dim-{fs:02d}"
            model_path, card_path = save_quality_model(model, out_dir)
            if model.ready:
                p = model.estimator.predict_proba(Xa[test_mask, :fs])[:, 1]
            else:
                p = np.full(len(test_ids), np.nan, dtype=float)
            probs[test_mask] = p
            hit = p >= 0.5
            yt = ya[test_mask]
            n_pos = int(yt.sum())
            n_neg = int(len(yt) - n_pos)
            rec = {
                "fold_id": fold["fold_id"], "fold_index": fold["fold_index"], "feature_set": fs,
                "training_id": training_id, "status": model.status, "reason": model.reason,
                "train_n": int(train_mask.sum()), "train_positive": int(ya[train_mask].sum()),
                "train_negative": int(train_mask.sum() - ya[train_mask].sum()),
                "test_n": int(test_mask.sum()), "test_positive": n_pos, "test_negative": n_neg,
                "tp": int(np.sum(hit & (yt == 1))), "fp": int(np.sum(hit & (yt == 0))),
                "fn": int(np.sum((~hit) & (yt == 1))), "tn": int(np.sum((~hit) & (yt == 0))),
                "fold_ap": (float(average_precision_score(yt, p)) if n_pos > 0 and n_neg > 0 else None),
            }
            per_fold.append(rec)
            for i in np.flatnonzero(test_mask):
                predictions_rows.append({
                    "feature_set": fs, "fold_id": fold["fold_id"], "row_id": row_ids[i],
                    "subject": record_rows[i]["subject"], "exercise": record_rows[i]["exercise"],
                    "set": record_rows[i]["set"], "rep": record_rows[i]["rep"], "y_true": int(ya[i]),
                    "probability": (None if not np.isfinite(probs[i]) else float(probs[i])),
                    "predicted": (None if not np.isfinite(probs[i]) else int(probs[i] >= 0.5)),
                })
            model_entries.append({
                "kind": "loso_fold", "feature_set": fs, "fold_id": fold["fold_id"], "fold_index": fold["fold_index"],
                "training_id": training_id, "model_id": model.model_id, "status": model.status,
                "train_positive": int(ya[train_mask].sum()), "train_negative": int(train_mask.sum() - ya[train_mask].sum()),
                "model_path": str(model_path.relative_to(E)), "card_path": str(card_path.relative_to(E)),
                "model_sha256": (sha256_file(model_path) if model_path.exists() else None),
                "card_sha256": sha256_file(card_path), "model_bytes": (model_path.stat().st_size if model_path.exists() else 0),
            })
        numeric = np.isfinite(probs)
        hit = (probs >= 0.5) & numeric
        ap = float(average_precision_score(ya, probs)) if numeric.all() else None
        overall = {
            "average_precision": ap, "threshold": 0.5, "n": 3173, "n_positive": 57, "n_negative": 3116,
            "coverage": float(numeric.mean()), "rejection_rate": float(1.0 - numeric.mean()),
            "detected": int(np.sum(hit & (ya == 1))), "false_positives": int(np.sum(hit & (ya == 0))),
            "missed": int(np.sum((~hit) & (ya == 1))), "true_negatives": int(np.sum((~hit) & (ya == 0))),
            "precision": (float(np.sum(hit & (ya == 1)) / np.sum(hit)) if np.sum(hit) else None),
            "recall": float(np.sum(hit & (ya == 1)) / 57),
        }
        metrics["feature_sets"][str(fs)] = {"overall": overall, "per_fold": per_fold}
        print(f"dim={fs} AP={ap} detected={overall['detected']} fp={overall['false_positives']} missed={overall['missed']} coverage={overall['coverage']}", flush=True)

    # Reference historical table is a saved pre-existing result, not this run's evidence.
    historical_for_prefix = {
        "2": None,
        "6": historical_compare["肌电"],
        "9": historical_compare["肌电加惯性形变"],
    }
    for fs in (6, 9):
        h = historical_for_prefix[str(fs)]
        o = metrics["feature_sets"][str(fs)]["overall"]
        o["historical_reported"] = h
        o["reproduction_delta"] = {
            "average_precision": float(o["average_precision"] - h["average_precision"]) if o["average_precision"] is not None else None,
            "detected": o["detected"] - h["detected"], "false_positives": o["false_positives"] - h["false_positives"],
            "missed": o["missed"] - h["missed"],
        }

    # Required denominator/difference breakdown: every held-out row stays in
    # its person and exercise group (no exclusion of positives or hard rows).
    for fs in (2, 6, 9):
        rows_fs = [r for r in predictions_rows if r["feature_set"] == fs]
        for field, target in (("subject", "breakdown_by_subject"), ("exercise", "breakdown_by_exercise")):
            groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for r in rows_fs:
                groups[str(r[field])].append(r)
            breakdown: dict[str, Any] = {}
            for key in sorted(groups):
                members = groups[key]
                yt = np.asarray([m["y_true"] for m in members], dtype=int)
                pp = np.asarray([m["probability"] for m in members], dtype=float)
                pred = pp >= 0.5
                pos = int(yt.sum())
                neg = int(len(yt) - pos)
                breakdown[key] = {
                    "n": len(members), "positive": pos, "negative": neg,
                    "detected": int(np.sum(pred & (yt == 1))),
                    "false_positives": int(np.sum(pred & (yt == 0))),
                    "missed": int(np.sum((~pred) & (yt == 1))),
                    "true_negatives": int(np.sum((~pred) & (yt == 0))),
                    "recall": (float(np.sum(pred & (yt == 1)) / pos) if pos else None),
                    "precision": (float(np.sum(pred & (yt == 1)) / int(np.sum(pred))) if int(np.sum(pred)) else None),
                    "average_precision": (float(average_precision_score(yt, pp)) if pos and neg else None),
                }
            metrics["feature_sets"][str(fs)][target] = breakdown
        fold_aps = [f["fold_ap"] for f in metrics["feature_sets"][str(fs)]["per_fold"] if f["fold_ap"] is not None]
        metrics["feature_sets"][str(fs)]["fold_ap_summary"] = {
            "defined_folds": len(fold_aps), "min": min(fold_aps), "max": max(fold_aps),
            "mean": float(np.mean(fold_aps)),
        }
    json_write(HERE / "loso_metrics.json", metrics)

    with (HERE / "loso_predictions.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["feature_set", "fold_id", "row_id", "subject", "exercise", "set", "rep", "y_true", "probability", "predicted"])
        w.writeheader()
        w.writerows(predictions_rows)

    # Separate full-data research fits.  They are not fold/test artifacts and
    # not production/streaming models.  Their cards carry the warning.
    full_entries: list[dict[str, Any]] = []
    for fs in (2, 6, 9):
        training_id = f"A05-B3-GIVEN-FULL-D{fs:02d}"
        tf = TrainingFold(
            fold_id="research-full-given", features=Xa, labels=ya, train_row_ids=row_ids,
            boundary_source="given", held_out_row_ids=(), data_version=f"A03:{manifest.manifest_digest}",
            training_id=training_id,
        )
        model = fit_quality(tf, fs)
        out_dir = MODEL_ROOT / "research_full" / f"dim-{fs:02d}"
        model_path, card_path = save_quality_model(model, out_dir)
        full_entries.append({
            "kind": "research_full_fit_not_deploy", "feature_set": fs, "fold_id": None,
            "training_id": training_id, "model_id": model.model_id, "status": model.status,
            "uses_all_rows": True, "model_path": str(model_path.relative_to(E)),
            "card_path": str(card_path.relative_to(E)),
            "model_sha256": (sha256_file(model_path) if model_path.exists() else None),
            "card_sha256": sha256_file(card_path), "model_bytes": (model_path.stat().st_size if model_path.exists() else 0),
        })

    fold_audit = []
    for fold in splits.folds:
        mask = np.asarray([row_fold[i] == fold["fold_id"] for i in range(3173)], dtype=bool)
        fold_audit.append({
            "fold_id": fold["fold_id"], "fold_index": fold["fold_index"], "held_out_subject": fold["held_out_subject"],
            "train_rows": fold["train_rows"], "test_rows": fold["test_rows"],
            "train_subjects": fold["train_subjects"], "test_subjects": fold["test_subjects"],
            "train_examples": int((~mask).sum()), "test_examples": int(mask.sum()),
            "train_positive_examples": int(ya[~mask].sum()), "test_positive_examples": int(ya[mask].sum()),
            "subject_intersection": sorted(set(fold["train_subjects"]) & set(fold["test_subjects"])),
        })
    assert all(not f["subject_intersection"] for f in fold_audit)
    assert sum(f["test_examples"] for f in fold_audit) == 3173
    assert all(f["test_positive_examples"] >= 0 for f in fold_audit)

    manifest_obj = {
        "schema_version": "a05.model_manifest.v1", "module_version": "A05-B3-R1", "contract_version": "1.0.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "model_version": MODEL_VERSION, "mode": "given_segment", "evidence_level": "raw_waveform_retraining_with_given_reference_boundaries",
        "feature_version": FEATURE_VERSION,
        "applicable_path": {
            "name": "offline_given_segment_research_only", "streaming_eligible": False,
            "auto_segment_eligible_without_refit": False,
            "note": "Historical whole-segment demeaning and global low-frequency peak are not causal. These are research/offline models, not T1 or end-side deployment models.",
        },
        "baseline_config": {
            "path": "configs/A05/baseline.v1.json", "file_sha256": sha256_file(E / "configs/A05/baseline.v1.json"),
            "parameters_sha256": CONFIG_SHA256,
        },
        "causal_config": {"path": "configs/A05/causal.v1.json", "file_sha256": sha256_file(E / "configs/A05/causal.v1.json")},
        "data": {
            "a03_manifest_digest": manifest.manifest_digest, "a03_module_version": manifest.module_version,
            "data_version": f"A03:{manifest.manifest_digest}",
            "source_sha256": dict(manifest.source_sha256), "n_examples": 3173, "n_positive": 57, "n_negative": 3116,
            "sessions": 100, "subjects": 20, "labels": "A03/逐次动作指标.csv flag; all rows retained",
            "artifacts_rows": 57, "excluded_rows": 0,
            "split_source": "datasets.loso_splits(manifest) — 20 folds, leave one subject out",
            "split_fold_count": 20, "split_train_sessions_per_fold": 95, "split_test_sessions_per_fold": 5,
            "subject_leak_violations": 0, "test_examples_per_session_partition": 3173,
        },
        "feature_spec": {"feature_id": "a05_given_segment_artifact", "feature_version": FEATURE_VERSION,
                         "feature_scope": "rep", "sampling_rate_hz": 500.0, "window_samples": 100,
                         "window_step_samples": 10, "column_order": list(FEATURE_NAMES_9),
                         "units": list(FEATURE_UNITS_9), "prefix_sizes": [2, 6, 9]},
        "classifier": {"class": "sklearn.ensemble.RandomForestClassifier", "n_estimators": 80,
                       "min_samples_leaf": 2, "class_weight": "balanced_subsample",
                       "random_state": 20261219, "n_jobs": 1, "threshold": 0.5,
                       "threshold_source": "task-frozen; not tuned"},
        "artifacts": model_entries, "research_full_artifacts": full_entries,
        "dependencies": json.loads((E / model_entries[0]["card_path"]).read_text(encoding="utf-8"))["dependencies"],
        "validation_evidence": {
            "feature_parity": "experiments/A05/batch3/feature_parity.json",
            "input_grid_audit": "experiments/A05/batch3/input_grid_audit.json",
            "metrics": "experiments/A05/batch3/loso_metrics.json",
            "predictions": "experiments/A05/batch3/loso_predictions.csv",
            "fold_audit": "experiments/A05/batch3/loso_fold_audit.json",
        },
    }
    json_write(MODEL_ROOT / "manifest.json", manifest_obj)
    json_write(HERE / "loso_fold_audit.json", {"schema_version": "a05.loso_fold_audit.v1", "fold_count": 20, "folds": fold_audit})

    result = {
        "schema_version": "a05.given_segment_baseline_result.v1", "module_version": "A05-B3-R1", "contract_version": "1.0.0",
        "evidence_level": "raw_waveform_retraining_with_saved_given_reference_boundaries",
        "source_summary": {"manifest_digest": manifest.manifest_digest, "n_sessions": 100, "n_subjects": 20,
                           "n_repetitions": 3173, "n_artifact_flags": 57, "n_negative": 3116,
                           "excluded_rows": 0, "given_boundary": "[start_ms, pause_start_ms) from A03 labels; artifact_flag only used as output label, never input"},
        "feature_parity": parity,
        "result": {k: v["overall"] for k, v in metrics["feature_sets"].items()},
        "per_fold": {k: v["per_fold"] for k, v in metrics["feature_sets"].items()},
        "history_source": {"feature_table": str(HIST_FEATURE_CSV), "comparison_table": str(HIST_COMPARE_CSV)},
        "history_is_separate_from_this_run": True,
        "elapsed_seconds": round(time.time() - t0, 3),
        "model_manifest": "models/A05/given_segment/1.0.0/manifest.json",
    }
    json_write(HERE / "baseline_result.json", result)
    print(json.dumps({"elapsed_seconds": result["elapsed_seconds"], "parity_all": parity["all_rows_close_rtol1e6"],
                      "result": result["result"]}, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
