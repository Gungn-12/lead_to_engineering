"""Fourth-batch A05 backtest on the real A09 automatic-segment artifact.

The only automatic-boundary input is the per-segment materialisation produced
by A10 via A09's own historical split functions from saved A08 predictions:
experiments/A10/a09_actual_prediction_segments.json (sha256 recorded below).
This is not a new online A09 run and is not the third-batch given-boundary AP.

Run from E:
  PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A05/batch4/reproduce_auto.py
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import csv
import hashlib
import json
import sys
import time

import numpy as np
from sklearn.metrics import average_precision_score

HERE = Path(__file__).resolve().parent
E = HERE.parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from datasets import build_manifest, loso_splits, reference_events  # noqa: E402
from evaluation import match_events  # noqa: E402
from smartmuscle.emg_quality import (  # noqa: E402
    BASELINE_PARAMS,
    FEATURE_NAMES_9,
    FEATURE_UNITS_9,
    FEATURE_VERSION,
    MODEL_VERSION,
    RawRecording,
    RepWindow,
    TrainingFold,
    extract_given_segment_features,
    fit_quality,
)
from smartmuscle.emg_quality.models import _sha256_json  # noqa: E402

SEGMENT_SOURCE = E / "experiments/A10/a09_actual_prediction_segments.json"
A09_AGGREGATE = E / "experiments/A09/historical_split_check.json"
A10_MANIFEST = E / "experiments/A10/file_manifest.sha256"
CONFIG_PATH = E / "configs/A05/auto_backtest.v1.json"
MODEL_ROOT = E / "models/A05/auto_segment" / MODEL_VERSION
DELIVERY_VERSION = "A05-B4-R1"
SCHEMA_RESULT = "a05.auto_segment_backtest_result.v1"
SCHEMA_METRICS = "a05.auto_segment_loso_metrics.v1"
THRESHOLD = 0.5


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def jdump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def save_auto_model(model, directory: Path) -> tuple[Path, Path]:
    """Persist auto-segment artifacts under non-given-segment filenames.

    A18 batch-3 truthfully pins its given-segment inventory at 63 *.joblib
    files.  These independently fitted automatic models must not retroactively
    mutate that count, so they use model.bin/auto_model_card.json and their own
    manifest namespace; the loader accepts explicit trusted filenames.
    """

    import joblib

    directory.mkdir(parents=True, exist_ok=True)
    model_path = directory / "model.bin"
    card_path = directory / "auto_model_card.json"
    if model.ready:
        joblib.dump(model.estimator, model_path, compress=3)
    elif model_path.exists():
        model_path.unlink()
    card_path.write_text(json.dumps(model.metadata(), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return model_path, card_path


def _manifest_hash(rel: str) -> str | None:
    if not A10_MANIFEST.exists():
        return None
    for line in A10_MANIFEST.read_text(encoding="utf-8").splitlines():
        if len(line) >= 66 and line[64:66] == "  " and line[66:] == rel:
            return line[:64]
    return None


def _metric_set(records: list[dict[str, Any]], row_indices: np.ndarray, probabilities: np.ndarray) -> dict[str, Any]:
    y = np.asarray([int(records[int(i)]["artifact_flag"]) for i in row_indices], dtype=int)
    p = np.asarray(probabilities[row_indices], dtype=float)
    finite = np.isfinite(p)
    n = int(len(y))
    n_pos = int(np.sum(y == 1))
    n_neg = n - n_pos
    assessed = int(np.sum(finite))
    hit = finite & (p >= THRESHOLD)
    detected = int(np.sum(hit & (y == 1)))
    fp = int(np.sum(hit & (y == 0)))
    missed = n_pos - detected
    tn = int(np.sum(finite & (~hit) & (y == 0)))
    ap = None
    if assessed > 0 and int(np.sum(y[finite] == 1)) > 0 and int(np.sum(y[finite] == 0)) > 0:
        ap = float(average_precision_score(y[finite], p[finite]))
    return {
        "n": n, "n_positive": n_pos, "n_negative": n_neg,
        "assessed": assessed, "unjudgeable": n - assessed, "coverage": (assessed / n if n else None),
        "rejection_rate": ((n - assessed) / n if n else None),
        "detected": detected, "missed": missed, "false_positives": fp,
        "true_negatives": tn, "unjudgeable_positive": n_pos - int(np.sum(finite & (y == 1))),
        "unjudgeable_negative": n_neg - int(np.sum(finite & (y == 0))),
        "detection_rate": (detected / n_pos if n_pos else None),
        "false_positive_rate": (fp / n_neg if n_neg else None),
        "precision": (detected / (detected + fp) if (detected + fp) else None),
        "threshold": THRESHOLD,
        "average_precision": ap,
        "ap_defined": ap is not None,
    }


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    started = time.time()
    HERE.mkdir(parents=True, exist_ok=True)
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    params = config["parameters"]
    assert config["delivery_version"] == DELIVERY_VERSION
    assert config["parameters_sha256"] == _sha256_json(params)
    assert params["boundary_source"] == "a09_auto"
    assert params["match_start_tolerance_ms"] == 500.0 and params["match_end_tolerance_ms"] == 500.0
    assert params["match_require_class"] is False
    assert params["primary_analysis_set"] == "double_boundary_matched"
    assert params["model_training_set"] == "strict_double_boundary_matched_only"
    assert params["feature_sets"] == [2, 6, 9]
    # Keep the historical given-segment configuration intact; only the
    # protocol fields above are new.  The same frozen 9-column features and
    # classifier hyperparameters are reused.
    for key in ("threshold", "n_estimators", "min_samples_leaf", "class_weight", "random_state", "low_power_floor", "window_samples", "window_step_samples"):
        assert params[key] == BASELINE_PARAMS[key], key

    seg_sha = sha256_file(SEGMENT_SOURCE)
    agg_sha = sha256_file(A09_AGGREGATE)
    source_manifest_hash = _manifest_hash("experiments/A10/a09_actual_prediction_segments.json")
    segment_source = json.loads(SEGMENT_SOURCE.read_text(encoding="utf-8"))
    a09_aggregate = json.loads(A09_AGGREGATE.read_text(encoding="utf-8"))
    assert segment_source["schema_version"] == "a10.a09_actual_prediction_segments.v1"
    assert segment_source["counts"]["split_segments"] == 3139
    assert segment_source["replay_after_n_pred"] == 3139
    assert source_manifest_hash == seg_sha, "A10 file_manifest does not match the automatic segment artifact"
    assert segment_source["a09_delivered_aggregate"]["sha256"] == agg_sha
    assert segment_source["a09_delivered_aggregate"]["after_n_pred"] == 3139
    assert segment_source["a09_delivered_aggregate"]["after_double_boundary_tp"] == 3106
    assert a09_aggregate["after"]["n_pred"] == 3139
    assert a09_aggregate["after"]["double_boundary_tp"] == 3106

    manifest = build_manifest()
    splits = loso_splits(manifest)
    refs = reference_events(manifest)
    assert manifest.manifest_digest == "9c440148919b1c6be2828168ab994ecccc079820ea64e13e83017a0e2cf98e61"
    assert len(manifest.sessions) == 100 and len(splits.folds) == 20
    assert len(refs) == 3173 and sum(1 for r in refs if r["artifact_flag"]) == 57
    refs_by_id = {r["reference_id"]: r for r in refs}
    refs_by_session: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in refs:
        refs_by_session[r["session_id"]].append(r)
    entries_by_key = {(e.subject, e.exercise): e for e in manifest.sessions}
    entries_by_session = {e.session_id: e for e in manifest.sessions}
    fold_by_id = {f["fold_id"]: f for f in splits.folds}
    assert len(entries_by_key) == 100 and len(entries_by_session) == 100

    records: list[dict[str, Any]] = []
    records_by_session: dict[str, list[dict[str, Any]]] = defaultdict(list)
    records_by_id: dict[str, dict[str, Any]] = {}
    for session_obj in segment_source["sessions"]:
        key = (session_obj["subject"], session_obj["exercise"])
        entry = entries_by_key[key]
        fold_id = splits.subject_to_fold[entry.subject]
        fold_index = fold_by_id[fold_id]["fold_index"]
        for idx, seg in enumerate(session_obj["a09_split_segments"]):
            auto_id = f"a09auto:{entry.session_id}:{idx:04d}"
            assert auto_id not in records_by_id
            r: dict[str, Any] = {
                "auto_id": auto_id, "session_id": entry.session_id, "sessions_csv_line": entry.sessions_csv_line,
                "subject": entry.subject, "exercise": entry.exercise, "fold_id": fold_id, "fold_index": fold_index,
                "auto_index": idx, "start_ms": float(seg["start_ms"]), "end_ms": float(seg["end_ms"]),
                "duration_ms": float(seg["end_ms"]) - float(seg["start_ms"]),
                "parent_start_ms": float(seg["parent_start_ms"]), "parent_end_ms": float(seg["parent_end_ms"]),
                "n_cuts": len(seg.get("cuts", [])),
                "match_status": None, "reference_id": None, "artifact_flag": None,
                "reference_start_ms": None, "reference_end_ms": None, "start_error_ms": None, "end_error_ms": None,
                "feature_status": None, "feature_reason": None,
            }
            records.append(r)
            records_by_session[entry.session_id].append(r)
            records_by_id[auto_id] = r
    assert len(records) == 3139

    # One-to-one A03 matching per session.  The same tolerances are used by
    # A09's delivered aggregate: 3106 double-boundary TP, 33 tail, 34 FN.
    ref_status: dict[str, str] = {}
    all_match_rows = 0
    for session_id, session_records in records_by_session.items():
        session_refs = refs_by_session[session_id]
        preds = [{"id": r["auto_id"], "start_ms": r["start_ms"], "end_ms": r["end_ms"]} for r in session_records]
        mr = match_events(
            session_refs, preds,
            start_tolerance_ms=float(params["match_start_tolerance_ms"]),
            end_tolerance_ms=float(params["match_end_tolerance_ms"]),
            require_class=False,
        )
        for row in mr.rows:
            all_match_rows += 1
            status = str(row["status"])
            ref_id = row.get("reference_id")
            if ref_id is not None:
                ref_status[str(ref_id)] = status
            pid = row.get("prediction_id")
            if pid is not None:
                rec = records_by_id[str(pid)]
                rec["match_status"] = status
                rec["reference_id"] = ref_id
                rec["start_error_ms"] = row.get("start_error_ms")
                rec["end_error_ms"] = row.get("end_error_ms")
                if ref_id is not None:
                    ref = refs_by_id[str(ref_id)]
                    rec["artifact_flag"] = int(bool(ref["artifact_flag"]))
                    rec["reference_start_ms"] = float(ref["start_ms"])
                    rec["reference_end_ms"] = float(ref["end_ms"])
    assert all_match_rows == 3173
    assert all(r["match_status"] is not None for r in records)
    assert all(r["reference_id"] in refs_by_id for r in records if r["match_status"] in ("tp", "tail"))
    auto_status = Counter(str(r["match_status"]) for r in records)
    reference_status = Counter(ref_status.values())
    # Reproduce A09's delivered aggregate before using the segments.
    assert auto_status["tp"] == 3106 and auto_status["tail"] == 33
    assert auto_status.get("fp", 0) == 0 and auto_status.get("rejected", 0) == 0
    assert reference_status["tp"] == 3106 and reference_status["tail"] == 33 and reference_status["fn"] == 34
    assert reference_status.get("fp", 0) == 0
    assert reference_status["tp"] == a09_aggregate["after"]["double_boundary_tp"]
    assert auto_status["tp"] + auto_status["tail"] == a09_aggregate["after"]["start_tp"]
    assert reference_status["fn"] + reference_status["tail"] == a09_aggregate["after"]["double_boundary_fn"]
    assert auto_status["tail"] == a09_aggregate["after"]["double_boundary_fp"]
    assert len(ref_status) == 3173

    matched_mask = np.asarray([r["artifact_flag"] is not None for r in records], dtype=bool)
    strict_mask = np.asarray([r["match_status"] == "tp" and r["artifact_flag"] is not None for r in records], dtype=bool)
    assert int(matched_mask.sum()) == 3139 and int(strict_mask.sum()) == 3106
    y_all = np.asarray([-1 if r["artifact_flag"] is None else int(r["artifact_flag"]) for r in records], dtype=int)
    assert int(np.sum(y_all[strict_mask] == 1)) == 56
    assert int(np.sum(y_all[strict_mask] == 0)) == 3050
    uncovered_positive = [r["reference_id"] for r in refs if r["artifact_flag"] and ref_status[r["reference_id"]] == "fn"]
    uncovered_any = sum(1 for r in refs if ref_status[r["reference_id"]] in ("fn", "tail"))
    missing_any = sum(1 for r in refs if ref_status[r["reference_id"]] == "fn")

    matching = {
        "schema_version": "a05.auto_segment_matching.v1",
        "evidence_level": "saved_prediction_replay_through_A09_historical_split_functions",
        "source": {
            "segments_path": "experiments/A10/a09_actual_prediction_segments.json", "segments_sha256": seg_sha,
            "a09_aggregate_path": "experiments/A09/historical_split_check.json", "a09_aggregate_sha256": agg_sha,
            "source_schema_version": segment_source["schema_version"],
            "producer": "A10-B4-R1 materialised per-segment A09 split output; A09 functions: " + ",".join(segment_source["a09_functions"]),
        },
        "protocol": {
            "function": "evaluation.match_events", "start_tolerance_ms": 500.0, "end_tolerance_ms": 500.0,
            "require_class": False, "scope": "per session; A03 reference events ↔ A09 automatic segments",
            "primary_analysis_set": "double_boundary_matched (tp)",
            "sensitivity_set": "all_start_matched (tp+tail)",
        },
        "a09_delivered_aggregate_reproduced": {
            "start_tp": 3139, "start_fn": 34, "start_fp": 0, "double_boundary_tp": 3106,
            "double_boundary_fn": 67, "double_boundary_fp": 33,
        },
        "reference_rows": dict(sorted(reference_status.items())),
        "auto_rows": dict(sorted(auto_status.items())),
        "n_reference": 3173, "n_auto": 3139,
        "auto_with_reference_start_link": 3139, "auto_strict_double_boundary": 3106,
        "auto_boundary_unqualified_tail": 33, "auto_without_reference_link": 0,
        "reference_with_any_start_link": 3139, "reference_strict_double_boundary": 3106,
        "reference_without_any_auto_prediction": missing_any,
        "reference_without_strict_match": uncovered_any,
        "coverage": {
            "auto_start_link": 3139 / 3139, "auto_strict_double_boundary": 3106 / 3139,
            "reference_start_link": 3139 / 3173, "reference_strict_double_boundary": 3106 / 3173,
        },
        "label_counts": {
            "reference_positive_total": 57, "reference_negative_total": 3116,
            "matched_any_start_positive": 56, "matched_any_start_negative": 3083,
            "strict_double_boundary_positive": 56, "strict_double_boundary_negative": 3050,
            "reference_positive_without_any_auto": 1, "reference_positive_without_strict_match": 1,
            "uncovered_positive_reference_ids": uncovered_positive,
        },
    }
    jdump(HERE / "auto_matching_summary.json", matching)

    # Recompute the nine frozen features on the automatic boundaries using the
    # same raw-waveform extractor as batch 3.  No given boundary is passed.
    X = np.full((len(records), 9), np.nan, dtype=float)
    feature_vectors = [None] * len(records)
    feature_status_counts: Counter[tuple[str, str | None]] = Counter()
    feature_missing: Counter[str] = Counter()
    # Stable row index map (kept separate to avoid relying on list equality).
    index_by_id = {r["auto_id"]: i for i, r in enumerate(records)}
    for session_id, session_records in records_by_session.items():
        entry = entries_by_session[session_id]
        emg_table = np.loadtxt(entry.emg_path, delimiter=",", skiprows=1, dtype=float)
        imu_table = np.loadtxt(entry.imu_path, delimiter=",", skiprows=1, dtype=float)
        flex_table = np.loadtxt(entry.flex_path, delimiter=",", skiprows=1, dtype=float)
        raw = RawRecording(
            emg_uv=emg_table[:, 1], accel_m_s2=imu_table[:, 1:4], flex_adc=flex_table[:, 1],
            source_id=session_id, site="right_upper_arm", side="right", session_id=session_id,
        )
        for rec in session_records:
            rep = RepWindow(float(rec["start_ms"]), float(rec["end_ms"]), rep_id=rec["auto_id"], boundary_source="a09_auto")
            fv = extract_given_segment_features(raw, rep)
            i = index_by_id[rec["auto_id"]]
            feature_vectors[i] = fv
            rec["feature_status"] = fv.status
            rec["feature_reason"] = fv.reason
            feature_status_counts[(fv.status, fv.reason)] += 1
            for name in fv.missing:
                feature_missing[name] += 1
            for j, value in enumerate(fv.values):
                if value is not None:
                    X[i, j] = float(value)
    feature_available = np.asarray([fv is not None and fv.status == "available" for fv in feature_vectors], dtype=bool)
    assert int(feature_available.sum()) == 3139
    assert all(np.isfinite(X[:, :fs]).all() for fs in (2, 6, 9))

    # Matching/feature audit CSV (contains saved reference flags for audit; never
    # passed to inference).  CSV is written for review, JSON carries the numbers.
    audit_rows = []
    for r, fv in zip(records, feature_vectors):
        audit_rows.append({
            **{k: r.get(k) for k in ("auto_id", "session_id", "sessions_csv_line", "subject", "exercise", "fold_id", "fold_index", "auto_index", "start_ms", "end_ms", "duration_ms", "parent_start_ms", "parent_end_ms", "n_cuts", "match_status", "reference_id", "artifact_flag", "reference_start_ms", "reference_end_ms", "start_error_ms", "end_error_ms", "feature_status", "feature_reason")},
            **{FEATURE_NAMES_9[j]: (None if fv.values[j] is None else float(fv.values[j])) for j in range(9)},
            "peak_window_index": fv.peak_window_index, "n_samples": fv.n_samples, "n_windows": fv.n_windows,
            "accel_rows": fv.accel_rows, "flex_rows": fv.flex_rows,
        })
    _write_csv(HERE / "auto_features_audit.csv", audit_rows, list(audit_rows[0].keys()))

    # 20-fold LOSO models trained only on strict double-boundary matched A09
    # automatic segments from training subjects.  Held-out subject never enters
    # training.  Predictions cover (a) the primary strict subset and (b) all
    # start-matched auto segments as a separately labelled sensitivity set.
    probs_by_fs: dict[int, np.ndarray] = {}
    model_entries: list[dict[str, Any]] = []
    per_fold_by_fs: dict[str, list[dict[str, Any]]] = {}
    for fs in (int(x) for x in params["feature_sets"]):
        probabilities = np.full(len(records), np.nan, dtype=float)
        per_fold: list[dict[str, Any]] = []
        for fold in splits.folds:
            held_id = str(fold["fold_id"])
            held_subject = str(fold["held_out_subject"])
            same_fold = np.asarray([r["fold_id"] == held_id for r in records], dtype=bool)
            train_idx = np.flatnonzero(strict_mask & ~same_fold)
            test_idx = np.flatnonzero(strict_mask & same_fold)
            held_all_idx = np.flatnonzero(matched_mask & same_fold)
            train_ids = tuple(records[int(i)]["auto_id"] for i in train_idx)
            test_ids = tuple(records[int(i)]["auto_id"] for i in test_idx)
            training_id = f"A05-B4-AUTO-{held_id}-D{fs:02d}"
            tf = TrainingFold(
                fold_id=held_id, features=X[train_idx].tolist(), labels=y_all[train_idx].tolist(),
                train_row_ids=train_ids, boundary_source="a09_auto", held_out_row_ids=test_ids,
                training_id=training_id, data_version=f"A05-B4-A09SEG:{seg_sha[:16]}",
            )
            model = fit_quality(tf, fs)
            out_dir = MODEL_ROOT / "loso" / f"fold-{fold['fold_index']:02d}" / f"dim-{fs:02d}"
            model_path, card_path = save_auto_model(model, out_dir)
            if model.ready:
                for i in held_all_idx:
                    p = model.predict_probability(feature_vectors[int(i)])
                    if p is not None:
                        probabilities[int(i)] = float(p)
            # Per-fold metrics use both the strict test subset and the scored
            # numbers; unjudgeable rows remain in n/positive denominators.
            fm = _metric_set(records, test_idx, probabilities)
            fold_entry = {
                "fold_id": held_id, "fold_index": int(fold["fold_index"]), "held_out_subject": held_subject,
                "feature_set": fs, "training_id": training_id, "status": model.status, "reason": model.reason,
                "train_n": int(len(train_idx)), "train_positive": int(y_all[train_idx].sum()),
                "train_negative": int(len(train_idx) - y_all[train_idx].sum()),
                **{k: fm[k] for k in ("n", "n_positive", "n_negative", "assessed", "unjudgeable", "coverage", "detected", "missed", "false_positives", "true_negatives", "detection_rate", "false_positive_rate", "average_precision", "ap_defined")},
            }
            per_fold.append(fold_entry)
            model_entries.append({
                "kind": "loso_fold_auto_segment", "feature_set": fs, "fold_id": held_id,
                "fold_index": int(fold["fold_index"]), "training_id": training_id, "model_id": model.model_id,
                "status": model.status, "train_positive": int(y_all[train_idx].sum()),
                "train_negative": int(len(train_idx) - y_all[train_idx].sum()), "train_n": int(len(train_idx)),
                "model_path": str(model_path.relative_to(E)), "card_path": str(card_path.relative_to(E)),
                "model_sha256": (sha256_file(model_path) if model_path.exists() else None),
                "card_sha256": sha256_file(card_path),
                "model_bytes": (model_path.stat().st_size if model_path.exists() else 0),
            })
        probs_by_fs[fs] = probabilities
        per_fold_by_fs[str(fs)] = per_fold

    metrics: dict[str, Any] = {
        "schema_version": SCHEMA_METRICS, "delivery_version": DELIVERY_VERSION,
        "module_version": "A05-B3-R1", "contract_version": "1.0.0",
        "evidence_level": "raw_waveform_retraining_loso_with_saved_A09_automatic_boundaries",
        "source": matching["source"], "matching_protocol": matching["protocol"],
        "threshold": THRESHOLD,
        "feature_sets": {},
        "given_segment_ap_reused": False,
        "notes": "Primary denominator is strict double-boundary matched A09 segments. The all-start-matched sensitivity includes 33 boundary-tail segments and is labelled separately; it is not the primary metric.",
    }
    for fs in (2, 6, 9):
        probabilities = probs_by_fs[fs]
        primary_idx = np.flatnonzero(strict_mask)
        sensitivity_idx = np.flatnonzero(matched_mask)
        fs_metrics: dict[str, Any] = {
            "primary_double_boundary_matched": _metric_set(records, primary_idx, probabilities),
            "sensitivity_all_start_matched": _metric_set(records, sensitivity_idx, probabilities),
            "per_fold_primary": per_fold_by_fs[str(fs)],
            "unjudgeable_primary": int(np.sum(~np.isfinite(probabilities[primary_idx]))),
            "unjudgeable_sensitivity": int(np.sum(~np.isfinite(probabilities[sensitivity_idx]))),
        }
        for field, target in (("subject", "breakdown_by_subject_primary"), ("exercise", "breakdown_by_exercise_primary")):
            groups: dict[str, list[int]] = defaultdict(list)
            for i in primary_idx:
                groups[str(records[int(i)][field])].append(int(i))
            fs_metrics[target] = {
                key: _metric_set(records, np.asarray(groups[key], dtype=int), probabilities)
                for key in sorted(groups)
            }
        fold_aps = [f["average_precision"] for f in per_fold_by_fs[str(fs)] if f["ap_defined"]]
        fs_metrics["fold_ap_summary_primary"] = {
            "defined_folds": len(fold_aps), "min": min(fold_aps), "max": max(fold_aps),
            "mean": float(np.mean(fold_aps)),
        }
        metrics["feature_sets"][str(fs)] = fs_metrics
    jdump(HERE / "auto_loso_metrics.json", metrics)

    fold_audit = []
    for fold in splits.folds:
        held_id = str(fold["fold_id"])
        same_fold = np.asarray([r["fold_id"] == held_id for r in records], dtype=bool)
        fold_audit.append({
            "fold_id": held_id, "fold_index": int(fold["fold_index"]),
            "held_out_subject": str(fold["held_out_subject"]),
            "train_subjects": list(fold["train_subjects"]), "test_subjects": list(fold["test_subjects"]),
            "subject_intersection": sorted(set(fold["train_subjects"]) & set(fold["test_subjects"])),
            "train_strict_examples": int(np.sum(strict_mask & ~same_fold)),
            "test_strict_examples": int(np.sum(strict_mask & same_fold)),
            "test_any_start_examples": int(np.sum(matched_mask & same_fold)),
            "test_strict_positive": int(np.sum((y_all == 1) & strict_mask & same_fold)),
            "test_strict_negative": int(np.sum((y_all == 0) & strict_mask & same_fold)),
        })
    assert all(not f["subject_intersection"] for f in fold_audit)
    assert sum(f["test_strict_examples"] for f in fold_audit) == 3106
    assert sum(f["test_any_start_examples"] for f in fold_audit) == 3139
    assert sum(f["test_strict_positive"] for f in fold_audit) == 56
    jdump(HERE / "auto_fold_audit.json", {"schema_version": "a05.auto_fold_audit.v1", "fold_count": 20, "folds": fold_audit})

    # Predictions for every A09 automatic segment, one row per feature set.
    prediction_rows: list[dict[str, Any]] = []
    for fs in (2, 6, 9):
        probabilities = probs_by_fs[fs]
        for i, r in enumerate(records):
            p = probabilities[i]
            prediction_rows.append({
                "feature_set": fs, "fold_id": r["fold_id"], "auto_id": r["auto_id"], "subject": r["subject"],
                "exercise": r["exercise"], "start_ms": r["start_ms"], "end_ms": r["end_ms"],
                "match_status": r["match_status"], "reference_id": r["reference_id"],
                "artifact_flag": r["artifact_flag"], "probability": (None if not np.isfinite(p) else float(p)),
                "predicted": (None if not np.isfinite(p) else int(p >= THRESHOLD)),
                "in_primary_strict": int(bool(strict_mask[i])),
            })
    _write_csv(HERE / "auto_loso_predictions.csv", prediction_rows, list(prediction_rows[0].keys()))

    # Full-data research candidates: separate from LOSO, not deployment, but
    # usable by assess_auto_rep for the same A09 automatic-boundary family.
    full_entries: list[dict[str, Any]] = []
    for fs in (2, 6, 9):
        training_id = f"A05-B4-AUTO-FULL-D{fs:02d}"
        tf = TrainingFold(
            fold_id="research-full-auto", features=X[strict_mask].tolist(), labels=y_all[strict_mask].tolist(),
            train_row_ids=tuple(records[int(i)]["auto_id"] for i in np.flatnonzero(strict_mask)),
            boundary_source="a09_auto", held_out_row_ids=(), training_id=training_id,
            data_version=f"A05-B4-A09SEG:{seg_sha[:16]}",
        )
        model = fit_quality(tf, fs)
        out_dir = MODEL_ROOT / "research_full" / f"dim-{fs:02d}"
        model_path, card_path = save_auto_model(model, out_dir)
        full_entries.append({
            "kind": "research_full_fit_not_deploy", "feature_set": fs, "fold_id": None,
            "training_id": training_id, "model_id": model.model_id, "status": model.status,
            "uses_all_rows": True, "model_path": str(model_path.relative_to(E)),
            "card_path": str(card_path.relative_to(E)),
            "model_sha256": (sha256_file(model_path) if model_path.exists() else None),
            "card_sha256": sha256_file(card_path),
            "model_bytes": (model_path.stat().st_size if model_path.exists() else 0),
        })

    unjudgeable = {
        "schema_version": "a05.auto_segment_unjudgeable.v1",
        "total_a09_auto_segments": 3139,
        "matching": {
            "auto_boundary_unqualified_not_in_primary": int(auto_status["tail"]),
            "auto_without_reference_label": int(auto_status.get("fp", 0) + auto_status.get("rejected", 0)),
            "reference_without_any_auto_prediction": missing_any,
            "reference_without_strict_boundary_match": uncovered_any,
            "reference_positive_without_any_auto_prediction": len(uncovered_positive),
        },
        "a05_features": {
            "auto_segments_feature_status": {f"{k[0]}:{k[1]}": int(v) for k, v in sorted(feature_status_counts.items(), key=lambda kv: str(kv[0]))},
            "auto_segments_feature_available": int(feature_available.sum()),
            "auto_segments_feature_unavailable": int(len(records) - feature_available.sum()),
            "missing_feature_counts": dict(feature_missing),
        },
        "a05_predictions_by_feature_set": {
            str(fs): {
                "primary_unjudgeable": int(metrics["feature_sets"][str(fs)]["unjudgeable_primary"]),
                "sensitivity_unjudgeable": int(metrics["feature_sets"][str(fs)]["unjudgeable_sensitivity"]),
                "primary_rejection_rate": metrics["feature_sets"][str(fs)]["primary_double_boundary_matched"]["rejection_rate"],
            } for fs in (2, 6, 9)
        },
        "notes": "33 auto segments fail the predeclared double-boundary match and are excluded from the primary denominator; they are not A05 feature refusals. 34 reference repetitions have no A09 automatic segment (1 positive, 33 negative), so they cannot be scored as automatic outputs. All 3139 auto segments have finite 9-column features.",
    }
    jdump(HERE / "auto_unjudgeable_summary.json", unjudgeable)

    manifest_obj = {
        "schema_version": "a05.model_manifest.v1", "delivery_version": DELIVERY_VERSION,
        "module_version": "A05-B3-R1", "contract_version": "1.0.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(), "model_version": MODEL_VERSION,
        "mode": "auto_segment_a09_actual", "boundary_source": "a09_auto",
        "evidence_level": "raw_waveform_retraining_loso_with_saved_A09_automatic_boundaries",
        "applicable_path": {
            "name": "a09_auto_segment_historical_backtest_only",
            "allowed": "offline A05 quality recheck on A09 saved-prediction automatic segments with separately fitted auto models",
            "streaming_eligible": False, "production_deployed": False,
            "note": "Trained on A09 historical saved-prediction automatic boundaries, not on a live A09 stream and not end-side. Not a given-segment T1/T2 model. The 33 boundary-tail A09 segments were excluded from training and primary scoring.",
        },
        "source": matching["source"], "matching": matching,
        "data": {
            "a03_manifest_digest": manifest.manifest_digest, "a09_segments_sha256": seg_sha,
            "data_version": f"A05-B4-A09SEG:{seg_sha[:16]}", "n_auto_segments": 3139,
            "n_strict_primary": 3106, "n_strict_positive": 56, "n_strict_negative": 3050,
            "n_any_start_matched": 3139, "n_any_start_positive": 56, "n_boundary_tail_excluded": 33,
            "n_reference": 3173, "n_reference_missing_any_auto": 34,
            "no_given_boundary_or_given_ap_used": True,
        },
        "feature_spec": {
            "feature_id": "a05_auto_segment_artifact", "feature_version": FEATURE_VERSION,
            "feature_scope": "rep", "sampling_rate_hz": 500.0, "window_samples": 100, "window_step_samples": 10,
            "column_order": list(FEATURE_NAMES_9), "units": list(FEATURE_UNITS_9), "prefix_sizes": [2, 6, 9],
            "boundary_source": "a09_auto",
        },
        "classifier": {
            "class": "sklearn.ensemble.RandomForestClassifier", "n_estimators": 80, "min_samples_leaf": 2,
            "class_weight": "balanced_subsample", "random_state": 20261219, "n_jobs": 1,
            "threshold": THRESHOLD, "threshold_source": "frozen task threshold; not tuned on auto test folds",
        },
        "training_protocol": {
            "fold_rule": "A03 loso_splits, leave one subject out, 20 folds; hold out all auto segments of the 5 test sessions",
            "training_rows": "strict double-boundary matched A09 segments only (3106 total; 19 subjects per fold)",
            "primary_test_rows": "strict double-boundary matched auto segments of held-out subject (3106 total)",
            "sensitivity_rows": "all start-matched A09 auto segments of held-out subject (3139 total; reported separately)",
            "held_out_subject_leak": False,
        },
        "artifacts": model_entries, "research_full_artifacts": full_entries,
        "dependencies": json.loads((E / model_entries[0]["card_path"]).read_text(encoding="utf-8"))["dependencies"],
        "validation_evidence": {
            "matching_summary": "experiments/A05/batch4/auto_matching_summary.json",
            "metrics": "experiments/A05/batch4/auto_loso_metrics.json",
            "predictions": "experiments/A05/batch4/auto_loso_predictions.csv",
            "features_audit": "experiments/A05/batch4/auto_features_audit.csv",
            "unjudgeable": "experiments/A05/batch4/auto_unjudgeable_summary.json",
            "fold_audit": "experiments/A05/batch4/auto_fold_audit.json",
        },
    }
    jdump(MODEL_ROOT / "manifest.json", manifest_obj)

    result = {
        "schema_version": SCHEMA_RESULT, "delivery_version": DELIVERY_VERSION,
        "module_version": "A05-B3-R1", "contract_version": "1.0.0",
        "evidence_level": "raw_waveform_retraining_loso_with_saved_A09_automatic_boundaries",
        "given_segment_ap_reused": False,
        "source": matching["source"], "matching": matching,
        "unjudgeable": unjudgeable,
        "result_primary_double_boundary": {
            str(fs): metrics["feature_sets"][str(fs)]["primary_double_boundary_matched"] for fs in (2, 6, 9)
        },
        "result_sensitivity_all_start_matched": {
            str(fs): metrics["feature_sets"][str(fs)]["sensitivity_all_start_matched"] for fs in (2, 6, 9)
        },
        "model_manifest": "models/A05/auto_segment/1.0.0/manifest.json",
        "evidence_dir": "experiments/A05/batch4/",
        "command": "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A05/batch4/reproduce_auto.py",
        "elapsed_seconds": round(time.time() - started, 3),
    }
    jdump(HERE / "auto_backtest_result.json", result)
    print(json.dumps({
        "matching": {"n_auto": 3139, "strict": 3106, "tail_unqualified": 33, "reference_fn": 34,
                     "strict_positive": 56, "strict_negative": 3050},
        "primary": result["result_primary_double_boundary"],
        "sensitivity": result["result_sensitivity_all_start_matched"],
        "unjudgeable": unjudgeable["a05_predictions_by_feature_set"],
        "elapsed_seconds": result["elapsed_seconds"],
    }, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
