#!/usr/bin/env python3
# ruff: noqa: E402  # local scripts insert E on sys.path before importing the package
"""A10 batch-4 historical given-segment EMG+FLEX 6-d/14-d baseline reproduction.

The 14-d model here is an OFFLINE HISTORICAL baseline only.  Its RMS/MDF are
the historical table's values (``history_bin256``); it is not the batch-5
deployment backup, which must be retrained from A07 whole-session features.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/reproduce_given.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from smartmuscle.classification import (
    CLASSES,
    L_NAMES,
    LR_NAMES,
    MODULE_VERSION,
    FeatureTable,
    FeatureVector,
    get_feature_spec,
    save_classifier_model,
    train_classifier,
)
from smartmuscle.classification.features import extract_features
from smartmuscle.classification.model import RF_PARAMETERS

DATA = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估"
RAW = DATA / "右大臂五动作训练记录" / "五动作_时序与标签"
SOURCE = DATA / "右大臂五动作训练记录"
REPS_CSV = SOURCE / "五动作_分析结果" / "逐次动作指标.csv"
ORIGINAL_GIVEN_CSV = ROOT.parent / "06_算法研究与复算" / "特征消融逐次预测.csv"
GAIN_CSV = ROOT.parent / "06_算法研究与复算" / "信号特征增益对照.csv"
EXPERIMENT_DIR = ROOT / "experiments" / "A10"
MODEL_DIR = ROOT / "models" / "A10" / "given_segment" / "1.0.0"
FEATURES_CSV = EXPERIMENT_DIR / "historical_given_features_14d.csv"
DIAGNOSTICS_CSV = EXPERIMENT_DIR / "historical_given_electromechanical.csv"
PREDICTIONS_CSV = EXPERIMENT_DIR / "historical_given_predictions.csv"
METRICS_JSON = EXPERIMENT_DIR / "historical_given_metrics.json"
GIVEN_MANIFEST_JSON = MODEL_DIR / "manifest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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


def build_features() -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray, np.ndarray]:
    sessions = pd.read_csv(RAW / "sessions.csv")
    reps = pd.read_csv(REPS_CSV)
    rows: list[dict[str, Any]] = []
    diag_rows: list[dict[str, Any]] = []
    features_14: list[np.ndarray] = []
    artifact_flags: list[bool] = []
    for session in sessions.itertuples(index=False):
        emg = pd.read_csv(RAW / session.emg_file).values[:, 1]
        flex = pd.read_csv(RAW / session.flex_file).values[:, 1]
        subset = reps[(reps["subject"] == session.subject) & (reps["exercise"] == session.exercise)].sort_values("start_ms")
        for r in subset.itertuples(index=False):
            rep = {"start_ms": int(r.start_ms), "end_ms": int(r.pause_start_ms)}
            signals = {
                "emg": emg,
                "flex": flex,
                "historical_given_stats": {
                    "rms_uv": float(r.RMS),
                    "mdf_hz": float(r.MDF),
                    "mdf_profile": "history_bin256",
                    "feature_scope": "rep",
                },
            }
            fv = extract_features(rep, signals, "LR")
            assert fv.names == LR_NAMES
            features_14.append(fv.as_array())
            artifact_flags.append(bool(r.flag))
            rows.append(
                {
                    "subject": str(session.subject),
                    "exercise": str(session.exercise),
                    "set": int(r.set),
                    "rep": int(r.rep),
                    "artifact_flag": bool(r.flag),
                    "start_ms": int(r.start_ms),
                    "end_ms": int(r.pause_start_ms),
                }
            )
            e = fv.diagnostics["electromechanical"]
            lr = e["loading_release"]
            diag_rows.append(
                {
                    "subject": str(session.subject),
                    "exercise": str(session.exercise),
                    "set": int(r.set),
                    "rep": int(r.rep),
                    "emg_peak_bin": e["emg_peak_bin"],
                    "flex_peak_bin": e["flex_peak_bin"],
                    "emg_peak_time_ms": e["emg_peak_time_ms"],
                    "flex_peak_time_ms": e["flex_peak_time_ms"],
                    "emg_peak_minus_flex_peak_ms": e["emg_peak_minus_flex_peak_ms"],
                    "peak_order": e["peak_order"],
                    "loading_release_available": lr["available"],
                    "n_matched_levels": lr.get("n_matched_levels"),
                    "mean_loading_minus_release_uV": lr.get("mean_loading_minus_release_uV"),
                    "median_loading_minus_release_uV": lr.get("median_loading_minus_release_uV"),
                    "emg_abs_mean_uV": fv.diagnostics["given_window"]["emg_abs_mean_uV"],
                    "flex_abs_mean_delta_adc": fv.diagnostics["given_window"]["flex_abs_mean_delta_adc"],
                }
            )
    frame = pd.DataFrame(rows)
    features = np.asarray(features_14, dtype=np.float64)
    assert len(frame) == len(features) == 3173
    return frame, pd.DataFrame(diag_rows), features, np.asarray(artifact_flags, dtype=bool)


def _confusion(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, dict[str, int]]:
    return {
        actual: {predicted: int(np.sum((y_true == actual) & (y_pred == predicted))) for predicted in CLASSES}
        for actual in CLASSES
    }


def _metrics_for(y_true: np.ndarray, y_pred: np.ndarray, subjects: np.ndarray) -> dict[str, Any]:
    errors = y_pred != y_true
    return {
        "n": int(len(y_true)),
        "accuracy": float(np.mean(y_pred == y_true)),
        "errors": int(errors.sum()),
        "macro_f1": float(f1_score(y_true, y_pred, labels=list(CLASSES), average="macro", zero_division=0)),
        "confusion_matrix_rows_actual_columns_predicted": _confusion(y_true, y_pred),
        "errors_by_action": {cls: int(errors[y_true == cls].sum()) for cls in CLASSES},
        "errors_by_subject": {str(subject): int(errors[subjects == subject].sum()) for subject in sorted(set(subjects))},
        "correct_by_subject": {str(subject): int((~errors)[subjects == subject].sum()) for subject in sorted(set(subjects))},
        "error_count_bench_to_shoulder_press": int(np.sum((y_true == "bench") & (y_pred == "shoulder_press"))),
        "error_count_shoulder_press_to_bench": int(np.sum((y_true == "shoulder_press") & (y_pred == "bench"))),
    }


def _save_manifest(entries: list[dict[str, Any]], diagnostics: pd.DataFrame, feature_summary: dict[str, Any], class_counts: dict[str, int]) -> None:
    manifest = {
        "schema_version": "a10.artifact_manifest.v1",
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "model_family": "historical_given_segment_emg_flex",
        "model_version": "1.0.0",
        "purpose": "historical offline given-segment ablation baseline ONLY; not deployable backup",
        "deployment_backup": {
            "available": False,
            "reason": "batch 4: waited for batch 5 A07 whole-session features and retraining; no whole-session backup weights shipped",
            "reserved_model_key": "EMG_FLEX_WS",
            "required_mdf_profile": "welch_v04",
            "required_feature_scope": "whole_session",
        },
        "applicable_path": "historical_given_segment_research_only_never_deploy",
        "deployable": False,
        "mdf_profile": "history_bin256",
        "mdf_scope": "rep",
        "feature_specs": {
            "L": get_feature_spec("L").card_dict(),
            "LR": get_feature_spec("LR").card_dict(),
            "R_INTERNAL_ONLY": get_feature_spec("R").card_dict(),
        },
        "class_order": list(CLASSES),
        "random_forest": {**RF_PARAMETERS, "n_jobs_runtime_recorded": 4},
        "training": {
            "source": "五动作_分析结果/逐次动作指标.csv RMS/MDF; raw EMG/FLEX for flex percentiles and relative profiles",
            "n_plan_examples": 3173,
            "subjects": 20,
            "folds": 20,
            "fold_rule": "leave one subject out; train other 19 subjects, evaluate held-out subject",
            "class_counts": dict(class_counts),
            "seed": 20261130,
            "artifact_flags_in_training": int(diagnostics["artifact_flag"].sum()) if "artifact_flag" in diagnostics else None,
            "artifact_exclusion_applied": False,
            "artifact_exclusion_note": (
                "Historical script's 6-d/14-d L/LR ablation uses all 3,173 given reps including artifact-flagged rows; "
                "deployment gate refuses emg_artifact, but the historical row reproduction keeps the original denominator."
            ),
        },
        "feature_audit": feature_summary,
        "dependencies": {
            "python": "3.13.9",
            "numpy": "2.3.5",
            "pandas": "2.3.3",
            "scikit-learn": "1.7.2",
            "joblib": "1.5.2",
            "pytest": "8.4.2",
            "jsonschema": "4.25.0",
        },
        "data_versions": {
            "reps_csv": str(REPS_CSV.relative_to(ROOT.parent)),
            "reps_csv_sha256": sha256_file(REPS_CSV),
            "original_given_predictions_csv_sha256": sha256_file(ORIGINAL_GIVEN_CSV),
            "gain_csv_sha256": sha256_file(GAIN_CSV),
            "sessions_csv_sha256": sha256_file(RAW / "sessions.csv"),
        },
        "model_count": len(entries),
        "loso_model_count": sum(1 for item in entries if item["role"] == "loso"),
        "full_model_count": sum(1 for item in entries if item["role"] == "full"),
        "entries": entries,
        "notes": [
            "L = RMS uV, MDF Hz, FLEX baseline-subtracted P10/P50/P90/P100 ADC (6).",
            "R = EMG and FLEX four-quarter means divided by whole-window mean absolute value + 1e-8 (8); global correlation X is excluded.",
            "Historical L/LR models carry a valid A01 model_manifest record with history_bin256, feature_scope=rep. A welch_v04 whole_session feature vector is rejected by the model compatibility check.",
            "No full model is a deployment artifact; they are saved only to reproduce the historical full-table fit.",
        ],
    }
    GIVEN_MANIFEST_JSON.write_text(json.dumps(_jsonable(manifest), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> dict[str, Any]:
    started = time.time()
    frame, diagnostics, features, artifact_flags = build_features()
    diagnostics_out = diagnostics.copy()
    diagnostics_out.insert(3, "artifact_flag", artifact_flags)
    diagnostics_out.to_csv(DIAGNOSTICS_CSV, index=False)
    y = frame["exercise"].to_numpy()
    subjects = frame["subject"].to_numpy()
    subjects_sorted = sorted(set(subjects))

    # Save all 14 canonical feature values for reproducibility/audit.
    feature_csv = pd.concat([frame.drop(columns=["start_ms", "end_ms"]), pd.DataFrame(features, columns=list(LR_NAMES))], axis=1)
    feature_csv.to_csv(FEATURES_CSV, index=False, encoding="utf-8")

    preds: dict[str, list[str | None]] = {mode: [None] * len(frame) for mode in ("L", "LR")}
    prob_arrays: dict[str, np.ndarray] = {mode: np.zeros((len(frame), len(CLASSES)), dtype=np.float64) for mode in ("L", "LR")}
    entries: list[dict[str, Any]] = []
    tables = {
        "L": FeatureTable(spec=get_feature_spec("L"), values=features[:, :6], subjects=tuple(subjects), labels=tuple(y)),
        "LR": FeatureTable(spec=get_feature_spec("LR"), values=features, subjects=tuple(subjects), labels=tuple(y)),
    }
    for mode in ("L", "LR"):
        table = tables[mode]
        for person in subjects_sorted:
            fold = {"fold_id": f"LOSO-{person}", "held_out_subject": person, "test_subjects": [person]}
            model = replace(
                train_classifier(fold, table, profile=mode, n_jobs=4),
                applicable_path="historical_given_segment_research_only_never_deploy",
            )
            rel_dir = Path("loso") / f"fold-{person}" / mode
            card = save_classifier_model(model, MODEL_DIR / rel_dir)
            entries.append(
                {
                    "mode": mode,
                    "role": "loso",
                    "fold_id": f"LOSO-{person}",
                    "held_out_subject": person,
                    "model_id": card["model_id"],
                    "model_version": card["model_version"],
                    "card": str((MODEL_DIR / rel_dir / "card.json").relative_to(ROOT)),
                    "weights": str((MODEL_DIR / rel_dir / "model.joblib").relative_to(ROOT)),
                    "weights_sha256": card["weights_sha256"],
                    "feature_version": card["feature_spec"]["feature_version"],
                    "mdf_profile": card["feature_spec"]["mdf_profile"],
                    "feature_scope": card["feature_spec"]["feature_scope"],
                }
            )
            indices = np.flatnonzero(subjects == person)
            for index in indices:
                fv = FeatureVector(spec=get_feature_spec(mode), values=tuple(features[index] if mode == "LR" else features[index, :6]))
                probabilities = model.predict_proba(fv)
                preds[mode][int(index)] = max(model.classes, key=lambda label: probabilities[label])
                prob_arrays[mode][int(index)] = [probabilities[cls] for cls in CLASSES]
            print(f"{mode} {person}: fitted; predicted {len(indices)} given reps", flush=True)
        full_fold = {"fold_id": "full", "train_subjects": subjects_sorted}
        full_model = replace(
            train_classifier(full_fold, table, profile=mode, n_jobs=4),
            applicable_path="historical_given_segment_research_only_never_deploy",
        )
        full_rel = Path("full") / mode
        full_card = save_classifier_model(full_model, MODEL_DIR / full_rel)
        entries.append(
            {
                "mode": mode,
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
            }
        )

    original = pd.read_csv(ORIGINAL_GIVEN_CSV)
    keys = ["subject", "exercise", "set", "rep"]
    assert not original.duplicated(keys).any()
    assert len(original) == len(frame)
    # Compare in original row order by merge; also assert key identity exactly.
    compare = frame[keys].merge(original[keys], on=keys, how="inner", validate="one_to_one")
    assert len(compare) == len(frame) == len(original)
    comparison: dict[str, Any] = {}
    for mode in ("L", "LR"):
        mine = pd.DataFrame({**{key: frame[key] for key in keys}, "pred": preds[mode]})
        merged = original[keys + [mode]].merge(mine, on=keys, how="inner", validate="one_to_one")
        assert len(merged) == len(original)
        matches = int((merged[mode].astype(str) == merged["pred"].astype(str)).sum())
        comparison[mode] = {"rows": int(len(merged)), "matching_original_predictions": matches, "mismatches": int(len(merged) - matches)}
        assert comparison[mode]["mismatches"] == 0

    prediction_frame = frame[["subject", "exercise", "set", "rep", "artifact_flag"]].copy()
    for mode in ("L", "LR"):
        prediction_frame[f"{mode}_pred"] = preds[mode]
        prediction_frame[f"{mode}_confidence"] = prob_arrays[mode].max(axis=1)
        prediction_frame[f"{mode}_correct"] = np.asarray(preds[mode]) == y
        for idx, cls in enumerate(CLASSES):
            prediction_frame[f"{mode}_prob_{cls}"] = prob_arrays[mode][:, idx]
    prediction_frame.to_csv(PREDICTIONS_CSV, index=False, encoding="utf-8")

    metrics: dict[str, Any] = {
        "schema_version": "a10.historical_given_metrics.v1",
        "module_version": MODULE_VERSION,
        "evidence_level": "raw_waveform_retraining_loso_with_given_plan_reference_boundaries_historical_table_rms_mdf",
        "is_retraining": True,
        "is_online_causal": False,
        "is_end_side": False,
        "is_independent_measurement": False,
        "historical_backup_only": True,
        "deployable": False,
        "deployment_status": "RESERVED_NOT_AVAILABLE_UNTIL_BATCH5_A07_WHOLE_SESSION_RETRAIN",
        "command": "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/reproduce_given.py",
        "source_sha256": {
            "reps_csv": sha256_file(REPS_CSV),
            "original_given_csv": sha256_file(ORIGINAL_GIVEN_CSV),
            "gain_csv": sha256_file(GAIN_CSV),
            "features_csv": sha256_file(FEATURES_CSV),
        },
        "n": 3173,
        "subjects": 20,
        "folds": 20,
        "feature_dimensions": {"L": 6, "R": 8, "LR": 14},
        "feature_names": {"L": list(L_NAMES), "R": list(get_feature_spec("R").names), "LR": list(LR_NAMES)},
        "feature_units": {"L": list(get_feature_spec("L").units), "R": list(get_feature_spec("R").units), "LR": list(get_feature_spec("LR").units)},
        "feature_order_sha256": {
            profile: hashlib.sha256("\n".join(get_feature_spec(profile).names).encode()).hexdigest()
            for profile in ("L", "R", "LR")
        },
        "global_correlation_features_in_vector": False,
        "mdf_profile": "history_bin256",
        "feature_scope": "rep",
        "mdf_source": "historical per-rep table RMS/MDF read-only; not A07 welch_v04, not deployment whole-session features",
        "artifact_flags_total": int(artifact_flags.sum()),
        "artifact_flags_used_in_historical_loso": True,
        "artifact_exclusion_note": "matches original given-segment ablation denominator 3173; deployment gate still refuses emg_artifact",
        "metrics": {
            "L": _metrics_for(y, np.asarray(preds["L"]), subjects),
            "LR": _metrics_for(y, np.asarray(preds["LR"]), subjects),
        },
        "class_sequence_reproduction": comparison,
        "target_check": {
            "expected_reference_lr_accuracy_percent": 73.34,
            "actual_lr_accuracy_percent": float(100 * np.mean(np.asarray(preds["LR"]) == y)),
            "actual_lr_accuracy_rounded_percent": round(float(100 * np.mean(np.asarray(preds["LR"]) == y)), 2),
            "actual_lr_errors": int(np.sum(np.asarray(preds["LR"]) != y)),
            "matches_reference_rounded": round(float(100 * np.mean(np.asarray(preds["LR"]) == y)), 2) == 73.34,
            "reference_is_historical_ablation_only": True,
        },
        "feature_preflight": {
            "low_signal_amplitude_rejected": 0,
            "min_emg_abs_mean_uV": float(diagnostics["emg_abs_mean_uV"].min()),
            "min_flex_abs_mean_delta_adc": float(diagnostics["flex_abs_mean_delta_adc"].min()),
            "note": "denominator guards are in extract_features; the actual historical data have no sub-1e-8 denominators",
        },
        "diagnostics": {
            "n_rows": int(len(diagnostics)),
            "peak_order_counts": {str(k): int(v) for k, v in diagnostics["peak_order"].value_counts().to_dict().items()},
            "loading_release_available_count": int(diagnostics["loading_release_available"].sum()),
            "median_abs_emg_minus_flex_peak_ms": float(np.median(np.abs(diagnostics["emg_peak_minus_flex_peak_ms"]))),
            "median_loading_minus_release_uV_when_available": (
                float(np.median(diagnostics.loc[diagnostics["loading_release_available"], "median_loading_minus_release_uV"]))
                if bool(diagnostics["loading_release_available"].any())
                else None
            ),
            "definition": (
                "20 ms bin peaks (first argmax), nominal bin-start timestamps; 20 ms resolution. "
                "loading=up to first FLEX peak, release=after peak; compare EMG RMS at same 10 equal-width "
                "baseline-subtracted FLEX level bins. Diagnostic only, never appended to 14-d features."
            ),
        },
        "probability_row_sums_max_abs_error": float(
            max(np.abs(prob_arrays[mode].sum(axis=1) - 1.0).max() for mode in ("L", "LR"))
        ),
        "model_manifest": str(GIVEN_MANIFEST_JSON.relative_to(ROOT)),
        "runtime_seconds": None,
    }
    # Explicit extraction preflight facts come from the feature diagnostics;
    # the count of successful extractions is 3,173 and no amplitude gate rejected.
    feature_summary = {
        "dimension": 14,
        "L_dim": 6,
        "R_dim": 8,
        "rows": 3173,
        "all_finite": bool(np.isfinite(features).all()),
        "global_correlation_features_included": False,
        "mdf_profile": "history_bin256",
        "scope": "rep",
        "artifact_flags_included": int(artifact_flags.sum()),
        "feature_order_sha256": metrics["feature_order_sha256"]["LR"],
    }
    assert metrics["probability_row_sums_max_abs_error"] <= 1e-9
    class_counts = {cls: int(np.sum(y == cls)) for cls in CLASSES}
    _save_manifest(entries, pd.DataFrame({"artifact_flag": artifact_flags}), feature_summary, class_counts)
    metrics["runtime_seconds"] = round(time.time() - started, 3)
    METRICS_JSON.write_text(json.dumps(_jsonable(metrics), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(metrics["target_check"], ensure_ascii=False, indent=2))
    print("L errors", metrics["metrics"]["L"]["errors"], "LR errors", metrics["metrics"]["LR"]["errors"])
    print("matching original", comparison)
    print("runtime_seconds", metrics["runtime_seconds"], "models", len(entries))
    return metrics


if __name__ == "__main__":
    main()
