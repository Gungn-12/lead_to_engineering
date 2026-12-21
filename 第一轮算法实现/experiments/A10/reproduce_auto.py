#!/usr/bin/env python3
# ruff: noqa: E402  # local scripts insert E on sys.path before importing the package
"""A10 batch-4 saved-prediction replay and LOSO retraining for B/BP/SP.

Reads only the original local historical CSV/raw waveforms.  Writes only under
experiments/A10/ and models/A10/.  Training uses plan boundaries; evaluation
uses the saved A08/A09 prediction boundaries.  No original script is imported
or executed; the historical table is used only for comparisons.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/reproduce_auto.py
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

from smartmuscle.classification import (
    B_NAMES,
    BP_NAMES,
    CLASSES,
    MODULE_VERSION,
    SP_NAMES,
    FeatureTable,
    FeatureVector,
    get_feature_spec,
    save_classifier_model,
    train_classifier,
)
from smartmuscle.classification.features import extract_features
from smartmuscle.classification.model import RF_PARAMETERS
from smartmuscle.classification.specs import R_NAMES, LR_NAMES
from smartmuscle.repetitions.historical import read_event_detail, replay_historical_split
from smartmuscle.repetitions.splitting import flex_gaps_from_intervals, historical_split_interval

DATA = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估"
RAW = DATA / "右大臂五动作训练记录" / "五动作_时序与标签"
SOURCE = DATA / "右大臂五动作训练记录"
EVENTS_CSV = DATA / "评估" / "事件匹配明细.csv"
ORIGINAL_AUTO_CSV = ROOT.parent / "06_算法研究与复算" / "自动分段逐次预测.csv"
ROUND_COMPARISON_CSV = ROOT.parent / "06_算法研究与复算" / "自动分段与分类对照.csv"
A09_AGGREGATE = ROOT / "experiments" / "A09" / "historical_split_check.json"
EXPERIMENT_DIR = ROOT / "experiments" / "A10"
MODEL_DIR = ROOT / "models" / "A10" / "auto_segment" / "1.0.0"
SEGMENTS_JSON = EXPERIMENT_DIR / "a09_actual_prediction_segments.json"
PREDICTIONS_CSV = EXPERIMENT_DIR / "historical_auto_predictions.csv"
METRICS_JSON = EXPERIMENT_DIR / "historical_auto_metrics.json"
CLASS_SEQUENCE_JSON = EXPERIMENT_DIR / "historical_auto_class_sequences.json"
AUTO_MANIFEST_JSON = MODEL_DIR / "manifest.json"
MAIN_MODE = "EMG+IMU+FLEX"
DETECTORS = ("三路", "FLEX", "三路加FLEX拆分")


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
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, Path):
        return str(value)
    return value


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    sessions = pd.read_csv(RAW / "sessions.csv")
    reps = pd.read_csv(SOURCE / "五动作_分析结果" / "逐次动作指标.csv")
    events = pd.read_csv(EVENTS_CSV)
    assert len(sessions) == 100 and len(reps) == 3173 and len(events) == 22301
    return sessions, reps, events


def _unique_intervals(events_session: pd.DataFrame, mode: str, prefix: str) -> list[tuple[int, int]]:
    sub = events_session[events_session["mode"] == mode]
    start_col, end_col = f"{prefix}_on_ms", f"{prefix}_off_ms"
    sub = sub.dropna(subset=[start_col, end_col])
    pairs = {(int(round(float(r[start_col]))), int(round(float(r[end_col])))) for r in sub.to_dict("records")}
    return sorted(pairs)


def build_a09_segments(events: pd.DataFrame, sessions: pd.DataFrame) -> dict[str, Any]:
    """Read the actual saved-prediction segment set through A09's rule.

    A09 batch 4 persisted aggregate counts, not a per-segment file.  We call
    its actual ``flex_gaps_from_intervals`` and ``historical_split_interval``
    on the same saved A08 mode rows and materialise the result, versioned and
    hash-stamped here.  This is saved-prediction replay, not online inference.
    """

    sessions_out: list[dict[str, Any]] = []
    detected_modes = {"main_intervals": 0, "split_segments": 0, "flex_intervals": 0}
    for session in sessions.itertuples(index=False):
        sub = events[(events["subject"] == session.subject) & (events["exercise"] == session.exercise)]
        main = _unique_intervals(sub, MAIN_MODE, "pred")
        flex = _unique_intervals(sub, "FLEX", "pred")
        gaps = flex_gaps_from_intervals(flex)
        split_rows: list[dict[str, Any]] = []
        for parent_start, parent_end in main:
            split = historical_split_interval(parent_start, parent_end, gaps, min_subsegment_ms=500.0)
            for segment_index, (start, end) in enumerate(split.segments):
                split_rows.append(
                    {
                        "start_ms": start,
                        "end_ms": end,
                        "parent_start_ms": parent_start,
                        "parent_end_ms": parent_end,
                        "parent_segment_index": segment_index,
                        "cuts": [[float(a), float(b)] for a, b in split.cuts],
                    }
                )
        split_rows.sort(key=lambda row: (row["start_ms"], row["end_ms"], row["parent_start_ms"]))
        detected_modes["main_intervals"] += len(main)
        detected_modes["flex_intervals"] += len(flex)
        detected_modes["split_segments"] += len(split_rows)
        sessions_out.append(
            {
                "subject": str(session.subject),
                "exercise": str(session.exercise),
                "main_intervals": [[float(a), float(b)] for a, b in main],
                "flex_intervals": [[float(a), float(b)] for a, b in flex],
                "a09_split_segments": split_rows,
            }
        )
    aggregate = replay_historical_split(read_event_detail(EVENTS_CSV))
    assert detected_modes == {"main_intervals": 3079, "split_segments": 3139, "flex_intervals": 3092}
    assert aggregate["after"]["n_pred"] == detected_modes["split_segments"]
    a09_old = json.loads(A09_AGGREGATE.read_text(encoding="utf-8"))
    payload = {
        "schema_version": "a10.a09_actual_prediction_segments.v1",
        "module_version": MODULE_VERSION,
        "evidence_level": "saved_prediction_replay_through_A09_historical_rule_no_retraining",
        "note": (
            "A09's persisted fourth-batch artifact contained aggregate counts only. "
            "This per-segment file was materialised by invoking A09's actual historical "
            "splitting functions on the same saved A08 predictions; no A09 file was modified."
        ),
        "a09_delivered_aggregate": {
            "path": "experiments/A09/historical_split_check.json",
            "sha256": sha256_file(A09_AGGREGATE),
            "before_n_pred": a09_old["before"]["n_pred"],
            "after_n_pred": a09_old["after"]["n_pred"],
            "after_double_boundary_tp": a09_old["after"]["double_boundary_tp"],
        },
        "source_csv": str(EVENTS_CSV.relative_to(ROOT.parent)),
        "source_csv_sha256": sha256_file(EVENTS_CSV),
        "a09_functions": [
            "smartmuscle.repetitions.splitting.flex_gaps_from_intervals",
            "smartmuscle.repetitions.splitting.historical_split_interval",
        ],
        "config": {"main_mode": MAIN_MODE, "helper_mode": "FLEX", "min_subsegment_ms": 500.0},
        "counts": detected_modes,
        "replay_after_n_pred": aggregate["after"]["n_pred"],
        "sessions": sessions_out,
    }
    SEGMENTS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return payload


def _training_rows_from_events(
    sessions: pd.DataFrame, events: pd.DataFrame, reps: pd.DataFrame
) -> list[tuple[str, str, float, float]]:
    """Plan-boundary training intervals in sessions.csv order, like the R script."""

    result: list[tuple[str, str, float, float]] = []
    for session in sessions.itertuples(index=False):
        sub = events[(events["subject"] == session.subject) & (events["exercise"] == session.exercise)]
        ref = _unique_intervals(sub, MAIN_MODE, "ref")
        # The historical plan table and the main-mode ref columns agree; assert it.
        plan = reps[(reps["subject"] == session.subject) & (reps["exercise"] == session.exercise)]
        plan_pairs = sorted((int(r.start_ms), int(r.pause_start_ms)) for r in plan.itertuples(index=False))
        assert ref == plan_pairs, (session.subject, session.exercise)
        for start, end in ref:
            result.append((str(session.subject), str(session.exercise), float(start), float(end)))
    assert len(result) == 3173
    return result


def _feature_quintet(imu: np.ndarray, start: float, end: float):
    """Extract BP and SP once; derive exact B/S/P slices after checking P parity."""

    rep = {"start_ms": start, "end_ms": end}
    signals = {"imu": imu}
    bp_vec = extract_features(rep, signals, "BP")
    sp_vec = extract_features(rep, signals, "SP")
    bp = bp_vec.values
    sp = sp_vec.values
    b = bp[:19]
    p_from_bp = bp[19:]
    s = sp[:13]
    p_from_sp = sp[13:]
    # P is precisely the last 24 dimensions of both composites.  A constant
    # directional quarter module would make BP/SP differ; reject that early.
    assert np.allclose(p_from_bp, p_from_sp, rtol=0.0, atol=1e-12)
    return {
        "B": np.asarray(b, dtype=np.float64),
        "S": np.asarray(s, dtype=np.float64),
        "P": np.asarray(p_from_bp, dtype=np.float64),
        "BP": np.asarray(bp, dtype=np.float64),
        "SP": np.asarray(sp, dtype=np.float64),
    }


def _independent_profiles_from_values(values: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    # Construct all 5 columns in canonical order from exact slices.  This does
    # not call a different implementation: slices come from extract_features.
    return {
        "B": values["B"],
        "S": values["S"],
        "P": values["P"],
        "BP": np.concatenate([values["B"], values["P"]]),
        "SP": np.concatenate([values["S"], values["P"]]),
    }


def make_training_and_test_sets(
    sessions: pd.DataFrame, events: pd.DataFrame, reps: pd.DataFrame, segments: dict[str, Any]
) -> tuple[dict[str, np.ndarray], list[dict[str, Any]], dict[str, np.ndarray]]:
    train_rows = _training_rows_from_events(sessions, events, reps)
    by_session: dict[tuple[str, str], np.ndarray] = {}
    for session in sessions.itertuples(index=False):
        by_session[(str(session.subject), str(session.exercise))] = pd.read_csv(RAW / session.imu_file).values[:, 1:]
    train_arrays: dict[str, list[np.ndarray]] = {key: [] for key in ("B", "S", "P", "BP", "SP")}
    for subject, exercise, start, end in train_rows:
        values = _feature_quintet(by_session[(subject, exercise)], start, end)
        for key, arr in values.items():
            train_arrays[key].append(arr)
    for key in train_arrays:
        train_arrays[key] = np.asarray(train_arrays[key], dtype=np.float64)

    test_rows: list[dict[str, Any]] = []
    for session in sessions.itertuples(index=False):
        key = (str(session.subject), str(session.exercise))
        # Use the exact A09-derived per-segment payload, not a second split
        # implementation, for the post-A09 detector.
        segment_payload = next(
            item for item in segments["sessions"] if (item["subject"], item["exercise"]) == key
        )
        detectors = {
            "三路": [(int(a), int(b)) for a, b in segment_payload["main_intervals"]],
            "FLEX": [(int(a), int(b)) for a, b in segment_payload["flex_intervals"]],
            "三路加FLEX拆分": [
                (int(item["start_ms"]), int(item["end_ms"])) for item in segment_payload["a09_split_segments"]
            ],
        }
        for detector in DETECTORS:
            for start, end in detectors[detector]:
                test_rows.append(
                    {
                        "subject": key[0],
                        "exercise": key[1],
                        "detector": detector,
                        "start_ms": start,
                        "end_ms": end,
                    }
                )
    assert len(test_rows) == 9310
    test_arrays: dict[str, list[np.ndarray]] = {key: [] for key in ("B", "S", "P", "BP", "SP")}
    for row in test_rows:
        values = _feature_quintet(
            by_session[(row["subject"], row["exercise"])], row["start_ms"], row["end_ms"]
        )
        for key, arr in values.items():
            test_arrays[key].append(arr)
    for key in test_arrays:
        test_arrays[key] = np.asarray(test_arrays[key], dtype=np.float64)
    return train_arrays, test_rows, test_arrays


def _matches_original(base: pd.DataFrame, predictions: dict[str, np.ndarray]) -> pd.DataFrame:
    original = pd.read_csv(ORIGINAL_AUTO_CSV)
    original = original.rename(columns={"start": "start_ms", "stop": "end_ms", "boundary_ok": "boundary_ok"})
    for column in ("start_ms", "end_ms"):
        original[column] = original[column].astype(int)
    keys = ["subject", "exercise", "detector", "start_ms", "end_ms"]
    assert not original.duplicated(keys).any()
    merged = base.merge(original[keys + ["boundary_ok"]], on=keys, how="left", validate="one_to_one")
    assert len(merged) == len(base) == 9310 and merged["boundary_ok"].notna().all()
    merged["boundary_ok"] = merged["boundary_ok"].astype(bool)
    return merged


def _label_drift(frame: pd.DataFrame, pred_col: str, train_counts: dict[str, int]) -> dict[str, Any]:
    ordered = frame.sort_values(["subject", "exercise", "start_ms", "end_ms"])
    switches = 0
    transitions = 0
    n_sessions = 0
    for _, group in ordered.groupby(["subject", "exercise"], sort=False):
        labels = group[pred_col].tolist()
        if not labels:
            continue
        n_sessions += 1
        transitions += len(labels) - 1
        switches += sum(labels[index] != labels[index - 1] for index in range(1, len(labels)))
    counts = ordered[pred_col].value_counts().reindex(CLASSES, fill_value=0)
    n = len(ordered)
    train_n = sum(train_counts.values())
    tv = 0.5 * float(
        sum(abs(int(counts[cls]) / n - train_counts[cls] / train_n) for cls in CLASSES)
    )
    return {
        "n_sessions_with_prediction": n_sessions,
        "n_adjacent_pairs": transitions,
        "n_within_session_class_switches": switches,
        "within_session_class_switch_rate": switches / transitions if transitions else None,
        "class_counts": {cls: int(counts[cls]) for cls in CLASSES},
        "train_plan_label_counts": {cls: int(train_counts[cls]) for cls in CLASSES},
        "class_distribution_total_variation_vs_train": tv,
    }


def _metrics(frame: pd.DataFrame, train_counts: dict[str, int]) -> dict[str, Any]:
    n_train = 3173
    out: dict[str, Any] = {
        "n_train": n_train,
        "n_pred_total": int(len(frame)),
        "n_ref_total": int(frame.groupby(["subject", "exercise"]).ngroups and sum(train_counts.values())),
        "per_detector": {},
        "pairwise_prediction_disagreement": {},
        "rejection": {
            "n_predictions": int(len(frame)),
            "n_rejected": 0,
            "rejection_rate": 0.0,
            "reason": "all 9,310 feature vectors were complete on native grids; historical script has no abstention threshold",
        },
    }
    for detector in DETECTORS:
        sub = frame[frame["detector"] == detector]
        det_out: dict[str, Any] = {
            "n_pred": int(len(sub)),
            "boundary_correct": int(sub["boundary_ok"].sum()),
        }
        for mode in ("B", "BP", "SP"):
            truth = sub["exercise"].to_numpy()
            pred = sub[f"{mode}_pred"].to_numpy()
            ok = pred == truth
            joint = int((ok & sub["boundary_ok"].to_numpy()).sum())
            boundary = int(sub["boundary_ok"].sum())
            det_out[mode] = {
                "n_pred": int(len(sub)),
                "boundary_correct": boundary,
                "joint_correct": joint,
                "boundary_correct_label_wrong": int(boundary - joint),
                "label_correct_irrespective_of_boundary": int(ok.sum()),
                "label_accuracy_all_pred": float(ok.mean()),
                "label_accuracy_among_boundary_correct": float(joint / boundary) if boundary else None,
                "joint_f1": float(2 * joint / (n_train + len(sub))),
                "joint_f1_numerator": 2 * joint,
                "joint_f1_denominator": n_train + len(sub),
            }
        # Path-label disagreement: a diagnostic for "class drift" across paths.
        for left, right in (("B", "BP"), ("B", "SP"), ("BP", "SP")):
            det_out.setdefault("pairwise_disagreement", {})[f"{left}_vs_{right}"] = {
                "n_differ": int((sub[f"{left}_pred"] != sub[f"{right}_pred"]).sum()),
                "rate": float((sub[f"{left}_pred"] != sub[f"{right}_pred"]).mean()),
            }
        out["per_detector"][detector] = det_out
        out["pairwise_prediction_disagreement"][detector] = det_out["pairwise_disagreement"]
    bp = out["per_detector"]["三路加FLEX拆分"]["BP"]
    out["target_checks"] = {
        "bp_split_joint_correct": bp["joint_correct"],
        "bp_split_double_boundary_correct": bp["boundary_correct"],
        "bp_split_category_accuracy_among_double_boundary": bp["label_accuracy_among_boundary_correct"],
        "bp_split_joint_f1_denominator": bp["joint_f1_denominator"],
        "reference_expected_joint_correct": 3052,
        "reference_expected_double_boundary_correct": 3106,
        "reference_expected_denominator": 3173 + 3139,
        "joint_correct_matches_reference": bp["joint_correct"] == 3052,
        "double_boundary_matches_reference": bp["boundary_correct"] == 3106,
        "denominator_matches_reference": bp["joint_f1_denominator"] == 6312,
    }
    out["label_drift_diagnostics"] = {
        "definition": (
            "within_session_class_switch_rate counts predicted class changes between adjacent "
            "predicted segments (sorted by start) in a same-exercise session; class_distribution_"
            "total_variation compares predicted counts with training plan-label counts. "
            "These are diagnostics only, not a frozen drift threshold."
        ),
        "per_detector": {
            detector: {
                mode: _label_drift(frame[frame["detector"] == detector], f"{mode}_pred", train_counts)
                for mode in ("B", "BP", "SP")
            }
            for detector in DETECTORS
        },
    }
    return out


def _save_auto_manifest(entries: list[dict[str, Any]], train_counts: dict[str, int]) -> None:
    manifest = {
        "schema_version": "a10.artifact_manifest.v1",
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "model_family": "auto_segment_imu_classifier",
        "model_version": "1.0.0",
        "purpose": "historical auto-segment ablation and fourth-batch A11 interface candidate",
        "applicable_path": {
            "loso": "historical_loso_reproduction_only",
            "full": "research_candidate_full_fit_in_sample_only_not_for_deployment",
        },
        "feature_specs": {
            mode: {
                **get_feature_spec(mode).card_dict(),
            }
            for mode in ("B", "S", "P", "BP", "SP")
        },
        "class_order": list(CLASSES),
        "random_forest": {**RF_PARAMETERS, "n_jobs_runtime_recorded": 4},
        "training": {
            "source": "plan boundaries from 五动作_分析结果/逐次动作指标.csv (verified equal to main-mode ref columns)",
            "n_plan_examples": 3173,
            "subjects": 20,
            "folds": 20,
            "fold_rule": "leave one subject out; train on other 19 subjects' plan segments; evaluate on held-out subject's A09 predicted segments",
            "classes": list(CLASSES),
            "class_counts": {cls: int(train_counts[cls]) for cls in CLASSES},
            "seed": 20261130,
            "no_test_label_used_for_fit": True,
        },
        "data_versions": {
            "events_csv": str(EVENTS_CSV.relative_to(ROOT.parent)),
            "events_csv_sha256": sha256_file(EVENTS_CSV),
            "sessions_csv_sha256": sha256_file(RAW / "sessions.csv"),
            "plan_metrics_csv_sha256": sha256_file(SOURCE / "五动作_分析结果" / "逐次动作指标.csv"),
            "original_predictions_csv_sha256": sha256_file(ORIGINAL_AUTO_CSV),
            "a09_actual_segments_sha256": sha256_file(SEGMENTS_JSON),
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
        "model_count": len(entries),
        "loso_model_count": sum(1 for item in entries if item["role"] == "loso"),
        "full_model_count": sum(1 for item in entries if item["role"] == "full"),
        "entries": entries,
        "note": (
            "B/BP/SP IMU models have no MDF dependency; mdf_profile is null in the A10 feature spec. "
            "They intentionally do not emit A01 model_manifest records (A01 enum has no not-applicable value). "
            "The full-fit models are interface/demo candidates and are not a frozen deployment validation."
        ),
    }
    AUTO_MANIFEST_JSON.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> dict[str, Any]:
    started = time.time()
    sessions, reps, events = load_inputs()
    segments = build_a09_segments(events, sessions)
    train_arrays, test_rows, test_arrays = make_training_and_test_sets(sessions, events, reps, segments)
    train_plan_rows = _training_rows_from_events(sessions, events, reps)
    train_subject_sequence = [row[0] for row in train_plan_rows]
    labels = [row[1] for row in train_plan_rows]
    assert len(train_subject_sequence) == len(labels) == 3173
    # Assert exact reconstruction parity for PLAN features against an explicit
    # independent direct extraction of B/S/P on one fold would be redundant; the
    # full metrics vs original predictions are the stronger end-to-end parity.
    assert np.array_equal(train_arrays["BP"][:, :19], train_arrays["B"])
    assert np.array_equal(train_arrays["SP"][:, :13], train_arrays["S"])
    assert np.array_equal(train_arrays["BP"][:, 19:], train_arrays["P"])
    assert np.array_equal(train_arrays["SP"][:, 13:], train_arrays["P"])

    plan_table = FeatureTable(
        spec=get_feature_spec("BP"),
        values=train_arrays["BP"],
        subjects=tuple(train_subject_sequence),
        labels=tuple(labels),
    )
    # B and SP differ only in spec; share row metadata through fresh tables.
    tables = {
        "B": FeatureTable(spec=get_feature_spec("B"), values=train_arrays["B"], subjects=tuple(train_subject_sequence), labels=tuple(labels)),
        "BP": plan_table,
        "SP": FeatureTable(spec=get_feature_spec("SP"), values=train_arrays["SP"], subjects=tuple(train_subject_sequence), labels=tuple(labels)),
    }

    base = pd.DataFrame(test_rows)
    preds: dict[str, list[str | None]] = {mode: [None] * len(base) for mode in ("B", "BP", "SP")}
    prob_arrays: dict[str, np.ndarray] = {mode: np.zeros((len(base), len(CLASSES)), dtype=np.float64) for mode in ("B", "BP", "SP")}
    entries: list[dict[str, Any]] = []
    subjects_sorted = sorted(set(base["subject"]))

    for mode in ("B", "BP", "SP"):
        table = tables[mode]
        for person in subjects_sorted:
            fold = {
                "fold_id": f"LOSO-{person}",
                "held_out_subject": person,
                "test_subjects": [person],
            }
            model = replace(
                train_classifier(fold, table, profile=mode, n_jobs=4),
                applicable_path="historical_loso_reproduction_only",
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
                }
            )
            indices = np.flatnonzero(base["subject"].to_numpy() == person)
            for index in indices:
                fv = FeatureVector(spec=get_feature_spec(mode), values=tuple(test_arrays[mode][index]))
                probabilities = model.predict_proba(fv)
                preds[mode][int(index)] = max(model.classes, key=lambda label: probabilities[label])
                prob_arrays[mode][index] = [probabilities[cls] for cls in CLASSES]
            print(f"{mode} {person}: fitted, predicted {len(indices)} segments", flush=True)

        # Full-data research/interface candidate, explicitly not a frozen deployment model.
        full_fold = {"fold_id": "full", "train_subjects": subjects_sorted, "test_subjects": []}
        full_model = replace(
            train_classifier(full_fold, table, profile=mode, n_jobs=4),
            applicable_path="research_candidate_full_fit_in_sample_only_not_for_deployment",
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
            }
        )

    assert all(len(values) == len(base) for values in preds.values())
    frame = base.copy()
    for mode in ("B", "BP", "SP"):
        frame[f"{mode}_pred"] = preds[mode]
        for column_index, cls in enumerate(CLASSES):
            frame[f"{mode}_prob_{cls}"] = prob_arrays[mode][:, column_index]
        frame[f"{mode}_confidence"] = prob_arrays[mode].max(axis=1)
    merged = _matches_original(frame, prob_arrays)
    for column in frame.columns:
        if column not in ("subject", "exercise", "detector", "start_ms", "end_ms"):
            merged[column] = frame[column].to_numpy()
    merged["n_ref"] = 3173
    merged["rejected"] = False

    # Check exact original prediction-sequence reproduction per mode.
    comparison: dict[str, Any] = {}
    for mode in ("B", "BP", "SP"):
        original = pd.read_csv(ORIGINAL_AUTO_CSV).rename(columns={"start": "start_ms", "stop": "end_ms"})
        original = original.sort_values(["subject", "exercise", "detector", "start_ms", "end_ms"]).reset_index(drop=True)
        mine = frame.sort_values(["subject", "exercise", "detector", "start_ms", "end_ms"]).reset_index(drop=True)
        assert len(original) == len(mine)
        for key in ("subject", "exercise", "detector", "start_ms", "end_ms"):
            assert original[key].equals(mine[key])
        matches = int((original[mode].astype(str) == mine[f"{mode}_pred"].astype(str)).sum())
        mismatches = int(len(original) - matches)
        comparison[mode] = {"rows": int(len(original)), "matching_original_predictions": matches, "mismatches": mismatches}
        assert mismatches == 0, (mode, mismatches)

    train_counts = {cls: int(sum(1 for label in labels if label == cls)) for cls in CLASSES}
    metrics = _metrics(merged, train_counts)
    metrics.update(
        {
            "schema_version": "a10.historical_auto_metrics.v1",
            "module_version": MODULE_VERSION,
            "evidence_level": "raw_waveform_retraining_loso_with_saved_prediction_boundaries",
            "is_retraining": True,
            "is_online_causal": False,
            "is_end_side": False,
            "is_independent_measurement": False,
            "command": "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/reproduce_auto.py",
            "source_sha256": {
                "events_csv": sha256_file(EVENTS_CSV),
                "original_predictions_csv": sha256_file(ORIGINAL_AUTO_CSV),
                "round_comparison_csv": sha256_file(ROUND_COMPARISON_CSV),
                "sessions_csv": sha256_file(RAW / "sessions.csv"),
                "a09_segments_json": sha256_file(SEGMENTS_JSON),
            },
            "feature_orders": {
                "B": list(B_NAMES),
                "BP": list(BP_NAMES),
                "SP": list(SP_NAMES),
                "LR": list(LR_NAMES),
                "R": list(R_NAMES),
            },
            "class_sequence_reproduction": comparison,
            "probability_columns": ["mode_prob_<class>" for mode in ("B", "BP", "SP")],
            "probability_row_sums_max_abs_error": float(
                max(
                    np.abs(prob_arrays[mode].sum(axis=1) - 1.0).max()
                    for mode in ("B", "BP", "SP")
                )
            ),
            "class_order": list(CLASSES),
            "model_manifest": str(AUTO_MANIFEST_JSON.relative_to(ROOT)),
            "runtime_seconds": None,
        }
    )
    assert metrics["probability_row_sums_max_abs_error"] <= 1e-9
    # Keep prediction CSV without redundant keys used only for joining.
    csv_columns = [
        "subject", "exercise", "detector", "start_ms", "end_ms", "boundary_ok",
        "B_pred", "B_confidence", "BP_pred", "BP_confidence", "SP_pred", "SP_confidence",
        "rejected",
    ] + [f"{mode}_prob_{cls}" for mode in ("B", "BP", "SP") for cls in CLASSES]
    merged[csv_columns].to_csv(PREDICTIONS_CSV, index=False, encoding="utf-8")
    METRICS_JSON.write_text(json.dumps(_jsonable(metrics), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _save_auto_manifest(entries, train_counts)

    # Explicit ordered class sequences (same segment identity as CSV).
    sequences = []
    for (subject, exercise, detector), group in merged.sort_values(
        ["subject", "exercise", "detector", "start_ms", "end_ms"]
    ).groupby(["subject", "exercise", "detector"], sort=True):
        sequences.append(
            {
                "subject": str(subject),
                "exercise": str(exercise),
                "detector": str(detector),
                "start_ms": [int(v) for v in group["start_ms"]],
                "end_ms": [int(v) for v in group["end_ms"]],
                "boundary_ok": [bool(v) for v in group["boundary_ok"]],
                "B": [str(v) for v in group["B_pred"]],
                "BP": [str(v) for v in group["BP_pred"]],
                "SP": [str(v) for v in group["SP_pred"]],
            }
        )
    CLASS_SEQUENCE_JSON.write_text(
        json.dumps(
            {
                "schema_version": "a10.historical_auto_class_sequences.v1",
                "source_csv": str(PREDICTIONS_CSV.relative_to(ROOT)),
                "source_csv_sha256": sha256_file(PREDICTIONS_CSV),
                "sequences": sequences,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    metrics["runtime_seconds"] = round(time.time() - started, 3)
    METRICS_JSON.write_text(json.dumps(_jsonable(metrics), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(metrics["target_checks"], ensure_ascii=False, indent=2))
    for detector in DETECTORS:
        for mode in ("B", "BP", "SP"):
            m = metrics["per_detector"][detector][mode]
            print(detector, mode, m["joint_correct"], m["boundary_correct"], m["joint_f1"])
    print("runtime_seconds", metrics["runtime_seconds"], "models", len(entries))
    return metrics


if __name__ == "__main__":
    main()
