#!/usr/bin/env python3
"""A17 7A · export the verified deployment models into portable tree bundles.

Public entry (frozen name from contracts/v1/INTERFACES.md section 10):

    export_model(model, manifest) -> {"manifest": <bundle manifest>, "forest": <flat forest>}

``model`` is the already verified source estimator object: an sklearn
``RandomForestClassifier`` for A10, or the ``DetectorModel`` wrapper from
``smartmuscle.detection.model`` (it exposes ``.estimator``) for A08.  The
function does NOT read or write files; the CLI below verifies source hashes,
calls ``export_model`` and writes ``models/bundles/``.

Nothing outside ``models/bundles/`` is written by this script.  Only the eight
frozen deployment models explicitly named by A00-B7-PREP-1 are exported:
A10 full ``EMG_FLEX_WS`` (1) and A08 causal_streaming deployment_full (7).
A05 has no deployable frozen model and is recorded as unavailable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

E = Path(__file__).resolve().parents[1]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

CONTRACT_VERSION = "1.0.0"
EXPORTER_VERSION = "A17-B7A-R1"
BUNDLE_SCHEMA = "a17.model_bundle.v1"
FOREST_SCHEMA = "a17.forest_flat.v1"
INDEX_SCHEMA = "a17.bundle_index.v1"
CONFIG_REL = "configs/A17/7a.config.json"
EXPORTED_AT_DEFAULT = "2026-12-21T18:00:00+08:00"

A08_MODES = ("emg", "imu", "flex", "emg_imu", "emg_flex", "imu_flex", "emg_imu_flex")
A08_MODE_COMPONENTS = {
    "emg": ["emg"],
    "imu": ["imu"],
    "flex": ["flex"],
    "emg_imu": ["emg", "imu"],
    "emg_flex": ["emg", "flex"],
    "imu_flex": ["imu", "flex"],
    "emg_imu_flex": ["emg", "imu", "flex"],
}
A08_CAUSAL_OFFSETS = [-8, -6, -4, -2, 0]

A10_SOURCE_DIR = "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS"
A08_SOURCE_DIR = "models/A08/causal_streaming/1.0.0/deployment_full"


class ExportError(ValueError):
    """A source artifact failed a precondition; code is stable and testable."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


# --------------------------------------------------------------------------
# hashing / serialization helpers
# --------------------------------------------------------------------------


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def json_bytes(obj: Any) -> bytes:
    """Deterministic compact UTF-8 JSON bytes (allow_nan=False)."""

    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def load_config() -> dict[str, Any]:
    p = E / CONFIG_REL
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def _label(value: Any) -> Any:
    if isinstance(value, (bool, int, str)):
        return value
    if hasattr(value, "item"):
        return value.item()
    return str(value)


# --------------------------------------------------------------------------
# forest serialization
# --------------------------------------------------------------------------


def estimator_of(model: Any) -> Any:
    """Accept a raw sklearn estimator or A08 DetectorModel wrapper."""

    if hasattr(model, "estimators_"):
        return model
    est = getattr(model, "estimator", None)
    if est is not None and hasattr(est, "estimators_"):
        return est
    raise ExportError("not_a_random_forest", f"{type(model).__name__} exposes no estimators_")


def export_forest(model: Any) -> dict[str, Any]:
    """Serialize the fitted RandomForest tree arrays faithfully (no retraining)."""

    rf = estimator_of(model)
    if not hasattr(rf, "estimators_") or not hasattr(rf, "n_features_in_"):
        raise ExportError("not_a_random_forest", f"{type(rf).__name__} is not a fitted forest")
    classes = [_label(c) for c in rf.classes_]
    n_classes = len(classes)
    trees: list[dict[str, Any]] = []
    for index, est in enumerate(rf.estimators_):
        t = est.tree_
        n = int(t.node_count)
        cl = [int(x) for x in t.children_left]
        cr = [int(x) for x in t.children_right]
        feat = [int(x) for x in t.feature]
        thr = [float(x) for x in t.threshold]
        val = [[float(v) for v in row] for row in t.value[:, 0, :n_classes]]
        nns = [int(x) for x in t.n_node_samples]
        if not (len(cl) == len(cr) == len(feat) == len(thr) == len(val) == len(nns) == n):
            raise ExportError("tree_array_length_mismatch", f"tree {index} arrays disagree with node_count")
        trees.append(
            {
                "n_nodes": n,
                "children_left": cl,
                "children_right": cr,
                "feature": feat,
                "threshold": thr,
                "value": val,
                "n_node_samples": nns,
            }
        )
    forest = {
        "schema_version": FOREST_SCHEMA,
        "layout": (
            "per-tree flat node arrays; node index is the array position; children -1 = leaf; "
            "feature -2 / threshold -2.0 on leaves; value[node][class] = sklearn tree_.value "
            "class proportions (float64, already normalized); n_node_samples is provenance only"
        ),
        "n_trees": len(trees),
        "n_features": int(rf.n_features_in_),
        "n_classes": n_classes,
        "classes": classes,
        "trees": trees,
    }
    return forest


def forest_counts(forest: Mapping[str, Any]) -> dict[str, int]:
    trees = forest["trees"]
    return {
        "n_trees": len(trees),
        "n_nodes": int(sum(t["n_nodes"] for t in trees)),
        "n_leaves": int(sum(1 for t in trees for c in t["children_left"] if c == -1)),
        "n_features": int(forest["n_features"]),
        "n_classes": int(forest["n_classes"]),
    }


