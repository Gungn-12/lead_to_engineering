#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""A10 batch 5: retrain, validate and freeze the EMG+FLEX whole-session backup.

This is a *new* 14-dimensional model (model version 2.0.0) trained only from
A07-B5-R1 ``whole_session_features`` (``welch_v04``, ``feature_scope=whole_session``)
on training-side no-IMU EMG+FLEX prediction intervals.  It never trains on or
reuses the historical table RMS/MDF or the batch-4 L/LR weights.

Training design
---------------
* Dataset: A09's historical FLEX-gap splitting applied to the saved A08 no-IMU
  ``EMG+FLEX`` predictions: 3,125 predicted intervals for 20 subjects.
* For each outer leave-one-subject-out fold, the held-out subject's rows are
  excluded.  Every training subject's boundary row already comes from that
  subject's own A08 OOF fold (``historical_predictions.csv``/events mode rows),
  so no training row uses its own subject's label to fit the upstream detector.
  The A08 detector was not retrained inside A10; this is the delivered
  training-side cross-fitted prediction table.  The held-out subject's rows
  are never in the fit.
* 20 LOSO models and one all-20-subjects deployment model are saved under
  ``models/A10/deployment_backup/2.0.0/``.
* A same-fold A07-on-PLAN-boundary control is retrained transiently to compare
  the MDF/scope change with the historical 73.34% baseline on exactly the
  same 3,173 given intervals; its weights are intentionally not frozen.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from smartmuscle.classification import (
    CLASSES,
    MODULE_VERSION,
    FeatureTable,
    FeatureVector,
    get_feature_spec,
    save_classifier_model,
    train_classifier,
)
from smartmuscle.classification.model import RF_PARAMETERS
from smartmuscle.classification.routing import _feature_vector_from_provider_result
from smartmuscle.emg_features import whole_session_features

BATCH = ROOT / "experiments" / "A10" / "batch5"
MODEL_DIR = ROOT / "models" / "A10" / "deployment_backup" / "2.0.0"
NO_IMU = BATCH / "a09_no_imu_emg_flex_segments.json"
PLAN_FEATURES_CSV = BATCH / "emg_flex_ws_features_plan.csv"
NO_IMU_FEATURES_CSV = BATCH / "emg_flex_ws_features_no_imu.csv"
PREDICTIONS_CSV = BATCH / "deployment_backup_loso_predictions.csv"
METRICS_JSON = BATCH / "deployment_backup_metrics.json"
FAMILY_MANIFEST = MODEL_DIR / "manifest.json"
COVERAGE_JSON = BATCH / "a07_whole_session_feature_coverage.json"
SAMPLE_PARITY_JSON = BATCH / "a07_sample_provider_parity.json"

DATA = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估"
RAW = DATA / "右大臂五动作训练记录" / "五动作_时序与标签"
REPS_CSV = DATA / "右大臂五动作训练记录" / "五动作_分析结果" / "逐次动作指标.csv"
EVENTS = DATA / "评估" / "事件匹配明细.csv"
A07_SAMPLE = ROOT / "experiments" / "A07" / "samples" / "a10_whole_session_feature_sample.v1.json"
OLD_GIVEN_PRED = ROOT / "experiments" / "A10" / "historical_given_predictions.csv"
OLD_ROOT_MANIFEST = BATCH / "batch4_root_manifest.snapshot.json"
OLD_FILE_MANIFEST = BATCH / "batch4_file_manifest.snapshot.sha256"
TRAINING_RUN_ID = "A10-B5-EMGWS-OOF-20261221"
APPLICABLE_PATH = "frozen_deployment_backup_emg_flex_whole_session_a07_welch_v04"
MODEL_VERSION = "2.0.0"


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            d.update(block)
    return d.hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def load_raw() -> tuple[pd.DataFrame, dict[tuple[str, str], tuple[np.ndarray, np.ndarray]]]:
    sessions = pd.read_csv(RAW / "sessions.csv")
    arrays = {}
    for s in sessions.itertuples(index=False):
        arrays[(str(s.subject), str(s.exercise))] = (
            pd.read_csv(RAW / s.emg_file).values[:, 1],
            pd.read_csv(RAW / s.flex_file).values[:, 1],
        )
    return sessions, arrays


