#!/usr/bin/env python3
# ruff: noqa: E402  # local scripts insert E on sys.path before importing the package
"""Build A10 versioned config, root artifact manifest, feature-order and failure evidence.

This writes only configs/A10/, experiments/A10/, models/A10/.  It never reads
held-out labels or runs inference.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.classification.specs import (
    BIN_MS,
    CLASSES,
    DEPLOYMENT_MDF_PROFILE,
    EMG_SAMPLES_PER_BIN,
    FEATURE_SPECS,
    FLEX_BASELINE_SAMPLES,
    HISTORY_MDF_PROFILE,
    MODULE_VERSION,
    RELATIVE_DENOM_EPS,
)
from smartmuscle.classification.specs import (
    EMG_SAMPLE_STEP_MS,
    FLEX_SAMPLE_STEP_MS,
    IMU_SAMPLE_STEP_MS,
)

CONFIG_DIR = ROOT / "configs" / "A10"
CONFIG_PATH = CONFIG_DIR / "classification.v1.json"
EXPERIMENT_DIR = ROOT / "experiments" / "A10"
AUTO_MANIFEST = ROOT / "models" / "A10" / "auto_segment" / "1.0.0" / "manifest.json"
GIVEN_MANIFEST = ROOT / "models" / "A10" / "given_segment" / "1.0.0" / "manifest.json"
ROOT_MANIFEST = ROOT / "models" / "A10" / "manifest.json"
FEATURE_ORDERS_JSON = EXPERIMENT_DIR / "feature_orders.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def config_payload() -> dict[str, Any]:
    parameter_registry = {
        "imu_sample_step_ms": {"value": IMU_SAMPLE_STEP_MS, "unit": "ms", "source": "native IMU 100 Hz grid and task §2 ceil index", "validation_status": "task_frozen"},
        "emg_sample_step_ms": {"value": EMG_SAMPLE_STEP_MS, "unit": "ms", "source": "native EMG 500 Hz grid", "validation_status": "task_frozen"},
        "flex_sample_step_ms": {"value": FLEX_SAMPLE_STEP_MS, "unit": "ms", "source": "native FLEX 50 Hz grid", "validation_status": "task_frozen"},
        "bin_ms": {"value": BIN_MS, "unit": "ms", "source": "task §2 20 ms complete box", "validation_status": "task_frozen"},
        "emg_samples_per_bin": {"value": EMG_SAMPLES_PER_BIN, "unit": "samples", "source": "task §2 EMG 每 10 点 RMS", "validation_status": "task_frozen"},
        "flex_baseline_samples": {"value": FLEX_BASELINE_SAMPLES, "unit": "samples", "source": "task §2 首 250 点中位数", "validation_status": "task_frozen"},
        "relative_denominator_eps": {"value": RELATIVE_DENOM_EPS, "unit": "1", "source": "原脚本 relative(z)=mean/abs_mean+1e-8", "validation_status": "source_script_frozen"},
        "quarters": {"value": 4, "unit": "count", "source": "task §2 array_split 四段", "validation_status": "task_frozen"},
        "min_imu_samples_for_P": {"value": 4, "unit": "samples", "source": "task §3 少于四点不能产生完整 P", "validation_status": "task_frozen"},
        "min_20ms_bins_for_given_quarters": {"value": 4, "unit": "bins", "source": "same remainder rule applied to 20 ms bins", "validation_status": "task_frozen"},
        "random_forest_n_estimators": {"value": 100, "unit": "trees", "source": "task §2", "validation_status": "task_frozen"},
        "random_forest_max_features": {"value": "sqrt", "unit": "1", "source": "task §2", "validation_status": "task_frozen"},
        "random_forest_min_samples_leaf": {"value": 2, "unit": "samples", "source": "task §2", "validation_status": "task_frozen"},
        "random_forest_class_weight": {"value": "balanced_subsample", "unit": "1", "source": "task §2", "validation_status": "task_frozen"},
        "random_forest_random_state": {"value": 20261130, "unit": "1", "source": "task §2", "validation_status": "task_frozen"},
        "random_forest_n_jobs": {"value": 4, "unit": "workers", "source": "原脚本复算性能设置，不改变模型定义", "validation_status": "source_script_performance_only"},
        "historical_mdf_profile": {"value": HISTORY_MDF_PROFILE, "unit": "profile id", "source": "contracts/v1/mdf_profiles.json and task MDF section", "validation_status": "task_frozen"},
        "future_deployment_mdf_profile": {"value": DEPLOYMENT_MDF_PROFILE, "unit": "profile id", "source": "A07 batch-5 contract; NOT USED by batch-4 weights", "validation_status": "reserved_not_available"},
        "probability_abstention_threshold": {"value": None, "unit": "1", "source": "not specified by task or historical script", "validation_status": "not_defined_no_confidence_abstention"},
        "electromechanical_level_bins": {"value": 10, "unit": "bins", "source": "A10 diagnostic operationalization for the task's 同形变水平 request", "validation_status": "example_not_frozen_not_a_classifier_feature"},
    }
    return {
        "schema_version": "a10.classification_config.v1",
        "config_version": "A10-CFG-B4-R1",
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "status": "fourth_batch_research_and_interface_candidate_not_frozen_deployment",
        "class_order": list(CLASSES),
        "class_index_0based": {label: index for index, label in enumerate(CLASSES)},
        "parameter_registry": parameter_registry,
        "feature_specs": {name: spec.card_dict() for name, spec in FEATURE_SPECS.items()},
        "mdf_profiles": {
            "contract_reference": "contracts/v1/mdf_profiles.json",
            "contract_reference_sha256": sha256_file(ROOT / "contracts" / "v1" / "mdf_profiles.json"),
            "interchangeable": False,
            "history_bin256": {
                "used_by": ["L", "R (no MDF value used; grouped in history family)", "LR"],
                "feature_scope": "rep",
                "sampling_rate_hz": 500.0,
                "window_type": "hann",
                "window_samples": 256,
                "overlap_samples": 128,
                "band_hz": [20.0, 210.0],
                "algorithm_version": "history_bin256",
                "source": "historical per-rep table RMS/MDF; read-only ablation",
            },
            "welch_v04": {
                "used_by": ["EMG_FLEX_WS reserved deployment backup only (no batch-4 weights)"],
                "feature_scope": "whole_session",
                "sampling_rate_hz": 500.0,
                "window_type": "hann_periodic",
                "window_samples": 256,
                "overlap_samples": 128,
                "band_hz": [20.0, 210.0],
                "algorithm_version": "welch_v04",
                "source": "A07 batch-5 whole prediction interval, not phase MDF average, not table RMS/MDF",
                "validation_status": "reserved_not_available",
            },
            "app_legacy": {"validation_status": "out_of_scope_not_used_no_numerical_comparison"},
        },
        "route_policy": [
            {"priority": 1, "profile": "BP", "path": "imu9_bp", "condition": "imu_available and imu_axes==9 and mag_valid and BP model supplied", "features": "B(19)+P(24)"},
            {"priority": 2, "profile": "SP", "path": "imu6_sp", "condition": "imu_available and SP model supplied and (not mag_valid or BP missing or only six axes physically supplied)", "features": "S(13)+P(24)"},
            {"priority": 3, "profile": "EMG_FLEX_WS", "path": "emg_flex_whole_session", "condition": "not imu_available, emg+flex present, flex_calibrated is true, emg_artifact false, future EMG_FLEX_WS model supplied AND a07_feature_provider supplied", "features": "reserved 14-d whole-session contract", "validation_status": "reserved_not_available_batch4"},
        ],
        "routing_guards": {
            "missing_gate_defaults": {"mag_valid": False, "flex_calibrated": False, "emg_artifact": False},
            "forbid_fallback": ["historical L/LR is never selected by classify_rep", "EMG_FLEX_WS is a distinct key; old LR weights under that key fail model_profile_mismatch"],
            "a06_review": {"policy": "advisory_only_not_applied_in_batch4", "conflict_flag": "a06_review_conflict"},
            "missing_data": "return ClassificationResult(status='unavailable', predicted_class=None, reason=stable_code); never guess a class",
        },
        "given_segment_history": {
            "scope": "rep",
            "window": "table start_ms to pause_start_ms for historical reproduction (the given activity window)",
            "emg": "ten 500 Hz samples squared-mean square-root = 20 ms RMS boxes from session start",
            "flex": "session FLEX minus median(first 250 samples), then complete 20 ms bins floor/ceil in interval",
            "L": "table RMS uV, table MDF Hz, FLEX P10/P50/P90/P100 ADC (6)",
            "R": "four array_split quarter means of EMG and FLEX divided by each whole-window mean absolute value + 1e-8 (8)",
            "forbidden_X": "global correlation features are excluded and never part of the 14-d model",
            "artifact_handling": "historical ablation includes all 3,173 given reps (57 flagged); deployment gate refuses emg_artifact",
            "missing_mdf_or_low_amplitude": "reject with mdf_unavailable/mdf_profile_mismatch or low_signal_amplitude; do not fill zero or use another unvalidated model",
            "deployment_eligible": False,
        },
        "future_a07_whole_session": {
            "model_key": "EMG_FLEX_WS",
            "feature_id": FEATURE_SPECS["EMG_FLEX_WS"].feature_id,
            "feature_version": FEATURE_SPECS["EMG_FLEX_WS"].feature_version,
            "required_feature_scope": "whole_session",
            "required_mdf_profile": "welch_v04",
            "required_dimension": 14,
            "retrain_when": "batch 5: after A07 whole-session prediction-interval features are actually delivered",
            "current_weights": False,
            "reason": "no A07 implementation or whole-session deployment features available in batch 4",
        },
        "diagnostics": {
            "electromechanical": {
                "bin_ms": 20.0,
                "peak": "first argmax of EMG RMS versus first argmax of baseline-subtracted FLEX in the same bins",
                "peak_time_convention": "nominal 20 ms bin start; 20 ms resolution, no sub-bin latency inference",
                "loading_release": "loading <= first FLEX peak; release > peak; compare EMG RMS at same equal-width FLEX level bins",
                "n_level_bins": 10,
                "added_to_14d_vector": False,
                "validation_status": "example_not_frozen_exploratory_only",
            },
            "drift": {
                "within_session_class_switch_rate": "adjacent predicted segments with class change / adjacent pairs in same exercise session",
                "class_distribution_total_variation_vs_train": "0.5 * sum |predicted class proportion - training plan label proportion|",
                "validation_status": "diagnostic_only_no_frozen_threshold",
            },
        },
        "confidence_policy": "confidence = max predict_proba (uncalibrated); no confidence threshold is invented or applied in batch 4",
        "data_policy": "inference accepts only numeric rep times + signals + explicit availability + supplied models; labels, file paths, plan boundaries are never read",
        "contract_inputs_sha256": {
            "contracts/v1/INTERFACES.md": sha256_file(ROOT / "contracts" / "v1" / "INTERFACES.md"),
            "contracts/v1/OBJECT_DICTIONARY.md": sha256_file(ROOT / "contracts" / "v1" / "OBJECT_DICTIONARY.md"),
            "contracts/v1/mdf_profiles.json": sha256_file(ROOT / "contracts" / "v1" / "mdf_profiles.json"),
            "contracts/v1/schema/contract.schema.json": sha256_file(ROOT / "contracts" / "v1" / "schema" / "contract.schema.json"),
        },
    }


def feature_orders_payload() -> dict[str, Any]:
    return {
        "schema_version": "a10.feature_orders.v1",
        "module_version": MODULE_VERSION,
        "note": "Model prediction never reorders features; names/units/version are checked exactly.",
        "profiles": {name: spec.card_dict() for name, spec in FEATURE_SPECS.items()},
    }


def minimal_failures_payload() -> dict[str, Any]:
    return {
        "schema_version": "a10.minimal_failures.v1",
        "module_version": MODULE_VERSION,
        "unexpected_failures": [],
        "note": "A10's delivered tests pass; below are intentional negative controls with actual stable result codes. No sample or label was removed to make metrics pass.",
        "expected_rejections": [
            {"id": "A10-01-short-P", "minimal_input": "3 IMU rows, [0,30) ms, profile=P/BP/SP", "expected": "reject", "actual_code": "too_few_imu_samples_for_quarters", "test": "tests/unit/A10/test_a10_features.py::test_fewer_than_four_imu_rows_cannot_produce_full_P"},
            {"id": "A10-02-six-axis-BP", "minimal_input": "6-axis IMU, profile=BP", "expected": "reject", "actual_code": "magnetic_axes_missing", "test": "tests/unit/A10/test_a10_features.py::test_six_axis_signals_route_to_s_sp_and_nine_axis_requirement_is_explicit"},
            {"id": "A10-03-order", "minimal_input": "BP FeatureVector with names+units+values reversed", "expected": "reject", "actual_code": "model_feature_contract_mismatch:names.order", "test": "tests/unit/A10/test_a10_models.py::test_feature_order_and_missing_column_are_rejected_not_repaired"},
            {"id": "A10-04-new-mdf", "minimal_input": "historical LR 14-d model + EMG_FLEX_WS welch_v04 whole_session FeatureVector", "expected": "reject", "actual_code": "model_feature_contract_mismatch:mdf_profile", "test": "tests/unit/A10/test_a10_models.py::test_historical_14d_model_rejects_new_welch_v04_whole_session_features"},
            {"id": "A10-05-no-mdf", "minimal_input": "historical_given_stats has RMS only", "expected": "reject", "actual_code": "mdf_unavailable", "test": "tests/unit/A10/test_a10_features.py::test_low_amplitude_and_missing_or_incompatible_mdf_are_rejected"},
            {"id": "A10-06-low-emg", "minimal_input": "given window with EMG all zero, FLEX non-flat", "expected": "reject", "actual_code": "low_signal_amplitude", "test": "tests/unit/A10/test_a10_features.py::test_low_amplitude_and_missing_or_incompatible_mdf_are_rejected"},
            {"id": "A10-07-uncalibrated", "minimal_input": "no IMU, EMG+FLEX present, flex_calibrated=False", "expected": "unavailable", "actual_code": "flex_uncalibrated", "test": "tests/unit/A10/test_a10_routing.py::test_no_imu_gates_disable_uncalibrated_flex_or_artifact_emg"},
            {"id": "A10-08-artifact", "minimal_input": "no IMU, EMG+FLEX present, flex_calibrated=True, emg_artifact=True", "expected": "unavailable", "actual_code": "emg_artifact", "test": "tests/unit/A10/test_a10_routing.py::test_no_imu_gates_disable_uncalibrated_flex_or_artifact_emg"},
            {"id": "A10-09-old-backup", "minimal_input": "no IMU, supply only models={'LR': historical_lr}, a07_feature_provider valid", "expected": "unavailable, no fallback", "actual_code": "deployment_backup_model_unavailable", "test": "tests/unit/A10/test_a10_routing.py::test_no_imu_reserved_route_never_falls_back_to_historical_lr"},
            {"id": "A10-10-no-a07", "minimal_input": "no IMU, future EMG_FLEX_WS model present, no a07_feature_provider", "expected": "unavailable", "actual_code": "a07_whole_session_features_unavailable", "test": "tests/unit/A10/test_a10_routing.py::test_no_imu_reserved_route_never_falls_back_to_historical_lr"},
        ],
    }


def acceptance_map() -> dict[str, Any]:
    return {
        "schema_version": "a10.acceptance_map.v1",
        "module_version": MODULE_VERSION,
        "items": [
            {"task_item": "A10-01 non-multiple-of-4 remainder / outer-quarter swap / <4 no P", "status": "passed", "tests": ["tests/unit/A10/test_a10_features.py"]},
            {"task_item": "A10-02 nine->six->no-IMU routing / wrong feature order / missing col / no label-path read / class dictionary probability column", "status": "passed (no-IMU actual weights reserved)", "tests": ["tests/unit/A10/test_a10_routing.py", "tests/unit/A10/test_a10_models.py"]},
            {"task_item": "A10-03 historical BP split 3052/3106; joint F1 denominator 3173+3139; given 14d 73.34%", "status": "passed", "tests": ["tests/unit/A10/test_a10_historical_evidence.py"], "evidence": ["experiments/A10/historical_auto_metrics.json", "experiments/A10/historical_given_metrics.json"]},
            {"task_item": "A10-04 historical 14d model rejects new welch_v04; batch-5 retrain not run", "status": "passed rejection; batch-5 blocked on A07", "tests": ["tests/unit/A10/test_a10_models.py::test_historical_14d_model_rejects_new_welch_v04_whole_session_features"], "not_run": ["batch-5 A07 whole-session retrain", "A06/A07 net-benefit re-evaluation"]},
            {"task_item": "stateful duplicate/session switch/stream reset/out-of-order", "status": "not applicable: A10 entry is pure/stateless; replay equality tests passed", "tests": ["tests/unit/A10/test_a10_routing.py::test_pure_replay_order_duplicate_session_switch_and_reset_are_not_applicable"]},
            {"task_item": "artifacts per mode/version/fold and manifests/digests", "status": "passed", "tests": ["tests/unit/A10/test_a10_artifacts.py"]},
            {"task_item": "A11 predicted_class interface", "status": "passed", "tests": ["tests/unit/A10/test_a10_public_api.py", "tests/unit/A10/test_a10_routing.py::test_a11_category_interface_and_unavailable_never_returns_a_guessed_class"], "entry": "smartmuscle.classification.classify_for_a11"},
        ],
    }


def main() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    write_json(CONFIG_PATH, config_payload())
    config_sha = sha256_file(CONFIG_PATH)
    write_json(FEATURE_ORDERS_JSON, feature_orders_payload())
    write_json(EXPERIMENT_DIR / "minimal_failures.json", minimal_failures_payload())
    write_json(EXPERIMENT_DIR / "acceptance_map.json", acceptance_map())

    for manifest_path in (AUTO_MANIFEST, GIVEN_MANIFEST):
        manifest = read_json(manifest_path)
        manifest["config"] = {
            "path": "configs/A10/classification.v1.json",
            "sha256": config_sha,
            "config_version": "A10-CFG-B4-R1",
        }
        manifest["feature_orders_file"] = {
            "path": "experiments/A10/feature_orders.json",
            "sha256": sha256_file(FEATURE_ORDERS_JSON),
        }
        write_json(manifest_path, manifest)

    auto = read_json(AUTO_MANIFEST)
    given = read_json(GIVEN_MANIFEST)
    root_manifest = {
        "schema_version": "a10.model_root_manifest.v1",
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "config": {"path": "configs/A10/classification.v1.json", "sha256": config_sha, "config_version": "A10-CFG-B4-R1"},
        "model_count": auto["model_count"] + given["model_count"],
        "families": {
            "auto_segment_imu": {
                "manifest": "models/A10/auto_segment/1.0.0/manifest.json",
                "sha256": sha256_file(AUTO_MANIFEST),
                "models": auto["model_count"],
                "modes": ["B", "BP", "SP"],
                "loso_models": auto["loso_model_count"],
                "full_models": auto["full_model_count"],
                "fold_rule": auto["training"]["fold_rule"],
                "seed": auto["training"]["seed"],
                "feature_orders": "experiments/A10/feature_orders.json",
            },
            "given_segment_historical": {
                "manifest": "models/A10/given_segment/1.0.0/manifest.json",
                "sha256": sha256_file(GIVEN_MANIFEST),
                "models": given["model_count"],
                "modes": ["L", "LR"],
                "loso_models": given["loso_model_count"],
                "full_models": given["full_model_count"],
                "fold_rule": given["training"]["fold_rule"],
                "seed": given["training"]["seed"],
                "deployable": False,
                "mdf_profile": "history_bin256",
                "feature_scope": "rep",
            },
        },
        "deployment_backup": {
            "available": False,
            "key": "EMG_FLEX_WS",
            "reason": "batch 4 reserves the A07 whole-session injection point; retrain and freeze only after batch-5 A07 features arrive",
        },
        "public_entries": [
            "train_classifier",
            "extract_features",
            "classify_rep",
            "classify_for_a11",
            "classify_historical_given",
        ],
        "evidence": {
            "historical_auto_metrics": "experiments/A10/historical_auto_metrics.json",
            "historical_given_metrics": "experiments/A10/historical_given_metrics.json",
            "a09_actual_prediction_segments": "experiments/A10/a09_actual_prediction_segments.json",
            "minimal_failures": "experiments/A10/minimal_failures.json",
            "acceptance_map": "experiments/A10/acceptance_map.json",
            "config": "configs/A10/classification.v1.json",
            "module_doc": "docs/modules/A10.md",
            "handoff": "reports/handoff/A10_交接报告.md",
        },
        "notes": [
            "No A10 deployment backup weights are present; only historical given-segment L/LR and auto-segment B/BP/SP historical/full-fit candidates exist.",
            "Full-fit auto models are in-sample interface candidates, not deployment validation; B/BP/SP have no MDF dependency and therefore no A01 model_manifest enum value.",
            "Historical LR/L models have A01-valid model_manifest records with history_bin256 and feature_scope=rep; they are never deployable whole-session backups.",
        ],
    }
    write_json(ROOT_MANIFEST, root_manifest)
    print(json.dumps({"config_sha256": config_sha, "root_manifest_sha256": sha256_file(ROOT_MANIFEST)}, indent=2))


if __name__ == "__main__":
    main()