def validate_forest(forest: Mapping[str, Any]) -> None:
    """Structural checks: index ranges, leaf sentinels, normalized leaves."""

    if forest.get("schema_version") != FOREST_SCHEMA:
        raise ExportError("forest_schema_mismatch", "unexpected forest schema")
    n_features = int(forest["n_features"])
    n_classes = int(forest["n_classes"])
    if len(forest["trees"]) != int(forest["n_trees"]):
        raise ExportError("forest_tree_count_mismatch", "n_trees != len(trees)")
    for ti, t in enumerate(forest["trees"]):
        n = int(t["n_nodes"])
        for key in ("children_left", "children_right", "feature", "threshold", "value", "n_node_samples"):
            if len(t[key]) != n:
                raise ExportError("forest_array_length_mismatch", f"tree {ti} {key} length != n_nodes")
        for i in range(n):
            left, right = int(t["children_left"][i]), int(t["children_right"][i])
            if left == -1 or right == -1:
                if left != right:
                    raise ExportError("forest_leaf_sentinel_mismatch", f"tree {ti} node {i}")
                # leaf: value row must be a normalized non-negative distribution
                row = t["value"][i]
                if len(row) != n_classes:
                    raise ExportError("forest_value_width_mismatch", f"tree {ti} node {i}")
                if any((not math.isfinite(float(v))) or float(v) < 0.0 for v in row):
                    raise ExportError("forest_value_invalid", f"tree {ti} node {i}")
                if abs(sum(float(v) for v in row) - 1.0) > 1e-9:
                    raise ExportError("forest_leaf_not_normalized", f"tree {ti} node {i}")
            else:
                if not (0 <= left < n and 0 <= right < n) or left == right:
                    raise ExportError("forest_child_index_invalid", f"tree {ti} node {i}")
                f = int(t["feature"][i])
                if not (0 <= f < n_features):
                    raise ExportError("forest_feature_index_invalid", f"tree {ti} node {i}")
                if not math.isfinite(float(t["threshold"][i])):
                    raise ExportError("forest_threshold_invalid", f"tree {ti} node {i}")
        # root must be 0 for sklearn trees
        if n > 0 and int(t["children_left"][0]) == -1 and n != 1:
            raise ExportError("forest_root_is_leaf_with_children", f"tree {ti}")


# --------------------------------------------------------------------------
# manifest builders
# --------------------------------------------------------------------------


def _inference_block(config: Mapping[str, Any]) -> dict[str, Any]:
    numerics = dict(config.get("inference_numerics") or {})
    return {
        "input_feature_precision": numerics.get("input_feature_precision", "float32"),
        "threshold_precision": numerics.get("threshold_precision", "float64"),
        "threshold_rule": numerics.get("threshold_rule", "feature <= threshold -> children_left, else children_right"),
        "leaf_distribution": numerics.get(
            "leaf_distribution",
            "sklearn tree_.value[:, 0, :] class proportions (float64, already normalized to sum 1)",
        ),
        "aggregation": numerics.get(
            "aggregation", "arithmetic mean over trees in estimator order, float64"
        ),
        "class_decision": numerics.get(
            "class_decision",
            "argmax in class order; exact tie -> first class in class_order; tie flag when top1-top2 <= 1e-12",
        ),
        "a08_positive_class_label": 1,
        "a08_positive_class_column_rule": "index of class label 1 in model.classes (classes=[0,1] -> index 1)",
        "class_tie_epsilon": float(dict(config.get("comparison") or {}).get("class_tie_epsilon", 1e-12)),
    }


A10_PREPROCESSING: dict[str, Any] = {
    "reference_implementation": "smartmuscle.emg_features.whole_session_features (A07-B5-R1)",
    "feature_scope": "whole_session",
    "scope_definition": (
        "single effective prediction interval [start_ms, end_ms) of one repetition; "
        "never an average of phase MDF and never a session-wide merge"
    ),
    "emg_slice": {
        "branch": "raw",
        "sample_period_ms": 2.0,
        "rule": "i0=ceil(start_ms/2.0 - 1e-9); i1=ceil(end_ms/2.0 - 1e-9); emg_slice=emg[i0:i1]",
        "rms_uV": "sqrt(mean(emg_slice^2))",
    },
    "welch_v04": {
        "sampling_rate_hz": 500.0,
        "window_type": "hann_periodic (0.5 - 0.5*cos(2*pi*i/256))",
        "window_samples": 256,
        "overlap_samples": 128,
        "step_samples": 128,
        "window_count_rule": "n>=256 ? 1+(n-256)//128 : 0 (complete windows only, no padding)",
        "per_window_demean": True,
        "psd_rule": (
            "|rfft((window-mean(window))*hann)|^2 / (fs*sum(hann^2)); "
            "interior bins 1..255 multiplied by 2; arithmetic mean across windows"
        ),
        "interpolation": (
            "linear interpolation of mean PSD at sorted unique grid = "
            "round(union(native rfftfreq bins in [20,210], [20,60,120,210]), 12)"
        ),
        "integration": "trapezoid over grid",
        "mdf_rule": "first cumulative integral >= total/2; linear interpolation between adjacent grid points",
        "mnf_rule": "trapezoid(grid*psd, grid) / total",
        "band_edges_hz": [20.0, 60.0, 120.0, 210.0],
        "band_names": ["20_60", "60_120", "120_210"],
        "total_power_floor_uv2": 1e-12,
        "refusal_reasons": ["window_too_short", "zero_power", "low_power"],
    },
    "flex": {
        "baseline": "median(flex[:250]) raw ADC",
        "bin_ms": 20.0,
        "bin_lo": "ceil(start_ms/20.0 - 1e-9)",
        "bin_hi": "floor(end_ms/20.0 + 1e-9)",
        "delta": "w = flex[lo:hi] - baseline (ADC)",
        "percentiles": "np.percentile(w, [10,50,90,100], method='linear')",
    },
    "emg_quarter_profile": (
        "u_i = sqrt(mean(emg[10*i:10*i+10]^2)) for 20 ms bins i in [lo,hi); "
        "np.array_split(u,4) (50 bins -> 13,13,12,12); "
        "q = part.mean() / (mean(abs(u)) + 1e-8)"
    ),
    "flex_quarter_profile": (
        "same np.array_split on w; q = part.mean() / (mean(abs(w)) + 1e-8)"
    ),
    "relative_denominator_eps": 1e-8,
    "minimum_requirements": [
        "emg and flex present",
        "n_emg >= 256 (at least one complete 256-sample window)",
        "flex.size >= 250",
        "n_20ms_bins >= 4",
        "emg_complete_bins = n_emg // 10 >= hi",
        "flex.size >= hi",
        "abs(mean(u)) >= 1e-8 and abs(mean(w)) >= 1e-8",
    ],
    "value_order": (
        "emg_rms_uV, emg_mdf_Hz, flex_delta_p10_ADC, flex_delta_p50_ADC, "
        "flex_delta_p90_ADC, flex_delta_p100_ADC, emg_rel_mean_q1..q4, flex_rel_mean_q1..q4"
    ),
}

