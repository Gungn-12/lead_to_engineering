#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""Build batch-5 config v2, end-side input contract and frozen model manifests.

The batch-4 root manifest/config and family manifests are immutable historical
snapshots.  This script leaves them untouched and writes a new lineage:
- configs/A10/classification.v2.json
- models/A10/end_side_input_contract.v1.json
- adds config/end-contract/version metadata to the *new* deployment family manifest
- models/A10/manifest.v2.json (all three families, total 126 models)
- models/A10/FREEZE-B5-R1.json (hash-pinned frozen artifact list)
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.classification import get_feature_spec

BATCH = ROOT / "experiments" / "A10" / "batch5"
CONFIG_V1 = ROOT / "configs" / "A10" / "classification.v1.json"
CONFIG_V2 = ROOT / "configs" / "A10" / "classification.v2.json"
OLD_ROOT_SNAPSHOT = BATCH / "batch4_root_manifest.snapshot.json"
ROOT_MANIFEST = ROOT / "models" / "A10" / "manifest.v2.json"
FAMILY = ROOT / "models" / "A10" / "deployment_backup" / "2.0.0" / "manifest.json"
FULL_CARD = ROOT / "models" / "A10" / "deployment_backup" / "2.0.0" / "full" / "EMG_FLEX_WS" / "card.json"
END_CONTRACT = ROOT / "models" / "A10" / "end_side_input_contract.v1.json"
FREEZE = ROOT / "models" / "A10" / "FREEZE-B5-R1.json"
METRICS = BATCH / "deployment_backup_metrics.json"
A06_METRICS = BATCH / "a06_review_integration_metrics.json"
TRAINING_AUDIT = BATCH / "training_audit.json"
COVERAGE = BATCH / "a07_whole_session_feature_coverage.json"
SAMPLE_PARITY = BATCH / "a07_sample_provider_parity.json"
NO_IMU = BATCH / "a09_no_imu_emg_flex_segments.json"
PLAN_FEATURES = BATCH / "emg_flex_ws_features_plan.csv"
NOIMU_FEATURES = BATCH / "emg_flex_ws_features_no_imu.csv"
FREEZE_ID = "A10-FREEZE-B5-R1"
CONFIG_VERSION = "A10-CFG-B5-R1"
MODULE_VERSION = "A10-B5-R1"


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            d.update(block)
    return d.hexdigest()


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_end_contract() -> dict[str, Any]:
    spec = get_feature_spec("EMG_FLEX_WS")
    card = load(FULL_CARD)
    return {
        "schema_version": "a10.end_side_input_contract.v1",
        "contract_version": "1.0.0",
        "module_version": MODULE_VERSION,
        "model_version": card["model_version"],
        "status": "FROZEN_REFERENCE_CONTRACT_FOR_A17_PORT_NOT_END_SIDE_IMPLEMENTED",
        "scope": "EMG_FLEX_WS 14-dimensional no-IMU deployment backup only; not the IMU BP/SP route",
        "model_family_manifest": str(FAMILY.relative_to(ROOT)),
        "full_deployment_model": {
            "card": str(FULL_CARD.relative_to(ROOT)),
            "model_id": card["model_id"],
            "model_version": card["model_version"],
            "weights_sha256": card["weights_sha256"],
            "classes_probability_order": card["classes"],
            "ensemble": "sklearn RandomForestClassifier, 100 trees",
            "preprocessing_or_scaler": "none; pass the 14 raw values in exact order below",
            "decision": "argmax predict_proba; first class in classes order on a tie; no confidence/abstention threshold",
        },
        "feature_provider_reference": {
            "python_entry": "smartmuscle.emg_features.whole_session_features",
            "package_version": "A07-B5-R1",
            "scope": "single effective repetition interval [rep.start_ms,rep.end_ms), not a phase average and not the whole multi-rep session",
            "feature_id": spec.feature_id,
            "feature_version": spec.feature_version,
            "feature_scope": spec.feature_scope,
            "mdf_profile": spec.mdf_profile,
            "branch": spec.branch,
            "sampling_rate_hz": spec.sampling_rate_hz,
            "window_type": spec.window_type,
            "window_samples": spec.window_samples,
            "overlap_samples": spec.overlap_samples,
            "band_hz": list(spec.band_hz),
            "algorithm_version": spec.algorithm_version,
            "feature_dimension": len(spec.names),
            "names_and_units_in_order": [{"name": n, "unit": u} for n, u in zip(spec.names, spec.units)],
            "not_compatible_with": ["history_bin256", "app_legacy", "any phase-scope or L/LR batch-4 weights"],
        },
        "runtime_inputs": {
            "rep": {"required": ["start_ms", "end_ms"], "unit": "session milliseconds", "interval": "[start_ms,end_ms)", "must_satisfy": "0 <= start_ms < end_ms", "optional_ids": ["rep_id", "set_id", "session_id"]},
            "emg": {"shape": "1-D full-session native array", "sampling_rate_hz": 500.0, "sample_step_ms": 2.0, "unit": "uV", "origin": "index 0 is session t=0; no per-rep reset/rebase", "must_be_finite": True, "optional_t_ms": "if present must equal arange(N)*2 ms", "window_rule": "i0=ceil(start_ms/2 - 1e-9), i1=ceil(end_ms/2 - 1e-9); raw_emg = emg[i0:i1]"},
            "flex": {"shape": "1-D full-session native array", "sampling_rate_hz": 50.0, "sample_step_ms": 20.0, "unit": "ADC code (raw)", "origin": "index 0 is session t=0", "must_be_finite": True, "optional_t_ms": "if present must equal arange(N)*20 ms", "baseline": "median(flex[:250]) from session start", "window_rule": "lo=ceil(start_ms/20 - 1e-9), hi=floor(end_ms/20 + 1e-9); w=flex[lo:hi]-baseline"},
            "unsupported_or_forbidden_inference_inputs": ["IMU", "exercise", "label", "subject", "fold", "plan boundary as a feature value", "file paths for class leakage", "phase MDF", "historical table RMS/MDF", "cross-channel global correlations"],
            "availability_gates": {"imu_available": False, "emg_available": True, "flex_available": True, "flex_calibrated": True, "emg_artifact": False},
        },
        "computation": {
            "feature_0_emg_rms_uV": "sqrt(mean(raw_emg^2)) over the ceil-aligned EMG slice",
            "feature_1_emg_mdf_Hz": "A07 welch_v04 on raw_emg: 500 Hz, 256-point periodic Hann, 128 step, per-window demean, averaged one-sided PSD; endpoints 20/60/120/210 Hz linearly inserted, trapezoid integration, linear interpolation between adjacent cumulative points at half total; reject window_too_short/zero_power/low_power",
            "features_2_5_flex_percentiles_ADC": "np.percentile(w,[10,50,90,100]) on the 20 ms-aligned complete boxes in the interval",
            "flex_20ms_alignment": "complete boxes lo..hi from the full session grid; n_bins=hi-lo must be >=4 and enough EMG/FLEX samples must exist; trailing incomplete boxes ignored",
            "features_6_9_emg_rel_mean_q1_q4": "array_split(u,4) mean per quarter divided by mean(abs(u))+1e-8, where u= RMS of each complete 20 ms box of raw EMG (ten 500 Hz samples per box) in the same lo..hi range",
            "features_10_13_flex_rel_mean_q1_q4": "array_split(w,4) mean per quarter divided by mean(abs(w))+1e-8",
            "relative_epsilon": 1e-8,
            "refuse_if_mean_abs_below_epsilon": True,
            "global_correlation_features": "not computed, not accepted, not part of vector",
            "reference_python": "smartmuscle/emg_features/whole_session.py A07-B5-R1; compare against experiments/A07/samples/a10_whole_session_feature_sample.v1.json and experiments/A10/batch5/a07_sample_provider_parity.json",
        },
        "model_input_vector": {"dimension": 14, "order": list(spec.names), "units": list(spec.units), "order_must_not_change": True},
        "missing_and_error_behavior": {
            "pattern": "return unavailable with a stable reason code; predicted_class must be null",
            "feature_codes": ["window_too_short", "zero_power", "low_power", "low_signal_amplitude", "flex_signal_unavailable", "emg_signal_unavailable", "flex_baseline_too_short", "emg_window_out_of_bounds", "flex_window_out_of_bounds", "too_few_20ms_bins_for_quarters", "non_native_time_grid", "invalid_rep_interval"],
            "route_gates": ["emg_artifact", "flex_uncalibrated", "deployment_backup_model_unavailable"],
            "fallback_forbidden": "Do not use historical L/LR/history_bin256 weights or a phase MDF average when the whole-session feature path is unavailable.",
        },
        "state_reset_and_ordering": {
            "python_entry_state": "stateless pure calls; no reset required",
            "caller_owned": "A00/A09 message dedupe, session/stream reset and revision ordering; A10 has no module-level cache",
            "thread_safety": "pure per-rep evaluation with an immutable trained forest; the same full-session arrays must be visible for the call (offline batch contract, not a causal streaming promise)",
        },
        "port_acceptance_for_A17": {
            "required_checks": ["bit-exact feature values to documented tolerance (prefer exact float64 for pure arithmetic where practical)", "same class order and probability columns", "argmax parity and unavailable parity on short/low-power/low-amplitude cases", "reject old history_bin256 vectors"],
            "reference_fixed_sample": "experiments/A07/samples/a10_whole_session_feature_sample.v1.json",
            "reference_provider_parity": "experiments/A10/batch5/a07_sample_provider_parity.json",
            "model_family_manifest": str(FAMILY.relative_to(ROOT)),
            "train_metrics_do_not_claim_end_side": True,
        },
        "end_side_status": {"implemented_in_A10": False, "js_bundle_exported": False, "end_side_test": "not_run", "owner": "A17 for export/adapter; A10 provides frozen contract and source weights only"},
    }


