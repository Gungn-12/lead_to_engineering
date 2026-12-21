#!/usr/bin/env python3
"""A00-B7-PREP: fixed replay inputs, Python expected nodes, source models, deps.

This is preparation only (no A17 export, no A19, no runtime).  It writes only
under experiments/A00/batch7_prepare/ and does not mutate any source model,
contract, or role code.

Run from E:
  PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_prepare/build_batch7_prepare.py
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.acquisition.protocol import decode_block  # noqa: E402
from smartmuscle.classification import (  # noqa: E402
    classify_for_a11,
    classify_rep,
    load_classifier_model,
)
from smartmuscle.detection import (  # noqa: E402
    CAUSAL_STREAMING,
    MODES,
    build_base_features,
    build_window_features,
    load_detector_model,
    predict_offline,
)
from smartmuscle.emg_features import (  # noqa: E402
    app_legacy,
    whole_session_emg,
    whole_session_features,
)
from smartmuscle.emg_features.filtering import CausalSOSChain, chain_for_notch  # noqa: E402

SCHEMA_PREFIX = "a00.batch7_prepare."


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def rel(path: Path) -> str:
    return path.resolve().relative_to(E.resolve()).as_posix()


def write_json(name: str, obj: Any) -> Path:
    path = HERE / name
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def _f32_bytes_digest(arr: np.ndarray) -> str:
    return hashlib.sha256(np.asarray(arr, dtype="<f4").tobytes()).hexdigest()


def _f64_bytes_digest(arr: np.ndarray) -> str:
    return hashlib.sha256(np.asarray(arr, dtype="<f8").tobytes()).hexdigest()


# ---------------------------------------------------------------------------
# 1) Fixed replay input
# ---------------------------------------------------------------------------


def build_fixed_replay_input() -> dict[str, Any]:
    # A02: one deterministic SMB1 block built by the already validated A02 fixture
    # builder (synthetic raw integers; not a captured device record).
    from tests.unit.A02._smb1_fixture import block_at

    line = block_at(0)

    # A08 causal fixed raw input: exactly the generator/order used by
    # experiments/A08/minimal_example.py (seed 20261220, 55 hundred-ms bins).
    n = 55
    rng = np.random.default_rng(20261220)
    emg = rng.normal(60.0, 10.0, n * 50)
    imu = rng.normal(0.0, 1.0, (n * 10, 9))
    flex = rng.normal(1000.0, 20.0, n * 5)

    a07_sample = E / "experiments/A07/samples/a10_whole_session_feature_sample.v1.json"
    a07_filter_input = E / "experiments/A07/fixed_vectors/js_parity_input.json"
    a07_filter_expected = E / "experiments/A07/fixed_vectors/app_legacy_node_parity.v1.json"

    data = {
        "schema_version": SCHEMA_PREFIX + "fixed_replay_input.v1",
        "contract_version": "1.0.0",
        "owner": "A00",
        "purpose": "fixed synthetic replay inputs for batch-7 Python/JS parity; NOT real human data and NOT a measured device replay",
        "a02_decode": {
            "source": "tests.unit.A02._smb1_fixture.block_at(0)",
            "block_index": 0,
            "line": line,
            "line_sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(),
            "note": "SMB1 v1 block, synthetic raw integers via the frozen A02 fixture builder; full counts 40/8/4, 9-axis IMU",
        },
        "a07_filter": {
            "input_path": rel(a07_filter_input),
            "input_sha256": sha_file(a07_filter_input),
            "expected_node_output_path": rel(a07_filter_expected),
            "expected_node_output_sha256": sha_file(a07_filter_expected),
            "note": "600 joined samples at 500 Hz (2 chunks of 240+360); Python/JS filter parity and app_legacy powerSpectrum fixture already owned by A07",
        },
        "a08_causal_streaming": {
            "source": "numpy.random.default_rng(20261220), same call order as experiments/A08/minimal_example.py",
            "rng_seed": 20261220,
            "generation": [
                "rng.normal(60.0, 10.0, 55*50)",
                "rng.normal(0.0, 1.0, (55*10, 9))",
                "rng.normal(1000.0, 20.0, 55*5)",
            ],
            "n_bins": n,
            "bin_ms": 100.0,
            "samples_per_bin": {"emg": 50, "imu": 10, "flex": 5},
            "emg": [float(v) for v in emg],
            "imu": [[float(x) for x in row] for row in imu],
            "flex": [float(v) for v in flex],
            "models": {
                mode: [
                    f"models/A08/causal_streaming/1.0.0/deployment_full/{mode}/model.joblib",
                    f"models/A08/causal_streaming/1.0.0/deployment_full/{mode}/model_card.json",
                ]
                for mode in MODES
            },
            "note": "synthetic Gaussian noise with a fixed RNG; no true activation label is claimed",
        },
        "a10_whole_session": {
            "input_path": rel(a07_sample),
            "input_sha256": sha_file(a07_sample),
            "rep": json.loads(a07_sample.read_text(encoding="utf-8"))["input"]["rep"],
            "note": "A07 official whole-session sample (5000 EMG samples @500 Hz + 500 FLEX @50 Hz, rep [1000,2000) ms)",
            "feature_provider": "smartmuscle.emg_features.whole_session_features",
            "model_card": "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json",
        },
        "not_included": {
            "A19": "not included in batch 7; no scale/weight/support input",
            "real_device_or_video": "absent in E/R/D; not fabricated here",
        },
    }
    return data


# ---------------------------------------------------------------------------
# 2) Python expected key nodes
# ---------------------------------------------------------------------------


def expected_decode(line: str) -> dict[str, Any]:
    block = decode_block(line)
    return dataclasses.asdict(block)


def expected_a07_filter(fixture: dict[str, Any]) -> dict[str, Any]:
    raw = np.asarray(fixture["joined_samples_uv"], dtype=np.float64)
    chain = CausalSOSChain(chain_for_notch("50"))
    filtered = np.array([chain.next(float(v)) for v in raw], dtype=np.float64)
    node = json.loads(
        (E / "experiments/A07/fixed_vectors/app_legacy_node_parity.v1.json").read_text(encoding="utf-8")
    )
    assert np.allclose(filtered, np.asarray(node["filter"]["filtered_js"]), rtol=0.0, atol=1e-12)
    res = app_legacy(filtered, sampling_rate_hz=500.0)
    return {
        "filter_chain": "notch50 then 4-section band SOS (causal transposed DF-II), initial state zeros",
        "input_samples": int(raw.size),
        "filtered_sha256_f64le": _f64_bytes_digest(filtered),
        "filtered_first8_uv": [float(v) for v in filtered[:8]],
        "filtered_last3_uv": [float(v) for v in filtered[-3:]],
        "app_legacy_mdf_hz": float(res.mdf_hz),
        "app_legacy_mnf_hz": float(res.mnf_hz),
        "app_legacy_frequency_resolution_hz": float(res.frequency_resolution_hz),
        "app_legacy_window_samples": int(res.window_samples),
        "app_legacy_n_windows": int(res.n_windows),
    }


def expected_a10_whole_session(sample: dict[str, Any]) -> dict[str, Any]:
    rep = sample["input"]["rep"]
    signals = sample["input"]["signals"]
    provider = whole_session_features(rep, signals)
    detailed = whole_session_emg(rep, signals)
    assert provider["values"] == detailed["values"]
    assert provider["values"][:2] == [detailed["rms_uv"], detailed["mdf_hz"]]
    catalog = json.loads(
        (E / "models/A10/deployment_backup/2.0.0/manifest.json").read_text(encoding="utf-8")
    )
    assert any(e.get("role") == "full" for e in catalog["entries"])
    model = load_classifier_model(
        E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json"
    )
    availability = {
        "imu_available": False,
        "mag_valid": False,
        "emg_available": True,
        "flex_available": True,
        "flex_calibrated": True,
        "emg_artifact": False,
    }
    result = classify_rep(rep, signals, availability, {"EMG_FLEX_WS": model})
    payload = classify_for_a11(rep, signals, availability, {"EMG_FLEX_WS": model})
    assert result.status == "available"
    assert result.predicted_class == payload["predicted_class"]
    result_dict = result.to_dict()
    return {
        "feature_node": {
            "feature_id": provider["feature_id"],
            "feature_version": provider["feature_version"],
            "feature_scope": provider["feature_scope"],
            "mdf_profile": provider["mdf_profile"],
            "branch": provider["branch"],
            "window_type": provider["window_type"],
            "window_samples": provider["window_samples"],
            "overlap_samples": provider["overlap_samples"],
            "band_hz": provider["band_hz"],
            "algorithm_version": provider["algorithm_version"],
            "names": provider["names"],
            "units": provider["units"],
            "values": provider["values"],
            "diagnostics_subset": {
                "emg_sample_range": detailed["diagnostics"]["emg_sample_range"],
                "emg_bin_range": detailed["diagnostics"]["emg_bin_range"],
                "n_20ms_bins": detailed["diagnostics"]["n_20ms_bins"],
                "welch_n_windows": detailed["diagnostics"]["welch_n_windows"],
                "welch_window_start_ms": detailed["diagnostics"]["welch_window_start_ms"],
                "mdf_scope": detailed["diagnostics"]["mdf_scope"],
            },
        },
        "probability_class_node": {
            "model_id": result.model_id,
            "model_version": result.model_version,
            "feature_version": result.feature_version,
            "status": result.status,
            "reason": result.reason,
            "predicted_class": result.predicted_class,
            "confidence": float(result.confidence),
            "class_order": list(result.class_order),
            "probabilities": {k: float(v) for k, v in result_dict["probabilities"].items()},
            "path": result.path,
            "conflict_flags": list(result.conflict_flags),
            "review_applied": bool(result.review_applied),
            "a07_provider_diagnostic": result.diagnostics.get("a07_provider"),
        },
        "a11_payload": {
            "predicted_class": payload["predicted_class"],
            "confidence": payload["confidence"],
            "status": payload["status"],
            "path": payload["path"],
            "conflict": payload["conflict"],
            "feature_version": payload["feature_version"],
            "model_version": payload["model_version"],
            "class_order": payload["class_order"],
        },
    }


def _candidate_dict(candidate: Any) -> dict[str, Any]:
    if hasattr(candidate, "to_dict"):
        return candidate.to_dict()
    return dataclasses.asdict(candidate)


def expected_a08(replay_input: dict[str, Any]) -> dict[str, Any]:
    block = replay_input["a08_causal_streaming"]
    n = int(block["n_bins"])
    emg = np.asarray(block["emg"], dtype=np.float64)
    imu = np.asarray(block["imu"], dtype=np.float64)
    flex = np.asarray(block["flex"], dtype=np.float64)
    base, rest = build_base_features(emg, imu, flex, n_bins=n)
    streams = {"emg": emg, "imu": imu, "flex": flex, "session_id": "a00-b7-fixed"}
    out = {
        "n_bins": n,
        "warmup_bins": 50,
        "first_prediction_bin": 50,
        "rest_reference": rest.to_dict(),
        "base_feature_shapes": {key: list(value.shape) for key, value in base.items()},
        "modes": {},
    }
    for mode in MODES:
        model = load_detector_model(
            E / "models/A08/causal_streaming/1.0.0/deployment_full" / mode
        )
        F = build_window_features(base, mode, CAUSAL_STREAMING)
        pred = predict_offline(streams, model)
        # The offline reference entry must use the same feature matrix.
        p_direct = np.asarray(model.positive_probability(F), dtype=np.float64)
        np.testing.assert_array_equal(pred.probabilities[50:], p_direct[50:])
        assert bool(np.isnan(pred.probabilities[:50]).all())
        tail = F[50:55].astype(np.float32)
        out["modes"][mode] = {
            "model_id": model.model_id,
            "model_version": model.model_version,
            "profile": model.profile,
            "mode": model.mode,
            "feature_version": model.feature_version,
            "feature_dimension": len(model.feature_names),
            "feature_names_sha256": hashlib.sha256(
                json.dumps(list(model.feature_names)).encode("utf-8")
            ).hexdigest(),
            "feature_tail_bins_50_54_sha256_float32": _f32_bytes_digest(tail),
            "feature_tail_bins_50_54": [[float(x) for x in row] for row in tail],
            "probabilities_bins_50_54": [float(v) for v in pred.probabilities[50:55]],
            "active_bins_50_54": [bool(v) for v in pred.active_mask[50:55]],
            "warmup_probabilities_are_nan": bool(np.isnan(pred.probabilities[:50]).all()),
            "n_candidates": len(pred.candidates),
            "candidates": [_candidate_dict(c) for c in pred.candidates],
            "complete": bool(pred.complete),
            "streaming_eligible": bool(pred.streaming_eligible),
        }
    return out


def anchor_summaries() -> dict[str, Any]:
    """Existing validated downstream anchors (no re-implementation by A00)."""

    def read(path: str) -> tuple[dict[str, Any], str]:
        target = E / path
        return json.loads(target.read_text(encoding="utf-8")), sha_file(target)

    chain, chain_sha = read("experiments/A00/batch5_integration/real_upstream_chain_audit.json")
    order, order_sha = read("experiments/A00/batch6_integration/scenario_order_audit.json")
    round2, round2_sha = read("experiments/A16/round2/round2_integration_evidence.json")
    a09_a15, a09_a15_sha = read("experiments/A09/batch6_a15_integration_check.json")

    c = chain["a13_a09_a10_a11_chain"]
    o = order["prompt_reference_write_order"]
    cyc = round2["cycle_order_a14"]
    return {
        "a13_a09_a10_a11_chain": {
            "source": "experiments/A00/batch5_integration/real_upstream_chain_audit.json",
            "source_sha256": chain_sha,
            "ok": bool(c["ok"]),
            "a13": {
                "frames": c["a13"]["frames"],
                "candidate_count": c["a13"]["candidate_count"],
                "candidate_interval_ms": c["a13"]["candidate_interval_ms"],
                "turn_ms": c["a13"]["turn_ms"],
                "turn_confidence": c["a13"]["turn_confidence"],
            },
            "a09": {
                "event_id": c["a09"]["event_id"],
                "event_interval_ms": c["a09"]["event_interval_ms"],
                "event_source_ids": c["a09"]["event_source_ids"],
                "counts_subset": {
                    "event_units": c["a09"]["counts"]["event_units"],
                    "completed_roundtrip": c["a09"]["counts"]["completed_roundtrip"],
                    "pending": c["a09"]["counts"]["pending"],
                },
                "replay_changed": c["a09"]["replay_changed"],
            },
            "a10": c["a10"],
            "a11": {
                "resolution_status": c["a11"]["resolution_status"],
                "turn_time_ms": c["a11"]["turn_time_ms"],
                "method": c["a11"]["method"],
                "phase_intervals": c["a11"]["phase_intervals"],
                "four_stage_complete": c["a11"]["four_stage_complete"],
                "quality": c["a11"]["quality"],
                "reasons": c["a11"]["reasons"],
            },
            "evidence_class": "synthetic fixed keypoint frames + real A13/A09/A10/A11 code; not real video",
        },
        "a07_to_a10_default_provider": {
            "source": "experiments/A00/batch5_integration/real_upstream_chain_audit.json",
            "ok": bool(chain["a07_a10_default_provider"]["ok"]),
            "provider_equals_official_sample": chain["a07_a10_default_provider"]["provider_equals_official_sample"],
            "default_provider_diagnostic": chain["a07_a10_default_provider"]["default_provider_diagnostic"],
            "values": chain["a07_a10_default_provider"]["values"],
            "note": "official A07 sample -> A10 default provider; no explicit provider argument",
        },
        "a16_prompt_reference_write_order": {
            "source": "experiments/A00/batch6_integration/scenario_order_audit.json",
            "source_sha256": order_sha,
            "ok": bool(order["all_checks_ok"]),
            "normal_cycle": {
                "order": o["normal_cycle"]["order"],
                "calls": o["normal_cycle"]["calls"],
                "selected": o["normal_cycle"]["selected"],
                "feedback_count": o["normal_cycle"]["feedback_count"],
                "snapshot_before": o["normal_cycle"]["snapshot_before"],
                "snapshot_after": o["normal_cycle"]["snapshot_after"],
                "decision_snapshot_matches_frozen_snapshot": o["normal_cycle"]["decision_snapshot_matches_frozen_snapshot"],
                "old_snapshot_unchanged": o["normal_cycle"]["old_snapshot_unchanged"],
                "feedback_log_unchanged_after_read_and_review": o["normal_cycle"]["feedback_log_unchanged_after_read_and_review"],
            },
            "frozen_suspected_merge": o["frozen_suspected_merge"],
            "source_round2_evidence_sha256": round2_sha,
            "round2_versions": round2.get("versions", {}),
            "round2_cycles_calls": cyc.get("calls"),
            "evidence_class": "synthetic fixed vectors + real A14/A16 code; not measured",
        },
        "a09_a15_receipt_anchor": {
            "source": "experiments/A09/batch6_a15_integration_check.json",
            "source_sha256": a09_a15_sha,
            "module_version": a09_a15.get("module_version"),
            "a15_module_version": a09_a15.get("a15_module_version"),
            "checks_total": a09_a15.get("checks_total"),
            "checks_passed": a09_a15.get("checks_passed"),
            "evidence_level": a09_a15.get("evidence_level"),
        },
        "scenario_status": {
            "A": order["scenarios"]["A"].get("end_to_end_status"),
            "B": order["scenarios"]["B"].get("end_to_end_status"),
            "independently_accepted": False,
            "note": "module-level checks are not an end-to-end scene run; no A18 batch7 acceptance yet",
        },
    }


# ---------------------------------------------------------------------------
# 3) Frozen source model inventory
# ---------------------------------------------------------------------------

FAMILIES: list[dict[str, Any]] = [
    {
        "key": "A05_given_segment_1.0.0",
        "module": "A05",
        "manifest": "models/A05/given_segment/1.0.0/manifest.json",
        "model_class": "offline_research_model",
        "exportable_for_end_side": False,
        "rationale": "manifest applicable_path: offline_given_segment_research_only, streaming_eligible=false; whole-segment demeaning/global peak is non-causal",
    },
    {
        "key": "A05_auto_segment_1.0.0",
        "module": "A05",
        "manifest": "models/A05/auto_segment/1.0.0/manifest.json",
        "model_class": "offline_research_model",
        "exportable_for_end_side": False,
        "rationale": "manifest applicable_path.production_deployed=false, streaming_eligible=false; historical A09 saved-prediction auto-segment backtest only",
    },
    {
        "key": "A08_causal_streaming_1.0.0",
        "module": "A08",
        "manifest": "models/A08/causal_streaming/1.0.0/manifest.json",
        "model_class": "real_causal_streaming_model",
        "exportable_for_end_side": True,
        "rationale": "profile=causal_streaming, streaming_eligible=true every entry, causal offsets -8..0, warmup 50 bins; deployment_full 7 modes recommended by A08 A17_model_spec; loso 140 are evaluation folds not deployment weights",
    },
    {
        "key": "A08_offline_baseline_1.0.0",
        "module": "A08",
        "manifest": "models/A08/offline_baseline/1.0.0/manifest.json",
        "model_class": "offline_lookahead_model",
        "exportable_for_end_side": False,
        "rationale": "future_feature_offsets_present=true and streaming_eligible=false in all 147 entries; offsets +2/+4 bins; NEVER load into T1",
    },
    {
        "key": "A10_deployment_backup_2.0.0",
        "module": "A10",
        "manifest": "models/A10/deployment_backup/2.0.0/manifest.json",
        "model_class": "real_frozen_deployment_backup_model",
        "exportable_for_end_side": True,
        "rationale": "status=FROZEN_BATCH5, deployable=true, freeze_id=A10-FREEZE-B5-R1; 1 full deployment weight + 20 LOSO evaluation weights; feature_scope=whole_session, mdf_profile=welch_v04, branch=raw, feature_version=2.0.0+welch-v04",
    },
    {
        "key": "A10_given_segment_1.0.0",
        "module": "A10",
        "manifest": "models/A10/given_segment/1.0.0/manifest.json",
        "model_class": "offline_research_model",
        "exportable_for_end_side": False,
        "rationale": "deployable=false; historical given-segment ablation only, mdf_profile=history_bin256, feature_scope=rep; never a deployment backup",
    },
    {
        "key": "A10_auto_segment_1.0.0",
        "module": "A10",
        "manifest": "models/A10/auto_segment/1.0.0/manifest.json",
        "model_class": "offline_research_model",
        "exportable_for_end_side": False,
        "rationale": "historical auto-segment ablation/fourth-batch A11 interface candidate; full models are in-sample research candidates, not a frozen deployment validation",
    },
]


def _entry_weight_card(entry: dict[str, Any]) -> tuple[str | None, str, str | None, str]:
    weight = entry.get("model_path") or entry.get("weights")
    card = entry.get("card_path") or entry.get("card")
    expected_weight = entry.get("model_sha256") or entry.get("weights_sha256") or entry.get("file_sha256")
    expected_card = entry.get("card_sha256")
    return weight, card or "", expected_weight, expected_card or ""


def build_source_model_inventory() -> dict[str, Any]:
    families_out: list[dict[str, Any]] = []
    n_weight_checked = 0
    n_card_checked = 0
    weight_mismatches: list[dict[str, Any]] = []
    card_mismatches: list[dict[str, Any]] = []
    missing: list[str] = []
    for spec in FAMILIES:
        manifest_path = E / spec["manifest"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = list(manifest.get("artifacts") or manifest.get("entries") or [])
        entries += list(manifest.get("research_full_artifacts") or [])
        summary_entries: list[dict[str, Any]] = []
        for entry in entries:
            weight, card, expected_weight, expected_card = _entry_weight_card(entry)
            if not weight or not card:
                missing.append(f"{spec['key']}: entry lacks weight/card path")
                continue
            wpath = E / weight
            cpath = E / card
            if not wpath.is_file():
                missing.append(weight)
                continue
            if not cpath.is_file():
                missing.append(card)
                continue
            actual_w = sha_file(wpath)
            actual_c = sha_file(cpath)
            n_weight_checked += 1
            n_card_checked += 1
            wmatch = actual_w == expected_weight
            cmatch = None if not expected_card else actual_c == expected_card
            if not wmatch:
                weight_mismatches.append({"key": spec["key"], "path": weight, "expected": expected_weight, "actual": actual_w})
            if cmatch is False:
                card_mismatches.append({"key": spec["key"], "path": card, "expected": expected_card, "actual": actual_c})
            computed_role = entry.get("role") or entry.get("kind") or "unknown"
            summary_entries.append(
                {
                    "model_id": entry.get("model_id"),
                    "role": computed_role,
                    "fold_id": entry.get("fold_id"),
                    "mode": entry.get("mode"),
                    "feature_set": entry.get("feature_set"),
                    "feature_version": entry.get("feature_version"),
                    "model_version": entry.get("model_version"),
                    "weight_path": weight,
                    "weight_sha256": actual_w,
                    "weight_bytes": wpath.stat().st_size,
                    "weight_sha256_matches_manifest": bool(wmatch),
                    "card_path": card,
                    "card_sha256": actual_c,
                    "card_sha256_matches_manifest": cmatch,
                    "streaming_eligible": entry.get("streaming_eligible"),
                    "future_feature_offsets_present": entry.get("future_feature_offsets_present"),
                }
            )
        families_out.append(
            {
                "key": spec["key"],
                "module": spec["module"],
                "model_class": spec["model_class"],
                "exportable_for_end_side": spec["exportable_for_end_side"],
                "rationale": spec["rationale"],
                "manifest_path": spec["manifest"],
                "manifest_sha256": sha_file(manifest_path),
                "manifest_schema_version": manifest.get("schema_version"),
                "module_version": manifest.get("module_version"),
                "model_version": manifest.get("model_version"),
                "model_count": len(entries),
                "fold_count": manifest.get("fold_count"),
                "profile": manifest.get("profile"),
                "feature_version": manifest.get("feature_version") or manifest.get("feature_version"),
                "feature_spec": manifest.get("feature_spec"),
                "status": manifest.get("status") or manifest.get("evidence_level"),
                "entries": summary_entries,
            }
        )
    # A10 freeze record's 54 critical artifacts (hash snapshot owned by A10).
    freeze_path = E / "models/A10/FREEZE-B5-R1.json"
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    freeze_bad: list[dict[str, Any]] = []
    for item in freeze.get("critical_artifacts", []):
        p = E / item["path"]
        if not p.is_file() or sha_file(p) != item.get("sha256") or (item.get("bytes") is not None and p.stat().st_size != item["bytes"]):
            freeze_bad.append(item)
    # A08 declared manifest validation fields (A08 own checked count, report verbatim).
    a08_validation = {}
    for spec in FAMILIES:
        if spec["module"] == "A08":
            m = json.loads((E / spec["manifest"]).read_text(encoding="utf-8"))
            a08_validation[spec["key"]] = m.get("sha256_validation")
    counts_by_class: dict[str, int] = {}
    for fam in families_out:
        counts_by_class[fam["model_class"]] = counts_by_class.get(fam["model_class"], 0) + fam["model_count"]
    return {
        "schema_version": SCHEMA_PREFIX + "frozen_source_models.v1",
        "contract_version": "1.0.0",
        "owner": "A00",
        "purpose": "read-only source model inventory snapshot for batch-7 A17 export/parity; no model was modified",
        "classification_legend": {
            "real_frozen_deployment_backup_model": "real trained weights with explicit FROZEN_BATCH5 records; A17 may export deployment_full",
            "real_causal_streaming_model": "real trained causal streaming weights; deployment_full 7 are A17 source candidates, 140 LOSO are evaluation folds only",
            "offline_research_model": "real trained offline research weights; NOT streaming/end-side eligible; do not export to T1",
            "offline_lookahead_model": "real trained offline models that use future +2/+4-bin features; NEVER load into T1",
            "test_fixture": "in-memory/dummy estimators and synthetic samples in tests; never a source model for export",
        },
        "classification_summary": counts_by_class,
        "deployment_candidate_shortlist": {
            "a10_full": {
                "model_id": "a10_emg_flex_ws_full",
                "model_version": "2.0.0",
                "card_path": "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json",
                "weights_path": "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/model.joblib",
                "feature_scope": "whole_session",
                "mdf_profile": "welch_v04",
                "branch": "raw",
                "feature_version": "2.0.0+welch-v04",
                "classes": ["bench", "curl", "fly", "lateral_raise", "shoulder_press"],
            },
            "a08_causal_deployment_full": [
                {
                    "mode": mode,
                    "model_id": f"a08.causal_streaming.{mode}.deployment_full.v1.0.0",
                    "card_path": f"models/A08/causal_streaming/1.0.0/deployment_full/{mode}/model_card.json",
                    "weights_path": f"models/A08/causal_streaming/1.0.0/deployment_full/{mode}/model.joblib",
                }
                for mode in MODES
            ],
            "warning": "A17 must still verify model-card SHA and exact feature order; A00 does not export or bless any bundle here",
        },
        "a10_freeze_record": {
            "path": "models/A10/FREEZE-B5-R1.json",
            "sha256": sha_file(freeze_path),
            "freeze_id": freeze.get("freeze_id"),
            "status": freeze.get("status"),
            "critical_artifacts_checked": len(freeze.get("critical_artifacts", [])),
            "critical_artifacts_mismatches": len(freeze_bad),
        },
        "a08_declared_sha_validation": a08_validation,
        "test_fixtures_not_source_models": [
            {"path": "tests/unit/A05/_helpers.py", "symbol": "FixedProbabilityEstimator"},
            {"path": "tests/unit/A10/a10_helpers.py", "symbol": "FixedProbabilityEstimator"},
            {"path": "tests/unit/A06/test_a06_review.py", "symbol": "_FixedEstimator"},
            {"path": "tests/unit/A08/_helpers.py", "symbol": "SequenceEstimator / FirstFeatureEstimator"},
            {"path": "tests/unit/A08/test_state_machine.py", "symbol": "_RecordingEstimator"},
            {"path": "tests/unit/A07/test_a07_whole_session.py", "symbol": "_DummyEstimator"},
            {"path": "experiments/A00/batch7_prepare/fixed_replay_input.v1.json", "symbol": "synthetic replay inputs; not device data"},
        ],
        "verification": {
            "families": len(families_out),
            "total_model_entries": sum(f["model_count"] for f in families_out),
            "weights_checked": n_weight_checked,
            "cards_checked": n_card_checked,
            "weight_sha256_mismatches": weight_mismatches,
            "card_sha256_mismatches": card_mismatches,
            "missing_files": missing,
            "all_weight_hashes_match": not weight_mismatches and not missing,
            "all_card_hashes_match": not card_mismatches and not missing,
            "all_refs_found": not missing,
        },
        "families": families_out,
    }


# ---------------------------------------------------------------------------
# 4) Contract and dependency status
# ---------------------------------------------------------------------------


def _dist_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def build_contract_dependency_status() -> dict[str, Any]:
    contract_files = [
        "contracts/v1/INTERFACES.md",
        "contracts/v1/OBJECT_DICTIONARY.md",
        "contracts/v1/VERSIONING.md",
        "contracts/v1/mdf_profiles.json",
        "contracts/v1/A00_REVIEW_RESPONSE.md",
        "contracts/v1/schema/contract.schema.json",
        "contracts/v1/schema/runtime_envelope.schema.json",
        "docs/integration/freeze.md",
        "pyproject.toml",
    ]
    pyproject_text = (E / "pyproject.toml").read_text(encoding="utf-8")
    node = shutil.which("node")
    node_version = None
    if node:
        try:
            node_version = subprocess.run(
                [node, "--version"], capture_output=True, text=True, check=True, timeout=20
            ).stdout.strip()
        except Exception:
            node_version = None
    return {
        "schema_version": SCHEMA_PREFIX + "contract_dependency_status.v1",
        "owner": "A00",
        "contract": {
            "version": "1.0.0",
            "freeze_tag": "A00-FREEZE-B1-R2",
            "mdf_profiles_interchangeable": False,
            "mdf_profiles": ["history_bin256", "app_legacy", "welch_v04"],
            "files": {name: {"sha256": sha_file(E / name), "bytes": (E / name).stat().st_size} for name in contract_files},
            "pyproject_sha256": sha_file(E / "pyproject.toml"),
            "dependency_declaration_from_pyproject": pyproject_text,
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
            "platform": platform.platform(),
        },
        "python_packages": {
            "numpy": _dist_version("numpy"),
            "scikit-learn": _dist_version("scikit-learn"),
            "joblib": _dist_version("joblib"),
            "jsonschema": _dist_version("jsonschema"),
            "pytest": _dist_version("pytest"),
            "pandas": _dist_version("pandas"),
            "scipy": _dist_version("scipy"),
        },
        "node": {"path": node, "version": node_version, "available_for_offline_7A_parity": bool(node_version)},
        "optional_dependency_flags": {
            "vqf": {"available": False, "note": "A06 official VQF not installed; gravity_reference only; not needed for batch-7 no-scale model export"},
            "camera_or_sensor_sdk": {"available": False, "note": "not used / not permitted"},
        },
        "no_new_dependency_declared": True,
        "a19_included": False,
        "contract_rule_notes": [
            "contract 1.0.0 schema types and runtime envelope are frozen; A00 only reads contracts/v1",
            "feature_scope/mdf_profile/branch/sampling/window/band/algorithm_version must be exact in model manifests",
            "A07 welch_v04 whole_session feature_version is 2.0.0+welch-v04",
            "app_legacy/history_bin256 remain read-only comparison profiles; not deployable model features",
        ],
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> None:
    HERES = HERE
    HERES.mkdir(parents=True, exist_ok=True)

    fixed_input = build_fixed_replay_input()
    input_path = write_json("fixed_replay_input.v1.json", fixed_input)
    input_sha = sha_file(input_path)

    sample = json.loads(
        (E / "experiments/A07/samples/a10_whole_session_feature_sample.v1.json").read_text(encoding="utf-8")
    )
    a07_fixture = json.loads(
        (E / "experiments/A07/fixed_vectors/js_parity_input.json").read_text(encoding="utf-8")
    )
    expected = {
        "schema_version": SCHEMA_PREFIX + "python_expected_outputs.v1",
        "contract_version": "1.0.0",
        "owner": "A00",
        "purpose": "Python reference outputs at key nodes for the fixed replay; parity targets for A17; not accuracy claims",
        "fixed_replay_input_sha256": input_sha,
        "comparison_rules": {
            "discrete_fields": "exact equality",
            "floating_fields": "rtol=1e-9, atol=1e-12 is sufficient for these fixed vectors; A10 RandomForest probabilities were observed to differ by 1 ULP between identical Python runs (e.g. lateral_raise 0.5746001341702143 vs 0.5746001341702144), so bitwise equality is NOT a valid requirement for probability floats",
            "first_divergence_policy": "record the first differing field/path and value; never change the expected vector to fit JS",
        },
        "nodes": {
            "a02_decode": expected_decode(fixed_input["a02_decode"]["line"]),
            "a07_filter": expected_a07_filter(a07_fixture),
            "a07_whole_session_features_and_a10_classification": expected_a10_whole_session(sample),
            "a08_causal_streaming": expected_a08(fixed_input),
            "downstream_anchors": anchor_summaries(),
        },
    }
    write_json("python_expected_outputs.v1.json", expected)

    inventory = build_source_model_inventory()
    write_json("frozen_source_models.v1.json", inventory)
    contract_dep = build_contract_dependency_status()
    write_json("contract_dependency_status.v1.json", contract_dep)

    print(
        json.dumps(
            {
                "input_sha256": input_sha,
                "source_models_weights_checked": inventory["verification"]["weights_checked"],
                "source_models_cards_checked": inventory["verification"]["cards_checked"],
                "weight_mismatches": len(inventory["verification"]["weight_sha256_mismatches"]),
                "card_mismatches": len(inventory["verification"]["card_sha256_mismatches"]),
                "missing": len(inventory["verification"]["missing_files"]),
                "a10_critical_checked": inventory["a10_freeze_record"]["critical_artifacts_checked"],
                "a10_critical_mismatches": inventory["a10_freeze_record"]["critical_artifacts_mismatches"],
                "a08_modes": list(expected["nodes"]["a08_causal_streaming"]["modes"]),
                "node_a10_class": expected["nodes"]["a07_whole_session_features_and_a10_classification"]["probability_class_node"]["predicted_class"],
                "node_a10_conf": expected["nodes"]["a07_whole_session_features_and_a10_classification"]["probability_class_node"]["confidence"],
                "input_size": input_path.stat().st_size,
            },
            ensure_ascii=False,
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