A08_PREPROCESSING: dict[str, Any] = {
    "reference_implementation": "smartmuscle.detection.features.build_base_features + build_window_features (A08-B3-R1)",
    "bin_ms": 100.0,
    "samples_per_bin": {"emg": 50, "imu": 10, "flex": 5},
    "fs_hz": {"emg": 500, "imu": 100, "flex": 50},
    "rest_bins": 50,
    "rest_flex_raw_points": 250,
    "rest_reference": {
        "emg": "median of the first 50 per-bin EMG RMS values (uV)",
        "imu_accel": "per-axis median of the first 50 per-bin accel means (m/s^2), axes ax,ay,az",
        "flex": "median of the first 250 raw FLEX ADC points (not the median of bin means)",
    },
    "base_features": {
        "emg": ["emg_log1p_rms_uv", "emg_log_ratio_to_rest"],
        "imu": [
            "imu_log1p_gyro_norm_deg_s",
            "imu_gx_mean_rad_s",
            "imu_gy_mean_rad_s",
            "imu_gz_mean_rad_s",
            "imu_ax_rest_centered_m_s2",
            "imu_ay_rest_centered_m_s2",
            "imu_az_rest_centered_m_s2",
        ],
        "flex": ["flex_delta_scaled_adc", "flex_delta_diff_scaled_adc"],
    },
    "emg": "rms=sqrt(mean(raw[50]^2)); log1p(rms); log((1+rms)/(1+rest_emg_rms_median))",
    "imu": (
        "use first 6 of 9 axes (ax,ay,az,gx,gy,gz; magnetometer ignored); "
        "per point gyro norm=sqrt(gx^2+gy^2+gz^2), mean over 10 points, *180/pi, log1p; "
        "then gx,gy,gz bin means (rad/s); then ax,ay,az bin means minus rest accel median"
    ),
    "flex": (
        "bin mean of 5 raw ADC points; scaled=(mean-rest_flex_median)/100000; "
        "second column=diff(scaled) with first value 0"
    ),
    "offsets_bins": A08_CAUSAL_OFFSETS,
    "concatenation": (
        "for modality in components (EMG -> IMU -> FLEX): for offset in -8,-6,-4,-2,0: "
        "append all base columns of that modality; ONLY after all modalities/offsets are "
        "concatenated cast the whole row to float32"
    ),
    "edge_padding": (
        "np.pad(base, ((8,0),(0,0)), mode='edge'); window i takes padded[i+8+offset] "
        "=> base[max(i+offset,0)] (earliest bin replicated at the left edge)"
    ),
    "warmup_bins": 50,
    "future_feature_offsets_present": False,
    "streaming_eligible": True,
    "a08_thresholds": (
        "active if p>=enter for confirm_frames consecutive bins; leave after p<exit for "
        "confirm_frames consecutive bins (p==exit keeps active); warmup bins set to 0 before "
        "the hysteresis scan"
    ),
}


