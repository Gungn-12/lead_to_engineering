#!/usr/bin/env python3
"""A00-B3-I1 read-only integration audit for the third batch.

Checks the concrete control-plane invariants requested for A04/A05/A08:
uncalibrated FLEX downgrade, the pre-high-pass EMG branch, 80 ms packet to
100 ms bin closure, causal-prefix invariance, and A05/A08 model manifests.
All writes stay inside experiments/A00/batch3_integration/.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import importlib.metadata as importlib_metadata
import json
import math
import sys
import tomllib
from pathlib import Path
from typing import Any

import numpy as np

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

import datasets  # noqa: E402
import smartmuscle  # noqa: E402
import smartmuscle.acquisition as acquisition  # noqa: E402
import smartmuscle.calibration as calibration  # noqa: E402
import smartmuscle.detection as detection  # noqa: E402
import smartmuscle.emg_quality as quality  # noqa: E402
from smartmuscle.detection.config import config_summary as a08_config_summary  # noqa: E402
from tests.unit.A05.test_causal import (  # noqa: E402
    _rest_prefix,
    _two_artifact_chunks,
)

HERE = Path(__file__).resolve().parent
DATA_ROOT = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"
SAMPLES = E / "experiments" / "A04" / "samples"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _version_checks() -> dict[str, Any]:
    pyproject = tomllib.loads((E / "pyproject.toml").read_text(encoding="utf-8"))
    declarations = list(pyproject["project"]["dependencies"])
    required_declared = {
        name: any(
            declaration.split(";")[0].strip().startswith(name)
            for declaration in declarations
        )
        for name in ("jsonschema", "numpy", "scikit-learn", "joblib")
    }
    installed = {
        name: importlib_metadata.version(name)
        for name in ("jsonschema", "numpy", "scikit-learn", "joblib", "pytest")
    }
    versions = {
        "smartmuscle": getattr(smartmuscle, "__version__", None),
        "contract": getattr(smartmuscle, "__contract_version__", None),
        "A04": getattr(calibration, "__version__", None),
        "A05": getattr(quality, "__version__", None),
        "A08": getattr(detection, "__version__", None),
        "A02": getattr(acquisition, "__version__", None),
        "A03_datasets": getattr(datasets, "__version__", None),
    }
    return {
        "ok": all(required_declared.values())
        and versions["contract"] == "1.0.0"
        and all(versions[name] is not None for name in ("A04", "A05", "A08")),
        "versions": versions,
        "declared_dependencies": declarations,
        "required_dependencies_declared": required_declared,
        "installed": installed,
    }


def _calibrated_from_sample(sample: MappingLike) -> calibration.Calibration:
    inp = sample["input"]
    return calibration.calibrate(
        inp["rest"],
        inp["trials"],
        inp["binding"],
        **inp.get("call_options", {}),
    )


MappingLike = dict[str, Any]


def _uncalibrated_check() -> dict[str, Any]:
    sample_02 = _json(SAMPLES / "02_three_trials.json")
    cal_valid = _calibrated_from_sample(sample_02)
    gate_valid = cal_valid.flex_gate()
    route_valid = detection.route_paths(
        cal_valid, available_modalities=("emg", "imu", "flex")
    )

    sample_05 = _json(SAMPLES / "05_flex_uncalibrated.json")
    cal_uncalibrated = _calibrated_from_sample(sample_05)
    gate_uncalibrated = cal_uncalibrated.flex_gate()
    route_uncalibrated = detection.route_paths(
        cal_uncalibrated, available_modalities=("emg", "imu", "flex")
    )
    route_none = detection.route_paths(None)
    flex_05 = calibration.analyze_flex(
        sample_05["input"]["samples"],
        cal_uncalibrated,
        sample_05["input"]["interval"],
    )
    features_all_none = all(value is None for value in flex_05.features.values())

    release_checks: dict[str, Any] = {}
    for filename in (
        "07_flex_bottom_release.json",
        "08_flex_top_hold.json",
        "09_flex_pending_release.json",
        "10_flex_low_snr.json",
    ):
        sample = _json(SAMPLES / filename)
        inp = sample["input"]
        evidence = calibration.analyze_flex(
            inp["samples"], inp["calibration"], inp["interval"]
        )
        release_checks[filename] = {
            "decision": evidence.decision,
            "split_allowed": bool(evidence.split_allowed),
            "handoff": evidence.handoff,
            "reason": evidence.reason,
        }

    no_flex_modes = [
        mode for mode in route_uncalibrated.allowed_modes if "flex" in mode
    ]
    ok = (
        cal_valid.validate().valid
        and gate_valid["use_flex"] is True
        and route_valid.primary == "emg_imu_flex"
        and gate_uncalibrated["use_flex"] is False
        and gate_uncalibrated["reason"] == "flex_polarity_conflict"
        and route_uncalibrated.primary == "emg_imu"
        and not no_flex_modes
        and route_none.primary == "emg_imu"
        and flex_05.decision == "unavailable"
        and flex_05.split_allowed is False
        and features_all_none
        and release_checks["07_flex_bottom_release.json"]["decision"]
        == "bottom_release"
        and release_checks["07_flex_bottom_release.json"]["split_allowed"] is True
        and release_checks["08_flex_top_hold.json"]["decision"] == "top_hold"
        and release_checks["08_flex_top_hold.json"]["split_allowed"] is False
        and release_checks["09_flex_pending_release.json"]["decision"]
        == "pending_release"
        and release_checks["09_flex_pending_release.json"]["split_allowed"]
        is False
    )
    return {
        "ok": bool(ok),
        "valid_calibration_record": cal_valid.validate().valid,
        "valid_gate": gate_valid,
        "valid_primary": route_valid.primary,
        "valid_allowed_modes": list(route_valid.allowed_modes),
        "uncalibrated_gate": gate_uncalibrated,
        "uncalibrated_primary": route_uncalibrated.primary,
        "uncalibrated_allowed_modes": list(route_uncalibrated.allowed_modes),
        "uncalibrated_disabled_reason": route_uncalibrated.disabled_reasons.get(
            "emg_imu_flex"
        ),
        "no_calibration_primary": route_none.primary,
        "no_calibration_allowed_modes": list(route_none.allowed_modes),
        "uncalibrated_flex_decision": flex_05.decision,
        "uncalibrated_flex_reason": flex_05.reason,
        "uncalibrated_features_all_none": features_all_none,
        "release_decisions": release_checks,
    }


def _slice_stream(stream: Any, start_ms: float, end_ms: float) -> tuple[Any, float]:
    times = np.asarray(stream.t_session_ms, dtype=float)
    values = np.asarray(stream.values)
    mask = (times >= start_ms) & (times < end_ms)
    idx = np.nonzero(mask)[0]
    if len(idx) == 0:
        raise AssertionError(f"empty stream slice [{start_ms}, {end_ms})")
    return values[idx], float(times[idx[0]])


def _raw_emg_branch() -> dict[str, Any]:
    manifest = datasets.build_manifest(DATA_ROOT)
    entry = manifest.sessions[0]
    labels = datasets.load_rep_labels(manifest)
    label = next(
        item
        for item in labels
        if item["session_id"] == entry.session_id and item["flag"] is False
    )
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    emg_stream = loaded.streams["emg"]
    start_ms = float(label["start_ms"])
    end_ms = float(label["pause_start_ms"])
    emg, emg_start = _slice_stream(emg_stream, start_ms, end_ms)
    imu, imu_start = _slice_stream(loaded.streams["imu"], start_ms, end_ms)
    flex, flex_start = _slice_stream(loaded.streams["flex"], start_ms, end_ms)
    raw = quality.RawRecording(
        emg_uv=emg,
        emg_start_ms=emg_start,
        accel_m_s2=imu[:, :3],
        accel_start_ms=imu_start,
        flex_adc=flex,
        flex_start_ms=flex_start,
        source_id=str(emg_stream.stream_id),
        site="right_upper_arm",
        side="right",
        session_id=entry.session_id,
    )
    model = quality.load_quality_model(
        E / "models/A05/given_segment/1.0.0/loso/fold-00/dim-09"
    )
    rep = quality.RepWindow(
        start_ms=start_ms,
        end_ms=end_ms,
        rep_id=label["reference_id"],
        boundary_source="given",
    )
    assessment = quality.assess_rep(raw, rep, model)
    predictions_path = E / "experiments/A05/batch3/loso_predictions.csv"
    with predictions_path.open(newline="", encoding="utf-8") as handle:
        prediction_row = next(
            row
            for row in csv.DictReader(handle)
            if row["feature_set"] == "9"
            and row["row_id"] == label["reference_id"]
        )
    expected_probability = float(prediction_row["probability"])
    probability_matches = math.isclose(
        float(assessment.probability),
        expected_probability,
        rel_tol=1e-12,
        abs_tol=1e-12,
    )

    # Q09's T1 branch: use the delivered synthetic causal helpers to show that
    # a suspected contact artifact restricts only EMG comparison families.
    state, rng, rest_results, _, seq0, t0 = _rest_prefix()
    artifact_results = _two_artifact_chunks(state, seq0, t0)
    hit = artifact_results[1]
    restricted = set(hit.restricted_metric_keys)
    protected = {
        key: hit.affected_metrics.affects(key)
        for key in (
            "rep.count",
            "rep.status",
            "pace.rhythm",
            "video.rom",
            "encoder.speed",
        )
    }
    ok = (
        emg_stream.filtered is False
        and float(emg_stream.sample_rate_hz) == 500.0
        and "uV" in emg_stream.units
        and assessment.status == "clean"
        and probability_matches
        and hit.status == "suspected"
        and restricted == {"emg.local.*", "emg.cross_modal.*"}
        and not any(protected.values())
    )
    return {
        "ok": bool(ok),
        "real_session": "SIM01:curl",
        "rep_id": label["reference_id"],
        "window_ms": [start_ms, end_ms],
        "emg_stream": {
            "filtered": bool(emg_stream.filtered),
            "sample_rate_hz": float(emg_stream.sample_rate_hz),
            "units": list(emg_stream.units),
            "samples_in_rep": int(len(emg)),
        },
        "raw_assessment": {
            "status": assessment.status,
            "probability": float(assessment.probability),
            "expected_probability": expected_probability,
            "probability_matches_saved_oof": bool(probability_matches),
            "feature_set": assessment.feature_set,
        },
        "q09_causal_hit": {
            "status": hit.status,
            "rest_snapshots": len(rest_results),
            "restricted_metric_keys": sorted(restricted),
            "protected_metric_affected": protected,
        },
    }


def _packet_and_box_check() -> dict[str, Any]:
    sources = acquisition.load_index(DATA_ROOT / "场次索引.csv")
    source = next(
        item
        for item in sources
        if item.subject == "SIM01" and item.exercise == "curl"
    )
    with Path(source.device_reencoded).open("rb") as handle:
        lines = [handle.readline() for _ in range(5)]
    blocks = [acquisition.decode_block(line) for line in lines]
    counts = {key: int(blocks[0].counts[key]) for key in ("emg", "imu", "flex")}
    implied_ms = {
        "emg": counts["emg"] * 1000.0 / 500.0,
        "imu": counts["imu"] * 1000.0 / 100.0,
        "flex": counts["flex"] * 1000.0 / 50.0,
    }
    state = detection.DetectorState(
        mode="emg_imu_flex", session_id="sess-a00-bin-check", warmup_bins=0
    )
    outcomes = [
        detection.push_samples(
            {"block": block, "arrival_ms": (i + 1) * 80.0}, state
        )
        for i, block in enumerate(blocks)
    ]
    boxes = [box for outcome in outcomes for box in outcome.boxes]
    box_indices = [int(box.box_index) for box in boxes]
    box_boundaries = [[float(box.start_ms), float(box.end_ms)] for box in boxes]
    boxes_per_packet = [len(outcome.boxes) for outcome in outcomes]
    first_box_available = float(boxes[0].available_at_ms) if boxes else None
    ok = (
        counts == {"emg": 40, "imu": 8, "flex": 4}
        and implied_ms == {"emg": 80.0, "imu": 80.0, "flex": 80.0}
        and box_indices == [0, 1, 2, 3]
        and box_boundaries == [[0.0, 100.0], [100.0, 200.0], [200.0, 300.0], [300.0, 400.0]]
        and boxes_per_packet == [0, 1, 1, 1, 1]
        and first_box_available == 160.0
        and float(state.watermark_ms) == 400.0
        and float(detection.BIN_MS) == 100.0
    )
    return {
        "ok": bool(ok),
        "source": source.subject + ":" + source.exercise,
        "first_five_packets": {
            "counts_per_packet": [counts] * 5,
            "implied_covered_ms": implied_ms,
            "mode": "emg_imu_flex",
        },
        "box_ms": float(detection.BIN_MS),
        "box_indices": box_indices,
        "box_boundaries_ms": box_boundaries,
        "boxes_per_packet": boxes_per_packet,
        "first_box_available_at_ms": first_box_available,
        "watermark_ms_after_five_packets": float(state.watermark_ms),
    }


def _prefix_invariance_check() -> dict[str, Any]:
    state, _rng, results, _chunks, seq0, t0 = _rest_prefix()
    before = [
        json.dumps(result.to_dict(), sort_keys=True, allow_nan=False)
        for result in results
    ]
    branch_a = copy.deepcopy(state)
    branch_b = copy.deepcopy(state)
    _two_artifact_chunks(branch_a, seq0, t0)
    future = np.zeros(50, dtype=float)
    for k in range(2):
        quality.screen_stream(
            quality.EmgChunk(
                session_id="sess-1",
                source_id="emg-1",
                site="biceps",
                side="right",
                sequence=seq0 + k,
                start_ms=t0 + k * 100.0,
                samples_uv=future if k == 0 else np.ones(50),
                message_id=f"future-b-{k}",
                context="exercise",
            ),
            branch_b,
        )
    after = [
        json.dumps(result.to_dict(), sort_keys=True, allow_nan=False)
        for result in results
    ]
    leakage = _json(HERE / "a08_leakage_rerun" / "leakage_checks.json")
    a08_keys = (
        "prefix_messages_identical_full_vs_prefix_only_vs_mutated_suffix",
        "prefix_messages_unchanged_after_suffix",
        "suffix_is_not_the_same_after_cutoff",
        "predict_offline_prefix_active_mask_equal_under_mutated_suffix",
        "predict_offline_prefix_completed_candidates_equal",
    )
    ok = (
        before == after
        and leakage["prefix_messages_unchanged_after_suffix"] is True
        and leakage["prefix_messages_identical_full_vs_prefix_only_vs_mutated_suffix"]
        is True
        and leakage["suffix_is_not_the_same_after_cutoff"] is True
        and float(
            leakage["predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix"]
        )
        == 0.0
        and float(leakage["state_vs_predict_offline_max_abs_probability_diff"]) == 0.0
        and leakage["offline_baseline_model_rejected_by_stream_state"]["code"]
        == "offline_model_not_streamable"
    )
    return {
        "ok": bool(ok),
        "a05": {
            "snapshots": len(before),
            "unchanged_after_future_branches": before == after,
        },
        "a08": {
            "prefix_message_count": int(leakage["prefix_message_count"]),
            "cutoff_bin": int(leakage["cutoff_bin"]),
            "prefix_messages_sha256": leakage["prefix_messages_sha256"],
            "checks": {key: leakage[key] for key in a08_keys},
            "prefix_probability_max_abs_diff": float(
                leakage["predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix"]
            ),
            "state_vs_offline_probability_max_abs_diff": float(
                leakage["state_vs_predict_offline_max_abs_probability_diff"]
            ),
            "offline_model_rejected_code": leakage[
                "offline_baseline_model_rejected_by_stream_state"
            ]["code"],
        },
    }


def _model_manifest_check() -> dict[str, Any]:
    a05_path = E / "models/A05/given_segment/1.0.0/manifest.json"
    a05 = _json(a05_path)
    a05_artifacts = list(a05["artifacts"])
    a05_full = list(a05["research_full_artifacts"])
    a05_bad: list[str] = []
    for item in a05_artifacts + a05_full:
        if _sha(E / item["model_path"]) != item["model_sha256"]:
            a05_bad.append(item["model_id"] + "::model")
        if _sha(E / item["card_path"]) != item["card_sha256"]:
            a05_bad.append(item["model_id"] + "::card")
    a05_config_checks = {
        "baseline": _sha(E / a05["baseline_config"]["path"])
        == a05["baseline_config"]["file_sha256"],
        "causal": _sha(E / a05["causal_config"]["path"])
        == a05["causal_config"]["file_sha256"],
    }

    root = _json(E / "models/A08/manifest.json")
    a08_bad: list[str] = []
    a08_counts: dict[str, dict[str, Any]] = {}
    total_entries = 0
    for profile in ("causal_streaming", "offline_baseline"):
        manifest_path = E / root["profiles"][profile]["manifest"]
        profile_manifest = _json(manifest_path)
        entries = list(profile_manifest["entries"])
        total_entries += len(entries)
        kinds: dict[str, int] = {}
        modes: dict[str, int] = {}
        profile_bad: list[str] = []
        for item in entries:
            kinds[item["kind"]] = kinds.get(item["kind"], 0) + 1
            modes[item["mode"]] = modes.get(item["mode"], 0) + 1
            model_path = E / item["model_path"]
            card_path = E / item["card_path"]
            if not model_path.is_file() or _sha(model_path) != item["file_sha256"]:
                a08_bad.append(item["model_id"] + "::model")
                profile_bad.append(item["model_id"] + "::model")
                continue
            if not card_path.is_file():
                a08_bad.append(item["model_id"] + "::card_missing")
                profile_bad.append(item["model_id"] + "::card_missing")
                continue
            card = _json(card_path)
            if (
                card.get("file_sha256") != item["file_sha256"]
                or card.get("model_id") != item["model_id"]
                or item.get("model_sha256_verifies") is not True
            ):
                a08_bad.append(item["model_id"] + "::card_link")
                profile_bad.append(item["model_id"] + "::card_link")
            expected_streaming = profile == "causal_streaming"
            expected_future_offsets = profile == "offline_baseline"
            if (
                bool(item["streaming_eligible"]) is not expected_streaming
                or bool(item["future_feature_offsets_present"])
                is not expected_future_offsets
            ):
                a08_bad.append(item["model_id"] + "::eligibility")
                profile_bad.append(item["model_id"] + "::eligibility")
        a08_counts[profile] = {
            "manifest_model_count": int(profile_manifest["model_count"]),
            "entries": len(entries),
            "loso_models": kinds.get("loso", 0),
            "deployment_full_models": kinds.get("deployment_full", 0),
            "modes": modes,
            "bad": profile_bad,
            "all_streaming_eligible": all(
                bool(item["streaming_eligible"]) for item in entries
            ),
            "streaming_eligibility_as_expected": all(
                bool(item["streaming_eligible"]) is (profile == "causal_streaming")
                for item in entries
            ),
            "no_future_feature_offsets": all(
                bool(item["future_feature_offsets_present"]) is False
                for item in entries
            )
            if profile == "causal_streaming"
            else None,
            "all_have_future_offsets": all(
                bool(item["future_feature_offsets_present"]) is True
                for item in entries
            )
            if profile == "offline_baseline"
            else None,
        }
    a08_config_matches = (
        a08_config_summary()["config_sha256"] == root["config"]["config_sha256"]
    )
    a05_ok = (
        len(a05_artifacts) == 60
        and len(a05_full) == 3
        and not a05_bad
        and all(a05_config_checks.values())
        and a05["model_version"] == "1.0.0"
        and a05["applicable_path"]["streaming_eligible"] is False
        and all(item["status"] == "ready" for item in a05_artifacts)
    )
    a08_ok = (
        total_entries == 294
        and not a08_bad
        and root["sha_validation"] == {"total_cards": 294, "failed": 0}
        and a08_config_matches
        and all(
            value["entries"] == 147
            and value["loso_models"] == 140
            and value["deployment_full_models"] == 7
            and len(value["modes"]) == 7
            for value in a08_counts.values()
        )
    )
    return {
        "ok": bool(a05_ok and a08_ok),
        "a05": {
            "manifest_path": str(a05_path.relative_to(E)),
            "model_version": a05["model_version"],
            "feature_version": a05["feature_version"],
            "loso_fold_artifacts": len(a05_artifacts),
            "research_full_artifacts": len(a05_full),
            "sha_mismatches": a05_bad,
            "config_hash_checks": a05_config_checks,
            "streaming_eligible": a05["applicable_path"]["streaming_eligible"],
            "auto_segment_eligible_without_refit": a05["applicable_path"][
                "auto_segment_eligible_without_refit"
            ],
            "ok": bool(a05_ok),
        },
        "a08": {
            "root_manifest": "models/A08/manifest.json",
            "total_entries_checked": total_entries,
            "sha_mismatches": a08_bad,
            "config_hash_matches": bool(a08_config_matches),
            "profiles": a08_counts,
            "ok": bool(a08_ok),
        },
    }


def main() -> int:
    versions = _version_checks()
    uncalibrated = _uncalibrated_check()
    raw_emg = _raw_emg_branch()
    packet_o_box = _packet_and_box_check()
    prefix = _prefix_invariance_check()
    manifests = _model_manifest_check()
    checks = {
        "dependencies": versions["ok"],
        "uncalibrated_degradation": uncalibrated["ok"],
        "raw_emg_branch": raw_emg["ok"],
        "packet_80ms_to_bins_100ms": packet_o_box["ok"],
        "causal_prefix_invariance": prefix["ok"],
        "model_manifests": manifests["ok"],
    }
    output = {
        "audit": "A00-B3-I1 batch-three integration",
        "all_ok": all(checks.values()),
        "checks": checks,
        "versions_and_dependencies": versions,
        "uncalibrated_degradation": uncalibrated,
        "raw_emg_branch": raw_emg,
        "packet_80ms_to_bins_100ms": packet_o_box,
        "causal_prefix_invariance": prefix,
        "model_manifests": manifests,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if output["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