def main() -> None:
    frozen_at = datetime.now(timezone.utc).isoformat()
    end = build_end_contract()
    write(END_CONTRACT, end)
    end_sha = sha256(END_CONTRACT)

    # Config v2 is derived from the immutable v1 content, with batch-5 facts
    # updated rather than silently rewriting the historical version.
    cfg = load(CONFIG_V1)
    cfg["config_version"] = CONFIG_VERSION
    cfg["module_version"] = MODULE_VERSION
    cfg["status"] = "fifth_batch_frozen_deployment_backup_with_a07_whole_session_features"
    cfg["parameter_registry"]["deployment_backup_model_version"] = {"value": "2.0.0", "unit": "semver", "source": "A10 batch-5 retrain", "validation_status": "frozen_for_batch5"}
    cfg["parameter_registry"]["deployment_backup_training_rows"] = {"value": 3125, "unit": "segments", "source": "A09-split no-IMU EMG+FLEX OOF predicted intervals", "validation_status": "observed_training_set_size"}
    cfg["parameter_registry"]["deployment_backup_training_seed"] = {"value": 20261130, "unit": "1", "source": "task-frozen RF seed", "validation_status": "task_frozen"}
    for entry in cfg["route_policy"]:
        if entry["profile"] == "EMG_FLEX_WS":
            entry["condition"] = "not imu_available, emg+flex present, flex_calibrated true, emg_artifact false AND frozen EMG_FLEX_WS model supplied; A07 whole_session_features is the default provider or may be explicitly injected"
            entry["validation_status"] = "frozen_available_batch5_after_gates"
    cfg["routing_guards"]["a06_review"] = {
        "policy": "batch5_read_evidence_keep_primary_always; negative historical gain, no independent positive-gain acceptance",
        "read_fields": ["status", "reason", "class_conflict", "pose_class", "recommended_class", "eligible", "override_enabled", "policy_version", "gain_report", "evidence"],
        "conflict_flag": "a06_review_conflict",
        "override_applied": False,
    }
    cfg["deployment_backup"] = {
        "available": True,
        "status": "FROZEN_BATCH5",
        "freeze_id": FREEZE_ID,
        "model_version": "2.0.0",
        "model_family": "deployment_backup_emg_flex_whole_session",
        "family_manifest": str(FAMILY.relative_to(ROOT)),
        "end_side_input_contract": {"path": str(END_CONTRACT.relative_to(ROOT)), "sha256": end_sha},
        "training_run_id": "A10-B5-EMGWS-OOF-20261221",
        "feature_version": get_feature_spec("EMG_FLEX_WS").feature_version,
        "mdf_profile": "welch_v04",
        "feature_scope": "whole_session",
        "weights_sha256_full": load(FULL_CARD)["weights_sha256"],
        "training_data": "3125 A09-split no-IMU EMG+FLEX OOF predicted intervals; A07 whole_session_features for train and inference; not historical table"
    }
    cfg["a06_review_integration"] = {
        "status": "integrated_advisory_only_override_never_applied",
        "a06_version": "A06-B5-R1",
        "a06_historical_gain_report": "experiments/A06/historical_gain_report.json",
        "a10_integration_metrics": str(A06_METRICS.relative_to(ROOT)),
        "historical_folds_positive_gain": 0,
        "historical_reviewable": 1239,
        "historical_candidate_pose_conflicts_flagged": 428,
        "override_applied": 0,
        "rule": "A10 reads full PoseReview fields and flags class_conflict/pose_class mismatch; keeps primary class because A06's delivered historical same-fold report is negative and independent acceptance has not occurred.",
    }
    cfg["a07_whole_session_integration"] = {
        "status": "delivered_and_retrained_batch5",
        "provider": "smartmuscle.emg_features.whole_session_features",
        "a07_version": "A07-B5-R1",
        "weights_available": True,
        "model_family_manifest": str(FAMILY.relative_to(ROOT)),
        "retrain_evidence": str(METRICS.relative_to(ROOT)),
        "coverage_evidence": str(COVERAGE.relative_to(ROOT)),
        "end_side_input_contract": {"path": str(END_CONTRACT.relative_to(ROOT)), "sha256": end_sha},
        "legacy_v1_preserved": "configs/A10/classification.v1.json",
    }
    # Keep the v1 compatibility keys but make their present-day truth explicit.
    cfg.pop("future_a07_whole_session", None)
    cfg["previous_config_version"] = "A10-CFG-B4-R1"
    write(CONFIG_V2, cfg)
    config_sha = sha256(CONFIG_V2)

    family = load(FAMILY)
    family["module_version"] = MODULE_VERSION
    family["status"] = "FROZEN_BATCH5"
    family["frozen_at_utc"] = frozen_at
    family["config"] = {"path": str(CONFIG_V2.relative_to(ROOT)), "sha256": config_sha, "config_version": CONFIG_VERSION}
    family["end_side_input_contract"] = {"path": str(END_CONTRACT.relative_to(ROOT)), "sha256": end_sha}
    family["evaluation"]["a06_review_integration"] = str(A06_METRICS.relative_to(ROOT))
    family["freeze_record"] = str(FREEZE.relative_to(ROOT))
    # Add a final cross-link to the frozen full card (already in entries).
    family["full_deployment_card"] = {
        "path": str(FULL_CARD.relative_to(ROOT)),
        "model_id": load(FULL_CARD)["model_id"],
        "model_version": load(FULL_CARD)["model_version"],
        "weights_sha256": load(FULL_CARD)["weights_sha256"],
    }
    write(FAMILY, family)
    family_sha = sha256(FAMILY)

    old_root = load(OLD_ROOT_SNAPSHOT)
    total = int(old_root["model_count"]) + int(family["model_count"])
    assert total == 126
    root = {
        "schema_version": "a10.model_root_manifest.v2",
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "generated_utc": frozen_at,
        "freeze": {"freeze_id": FREEZE_ID, "status": "frozen", "record": str(FREEZE.relative_to(ROOT)), "scope": "new batch-5 deployment_backup/2.0.0 weights plus config/feature contract; previous v1 families remain unchanged historical artifacts"},
        "previous_root_manifest_snapshot": {"path": str(OLD_ROOT_SNAPSHOT.relative_to(ROOT)), "sha256": sha256(OLD_ROOT_SNAPSHOT), "note": "batch-4 root manifest and all its source models are retained unchanged; batch-4 A18 audit still reads models/A10/manifest.json"},
        "canonical_root_manifest": str(ROOT_MANIFEST.relative_to(ROOT)),
        "config": {"path": str(CONFIG_V2.relative_to(ROOT)), "sha256": config_sha, "config_version": CONFIG_VERSION},
        "model_count": total,
        "families": {
            **copy.deepcopy(old_root["families"]),
            "deployment_backup_emg_flex_whole_session": {
                "manifest": str(FAMILY.relative_to(ROOT)),
                "sha256": family_sha,
                "models": int(family["model_count"]),
                "modes": ["EMG_FLEX_WS"],
                "loso_models": int(family["loso_model_count"]),
                "full_models": int(family["full_model_count"]),
                "fold_rule": family["training"]["fold_rule"],
                "seed": family["training"]["seed"],
                "status": "FROZEN_BATCH5",
                "deployable": True,
                "model_version": "2.0.0",
                "feature_version": family["feature_spec"]["feature_version"],
                "mdf_profile": "welch_v04",
                "feature_scope": "whole_session",
                "end_side_input_contract": {"path": str(END_CONTRACT.relative_to(ROOT)), "sha256": end_sha},
            },
        },
        "deployment_backup": {
            "available": True,
            "status": "FROZEN_BATCH5",
            "freeze_id": FREEZE_ID,
            "model_version": "2.0.0",
            "key": "EMG_FLEX_WS",
            "family_manifest": str(FAMILY.relative_to(ROOT)),
            "full_card": str(FULL_CARD.relative_to(ROOT)),
            "feature_version": family["feature_spec"]["feature_version"],
            "mdf_profile": "welch_v04",
            "feature_scope": "whole_session",
            "provider_default": "smartmuscle.emg_features.whole_session_features (A07-B5-R1)",
            "weights_reused_from_previous_versions": False,
            "end_side_input_contract": {"path": str(END_CONTRACT.relative_to(ROOT)), "sha256": end_sha},
        },
        "public_entries": old_root["public_entries"] + ["load_classifier_model", "apply_a06_review", "default_a07_feature_provider"],
        "evidence": {
            **old_root.get("evidence", {}),
            "deployment_backup_metrics": str(METRICS.relative_to(ROOT)),
            "a06_review_integration_metrics": str(A06_METRICS.relative_to(ROOT)),
            "a07_whole_session_feature_coverage": str(COVERAGE.relative_to(ROOT)),
            "training_audit": str(TRAINING_AUDIT.relative_to(ROOT)),
            "end_side_input_contract": str(END_CONTRACT.relative_to(ROOT)),
            "no_imu_segments": str(NO_IMU.relative_to(ROOT)),
            "freeze_record": str(FREEZE.relative_to(ROOT)),
        },
        "notes": [
            "models/A10/manifest.json is the immutable batch-4 root manifest read by the batch-4 A18 audit; current batch-5 users must read models/A10/manifest.v2.json.",
            "The previous 105 models remain unchanged and are not replaced by the new 21 deployment backup models.",
            "Batch-5 config is configs/A10/classification.v2.json; classification.v1.json remains the historical batch-4 record.",
            "Frozen deployment backup uses A07 whole-session welch_v04 features on no-IMU EMG+FLEX OOF predicted intervals; it never uses historical table RMS/MDF or batch-4 L/LR weights.",
            "A06 review evidence is read and conflict-flagged but never overrides A10's primary class; A06's delivered same-fold gain is negative.",
            "No end-side JS are implemented in A10; end_side_input_contract.v1.json is the frozen contract handed to A17.",
        ],
    }
    write(ROOT_MANIFEST, root)
    root_sha = sha256(ROOT_MANIFEST)

    critical_paths = [FAMILY, CONFIG_V2, END_CONTRACT, ROOT_MANIFEST, METRICS, A06_METRICS, TRAINING_AUDIT, COVERAGE, SAMPLE_PARITY, NO_IMU, PLAN_FEATURES, NOIMU_FEATURES]
    critical_paths += [FULL_CARD, FULL_CARD.parent / "model.joblib"]
    for entry in family["entries"]:
        if entry["role"] == "loso":
            critical_paths.extend([ROOT / entry["weights"], ROOT / entry["card"]])
    entries = []
    for p in critical_paths:
        if not p.is_file():
            raise FileNotFoundError(p)
        entries.append({"path": str(p.relative_to(ROOT)), "sha256": sha256(p), "bytes": p.stat().st_size})
    freeze = {
        "schema_version": "a10.freeze_manifest.v1",
        "freeze_id": FREEZE_ID,
        "status": "FROZEN",
        "frozen_at_utc": frozen_at,
        "module_version": MODULE_VERSION,
        "contract_version": "1.0.0",
        "config": {"path": str(CONFIG_V2.relative_to(ROOT)), "sha256": config_sha, "config_version": CONFIG_VERSION},
        "root_manifest": {"path": str(ROOT_MANIFEST.relative_to(ROOT)), "sha256": root_sha},
        "family_manifest": {"path": str(FAMILY.relative_to(ROOT)), "sha256": family_sha, "model_count": 21},
        "end_side_input_contract": {"path": str(END_CONTRACT.relative_to(ROOT)), "sha256": end_sha},
        "training_audit": {"path": str(TRAINING_AUDIT.relative_to(ROOT)), "sha256": sha256(TRAINING_AUDIT)},
        "verification": {
            "fresh_retrain": True,
            "new_model_count": 21,
            "old_model_count_preserved": 105,
            "old_weights_reused": False,
            "old_new_weight_hash_overlap": 0,
            "loso_folds": 20,
            "feature_profile": "welch_v04",
            "feature_scope": "whole_session",
            "a06_override_applied": 0,
        },
        "critical_artifacts": sorted(entries, key=lambda e: e["path"]),
        "not_frozen_here": ["end-side JavaScript implementation", "A17 bundle export", "A18 independent acceptance", "real device measurement"],
    }
    write(FREEZE, freeze)
    print(json.dumps({"config_sha256": config_sha, "family_sha256": family_sha, "root_manifest_sha256": root_sha, "end_contract_sha256": end_sha, "freeze_sha256": sha256(FREEZE), "critical_artifact_count": len(entries), "model_count": total}, indent=2))


if __name__ == "__main__":
    main()