def build_plan_rows(reps: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for r in reps.itertuples(index=False):
        rows.append(
            {
                "subject": str(r.subject),
                "exercise": str(r.exercise),
                "set": int(r.set),
                "rep": int(r.rep),
                "start_ms": int(r.start_ms),
                "end_ms": int(r.pause_start_ms),
                "artifact_flag": bool(r.flag),
                "row_id": f"{r.subject}|{r.exercise}|{int(r.set)}|{int(r.rep)}",
            }
        )
    return rows


def build_no_imu_rows(segments: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for sess in segments["sessions"]:
        for j, item in enumerate(sess["a09_no_imu_segments"]):
            rows.append(
                {
                    "subject": str(sess["subject"]),
                    "exercise": str(sess["exercise"]),
                    "start_ms": int(item["start_ms"]),
                    "end_ms": int(item["end_ms"]),
                    "parent_start_ms": int(item["parent_start_ms"]),
                    "parent_end_ms": int(item["parent_end_ms"]),
                    "parent_segment_index": int(item["parent_segment_index"]),
                    "row_id": f"{sess['subject']}|{sess['exercise']}|{int(item['start_ms'])}|{int(item['end_ms'])}|{j}",
                }
            )
    return rows


def build_raw_no_imu_rows(segments: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for sess in segments["sessions"]:
        for j, pair in enumerate(sess["emg_flex_raw_intervals"]):
            rows.append(
                {
                    "subject": str(sess["subject"]),
                    "exercise": str(sess["exercise"]),
                    "start_ms": int(pair[0]),
                    "end_ms": int(pair[1]),
                    "row_id": f"{sess['subject']}|{sess['exercise']}|{int(pair[0])}|{int(pair[1])}|raw-{j}",
                }
            )
    return rows


def extract_a07_features(
    rows: list[dict[str, Any]], arrays: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]]
) -> tuple[np.ndarray, list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Use the delivered A07 provider for every row and record every refusal.

    The returned feature array only contains successful rows; ``coverage`` has
    one record per input row with status/value retention metadata.
    """

    profile = get_feature_spec("EMG_FLEX_WS")
    out: list[np.ndarray] = []
    failures: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    for row in rows:
        emg, flex = arrays[(row["subject"], row["exercise"])]
        rep = {"start_ms": row["start_ms"], "end_ms": row["end_ms"]}
        signals = {"emg": emg, "flex": flex}
        try:
            mapping = whole_session_features(rep, signals)
            fv = _feature_vector_from_provider_result(mapping)
            if fv.spec != profile:
                raise AssertionError(f"A07 provider metadata differs from canonical EMG_FLEX_WS: {fv.spec}")
            if fv.names != profile.names or fv.units != profile.units:
                raise AssertionError("A07 feature names/units do not equal A10 canonical EMG_FLEX_WS")
            out.append(fv.as_array())
            coverage.append({"row_id": row["row_id"], "status": "available", "reason": None})
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            failures.append({"row_id": row["row_id"], "subject": row["subject"], "exercise": row["exercise"], "start_ms": row["start_ms"], "end_ms": row["end_ms"], "code": str(code), "message": str(exc)})
            coverage.append({"row_id": row["row_id"], "status": "unavailable", "reason": str(code)})
    return np.asarray(out, dtype=np.float64), [row["row_id"] for row in rows], coverage, failures


def _metrics(y_true: np.ndarray, y_pred: np.ndarray, subjects: np.ndarray, actions: np.ndarray) -> dict[str, Any]:
    errors = np.asarray(y_pred) != np.asarray(y_true)
    return {
        "n": int(len(y_true)),
        "errors": int(errors.sum()),
        "accuracy": float(np.mean(~errors)),
        "macro_f1": float(f1_score(y_true, y_pred, labels=list(CLASSES), average="macro", zero_division=0)),
        "confusion_matrix_rows_actual_columns_predicted": {
            actual: {pred: int(np.sum((np.asarray(y_true) == actual) & (np.asarray(y_pred) == pred))) for pred in CLASSES}
            for actual in CLASSES
        },
        "errors_by_action": {cls: int(errors[np.asarray(y_true) == cls].sum()) for cls in CLASSES},
        "errors_by_subject": {str(sub): int(errors[np.asarray(subjects) == sub].sum()) for sub in sorted(set(subjects))},
        "correct_by_subject": {str(sub): int((~errors)[np.asarray(subjects) == sub].sum()) for sub in sorted(set(subjects))},
    }


def _write_feature_csv(rows: list[dict[str, Any]], values: np.ndarray, path: Path, profile) -> None:
    assert len(rows) == len(values)
    metadata = pd.DataFrame(rows)
    data = pd.concat([metadata, pd.DataFrame(values, columns=list(profile.names))], axis=1)
    data.to_csv(path, index=False, encoding="utf-8")


def _a07_sample_parity() -> dict[str, Any]:
    sample = json.loads(A07_SAMPLE.read_text(encoding="utf-8"))
    inp = sample["input"]
    mapping = whole_session_features(inp["rep"], inp["signals"])
    expected = sample["provider_output"]
    values_equal = bool(np.array_equal(np.asarray(mapping["values"], dtype=float), np.asarray(expected["values"], dtype=float)))
    keys_equal = sorted(mapping) == sorted(expected)
    fields_equal = keys_equal and all(mapping[k] == expected[k] for k in ("profile", "feature_id", "feature_version", "feature_scope", "mdf_profile", "branch", "sampling_rate_hz", "window_type", "window_samples", "overlap_samples", "band_hz", "algorithm_version", "names", "units"))
    assert values_equal and fields_equal, "A07 sample provider parity failed"
    payload = {
        "schema_version": "a10.batch5.a07_sample_provider_parity.v1",
        "a07_sample_sha256": sha256(A07_SAMPLE),
        "a07_sample_schema": sample.get("schema_version"),
        "values_bitwise_equal": values_equal,
        "fields_equal": fields_equal,
        "dimension": len(mapping["values"]),
        "feature_version": mapping["feature_version"],
        "mdf_profile": mapping["mdf_profile"],
        "feature_scope": mapping["feature_scope"],
        "mdf_hz": float(mapping["values"][1]),
        "rms_uv": float(mapping["values"][0]),
    }
    SAMPLE_PARITY_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def main() -> dict[str, Any]:
    started = time.time()
    spec = get_feature_spec("EMG_FLEX_WS")
    sample_parity = _a07_sample_parity()
    sessions, arrays = load_raw()
    reps = pd.read_csv(REPS_CSV)
    segments = json.loads(NO_IMU.read_text(encoding="utf-8"))
    plan_rows = build_plan_rows(reps)
    noimu_rows = build_no_imu_rows(segments)
    raw_noimu_rows = build_raw_no_imu_rows(segments)
    assert len(plan_rows) == 3173 and len(noimu_rows) == 3125 and len(raw_noimu_rows) == 3085
    assert len({r["row_id"] for r in noimu_rows}) == 3125
    # Feature extraction is the delivered A07 whole-session reference; check
    # metadata from the first result on every row through _feature_vector_from_provider_result.
    print("extracting A07 whole-session features for plan boundaries", flush=True)
    plan_values, _, plan_cov, plan_fail = extract_a07_features(plan_rows, arrays)
    print("extracting A07 whole-session features for no-IMU predicted boundaries", flush=True)
    noimu_values, _, noimu_cov, noimu_fail = extract_a07_features(noimu_rows, arrays)
    raw_noimu_values, _, raw_noimu_cov, raw_noimu_fail = extract_a07_features(raw_noimu_rows, arrays)
    assert len(raw_noimu_values) == 3085, raw_noimu_fail
    assert len(plan_values) == len(plan_rows) and len(noimu_values) == len(noimu_rows), (plan_fail, noimu_fail)
    assert np.isfinite(plan_values).all() and np.isfinite(noimu_values).all()
    _write_feature_csv(plan_rows, plan_values, PLAN_FEATURES_CSV, spec)
    _write_feature_csv(noimu_rows, noimu_values, NO_IMU_FEATURES_CSV, spec)

    # Feature/provider contract coverage: no feature extraction refused on this
    # historical path.  A07's own raw-shape exceptions are recorded as rows.
    noimu_before = segments["a09_replay_before"]
    noimu_after = segments["a09_replay_after"]
    coverage = {
        "schema_version": "a10.batch5.a07_feature_coverage.v1",
        "module_version": MODULE_VERSION,
        "feature_id": spec.feature_id,
        "feature_version": spec.feature_version,
        "mdf_profile": spec.mdf_profile,
        "feature_scope": spec.feature_scope,
        "algorithm_version": spec.algorithm_version,
        "mdf_definition_sha256": sha256(ROOT / "contracts" / "v1" / "mdf_profiles.json"),
        "inputs": {
            "plan_reference_intervals": {"n": len(plan_rows), "feature_available": len(plan_values), "rejected": len(plan_fail), "coverage_rate": len(plan_values) / len(plan_rows)},
            "no_imu_emg_flex_raw_intervals": {"n": len(raw_noimu_rows), "feature_available": len(raw_noimu_values), "rejected": len(raw_noimu_fail), "coverage_rate": len(raw_noimu_values) / len(raw_noimu_rows)},
            "no_imu_a09_split_intervals": {"n": len(noimu_rows), "feature_available": len(noimu_values), "rejected": len(noimu_fail), "coverage_rate": len(noimu_values) / len(noimu_rows)},
        },
        "no_imu_boundary_coverage": {
            "n_reference": int(noimu_after["n_ref"]),
            "n_pred_raw": int(noimu_before["n_pred"]),
            "n_pred_split": int(noimu_after["n_pred"]),
            "start_tp_raw": int(noimu_before["start_tp"]),
            "start_tp_split": int(noimu_after["start_tp"]),
            "double_boundary_tp_raw": int(noimu_before["double_boundary_tp"]),
            "double_boundary_tp_split": int(noimu_after["double_boundary_tp"]),
            "start_coverage_split": noimu_after["start_tp"] / noimu_after["n_ref"],
            "double_boundary_coverage_split": noimu_after["double_boundary_tp"] / noimu_after["n_ref"],
            "start_f1_split": noimu_after["start_f1"],
            "double_boundary_f1_split": noimu_after["double_boundary_f1"],
        },
        "coverage_note": (
            "The official no-IMU path assumed here is A08 EMG+FLEX saved candidates plus A09 FLEX-gap splitting. "
            "Feature extraction coverage is conditional on the supplied candidate being detected and passing explicit "
            "calibration/artifact gates. End-to-end start coverage is 3125/3173; double-boundary coverage is 3077/3173."
        ),
        "rejection_reasons": {str(code): sum(1 for r in plan_fail + noimu_fail + raw_noimu_fail if r["code"] == code) for code in sorted({r["code"] for r in plan_fail + noimu_fail + raw_noimu_fail})},
        "plan_failures_sample": plan_fail[:5],
        "no_imu_failures_sample": noimu_fail[:5],
    }
    COVERAGE_JSON.write_text(json.dumps(_jsonable(coverage), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # No raw-EMG+FLEX features are needed for the frozen training set, but we
    # account for the 3,085→3,125 split count explicitly in coverage.

    plan_labels = np.asarray([r["exercise"] for r in plan_rows], dtype=object)
    noimu_labels = np.asarray([r["exercise"] for r in noimu_rows], dtype=object)
    plan_subjects = np.asarray([r["subject"] for r in plan_rows], dtype=object)
    noimu_subjects = np.asarray([r["subject"] for r in noimu_rows], dtype=object)
    subjects_sorted = sorted(set(noimu_subjects))
    assert subjects_sorted == sorted(set(plan_subjects)) and len(set(plan_subjects)) == sessions["subject"].nunique() and len(subjects_sorted) == 20

    plan_table = FeatureTable(spec=spec, values=plan_values, subjects=tuple(plan_subjects), labels=tuple(plan_labels), row_ids=tuple(r["row_id"] for r in plan_rows))
    noimu_table = FeatureTable(spec=spec, values=noimu_values, subjects=tuple(noimu_subjects), labels=tuple(noimu_labels), row_ids=tuple(r["row_id"] for r in noimu_rows))

    # ---- primary frozen deployment model: training-side no-IMU OOF prediction boundaries ----
    preds: list[str | None] = [None] * len(noimu_rows)
    probs = np.zeros((len(noimu_rows), len(CLASSES)), dtype=np.float64)
    entries: list[dict[str, Any]] = []
    fold_metrics: list[dict[str, Any]] = []
    print("retraining 20 LOSO EMG_FLEX_WS deployment models from A07 whole-session features", flush=True)
    for person in subjects_sorted:
        fold = {"fold_id": f"LOSO-{person}", "held_out_subject": person, "test_subjects": [person]}
        model = train_classifier(fold, noimu_table, profile="EMG_FLEX_WS", n_jobs=4)
        model = replace(
            model,
            model_version=MODEL_VERSION,
            applicable_path=APPLICABLE_PATH,
            training_metadata={
                **model.training_metadata,
                "training_run_id": TRAINING_RUN_ID,
                "training_feature_source": "smartmuscle.emg_features.whole_session_features (A07-B5-R1)",
                "training_boundary_source": "A09 historical FLEX-gap split of A08 saved EMG+FLEX OOF predictions",
                "training_crossfit": "per-subject upstream OOF predictions; held-out subject excluded from fit",
                "test_subject_used_in_fit": False,
            },
        )
        rel = Path("loso") / f"fold-{person}" / "EMG_FLEX_WS"
        card = save_classifier_model(model, MODEL_DIR / rel)
        entries.append(
            {
                "mode": "EMG_FLEX_WS",
                "role": "loso",
                "fold_id": f"LOSO-{person}",
                "held_out_subject": person,
                "model_id": card["model_id"],
                "model_version": card["model_version"],
                "card": str((MODEL_DIR / rel / "card.json").relative_to(ROOT)),
                "weights": str((MODEL_DIR / rel / "model.joblib").relative_to(ROOT)),
                "weights_sha256": card["weights_sha256"],
                "feature_version": card["feature_spec"]["feature_version"],
                "mdf_profile": card["feature_spec"]["mdf_profile"],
                "feature_scope": card["feature_spec"]["feature_scope"],
                "train_example_count": model.training_metadata["train_example_count"],
                "train_subject_count": len(model.training_metadata["train_subject_ids"]),
                "test_subject_ids": [person],
            }
        )
        idx = np.flatnonzero(noimu_subjects == person)
        for i in idx:
            fv = FeatureVector(spec=spec, values=tuple(noimu_values[i]))
            dist = model.predict_proba(fv)
            predicted = max(model.classes, key=lambda label: dist[label])
            preds[int(i)] = predicted
            probs[int(i)] = [dist[cls] for cls in CLASSES]
        fold_y = noimu_labels[idx]
        fold_pred = np.asarray([preds[int(i)] for i in idx], dtype=object)
        fold_metrics.append(
            {
                "fold_id": f"LOSO-{person}",
                "held_out_subject": person,
                "train_example_count": int(model.training_metadata["train_example_count"]),
                "test_example_count": int(len(idx)),
                "correct": int(np.sum(fold_pred == fold_y)),
                "errors": int(np.sum(fold_pred != fold_y)),
                "accuracy": float(np.mean(fold_pred == fold_y)),
            }
        )
        print(f"EMG_FLEX_WS {person}: trained/predicted {len(idx)}; errors={int(np.sum(fold_pred != fold_y))}", flush=True)

    # Full deployment weights: all 20 subjects' training-side no-IMU OOF
    # prediction intervals, same A07 feature extractor and RF settings.
    full_model = train_classifier({"fold_id": "full", "train_subjects": subjects_sorted}, noimu_table, profile="EMG_FLEX_WS", n_jobs=4)
    full_model = replace(
        full_model,
        model_version=MODEL_VERSION,
        applicable_path=APPLICABLE_PATH,
        training_metadata={
            **full_model.training_metadata,
            "training_run_id": TRAINING_RUN_ID,
            "training_feature_source": "smartmuscle.emg_features.whole_session_features (A07-B5-R1)",
            "training_boundary_source": "A09 historical FLEX-gap split of A08 saved EMG+FLEX OOF predictions",
            "training_crossfit": "per-subject upstream OOF predictions; full deployment model uses all 20 subjects",
            "test_subject_used_in_fit": False,
        },
    )
    full_rel = Path("full") / "EMG_FLEX_WS"
    full_card = save_classifier_model(full_model, MODEL_DIR / full_rel)
    entries.append(
        {
            "mode": "EMG_FLEX_WS",
            "role": "full",
            "fold_id": "full",
            "held_out_subject": None,
            "model_id": full_card["model_id"],
            "model_version": full_card["model_version"],
            "card": str((MODEL_DIR / full_rel / "card.json").relative_to(ROOT)),
            "weights": str((MODEL_DIR / full_rel / "model.joblib").relative_to(ROOT)),
            "weights_sha256": full_card["weights_sha256"],
            "feature_version": full_card["feature_spec"]["feature_version"],
            "mdf_profile": full_card["feature_spec"]["mdf_profile"],
            "feature_scope": full_card["feature_spec"]["feature_scope"],
            "train_example_count": full_model.training_metadata["train_example_count"],
            "train_subject_count": 20,
            "test_subject_ids": None,
        }
    )
    print("saved full EMG_FLEX_WS deployment model", flush=True)

    preds_array = np.asarray(preds, dtype=object)
    assert all(p is not None for p in preds)
    dep_metrics = _metrics(noimu_labels, preds_array, noimu_subjects, noimu_labels)
    dep_metrics["per_fold"] = fold_metrics

    # ---- same-fold A07-on-PLAN control (transient; no frozen weights) ----
    print("same-fold A07 plan-boundary control (weights are not kept)", flush=True)
    plan_pred = np.empty(len(plan_rows), dtype=object)
    plan_pred[:] = None
    plan_pred_noimu = np.empty(len(noimu_rows), dtype=object)
    plan_pred_noimu[:] = None
    for person in subjects_sorted:
        fold = {"fold_id": f"LOSO-{person}", "held_out_subject": person, "test_subjects": [person]}
        model = train_classifier(fold, plan_table, profile="EMG_FLEX_WS", n_jobs=4)
        for idx_arr, target, values in ((np.flatnonzero(plan_subjects == person), plan_pred, plan_values), (np.flatnonzero(noimu_subjects == person), plan_pred_noimu, noimu_values)):
            for i in idx_arr:
                fv = FeatureVector(spec=spec, values=tuple(values[i]))
                dist = model.predict_proba(fv)
                target[i] = max(model.classes, key=lambda label: dist[label])
    assert all(p is not None for p in plan_pred) and all(p is not None for p in plan_pred_noimu)
    plan_pred_arr = np.asarray(plan_pred, dtype=object)
    plan_to_noimu = np.asarray(plan_pred_noimu, dtype=object)
    plan_control = _metrics(plan_labels, plan_pred_arr, plan_subjects, plan_labels)
    cross_boundary = _metrics(noimu_labels, plan_to_noimu, noimu_subjects, noimu_labels)

    old = pd.read_csv(OLD_GIVEN_PRED)
    keys = ["subject", "exercise", "set", "rep"]
    join = pd.DataFrame(plan_rows)[keys].copy()
    join["new_a07_plan_pred"] = plan_pred_arr
    join = join.merge(old[keys + ["LR_pred"]], on=keys, how="left", validate="one_to_one")
    join = join.rename(columns={"LR_pred": "old_pred"})
    assert len(join) == 3173 and join["old_pred"].notna().all()
    old_error = join["old_pred"] != join["exercise"]
    new_error = join["new_a07_plan_pred"] != join["exercise"]
    plan_control.update(
        {
            "historical_given_lr_comparison": {
                "method": "same 3173 given intervals and same 20 LOSO folds; only features/old weights differ from old historical given L/LR (history_bin256 table)",
                "old_historical_lr_errors": int(old_error.sum()),
                "old_historical_lr_accuracy": float((~old_error).mean()),
                "new_a07_plan_lr_errors": int(new_error.sum()),
                "new_a07_plan_lr_accuracy": float((~new_error).mean()),
                "old_to_new_prediction_changes": int((join["old_pred"] != join["new_a07_plan_pred"]).sum()),
                "new_corrected_old_wrong": int((old_error & ~new_error).sum()),
                "old_correct_new_wrong": int((~old_error & new_error).sum()),
                "accuracy_delta_new_minus_old": float((~new_error).mean() - (~old_error).mean()),
            }
        }
    )

    # predictions CSV
    pred_frame = pd.DataFrame(noimu_rows)
    pred_frame["truth_exercise"] = noimu_labels
    pred_frame["predicted_class"] = preds_array
    pred_frame["confidence"] = probs.max(axis=1)
    pred_frame["correct"] = preds_array == noimu_labels
    for j, cls in enumerate(CLASSES):
        pred_frame[f"prob_{cls}"] = probs[:, j]
    pred_frame.to_csv(PREDICTIONS_CSV, index=False, encoding="utf-8")

    # Freshness / no-reuse audit against the batch-4 frozen snapshot.
    old_weights = {}
    for line in OLD_FILE_MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        h, rel = line.split("  ", 1)
        if rel.startswith("models/A10/") and rel.endswith("model.joblib"):
            old_weights[rel] = h
    new_weight_hashes = {entry["weights_sha256"] for entry in entries}
    all_new_unique = len(new_weight_hashes) == len(entries) == 21
    old_hash_set = set(old_weights.values())
    overlap = sorted(new_weight_hashes & old_hash_set)
    old_weights_still_match = all(sha256(ROOT / rel) == h for rel, h in old_weights.items())
    assert all_new_unique and not overlap and old_weights_still_match
    training_audit = {
        "schema_version": "a10.batch5.training_audit.v1",
        "module_version": MODULE_VERSION,
        "training_run_id": TRAINING_RUN_ID,
        "fresh_retrain": True,
        "old_weight_reused": bool(overlap),
        "old_weights_in_batch4_snapshot": len(old_weights),
        "old_weights_still_match_batch4_hashes": old_weights_still_match,
        "new_model_count": len(entries),
        "new_weights_unique": all_new_unique,
        "old_new_weight_hash_overlap": overlap,
        "new_weights": [{"path": e["weights"], "sha256": e["weights_sha256"]} for e in entries],
        "rf_parameters": {**RF_PARAMETERS},
        "training_data": "A07 whole_session_features on A09-split no-IMU EMG+FLEX OOF predicted intervals (3125)",
        "model_version": MODEL_VERSION,
        "feature_version": spec.feature_version,
        "old_historical_given_models_untouched": old_weights_still_match,
    }
    (BATCH / "training_audit.json").write_text(json.dumps(_jsonable(training_audit), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Family manifest is frozen only after all checks.  Its manifest digest is
    # independent of the final top-level freeze file; see build_freeze_manifest.
    manifest = {
        "schema_version": "a10.artifact_manifest.v1",
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "model_family": "deployment_backup_emg_flex_whole_session",
        "model_version": MODEL_VERSION,
        "status": "FROZEN_BATCH5",
        "freeze_id": "A10-FREEZE-B5-R1",
        "purpose": "frozen batch-5 deployment backup for no-IMU EMG+FLEX whole-session classification",
        "deployable": True,
        "applicable_path": APPLICABLE_PATH,
        "module_training_run_id": TRAINING_RUN_ID,
        "model_count": 21,
        "loso_model_count": 20,
        "full_model_count": 1,
        "feature_spec": spec.card_dict(),
        "mdf": {
            "profile": spec.mdf_profile,
            "scope": spec.feature_scope,
            "branch": spec.branch,
            "sampling_rate_hz": spec.sampling_rate_hz,
            "window_type": spec.window_type,
            "window_samples": spec.window_samples,
            "overlap_samples": spec.overlap_samples,
            "band_hz": list(spec.band_hz),
            "algorithm_version": spec.algorithm_version,
            "feature_version": spec.feature_version,
            "provenance": "A07-B5-R1 whole_session_features on [rep.start_ms, rep.end_ms) raw EMG+FLEX; not phase average; not history_bin256 table",
            "not_compatible_with": ["history_bin256 / rep / batch4 L/LR weights", "any phase-scope MDF average"],
        },
        "classes": list(CLASSES),
        "random_forest": {**RF_PARAMETERS, "n_jobs_runtime_recorded": 4},
        "training": {
            "training_run_id": TRAINING_RUN_ID,
            "freshly_retrained": True,
            "seed": 20261130,
            "fold_rule": "leave one subject out; train on other 19 subjects' A08 OOF no-IMU EMG+FLEX predicted intervals; evaluate heldout subject; full model trains on all 20",
            "boundary_source": "A09 historical FLEX-gap splitting applied to saved A08 EMG+FLEX predictions (derived in batch5)",
            "n_training_rows_total": len(noimu_rows),
            "n_train_per_fold_min": min(entry["train_example_count"] for entry in entries if entry["role"] == "loso"),
            "n_train_per_fold_max": max(entry["train_example_count"] for entry in entries if entry["role"] == "loso"),
            "feature_source": "smartmuscle.emg_features.whole_session_features A07-B5-R1 (reference Python provider)",
            "upstream_crossfit": "per-subject A08 OOF predicted boundaries; heldout subject rows excluded from each fit",
            "nested_a08_retraining": False,
            "test_subject_used_in_fit": False,
            "artifact_exclusion": "none in historical replay; deployment gate still rejects explicit emg_artifact; historical flags not mapped to predicted segments",
        },
        "data": {
            "no_imu_segments_path": str(NO_IMU.relative_to(ROOT)),
            "no_imu_segments_sha256": sha256(NO_IMU),
            "source_events_csv_sha256": sha256(EVENTS),
            "reps_csv_sha256": sha256(REPS_CSV),
            "a07_provider_sample_sha256": sha256(A07_SAMPLE),
            "feature_csv_plan_sha256": sha256(PLAN_FEATURES_CSV),
            "feature_csv_no_imu_sha256": sha256(NO_IMU_FEATURES_CSV),
        },
        "dependencies": {
            "python": "3.13.9",
            "numpy": "2.3.5",
            "pandas": "2.3.3",
            "scikit-learn": "1.7.2",
            "joblib": "1.5.2",
            "pytest": "8.4.2",
            "jsonschema": "4.25.0",
        },
        "entries": entries,
        "notes": [
            "This family is a new batch-5 training run; every weight SHA-256 is distinct from all 105 batch-4 model weights.",
            "Training intervals are training-side cross-fitted no-IMU OOF predicted segments, not historical plan/table features; the extra plan-boundary control is kept only as metrics, not deployment weights.",
            "MDF profile welch_v04 and feature_scope whole_session are exact; phase-scope features and history_bin256/rep features must be rejected.",
            "No end-side JS implementation is claimed; end-side contract is recorded separately for A17.",
            "Full model is the frozen deployment weight after LOSO validation; it saw all 20 subjects' training-side OOF predictions and is not an external independent test.",
        ],
    }
    manifest["data"]["matched_control_plan_sha256"] = sha256(PLAN_FEATURES_CSV)
    manifest["evaluation"] = {
        "primary": "deployment backup LOSO: training-side no-IMU predicted OOF boundaries",
        "loso_metrics": {
            "n": dep_metrics["n"], "errors": dep_metrics["errors"], "accuracy": dep_metrics["accuracy"], "macro_f1": dep_metrics["macro_f1"],
            "per_fold": fold_metrics,
        },
        "same_fold_plan_a07_control": {
            "n": plan_control["n"], "errors": plan_control["errors"], "accuracy": plan_control["accuracy"], "macro_f1": plan_control["macro_f1"],
            "historical_given_lr_comparison": plan_control["historical_given_lr_comparison"],
        },
        "metrics_path": str(METRICS_JSON.relative_to(ROOT)),
        "feature_coverage_path": str(COVERAGE_JSON.relative_to(ROOT)),
        "a07_sample_parity_path": str(SAMPLE_PARITY_JSON.relative_to(ROOT)),
        "training_audit_path": str((BATCH / "training_audit.json").relative_to(ROOT)),
    }
    FAMILY_MANIFEST.write_text(json.dumps(_jsonable(manifest), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    metrics = {
        "schema_version": "a10.batch5.deployment_backup_metrics.v1",
        "module_version": MODULE_VERSION,
        "evidence_level": "raw_waveform_A07_retraining_LOSO_saved_prediction_no_imu",
        "is_retraining": True,
        "is_online_causal": False,
        "is_end_side": False,
        "is_independent_measurement": False,
        "training_run_id": TRAINING_RUN_ID,
        "deployment_model_version": MODEL_VERSION,
        "feature_version": spec.feature_version,
        "mdf_profile": spec.mdf_profile,
        "feature_scope": spec.feature_scope,
        "primary": {
            "name": "A07 whole_session_features LOSO, training-side cross-fitted no-IMU predicted intervals",
            "training_boundary": "training-side no-IMU predicted OOF intervals (not plan/table)",
            "n": dep_metrics["n"],
            "errors": dep_metrics["errors"],
            "accuracy": dep_metrics["accuracy"],
            "macro_f1": dep_metrics["macro_f1"],
            "confusion_matrix_rows_actual_columns_predicted": dep_metrics["confusion_matrix_rows_actual_columns_predicted"],
            "errors_by_action": dep_metrics["errors_by_action"],
            "errors_by_subject": dep_metrics["errors_by_subject"],
            "correct_by_subject": dep_metrics["correct_by_subject"],
            "per_fold": fold_metrics,
            "rejection_count_features": len(noimu_fail),
            "rejection_rate_features": len(noimu_fail) / len(noimu_rows),
            "confidence_max": float(probs.max()),
            "confidence_mean": float(probs.max(axis=1).mean()),
        },
        "same_fold_control_a07_plan": plan_control,
        "diagnostic_plan_train_a07_to_no_imu_predicted": cross_boundary,
        "coverage": coverage,
        "a07_sample_parity": sample_parity,
        "fresh_weight_audit_path": str((BATCH / "training_audit.json").relative_to(ROOT)),
        "family_manifest_path": str(FAMILY_MANIFEST.relative_to(ROOT)),
        "source_sha256": {
            "no_imu_segments": sha256(NO_IMU),
            "plan_features_csv": sha256(PLAN_FEATURES_CSV),
            "no_imu_features_csv": sha256(NO_IMU_FEATURES_CSV),
            "a07_sample": sha256(A07_SAMPLE),
            "events_csv": sha256(EVENTS),
        },
        "runtime_seconds": round(time.time() - started, 3),
    }
    METRICS_JSON.write_text(json.dumps(_jsonable(metrics), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"primary": {"n": dep_metrics["n"], "errors": dep_metrics["errors"], "accuracy": dep_metrics["accuracy"], "macro_f1": dep_metrics["macro_f1"]}, "same_fold_plan": {"errors": plan_control["errors"], "accuracy": plan_control["accuracy"], "macro_f1": plan_control["macro_f1"], "vs_old": plan_control["historical_given_lr_comparison"]}, "coverage": coverage["no_imu_boundary_coverage"], "runtime": metrics["runtime_seconds"]}, ensure_ascii=False, indent=2))
    return metrics


if __name__ == "__main__":
    main()