def _a10_manifest(
    card: Mapping[str, Any],
    forest: Mapping[str, Any],
    source: Mapping[str, Any],
    config: Mapping[str, Any],
    exported_at: str,
) -> dict[str, Any]:
    spec = card["feature_spec"]
    manifest = card.get("a01_model_manifest") or {}
    training = card.get("training") or {}
    rf = training.get("random_forest") or {}
    counts = forest_counts(forest)
    feature_spec = {
        "profile": "EMG_FLEX_WS",
        "feature_id": spec["feature_id"],
        "feature_version": spec["feature_version"],
        "feature_scope": spec["feature_scope"],
        "mdf_profile": spec["mdf_profile"],
        "branch": spec["branch"],
        "sampling_rate_hz": float(spec["sampling_rate_hz"]),
        "window_type": spec["window_type"],
        "window_samples": int(spec["window_samples"]),
        "overlap_samples": int(spec["overlap_samples"]),
        "band_hz": [float(x) for x in spec["band_hz"]],
        "algorithm_version": spec["algorithm_version"],
        "names": list(spec["names"]),
        "units": list(spec["units"]),
        "dimension": int(spec["dimension"]),
        "mdf_required": True,
    }
    model = {
        "model_id": card["model_id"],
        "model_version": card["model_version"],
        "module_version": card["module_version"],
        "model_kind": manifest.get("model_kind", "repetition_classifier"),
        "classes": list(card["classes"]),
        "class_order": list(card["classes"]),
        "n_features": counts["n_features"],
        "n_estimators": counts["n_trees"],
        "seed": rf.get("random_state"),
        "thresholds": None,
        "threshold_rule": "no threshold; predicted class = argmax probability (first in class order on exact tie)",
        "training": {
            "training_run_id": training.get("training_run_id"),
            "training_feature_source": training.get("training_feature_source"),
            "training_boundary_source": training.get("training_boundary_source"),
            "training_crossfit": training.get("training_crossfit"),
            "fold_id": training.get("fold_id"),
            "train_example_count": training.get("train_example_count"),
            "train_subject_ids": training.get("train_subject_ids"),
            "test_subject_ids": training.get("test_subject_ids"),
            "test_subject_used_in_fit": training.get("test_subject_used_in_fit"),
            "random_forest": rf,
            "feature_profile": training.get("feature_profile"),
        },
        "estimator": {
            "class": card.get("estimator"),
            "n_estimators": counts["n_trees"],
            "max_features": rf.get("max_features"),
            "min_samples_leaf": rf.get("min_samples_leaf"),
            "random_state": rf.get("random_state"),
            "class_weight": rf.get("class_weight"),
            "n_features_in_": counts["n_features"],
            "classes": list(card["classes"]),
        },
        "applicable_path": card.get("applicable_path"),
        "contract_version": card.get("contract_version", CONTRACT_VERSION),
    }
    return {
        "schema_version": BUNDLE_SCHEMA,
        "bundle_id": "a10_emg_flex_ws_full",
        "bundle_version": "1.0.0",
        "exporter": EXPORTER_VERSION,
        "exported_at_utc": exported_at,
        "contract_version": card.get("contract_version", CONTRACT_VERSION),
        "evidence_level": "real_frozen_deployment_backup_model",
        "deployable": True,
        "streaming_eligible": False,
        "applicable_time_mode": "rep_end_whole_session",
        "applicable_stage": "T2/T3/T4 repetition-level whole-session classification (NOT T1 streaming)",
        "channels": ["emg_raw", "flex_adc"],
        "model": model,
        "feature_spec": feature_spec,
        "preprocessing": A10_PREPROCESSING,
        "inference": _inference_block(config),
        "forest": {
            "path": "forest.json",
            "sha256": None,  # set by caller after serializing
            "bytes": None,
            "layout": FOREST_SCHEMA,
            "counts": counts,
        },
        "source": dict(source),
        "validation": {
            "source_weights_sha256_verified": True,
            "source_card_sha256_verified": True,
            "source_manifest_listed": True,
            "training_fold_identity": "full",
            "is_frozen_deployment_backup": True,
            "not_loso_fold_model": True,
            "streaming_eligible": False,
            "future_feature_offsets_present": False,
            "real_weights": True,
            "fixture": False,
        },
        "known_limitations": [
            "whole_session feature scope is a repetition-end feature (requires [start_ms,end_ms)); not T1 streaming",
            "probability float may differ by <=1 ULP across Python processes (A00-B7); use rtol=1e-9, atol=1e-12",
            "no independent device validation; exported weights are the frozen source weights unchanged",
        ],
    }


def _a08_manifest(
    card: Mapping[str, Any],
    forest: Mapping[str, Any],
    source: Mapping[str, Any],
    config: Mapping[str, Any],
    exported_at: str,
) -> dict[str, Any]:
    mode = card["mode"]
    training = card.get("training") or {}
    counts = forest_counts(forest)
    feature_spec = {
        "profile": card["profile"],
        "mode": mode,
        "components": list(card["components"]),
        "feature_id": f"a08_{mode}_{card['feature_version']}",
        "feature_version": card["feature_version"],
        "feature_scope": "window",
        "mdf_profile": None,
        "mdf_required": False,
        "branch": "raw",
        "sampling_rate_hz": {"emg": 500.0, "imu": 100.0, "flex": 50.0},
        "window_type": "causal_trailing5_bins",
        "window_bins": 5,
        "window_samples": None,
        "overlap_samples": None,
        "band_hz": None,
        "algorithm_version": card["feature_version"],
        "offsets_bins": list(A08_CAUSAL_OFFSETS),
        "names": list(card["feature_names"]),
        "units": list(card["feature_units"]),
        "dimension": int(card["dimension"]),
        "warmup_bins": int(training.get("warmup_bins", 50)),
    }
    model = {
        "model_id": card["model_id"],
        "model_version": card["model_version"],
        "module_version": card["module_version"],
        "model_kind": "activity_detector",
        "classes": list(card["estimator"]["classes"]),
        "class_order": list(card["estimator"]["classes"]),
        "positive_class_label": 1,
        "n_features": counts["n_features"],
        "n_estimators": counts["n_trees"],
        "seed": int(card["seed"]),
        "thresholds": dict(card["thresholds"]),
        "warmup_bins": int(training.get("warmup_bins", 50)),
        "training": {
            "training_id": training.get("training_id"),
            "fold_id": training.get("fold_id"),
            "deployment_only": training.get("deployment_only"),
            "evaluated_on_holdout": training.get("evaluated_on_holdout"),
            "not_for_loso_metrics": training.get("not_for_loso_metrics"),
            "train_session_count": training.get("train_session_count"),
            "train_sampled_rows": training.get("train_sampled_rows"),
            "test_session_count": training.get("test_session_count"),
            "data_manifest_digest": training.get("data_manifest_digest"),
            "dataset_content_digest": training.get("dataset_content_digest"),
            "feature_version": training.get("feature_version"),
            "warmup_bins": training.get("warmup_bins"),
        },
        "estimator": dict(card["estimator"]),
        "applicable_path": card.get("applicable_path"),
        "contract_version": card.get("contract_version", CONTRACT_VERSION),
        "streaming_eligible": bool(card["streaming_eligible"]),
        "future_feature_offsets_present": bool(card["future_feature_offsets_present"]),
    }
    return {
        "schema_version": BUNDLE_SCHEMA,
        "bundle_id": f"a08_causal_streaming_{mode}",
        "bundle_version": "1.0.0",
        "exporter": EXPORTER_VERSION,
        "exported_at_utc": exported_at,
        "contract_version": card.get("contract_version", CONTRACT_VERSION),
        "evidence_level": "real_causal_streaming_deployment_full_model",
        "deployable": True,
        "streaming_eligible": True,
        "applicable_time_mode": "t1_causal_streaming_window",
        "applicable_stage": "T1 causal 100 ms bin loop (warmup 50 bins); fixed-array feature/forest inference in 7A",
        "channels": list(card["components"]),
        "model": model,
        "feature_spec": feature_spec,
        "preprocessing": A08_PREPROCESSING,
        "inference": _inference_block(config),
        "forest": {
            "path": "forest.json",
            "sha256": None,
            "bytes": None,
            "layout": FOREST_SCHEMA,
            "counts": counts,
        },
        "source": dict(source),
        "validation": {
            "source_weights_sha256_verified": True,
            "source_card_sha256_verified": True,
            "source_manifest_listed": True,
            "training_fold_identity": "deployment_full",
            "is_frozen_deployment_backup": False,
            "not_loso_fold_model": True,
            "streaming_eligible": True,
            "future_feature_offsets_present": False,
            "real_weights": True,
            "fixture": False,
        },
        "known_limitations": [
            "deployment_full is a refit on all 100 training sessions; it has no holdout evaluation",
            "causal trailing features need 50 warmup bins and 300 ms of history (2 bins of edge replication at start)",
            "7A does not implement the streaming detector state, candidate events or availability timing (7B)",
            "no independent device validation; exported weights are the frozen source weights unchanged",
        ],
    }


