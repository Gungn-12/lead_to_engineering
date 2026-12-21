#!/usr/bin/env python3
"""A17 7A · build read-only source audit + real-model threshold cases.

Writes only under experiments/A17/7a/.  Does not touch W, models/, smartmuscle/
or any other role's paths.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

OUT = E / "experiments/A17/7a"
W = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source")

FILES_TO_HASH = [
    "contracts/v1/INTERFACES.md",
    "contracts/v1/mdf_profiles.json",
    "models/A05/given_segment/1.0.0/manifest.json",
    "models/A05/auto_segment/1.0.0/manifest.json",
    "models/A08/causal_streaming/1.0.0/manifest.json",
    "models/A08/offline_baseline/1.0.0/manifest.json",
    "models/A10/manifest.v2.json",
    "models/A10/deployment_backup/2.0.0/manifest.json",
    "models/A10/FREEZE-B5-R1.json",
    "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json",
    "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/model.joblib",
    "experiments/A00/batch7_prepare/fixed_replay_input.v1.json",
    "experiments/A00/batch7_prepare/python_expected_outputs.v1.json",
    "experiments/A00/batch7_prepare/frozen_source_models.v1.json",
]


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, obj) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def node_filters() -> dict:
    wf = W / "assets/studio/filters.js"
    code = (
        "const f=require(process.argv[1]);"
        "process.stdout.write(JSON.stringify(f));"
    )
    out = subprocess.run(
        ["node", "-e", code, str(wf)], capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout)


def build_source_audit() -> dict:
    from smartmuscle.emg_features.filtering import (
        BAND_SOS_500,
        NOTCH50_SOS_500,
        NOTCH60_SOS_500,
    )

    hashes = {rel: sha256_file(E / rel) for rel in FILES_TO_HASH}
    for name in ["filters.js", "engine.js", "camera.js", "index.src.html", "smartmuscle-protocol.js"]:
        hashes[f"W/assets/studio/{name}"] = sha256_file(W / "assets/studio" / name)

    frozen = read_json(E / "experiments/A00/batch7_prepare/frozen_source_models.v1.json")
    a10_card = read_json(E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json")
    a08_manifest = read_json(E / "models/A08/causal_streaming/1.0.0/manifest.json")
    a10_root = read_json(E / "models/A10/manifest.v2.json")

    f = node_filters()
    band_eq = [list(r) for r in BAND_SOS_500] == f["500"]["band"]
    n50_eq = [list(r) for r in NOTCH50_SOS_500] == f["500"]["notch50"]
    n60_eq = [list(r) for r in NOTCH60_SOS_500] == f["500"]["notch60"]

    html = (W / "assets/studio/index.src.html").read_text(encoding="utf-8")
    script_order = re.findall(r'<script[^>]*\bsrc="([^"]+)"', html)
    # only the listed order; do not execute or alter W
    engine = (W / "assets/studio/engine.js").read_text(encoding="utf-8").splitlines()
    camera = (W / "assets/studio/camera.js").read_text(encoding="utf-8").splitlines()
    threshold_locations = [
        {"file": "W/assets/studio/engine.js", "line": 120, "text": engine[119].strip()},
        {"file": "W/assets/studio/engine.js", "line": 51, "text": engine[50].strip()},
        {"file": "W/assets/studio/filters.js", "line": 1, "text": "globalThis.SignalFilters = ... (coeffs compared above)"},
        {"file": "W/assets/studio/camera.js", "line": 58, "text": camera[57].strip()},
        {"file": "W/assets/studio/camera.js", "line": 59, "text": camera[58].strip()},
        {"file": "W/assets/studio/camera.js", "line": 63, "text": camera[62].strip()},
        {"file": "W/assets/studio/engine.js", "line": 209, "text": engine[208].strip()},
    ]

    return {
        "schema_version": "a17.7a.source_audit.v1",
        "owner": "A17",
        "generated_at_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "contract": {
            "path": "contracts/v1/INTERFACES.md",
            "sha256": hashes["contracts/v1/INTERFACES.md"],
            "mdf_profiles_sha256": hashes["contracts/v1/mdf_profiles.json"],
            "contract_version": "1.0.0",
            "a17_public_names": ["export_model", "loadModel", "processBlock", "finalizeSet"],
        },
        "file_hashes": hashes,
        "frozen_snapshot": {
            "path": "experiments/A00/batch7_prepare/frozen_source_models.v1.json",
            "sha256": hashes["experiments/A00/batch7_prepare/frozen_source_models.v1.json"],
            "classification_summary": frozen.get("classification_summary"),
            "verification": frozen.get("verification"),
            "classification_note": "copied read-only from the A00 snapshot; not recomputed here except sha above",
        },
        "a10": {
            "root_manifest": "models/A10/manifest.v2.json",
            "root_manifest_sha256": hashes["models/A10/manifest.v2.json"],
            "root_model_count": a10_root.get("model_count"),
            "deployment_backup_family": "models/A10/deployment_backup/2.0.0",
            "full_card": "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json",
            "card_sha256": hashes["models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json"],
            "weights": "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/model.joblib",
            "weights_sha256": a10_card["weights_sha256"],
            "weights_sha256_actual": sha256_file(E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/model.joblib"),
            "model_id": a10_card["model_id"],
            "model_version": a10_card["model_version"],
            "module_version": a10_card["module_version"],
            "feature_version": a10_card["feature_spec"]["feature_version"],
            "mdf_profile": a10_card["feature_spec"]["mdf_profile"],
            "feature_scope": a10_card["feature_spec"]["feature_scope"],
            "classes": a10_card["classes"],
            "freeze_id": a10_root.get("deployment_backup", {}).get("freeze_id"),
            "freeze_status": a10_root.get("deployment_backup", {}).get("status"),
            "weights_sha_matches_card": a10_card["weights_sha256"] == a10_card["a01_model_manifest"]["weights_sha256"],
        },
        "a08": {
            "manifest": "models/A08/causal_streaming/1.0.0/manifest.json",
            "manifest_sha256": hashes["models/A08/causal_streaming/1.0.0/manifest.json"],
            "model_count": a08_manifest.get("model_count"),
            "deployment_full_model_count": a08_manifest.get("deployment_full_model_count"),
            "modes": a08_manifest.get("modes"),
            "sha256_validation": a08_manifest.get("sha256_validation"),
            "streaming_feature_version": a08_manifest.get("feature_version"),
            "causal_offsets_bins": a08_manifest.get("config", {}).get("parameters", {}).get("causal_offsets_bins"),
            "warmup_bins": a08_manifest.get("config", {}).get("parameters", {}).get("warmup_bins"),
            "offline_baseline_note": "147 offline_baseline models have future_feature_offsets_present=true; permanently banned from T1/A17 real-time",
        },
        "a05": {
            "given_segment_manifest_sha256": hashes["models/A05/given_segment/1.0.0/manifest.json"],
            "auto_segment_manifest_sha256": hashes["models/A05/auto_segment/1.0.0/manifest.json"],
            "exportable_for_end_side": False,
            "reason": "no frozen deployment model: all A05 models are offline research / historical saved-boundary backtests",
        },
        "w_filters_js": {
            "path": "工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js",
            "sha256": hashes["W/assets/studio/filters.js"],
            "fs_keys": list(f.keys()),
            "band_500_equals_a07_BAND_SOS_500": bool(band_eq),
            "notch50_500_equals_a07_NOTCH50_SOS_500": bool(n50_eq),
            "notch60_500_equals_a07_NOTCH60_SOS_500": bool(n60_eq),
            "note": "7A only verifies coefficients; causal filter state / streaming use is not part of 7A",
        },
        "w_loading_order_readonly_audit": {
            "index_src_html_sha256": hashes["W/assets/studio/index.src.html"],
            "script_src_order": script_order,
            "globals": {
                "filters.js": "globalThis.SignalFilters (keys 500,1000,2000)",
                "engine.js": "root.Muscle = {Session,restoreSession,Filter,powerSpectrum,features,packet,DEFAULT,average,median}",
                "smartmuscle-protocol.js": "root.SmartMuscleProtocol",
                "camera.js": "top-level browser script functions (angle, infer, resetPose, ...); no module export",
            },
            "note": "script order = smartmuscle-protocol.js in <head>; filters.js, engine.js then the rest of the body scripts; camera.js after transport.js",
            "threshold_locations": threshold_locations,
        },
    }


def _f32_up(x: float) -> float:
    t = np.float32(x)
    if float(t) > x:
        return float(t)
    return float(np.nextafter(t, np.float32(np.inf), dtype=np.float32))


def _f32_down(x: float) -> float:
    t = np.float32(x)
    if float(t) < x:
        return float(t)
    return float(np.nextafter(t, np.float32(-np.inf), dtype=np.float32))


def build_threshold_cases() -> dict:
    from smartmuscle.classification.model import load_classifier_model
    from smartmuscle.detection.model import load_detector_model

    # -------- A10: tree 0 root, feature 5, threshold 218086.0 (float32 exact)
    card_path = E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json"
    cm = load_classifier_model(card_path, verify_digest=True)
    rf = cm.estimator
    t = rf.estimators_[0].tree_
    node = 0
    feat = int(t.feature[node])
    thr = float(t.threshold[node])
    assert float(np.float32(thr)) == thr, "A10 threshold must be float32-exact"
    x = np.zeros(14, dtype=np.float64)
    x[feat] = thr
    x_up = x.copy()
    x_up[feat] = _f32_up(thr)
    x_dn = x.copy()
    x_dn[feat] = _f32_down(thr)
    p_eq = rf.predict_proba(x.reshape(1, -1))[0].tolist()
    p_up = rf.predict_proba(x_up.reshape(1, -1))[0].tolist()
    p_dn = rf.predict_proba(x_dn.reshape(1, -1))[0].tolist()
    assert sum(abs(a - b) for a, b in zip(p_eq, p_up)) > 1e-6, "adjacent above must change the branch"
    classes = [str(c) for c in rf.classes_]
    a10_case = {
        "id": "a10_emg_flex_ws_full.tree0.root_feature5",
        "bundle_id": "a10_emg_flex_ws_full",
        "model_id": cm.model_id,
        "node": {"tree_index": 0, "node_index": node, "feature_index": feat, "threshold": thr},
        "threshold_is_float32_exact": True,
        "vectors": {
            "equal": x.tolist(),
            "next_float32_up": x_up.tolist(),
            "next_float32_down": x_dn.tolist(),
        },
        "next_float32_values": {"up": _f32_up(thr), "down": _f32_down(thr)},
        "python_probabilities": {"equal": p_eq, "next_float32_up": p_up, "next_float32_down": p_dn},
        "python_class_order": classes,
        "python_predicted_class": {
            "equal": classes[int(np.argmax(p_eq))],
            "next_float32_up": classes[int(np.argmax(p_up))],
            "next_float32_down": classes[int(np.argmax(p_dn))],
        },
        "note": (
            "x is zero except feature 5 = threshold. equal/down must take the LEFT branch; "
            "next float32 above must take RIGHT. Python probabilities are the gold for the Node test."
        ),
    }

    # -------- A08 emg_imu: search a reachable float32-exact split whose branch
    # change actually alters the positive probability.
    dm = load_detector_model(E / "models/A08/causal_streaming/1.0.0/deployment_full/emg_imu")
    rf8 = dm.estimator
    pos_idx = [int(c) for c in rf8.classes_].index(1)
    a08_case = None
    for ei, est in enumerate(rf8.estimators_):
        t8 = est.tree_
        if a08_case is not None:
            break
        par = {0: (None, None)}
        for n in range(t8.node_count):
            left = int(t8.children_left[n])
            if left != -1:
                par[left] = (n, "L")
                par[int(t8.children_right[n])] = (n, "R")
        for node in range(t8.node_count):
            if t8.children_left[node] == -1:
                continue
            thr8 = float(t8.threshold[node])
            f8 = int(t8.feature[node])
            if float(np.float32(thr8)) != thr8:
                continue
            path = []
            cur = node
            while par[cur][0] is not None:
                p, d = par[cur]
                path.append((p, d))
                cur = p
            path = path[::-1]
            feats = [int(t8.feature[p]) for p, _ in path] + [f8]
            if len(set(feats)) != len(feats):
                continue
            x8 = np.zeros(45, dtype=np.float64)
            ok = True
            for p, d in path:
                pf = int(t8.feature[p])
                pt = float(t8.threshold[p])
                x8[pf] = _f32_up(pt) if d == "R" else pt
                if d == "L" and not (np.float32(x8[pf]) <= pt):
                    ok = False
                    break
                if d == "R" and not (np.float32(x8[pf]) > pt):
                    ok = False
                    break
            if not ok:
                continue
            x8[f8] = thr8
            cur = 0
            while cur != node and t8.children_left[cur] != -1:
                cur = int(t8.children_left[cur]) if np.float32(x8[t8.feature[cur]]) <= t8.threshold[cur] else int(t8.children_right[cur])
            if cur != node:
                continue
            x8_up = x8.copy()
            x8_up[f8] = _f32_up(thr8)
            cur = 0
            while cur != node and t8.children_left[cur] != -1:
                cur = int(t8.children_left[cur]) if np.float32(x8_up[t8.feature[cur]]) <= t8.threshold[cur] else int(t8.children_right[cur])
            if cur != node or not (np.float32(x8_up[f8]) > thr8):
                continue
            pp_eq = float(rf8.predict_proba(x8.reshape(1, -1))[0][pos_idx])
            pp_up = float(rf8.predict_proba(x8_up.reshape(1, -1))[0][pos_idx])
            if abs(pp_up - pp_eq) < 1e-5:
                continue
            x8_dn = x8.copy()
            x8_dn[f8] = _f32_down(thr8)
            pp_dn = float(rf8.predict_proba(x8_dn.reshape(1, -1))[0][pos_idx])
            a08_case = {
                "id": f"a08_causal_streaming_emg_imu.tree{ei}.node{node}_feature{f8}",
                "bundle_id": "a08_causal_streaming_emg_imu",
                "mode": "emg_imu",
                "model_id": dm.model_id,
                "node": {"tree_index": ei, "node_index": node, "feature_index": f8, "threshold": thr8},
                "threshold_is_float32_exact": True,
                "vectors": {
                    "equal": x8.tolist(),
                    "next_float32_up": x8_up.tolist(),
                    "next_float32_down": x8_dn.tolist(),
                },
                "next_float32_values": {"up": _f32_up(thr8), "down": _f32_down(thr8)},
                "python_positive_probability": {"equal": pp_eq, "next_float32_up": pp_up, "next_float32_down": pp_dn},
                "note": (
                    "binary classes [0,1], positive class probability; path ancestors set to "
                    "their threshold / next float32 above; target feature = threshold; the rest 0"
                ),
            }
            break
    assert a08_case is not None, "no reachable float32-exact A08 split with a visible probability change found"

    return {
        "schema_version": "a17.7a.real_threshold_cases.v1",
        "owner": "A17",
        "purpose": (
            "real-model threshold equality and float32-adjacent vectors; Python gold computed by "
            "sklearn RandomForestClassifier.predict_proba on the frozen source estimator"
        ),
        "tolerance": {"rtol": 1e-9, "atol": 1e-12},
        "caveat": (
            "A10 sklearn n_jobs=4 may change summation order by <=1 ULP between Python processes; "
            "compare with tolerance, never bitwise"
        ),
        "cases": [a10_case, a08_case],
    }


def build_failure_inputs() -> dict:
    return {
        "schema_version": "a17.7a.failure_inputs.v1",
        "owner": "A17",
        "purpose": "minimal failing inputs and expected stable error codes (7A loaders/features)",
        "cases": [
            {
                "id": "dimension_mismatch_13_for_14",
                "input": {"bundle": "a10_emg_flex_ws_full", "feature_vector_length": 13},
                "expected_code": "feature_dimension_mismatch",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "feature_order_swapped_first_two",
                "input": {"bundle": "a08_causal_streaming_emg_imu", "swapped_indices": [0, 1]},
                "expected_code": "feature_order_mismatch",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "missing_flex_channel",
                "input": {"signals": {"emg": "5000 samples", "flex": "absent"}, "rep_ms": [1000, 2000]},
                "expected": {"status": "unavailable", "reason": "flex_signal_unavailable", "values": None},
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "missing_imu_channel_for_base_features",
                "input": {"raw": {"emg": "550 samples", "flex": "55 samples", "imu": "absent"}},
                "expected_code": "missing_modality",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "manifest_mdf_profile_tampered_history_bin256",
                "input": {"bundle": "a10_emg_flex_ws_full", "mutate": "feature_spec.mdf_profile='history_bin256' + manifest.sha256 recomputed"},
                "expected_code": "feature_spec_inconsistent",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "explicit_mdf_expectation_history_bin256",
                "input": {"bundle": "a10_emg_flex_ws_full", "loadModel_expect": {"mdf_profile": "history_bin256"}},
                "expected_code": "model_compatibility_mismatch",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "model_version_conflict",
                "input": {"bundle": "a08_causal_streaming_emg_imu", "loadModel_expect": {"model_version": "9.9.9"}},
                "expected_code": "model_compatibility_mismatch",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "truncated_forest_half",
                "input": {"bundle": "a08_causal_streaming_emg", "forest_bytes": "half of manifest bytes"},
                "expected_code": "forest_truncated",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "same_length_forest_byte_flip",
                "input": {"bundle": "fixtures/a17_fixed_tree_fixture_v1", "mutate": "flip one byte of forest.json"},
                "expected_code": "forest_digest_mismatch",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "fixture_loaded_as_deployable",
                "input": {"bundle": "fixtures/a17_fixed_tree_fixture_v1", "allowFixture": False},
                "expected_code": "bundle_not_deployable",
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "exact_class_tie_fixture",
                "input": {"bundle": "fixtures/a17_tie_fixture_v1", "x": 1.0},
                "expected": {"probabilities": [0.5, 0.5], "predictedClass": "alpha", "tie": True},
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "threshold_equality_fixture",
                "input": {"bundle": "fixtures/a17_fixed_tree_fixture_v1", "vector": [1.0, 0.0]},
                "expected": {"predictedClass": "alpha", "note": "x == threshold goes LEFT (<=)"},
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "threshold_next_float32_fixture",
                "input": {"bundle": "fixtures/a17_fixed_tree_fixture_v1", "vector": [1.0000001192092896, 0.0]},
                "expected": {"predictedClass": "gamma"},
                "observed_in": "deployment/tests/01_bundle_loader.test.mjs",
            },
            {
                "id": "wrong_model_kind_for_whole_session",
                "input": {"bundle": "a08_causal_streaming_emg_imu", "call": "classifyWholeSession"},
                "expected_code": "wrong_model_kind",
                "observed_in": "deployment/src/inference.mjs",
            },
        ],
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / "source_audit_7a.json", build_source_audit())
    write_json(OUT / "real_threshold_cases_7a.json", build_threshold_cases())
    write_json(OUT / "failure_inputs_7a.json", build_failure_inputs())
    print("wrote source_audit_7a.json, real_threshold_cases_7a.json, failure_inputs_7a.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
