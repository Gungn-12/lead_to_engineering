from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path

from smartmuscle.emg_quality import FEATURE_NAMES_9, load_quality_model

E = Path(__file__).resolve().parents[3]
B = E / "experiments/A05/batch3"


def _load(name):
    return json.loads((B / name).read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_true_raw_waveform_retraining_reproduces_57_flags_and_all_three_prefix_results():
    result = _load("baseline_result.json")
    parity = result["feature_parity"]
    assert parity["n_rows"] == 3173 and parity["n_rows_close_rtol1e6"] == 3173
    assert parity["n_flag_equal"] == 3173 and parity["all_rows_close_rtol1e6"] is True
    assert parity["input_grid_all_ok"] is True and parity["missing_feature_rows"] == []
    assert parity["n_input_sessions"] == 100
    assert result["source_summary"]["n_artifact_flags"] == 57
    assert result["source_summary"]["excluded_rows"] == 0
    assert result["source_summary"]["n_repetitions"] == 3173

    r2 = result["result"]["2"]
    r6 = result["result"]["6"]
    r9 = result["result"]["9"]
    assert abs(r2["average_precision"] - 0.47849542492273084) < 1e-12
    assert abs(r6["average_precision"] - 0.923364) < 2e-6
    assert abs(r9["average_precision"] - 0.9387398) < 2e-6
    assert (r6["detected"], r6["false_positives"], r6["missed"]) == (52, 4, 5)
    assert (r9["detected"], r9["false_positives"], r9["missed"]) == (52, 3, 5)
    assert (r2["detected"], r2["false_positives"], r2["missed"]) == (24, 12, 33)
    for item in (r2, r6, r9):
        assert item["n"] == 3173 and item["n_positive"] == 57 and item["n_negative"] == 3116
        assert item["threshold"] == 0.5 and item["coverage"] == 1.0 and item["rejection_rate"] == 0.0
        assert item["detected"] + item["missed"] == 57
        assert item["false_positives"] + item["true_negatives"] == 3116
    # Historical numbers are kept separate and the exact parity result is not
    # mistaken for the saved pre-existing file.
    assert result["history_is_separate_from_this_run"] is True


def test_all_20_loso_folds_partition_examples_and_record_positive_fp_miss_counts():
    m = _load("loso_metrics.json")
    fold_audit = _load("loso_fold_audit.json")
    assert m["n_fold"] == 20 and m["n"] == 3173 and m["n_positive"] == 57
    assert fold_audit["fold_count"] == 20
    assert all(not f["subject_intersection"] for f in fold_audit["folds"])
    assert sum(f["test_examples"] for f in fold_audit["folds"]) == 3173
    assert sum(f["test_positive_examples"] for f in fold_audit["folds"]) == 57
    for fs in ("2", "6", "9"):
        folds = m["feature_sets"][fs]["per_fold"]
        assert len(folds) == 20
        assert len({f["fold_id"] for f in folds}) == 20
        assert sum(f["test_n"] for f in folds) == 3173
        assert sum(f["test_positive"] for f in folds) == 57
        for f in folds:
            assert f["train_n"] + f["test_n"] == 3173
            assert f["train_positive"] + f["train_negative"] == f["train_n"]
            assert f["test_positive"] + f["test_negative"] == f["test_n"]
            assert f["tp"] + f["fn"] == f["test_positive"]
            assert f["fp"] + f["tn"] == f["test_negative"]
            assert f["status"] == "ready"
            assert f["train_positive"] > 0 and f["train_negative"] > 0
            for key in ("test_positive", "test_negative", "fn", "fp"):
                assert isinstance(f[key], int)
        overall = m["feature_sets"][fs]["overall"]
        for field, n_groups in (("breakdown_by_subject", 20), ("breakdown_by_exercise", 5)):
            breakdown = m["feature_sets"][fs][field]
            assert len(breakdown) == n_groups
            assert sum(g["n"] for g in breakdown.values()) == 3173
            assert sum(g["positive"] for g in breakdown.values()) == 57
            assert sum(g["detected"] for g in breakdown.values()) == overall["detected"]
            assert sum(g["false_positives"] for g in breakdown.values()) == overall["false_positives"]
            assert sum(g["missed"] for g in breakdown.values()) == overall["missed"]
        fs_ap = m["feature_sets"][fs]["fold_ap_summary"]
        assert fs_ap["defined_folds"] == 20 and fs_ap["min"] <= fs_ap["mean"] <= fs_ap["max"]


def test_predictions_cover_every_row_once_per_feature_set_and_manifest_hashes_match():
    with (B / "loso_predictions.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 * 3173
    for fs in ("2", "6", "9"):
        subset = [r for r in rows if r["feature_set"] == fs]
        assert len(subset) == 3173 and len({r["row_id"] for r in subset}) == 3173
        assert sum(int(r["y_true"]) for r in subset) == 57
        assert all(r["probability"] != "" and math.isfinite(float(r["probability"])) for r in subset)
        assert all((float(r["probability"]) >= 0.5) == (r["predicted"] == "1") for r in subset)

    manifest = json.loads((E / "models/A05/given_segment/1.0.0/manifest.json").read_text(encoding="utf-8"))
    assert manifest["model_version"] == "1.0.0" and manifest["mode"] == "given_segment"
    assert manifest["applicable_path"]["streaming_eligible"] is False
    assert manifest["applicable_path"]["auto_segment_eligible_without_refit"] is False
    assert manifest["data"]["n_examples"] == 3173 and manifest["data"]["n_positive"] == 57
    assert manifest["data"]["excluded_rows"] == 0 and manifest["data"]["subject_leak_violations"] == 0
    assert manifest["data"]["split_fold_count"] == 20
    assert manifest["data"]["data_version"].startswith("A03:")
    assert manifest["feature_version"] == manifest["feature_spec"]["feature_version"]
    assert manifest["dependencies"]["scikit-learn"] == importlib.metadata.version("scikit-learn")
    assert manifest["dependencies"]["numpy"] == importlib.metadata.version("numpy")
    assert manifest["feature_spec"]["column_order"] == list(FEATURE_NAMES_9)
    assert manifest["classifier"]["random_state"] == 20261219
    assert manifest["classifier"]["n_estimators"] == 80
    assert manifest["classifier"]["min_samples_leaf"] == 2
    assert manifest["classifier"]["class_weight"] == "balanced_subsample"
    assert len(manifest["artifacts"]) == 60
    for fs in (2, 6, 9):
        entries = [a for a in manifest["artifacts"] if a["feature_set"] == fs and a["kind"] == "loso_fold"]
        assert len(entries) == 20
        assert all(a["status"] == "ready" for a in entries)
        for a in entries:
            assert _sha(E / a["model_path"]) == a["model_sha256"]
            assert _sha(E / a["card_path"]) == a["card_sha256"]
    full = manifest["research_full_artifacts"]
    assert len(full) == 3 and all(a["kind"] == "research_full_fit_not_deploy" for a in full)
    assert all(a["uses_all_rows"] is True for a in full)
    for a in full:
        assert _sha(E / a["model_path"]) == a["model_sha256"]
        assert _sha(E / a["card_path"]) == a["card_sha256"]
    # Actual local load + prediction on one real fold artifact, not just JSON.
    one = manifest["artifacts"][0]
    loaded = load_quality_model((E / one["model_path"]).parent)
    assert loaded.ready and loaded.feature_set == one["feature_set"]
    p = loaded.predict_probability([170.0, 40.0][:loaded.feature_set] if loaded.feature_set == 2 else [170.0, 40.0, 1.5, 0.05, 0.02, 0.03, 0.1, 4000.0, 20000.0][:loaded.feature_set])
    assert p is not None and 0.0 <= p <= 1.0