# --------------------------------------------------------------------------
# export_model public entry
# --------------------------------------------------------------------------


def export_model(model: Any, manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Serialize one verified model + its source model card into a bundle payload.

    Parameters
    ----------
    model:
        A10: fitted sklearn ``RandomForestClassifier`` (or ClassifierModel with
        ``.estimator``).  A08: ``DetectorModel`` wrapper (or its ``.estimator``).
    manifest:
        The source model card mapping (A10 ``card.json`` or A08
        ``model_card.json``).  Its schema decides the bundle builder.

    Returns
    -------
    dict with keys ``manifest`` (the bundle manifest, forest sha/bytes not yet
    filled) and ``forest`` (flat tree arrays).  Pure: no file IO.
    """

    config = load_config()
    exported_at = str(config.get("exported_at_utc") or EXPORTED_AT_DEFAULT)
    schema = str(manifest.get("schema_version", ""))
    forest = export_forest(model)
    if schema == "a10.model_card.v1":
        if forest["classes"] != list(manifest.get("classes", [])):
            raise ExportError("source_class_order_mismatch", "estimator classes != card classes")
        spec = manifest["feature_spec"]
        if len(spec["names"]) != len(spec["units"]) or int(spec["dimension"]) != len(spec["names"]):
            raise ExportError("source_feature_spec_inconsistent", "A10 card names/units/dimension")
        if int(spec["dimension"]) != forest["n_features"]:
            raise ExportError("source_dimension_mismatch", "card dimension != estimator n_features_in_")
        if int(manifest.get("training", {}).get("random_forest", {}).get("n_estimators", forest["n_trees"])) != forest["n_trees"]:
            raise ExportError("source_n_estimators_mismatch", "card n_estimators != fitted forest")
        bundle_manifest = _a10_manifest(manifest, forest, {}, config, exported_at)
    elif schema == "a08.detector_model_card.v1":
        if list(manifest.get("estimator", {}).get("classes", [])) != forest["classes"]:
            raise ExportError("source_class_order_mismatch", "estimator classes != card classes")
        if int(manifest["dimension"]) != forest["n_features"]:
            raise ExportError("source_dimension_mismatch", "card dimension != estimator n_features_in_")
        if list(manifest["feature_names"]) != [str(x) for x in _feature_names_for_a08(model)]:
            raise ExportError("source_feature_order_mismatch", "card feature_names != model.feature_names")
        if manifest.get("streaming_eligible") is not True or manifest.get("future_feature_offsets_present") is not False:
            raise ExportError("source_not_streaming_eligible", "only causal_streaming deployment_full is exportable")
        bundle_manifest = _a08_manifest(manifest, forest, {}, config, exported_at)
    else:
        raise ExportError("unsupported_source_card_schema", f"unsupported source card schema {schema!r}")
    validate_forest(forest)
    return {"manifest": bundle_manifest, "forest": forest}


def _feature_names_for_a10(model: Any) -> Sequence[str]:
    # Only a structural placeholder: the A10 estimator has no feature_names_in_.
    return []


def _feature_names_for_a08(model: Any) -> Sequence[str]:
    return list(getattr(model, "feature_names", ()) or ())


def finalize_bundle_payload(
    payload: Mapping[str, Any], source: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Attach forest digest/size and source provenance, then fill the manifest."""

    forest = payload["forest"]
    forest_bytes = json_bytes(forest)
    manifest = dict(payload["manifest"])
    manifest["forest"] = dict(manifest["forest"])
    manifest["forest"]["sha256"] = sha256_bytes(forest_bytes)
    manifest["forest"]["bytes"] = len(forest_bytes)
    manifest["source"] = dict(source)
    counts = forest_counts(forest)
    manifest["forest"]["counts"] = counts
    if manifest["forest"]["layout"] != FOREST_SCHEMA:
        raise ExportError("forest_layout_mismatch", "manifest forest layout")
    return manifest, forest


# --------------------------------------------------------------------------
# CLI: verify sources, build all bundles, write models/bundles/
# --------------------------------------------------------------------------


def _source_evidence_a10() -> tuple[dict[str, Any], dict[str, Any], Any, dict[str, Any]]:
    card_path = E / A10_SOURCE_DIR / "card.json"
    weights_path = E / A10_SOURCE_DIR / "model.joblib"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    card_sha = sha256_file(card_path)
    weights_sha = sha256_file(weights_path)
    if weights_sha != card.get("weights_sha256"):
        raise ExportError("source_weights_sha256_mismatch", "A10 weights != card weights_sha256")
    if card.get("a01_model_manifest", {}).get("weights_sha256") != weights_sha:
        raise ExportError("source_manifest_weights_sha256_mismatch", "A10 a01 manifest weights sha")
    if card.get("feature_spec", {}).get("mdf_profile") != "welch_v04":
        raise ExportError("source_mdf_profile_not_welch_v04", "A10 deployment backup must be welch_v04")

    from smartmuscle.classification.model import load_classifier_model

    cm = load_classifier_model(card_path, verify_digest=True)
    if cm.model_id != card["model_id"] or list(cm.classes) != list(card["classes"]):
        raise ExportError("source_loaded_model_mismatch", "classifier model id/classes differ from card")
    if list(cm.spec.names) != list(card["feature_spec"]["names"]):
        raise ExportError("source_loaded_model_mismatch", "classifier feature names differ from card")
    estimator = cm.estimator if not hasattr(cm, "estimators_") else cm

    freeze_path = E / "models/A10/FREEZE-B5-R1.json"
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    critical = {a["path"]: a for a in freeze.get("critical_artifacts", [])}
    card_rel = f"{A10_SOURCE_DIR}/card.json"
    weights_rel = f"{A10_SOURCE_DIR}/model.joblib"
    if card_sha != critical.get(card_rel, {}).get("sha256"):
        raise ExportError("freeze_card_sha256_mismatch", "card sha is not the A10 freeze critical artifact")
    if weights_sha != critical.get(weights_rel, {}).get("sha256"):
        raise ExportError("freeze_weights_sha256_mismatch", "weights sha is not the A10 freeze critical artifact")

    root_manifest = E / "models/A10/manifest.v2.json"
    root = json.loads(root_manifest.read_text(encoding="utf-8"))
    if root.get("deployment_backup", {}).get("full_card") != card_rel:
        raise ExportError("root_manifest_card_path_mismatch", "A10 manifest.v2 full_card != source card path")

    source = {
        "root_manifest": "models/A10/manifest.v2.json",
        "root_manifest_sha256": sha256_file(root_manifest),
        "family_manifest": "models/A10/deployment_backup/2.0.0/manifest.json",
        "family_manifest_sha256": sha256_file(E / "models/A10/deployment_backup/2.0.0/manifest.json"),
        "freeze_record": "models/A10/FREEZE-B5-R1.json",
        "freeze_record_sha256": sha256_file(freeze_path),
        "card_path": card_rel,
        "card_sha256": card_sha,
        "weights_path": weights_rel,
        "weights_sha256": weights_sha,
        "weights_bytes": weights_path.stat().st_size,
        "exported_from": "A10 deployment_backup/2.0.0 full (frozen batch-5 deployment backup)",
        "source_module_version": card.get("module_version"),
        "training_run_id": card.get("training", {}).get("training_run_id"),
    }
    return card, source, estimator, cm


def _source_evidence_a08(mode: str) -> tuple[dict[str, Any], dict[str, Any], Any]:
    directory = E / A08_SOURCE_DIR / mode
    card_path = directory / "model_card.json"
    weights_path = directory / "model.joblib"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    card_sha = sha256_file(card_path)
    weights_sha = sha256_file(weights_path)
    if weights_sha != card.get("files", {}).get("model_sha256"):
        raise ExportError("source_weights_sha256_mismatch", f"A08 {mode} weights != card model_sha256")
    if weights_sha != card.get("file_sha256"):
        raise ExportError("source_card_file_sha256_mismatch", f"A08 {mode} file_sha256")
    if card.get("streaming_eligible") is not True:
        raise ExportError("source_not_streaming_eligible", f"A08 {mode}")
    if card.get("future_feature_offsets_present") is not False:
        raise ExportError("source_has_future_features", f"A08 {mode} has future offsets")

    from smartmuscle.detection.model import load_detector_model

    detector = load_detector_model(directory)
    if detector.model_id != card["model_id"] or detector.mode != mode:
        raise ExportError("source_loaded_model_mismatch", f"A08 {mode} model_id/mode")
    if list(detector.feature_names) != list(card["feature_names"]):
        raise ExportError("source_loaded_model_mismatch", f"A08 {mode} feature_names")
    if list(detector.feature_units) != list(card["feature_units"]):
        raise ExportError("source_loaded_model_mismatch", f"A08 {mode} feature_units")
    if detector.feature_version != card["feature_version"]:
        raise ExportError("source_loaded_model_mismatch", f"A08 {mode} feature_version")

    manifest_path = E / "models/A08/causal_streaming/1.0.0/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rel_weights = f"{A08_SOURCE_DIR}/{mode}/model.joblib"
    rel_card = f"{A08_SOURCE_DIR}/{mode}/model_card.json"
    entry = next(
        (e for e in manifest["entries"] if e.get("model_path") == rel_weights and e.get("kind") == "deployment_full"),
        None,
    )
    if entry is None:
        raise ExportError("source_not_in_manifest", f"A08 {mode} deployment_full entry missing")
    if entry.get("card_path") != rel_card:
        raise ExportError("source_manifest_entry_mismatch", f"A08 {mode} card path")
    if entry.get("file_sha256") != weights_sha:
        raise ExportError("source_manifest_entry_sha_mismatch", f"A08 {mode} file_sha256")
    if entry.get("streaming_eligible") is not True or entry.get("future_feature_offsets_present") is not False:
        raise ExportError("source_manifest_entry_not_streaming", f"A08 {mode}")
    if int(entry.get("dimension", -1)) != int(card["dimension"]):
        raise ExportError("source_manifest_entry_dimension_mismatch", f"A08 {mode}")

    source = {
        "root_manifest": "models/A08/causal_streaming/1.0.0/manifest.json",
        "root_manifest_sha256": sha256_file(manifest_path),
        "card_path": rel_card,
        "card_sha256": card_sha,
        "weights_path": rel_weights,
        "weights_sha256": weights_sha,
        "weights_bytes": weights_path.stat().st_size,
        "exported_from": "A08 causal_streaming/1.0.0 deployment_full (streaming-eligible refit on all 100 training sessions)",
        "source_module_version": card.get("module_version"),
        "training_run_id": card.get("training", {}).get("training_id"),
        "manifest_entry_kind": entry.get("kind"),
        "manifest_entry_fold_id": entry.get("fold_id"),
    }
    return card, source, detector


def build_all(config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return every bundle payload (no writes): used by CLI --write/--check and tests."""

    cfg = config or load_config()
    bundles: list[dict[str, Any]] = []

    card, source, estimator, _cm = _source_evidence_a10()
    payload = export_model(estimator, card)
    manifest, forest = finalize_bundle_payload(payload, source)
    bundles.append({"bundle_id": manifest["bundle_id"], "manifest": manifest, "forest": forest})

    for mode in A08_MODES:
        card, source, detector = _source_evidence_a08(mode)
        payload = export_model(detector, card)
        manifest, forest = finalize_bundle_payload(payload, source)
        bundles.append({"bundle_id": manifest["bundle_id"], "manifest": manifest, "forest": forest})

    return {"bundles": bundles, "a05_unavailable": a05_unavailable_record()}


def a05_unavailable_record() -> dict[str, Any]:
    """Why A05 has no 7A bundle (read-only facts from its manifests; no export attempt)."""

    given = json.loads((E / "models/A05/given_segment/1.0.0/manifest.json").read_text(encoding="utf-8"))
    auto = json.loads((E / "models/A05/auto_segment/1.0.0/manifest.json").read_text(encoding="utf-8"))
    return {
        "family": "A05",
        "exportable_for_end_side": False,
        "no_bundle_written": True,
        "reason_code": "no_deployable_frozen_model",
        "reason": (
            "A05 has no frozen deployment model: given_segment models use full-segment demean + "
            "global peak window (streaming_eligible=false, research_full_fit_not_deploy); "
            "auto_segment models are historical A09 saved-boundary backtests "
            "(streaming_eligible=false, production_deployed=false, boundary_source=a09_auto). "
            "Their feature profile is not a deployable MDF profile in contracts/v1/mdf_profiles.json."
        ),
        "given_segment_manifest": "models/A05/given_segment/1.0.0/manifest.json",
        "given_segment_manifest_sha256": sha256_file(E / "models/A05/given_segment/1.0.0/manifest.json"),
        "auto_segment_manifest": "models/A05/auto_segment/1.0.0/manifest.json",
        "auto_segment_manifest_sha256": sha256_file(E / "models/A05/auto_segment/1.0.0/manifest.json"),
        "given_segment_applicable_path": given.get("applicable_path"),
        "auto_segment_applicable_path": auto.get("applicable_path"),
        "given_segment_feature_version": given.get("feature_version"),
        "auto_segment_feature_version": auto.get("feature_version"),
        "auto_segment_boundary_source": auto.get("boundary_source"),
        "counts": {
            "given_segment": len(given.get("artifacts", [])) + len(given.get("research_full_artifacts", [])),
            "auto_segment": len(auto.get("artifacts", [])) + len(auto.get("research_full_artifacts", [])),
        },
        "banned_paths": [
            "A05 given_segment research/full/LOSO models (offline given-segment only)",
            "A05 auto_segment historical saved-boundary backtest models (not streaming)",
        ],
        "future_work": (
            "A05 would need an explicitly frozen causal/streaming quality model with a versioned "
            "feature profile before an A17 bundle can exist; no such model is on disk in this round."
        ),
    }


def _write_json(path: Path, obj: Any) -> bytes:
    data = json_bytes(obj)
    path.write_bytes(data)
    return data


def write_all(out: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write bundles to models/bundles/ (the only directory this script writes)."""

    out = out or build_all()
    root = E / "models/bundles"
    root.mkdir(parents=True, exist_ok=True)
    index_entries: list[dict[str, Any]] = []
    written: list[str] = []
    for bundle in out["bundles"]:
        bid = bundle["bundle_id"]
        directory = root / bid
        directory.mkdir(parents=True, exist_ok=True)
        forest_bytes = _write_json(directory / "forest.json", bundle["forest"])
        manifest = dict(bundle["manifest"])
        # forest digest is already part of the manifest; write manifest after forest.
        manifest_bytes = _write_json(directory / "manifest.json", manifest)
        (directory / "manifest.sha256").write_text(
            f"{sha256_bytes(manifest_bytes)}  manifest.json\n", encoding="utf-8"
        )
        written.extend(
            [
                f"models/bundles/{bid}/manifest.json",
                f"models/bundles/{bid}/forest.json",
                f"models/bundles/{bid}/manifest.sha256",
            ]
        )
        index_entries.append(
            {
                "bundle_id": bid,
                "path": bid,
                "manifest_path": f"{bid}/manifest.json",
                "manifest_sha256": sha256_bytes(manifest_bytes),
                "forest_sha256": sha256_bytes(forest_bytes),
                "forest_bytes": len(forest_bytes),
                "model_id": manifest["model"]["model_id"],
                "model_kind": manifest["model"]["model_kind"],
                "model_version": manifest["model"]["model_version"],
                "feature_version": manifest["feature_spec"]["feature_version"],
                "feature_dimension": manifest["feature_spec"]["dimension"],
                "evidence_level": manifest["evidence_level"],
                "deployable": manifest["deployable"],
                "streaming_eligible": manifest["streaming_eligible"],
                "forest_counts": manifest["forest"]["counts"],
                "source_weights_sha256": manifest["source"]["weights_sha256"],
            }
        )

    # Documented fixture bundles (hand-authored, marked fixture, never deployable).
    fixtures_root = root / "fixtures"
    if fixtures_root.exists():
        for fdir in sorted(fixtures_root.iterdir()):
            if not fdir.is_dir() or not (fdir / "manifest.json").exists():
                continue
            mbytes = (fdir / "manifest.json").read_bytes()
            fbytes = (fdir / "forest.json").read_bytes()
            m = json.loads(mbytes.decode("utf-8"))
            index_entries.append(
                {
                    "bundle_id": m["bundle_id"],
                    "path": f"fixtures/{fdir.name}",
                    "manifest_path": f"fixtures/{fdir.name}/manifest.json",
                    "manifest_sha256": sha256_bytes(mbytes),
                    "forest_sha256": sha256_bytes(fbytes),
                    "forest_bytes": len(fbytes),
                    "model_id": m["model"]["model_id"],
                    "model_kind": "fixed_tree_fixture",
                    "model_version": m["model"]["model_version"],
                    "feature_version": m["feature_spec"]["feature_version"],
                    "feature_dimension": m["feature_spec"]["dimension"],
                    "evidence_level": m["evidence_level"],
                    "deployable": False,
                    "streaming_eligible": False,
                    "fixture": True,
                    "forest_counts": m["forest"]["counts"],
                    "source_weights_sha256": None,
                }
            )

    index = {
        "schema_version": INDEX_SCHEMA,
        "owner": "A17",
        "delivery_version": EXPORTER_VERSION,
        "contract_version": CONTRACT_VERSION,
        "exported_at_utc": str((load_config().get("exported_at_utc") or EXPORTED_AT_DEFAULT)),
        "bundle_count": sum(1 for e in index_entries if not e.get("fixture")),
        "fixture_count": sum(1 for e in index_entries if e.get("fixture")),
        "exported_bundles": index_entries,
        "a05_unavailable": out["a05_unavailable"],
        "not_exported": [
            {
                "source": "models/A08/offline_baseline/1.0.0",
                "reason_code": "offline_lookahead_model_permanently_banned_from_t1",
                "reason": "future +2/+4-bin features (future_feature_offsets_present=true, streaming_eligible=false); offline comparison only",
            },
            {
                "source": "models/A08/causal_streaming/1.0.0/loso",
                "reason_code": "loso_evaluation_fold_not_deployment",
                "reason": "140 LOSO fold models are evaluation artifacts, not deployment_full",
            },
            {
                "source": "models/A10/deployment_backup/2.0.0/loso",
                "reason_code": "loso_evaluation_fold_not_deployment",
                "reason": "20 LOSO fold models are evaluation artifacts, not the frozen full deployment model",
            },
            {
                "source": "models/A10/given_segment/1.0.0 + models/A10/auto_segment/1.0.0",
                "reason_code": "offline_research_history_bin256_not_deployable",
                "reason": "deployable=false, history_bin256 / old feature profiles, not the frozen B5 whole-session model",
            },
            {
                "source": "models/A05/given_segment/1.0.0 + models/A05/auto_segment/1.0.0",
                "reason_code": "no_deployable_frozen_model",
                "reason": "all 126 A05 weights are offline research/backtest models (see a05_unavailable)",
            },
        ],
    }
    _write_json(root / "bundle_index.json", index)
    written.append("models/bundles/bundle_index.json")
    return {"index": index, "written": written}


def check_all() -> dict[str, Any]:
    """Recompute all bundles in memory and compare bytes with the on-disk files."""

    out = build_all()
    problems: list[dict[str, Any]] = []
    checked = 0
    for bundle in out["bundles"]:
        bid = bundle["bundle_id"]
        d = E / "models/bundles" / bid
        for name, obj in (("forest.json", bundle["forest"]), ("manifest.json", bundle["manifest"])):
            checked += 1
            p = d / name
            if not p.exists():
                problems.append({"bundle": bid, "file": name, "issue": "missing"})
                continue
            disk = p.read_bytes()
            want = json_bytes(obj)
            if disk != want:
                problems.append(
                    {"bundle": bid, "file": name, "issue": "byte_mismatch",
                     "disk_sha256": sha256_bytes(disk), "want_sha256": sha256_bytes(want)}
                )
        idx = json.loads((E / "models/bundles/bundle_index.json").read_text(encoding="utf-8"))
        entry = next((e for e in idx["exported_bundles"] if e["bundle_id"] == bid), None)
        if entry is None:
            problems.append({"bundle": bid, "issue": "missing_from_index"})
        else:
            mh = sha256_bytes((d / "manifest.json").read_bytes())
            if entry["manifest_sha256"] != mh:
                problems.append({"bundle": bid, "issue": "index_manifest_sha256_mismatch"})
    return {"checked": checked, "problems": problems, "ok": not problems}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A17 7A model bundle exporter")
    parser.add_argument("--write", action="store_true", help="write models/bundles/{bundle}/*")
    parser.add_argument("--check", action="store_true", help="recompute and compare with disk")
    args = parser.parse_args(argv)
    if not args.write and not args.check:
        print("nothing to do; pass --write and/or --check", file=sys.stderr)
        return 2
    if args.write:
        out = build_all()
        result = write_all(out)
        counts = [
            {
                "bundle_id": b["bundle_id"],
                "n_trees": b["manifest"]["forest"]["counts"]["n_trees"],
                "n_nodes": b["manifest"]["forest"]["counts"]["n_nodes"],
                "n_leaves": b["manifest"]["forest"]["counts"]["n_leaves"],
                "forest_sha256": b["manifest"]["forest"]["sha256"],
                "forest_bytes": b["manifest"]["forest"]["bytes"],
            }
            for b in out["bundles"]
        ]
        print(json.dumps({"written": result["written"], "bundles": counts}, ensure_ascii=False, indent=2))
    if args.check:
        r = check_all()
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
