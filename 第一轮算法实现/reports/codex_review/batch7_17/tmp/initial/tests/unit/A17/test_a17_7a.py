"""A17 7A · pytest checks for model export, bundle integrity, Node parity, W audit.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node runtime unavailable")


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_json(rel: str):
    return json.loads((E / rel).read_text(encoding="utf-8"))


SCRATCH = E / "experiments/A17/repair1/test_scratch/pytest_7a"
SCRATCH.mkdir(parents=True, exist_ok=True)


def scratch_json(name: str):
    return json.loads((SCRATCH / name).read_text(encoding="utf-8"))


def run_node(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    assert NODE is not None
    env = dict(os.environ)
    env["A17_EVIDENCE_DIR"] = str(SCRATCH)  # isolate CLI evidence writes
    return subprocess.run(
        [NODE, *args], cwd=str(cwd or E), capture_output=True, text=True, timeout=300, env=env
    )


def test_bundle_index_counts_and_digest_pins():
    index = read_json("models/bundles/bundle_index.json")
    assert index["schema_version"] == "a17.bundle_index.v1"
    assert index["bundle_count"] == 8
    assert index["fixture_count"] == 2
    reals = [e for e in index["exported_bundles"] if not e.get("fixture")]
    fixtures = [e for e in index["exported_bundles"] if e.get("fixture")]
    assert len(reals) == 8 and len(fixtures) == 2
    for entry in index["exported_bundles"]:
        d = E / "models/bundles" / entry["path"]
        assert sha_file(d / "manifest.json") == entry["manifest_sha256"], entry["bundle_id"]
        assert sha_file(d / "forest.json") == entry["forest_sha256"], entry["bundle_id"]
        assert (
            (d / "manifest.sha256").read_text(encoding="utf-8").split()[0]
            == entry["manifest_sha256"]
        )
    # A05 is explicitly unavailable, no A05 bundle exists
    assert index["a05_unavailable"]["exportable_for_end_side"] is False
    assert index["a05_unavailable"]["no_bundle_written"] is True
    assert not any("a05" in e["bundle_id"].lower() for e in index["exported_bundles"])
    reasons = {x["reason_code"] for x in index["not_exported"]}
    assert "offline_lookahead_model_permanently_banned_from_t1" in reasons
    assert "no_deployable_frozen_model" in reasons


def test_real_bundle_manifests_have_required_contract_and_source_pins():
    index = read_json("models/bundles/bundle_index.json")
    reals = [e for e in index["exported_bundles"] if not e.get("fixture")]
    assert len(reals) == 8
    a10 = [e for e in reals if e["bundle_id"] == "a10_emg_flex_ws_full"]
    assert len(a10) == 1
    a08 = [e for e in reals if e["bundle_id"].startswith("a08_causal_streaming_")]
    assert len(a08) == 7
    for entry in reals:
        manifest = read_json("models/bundles/" + entry["manifest_path"])
        assert manifest["schema_version"] == "a17.model_bundle.v1"
        assert manifest["deployable"] is True
        assert manifest["validation"]["real_weights"] is True
        assert manifest["validation"]["fixture"] is False
        # required descriptive fields (source / training / feature order / units / checksum)
        for key in (
            "model_id",
            "model_version",
            "module_version",
            "model_kind",
            "classes",
            "n_features",
            "n_estimators",
            "training",
            "thresholds",
            "estimator",
        ):
            assert key in manifest["model"], (entry["bundle_id"], key)
        fs = manifest["feature_spec"]
        assert fs["dimension"] == len(fs["names"]) == len(fs["units"]) == manifest["forest"]["counts"]["n_features"]
        assert len(set(fs["names"])) == fs["dimension"]
        assert "preprocessing" in manifest
        assert "inference" in manifest
        # source weights/card on disk match the recorded SHAs
        assert sha_file(E / manifest["source"]["weights_path"]) == manifest["source"]["weights_sha256"]
        assert sha_file(E / manifest["source"]["card_path"]) == manifest["source"]["card_sha256"]
        # forest hash matches file
        assert sha_file(E / "models/bundles" / entry["path"] / "forest.json") == manifest["forest"]["sha256"]
        assert manifest["forest"]["bytes"] == (E / "models/bundles" / entry["path"] / "forest.json").stat().st_size

    a10_manifest = read_json("models/bundles/a10_emg_flex_ws_full/manifest.json")
    assert a10_manifest["streaming_eligible"] is False
    assert a10_manifest["feature_spec"]["feature_scope"] == "whole_session"
    assert a10_manifest["feature_spec"]["mdf_profile"] == "welch_v04"
    assert a10_manifest["feature_spec"]["algorithm_version"] == "welch_v04"
    assert a10_manifest["feature_spec"]["window_samples"] == 256
    assert a10_manifest["feature_spec"]["overlap_samples"] == 128
    assert a10_manifest["feature_spec"]["band_hz"] == [20.0, 210.0]
    assert a10_manifest["model"]["classes"] == ["bench", "curl", "fly", "lateral_raise", "shoulder_press"]
    assert a10_manifest["forest"]["counts"] == {
        "n_trees": 100, "n_nodes": 89404, "n_leaves": 44752, "n_features": 14, "n_classes": 5,
    }
    for m in a08:
        mm = read_json("models/bundles/" + m["manifest_path"])
        assert mm["streaming_eligible"] is True
        assert mm["model"]["future_feature_offsets_present"] is False
        assert mm["feature_spec"]["offsets_bins"] == [-8, -6, -4, -2, 0]
        assert mm["model"]["n_estimators"] == 36
        assert mm["model"]["warmup_bins"] == 50


def test_export_model_public_entry_and_check_all_are_reproducible():
    from deployment.export_model import check_all, export_model
    from smartmuscle.classification.model import load_classifier_model

    r = check_all()
    assert r["ok"] is True
    assert r["checked"] == 16

    card_path = E / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    cm = load_classifier_model(card_path, verify_digest=True)
    payload = export_model(cm.estimator, card)
    assert set(payload) == {"manifest", "forest"}
    forest = payload["forest"]
    assert forest["n_trees"] == 100
    assert forest["n_features"] == 14
    assert sum(t["n_nodes"] for t in forest["trees"]) == 89404
    assert sum(1 for t in forest["trees"] for c in t["children_left"] if c == -1) == 44752
    assert payload["manifest"]["feature_spec"]["mdf_profile"] == "welch_v04"
    assert payload["manifest"]["model"]["model_id"] == "a10_emg_flex_ws_full"
    # first tree's leaf distributions are normalized sklearn proportions
    t0 = forest["trees"][0]
    for i, left in enumerate(t0["children_left"]):
        if left == -1:
            assert abs(sum(t0["value"][i]) - 1.0) <= 1e-9


def test_offline_lookahead_model_is_refused_by_export_model():
    from deployment.export_model import ExportError, export_model
    from smartmuscle.detection.model import load_detector_model

    d = E / "models/A08/offline_baseline/1.0.0/deployment_full/emg"
    card = json.loads((d / "model_card.json").read_text(encoding="utf-8"))
    assert card["future_feature_offsets_present"] is True
    assert card["streaming_eligible"] is False
    detector = load_detector_model(d)
    with pytest.raises(ExportError) as excinfo:
        export_model(detector, card)
    assert excinfo.value.code == "source_not_streaming_eligible"


def test_a05_unavailable_record_is_explicit():
    from deployment.export_model import a05_unavailable_record

    r = a05_unavailable_record()
    assert r["family"] == "A05"
    assert r["exportable_for_end_side"] is False
    assert r["reason_code"] == "no_deployable_frozen_model"
    given = json.loads((E / "models/A05/given_segment/1.0.0/manifest.json").read_text(encoding="utf-8"))
    auto = json.loads((E / "models/A05/auto_segment/1.0.0/manifest.json").read_text(encoding="utf-8"))
    assert given["applicable_path"]["streaming_eligible"] is False
    assert given["applicable_path"]["auto_segment_eligible_without_refit"] is False
    assert auto["applicable_path"]["streaming_eligible"] is False
    assert auto["applicable_path"]["production_deployed"] is False
    assert auto.get("boundary_source") == "a09_auto"
    assert r["given_segment_manifest_sha256"] == sha_file(E / "models/A05/given_segment/1.0.0/manifest.json")
    assert r["auto_segment_manifest_sha256"] == sha_file(E / "models/A05/auto_segment/1.0.0/manifest.json")


@needs_node
def test_w_filters_js_matches_frozen_a07_sos_exactly():
    from smartmuscle.emg_features.filtering import (
        BAND_SOS_500,
        NOTCH50_SOS_500,
        NOTCH60_SOS_500,
    )

    wf = Path("/Users/huangleran/Desktop/lead_to_engineering/工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js")
    code = "const f=require(process.argv[1]);process.stdout.write(JSON.stringify(f));"
    p = run_node("-e", code, str(wf))
    assert p.returncode == 0, p.stderr
    f = json.loads(p.stdout)
    assert list(f.keys()) == ["500", "1000", "2000"]
    assert [list(r) for r in BAND_SOS_500] == f["500"]["band"]
    assert [list(r) for r in NOTCH50_SOS_500] == f["500"]["notch50"]
    assert [list(r) for r in NOTCH60_SOS_500] == f["500"]["notch60"]
    audit = read_json("experiments/A17/7a/source_audit_7a.json")
    assert audit["w_filters_js"]["band_500_equals_a07_BAND_SOS_500"] is True
    assert audit["w_filters_js"]["notch50_500_equals_a07_NOTCH50_SOS_500"] is True
    assert audit["w_filters_js"]["notch60_500_equals_a07_NOTCH60_SOS_500"] is True
    assert sha_file(wf) == audit["w_filters_js"]["sha256"]


@needs_node
def test_node_test_suite_passes():
    files = sorted(str(p.relative_to(E)) for p in (E / "deployment/tests").glob("*.test.mjs"))
    assert len(files) >= 8
    p = run_node("--test", *files)
    assert p.returncode == 0, p.stdout[-4000:] + p.stderr[-2000:]
    combined = p.stdout + p.stderr
    assert "fail 0" in combined
    # 134 node:test cases after batch7_11: 129 after batch7_10 + 5 time-boundary regressions
    assert "ℹ pass 134" in combined or "# pass 134" in combined


@needs_node
def test_node_parity_86_checks_pass():
    p = run_node("deployment/cli/run_parity_7a.mjs", "--quiet")
    assert p.returncode == 0, p.stderr[-2000:]
    r = scratch_json("node_parity_7a_result.json")
    assert r["schema_version"] == "a17.7a.node_parity.v1"
    assert r["summary"]["ok"] is True
    assert r["summary"]["total_checks"] == 86
    assert r["summary"]["passed"] == 86
    assert r["summary"]["failed"] == 0
    assert r["first_divergence"] is None
    assert r["node_version"].startswith("v")
    # A10 numeric tolerance stays tiny; A08 fixed vector is bit-identical
    a10 = next(c for c in r["checks"] if c["id"] == "a10.feature.values")
    assert a10["max_abs_diff"] <= 2e-15
    a08float = [c for c in r["checks"] if c["id"].startswith("a08.") and c["kind"] == "float_array"]
    assert a08float and all(c["max_abs_diff"] == 0 for c in a08float)


@needs_node
def test_real_threshold_parity_and_first_divergence_demo():
    p = run_node("deployment/cli/real_threshold_parity_7a.mjs")
    assert p.returncode == 0, p.stderr
    r = scratch_json("real_threshold_parity_7a_result.json")
    assert r["summary"]["ok"] is True
    assert r["summary"]["total_checks"] == 9
    assert r["summary"]["failed"] == 0
    assert r["first_divergence"] is None
    assert r["summary"]["max_abs_diff"] <= 1e-12

    q = run_node("deployment/cli/demo_first_divergence_7a.mjs")
    assert q.returncode == 0
    demo = scratch_json("first_divergence_demo.json")
    fd = demo["float_case"]["first_divergence"]
    assert fd["path"] == "a10.feature.values[2]"
    assert fd["abs_diff"] > 1e-12
    assert demo["float_case"]["mutated_index"] == 2
    assert demo["discrete_case"]["first_divergence"]["expected"] == "lateral_raise"
    assert demo["discrete_case"]["first_divergence"]["actual"] == "curl"


def test_python_reference_recompute_matches_a00_gold():
    """The Python side actually recomputes the same fixed vectors (not hardcoded)."""
    from smartmuscle.emg_features.whole_session import whole_session_features
    from smartmuscle.detection.features import build_base_features, build_window_features
    from smartmuscle.detection.model import load_detector_model
    from smartmuscle.detection.config import CAUSAL_STREAMING

    fixed = read_json("experiments/A00/batch7_prepare/fixed_replay_input.v1.json")
    expected = read_json("experiments/A00/batch7_prepare/python_expected_outputs.v1.json")
    sample = json.loads((E / fixed["a10_whole_session"]["input_path"]).read_text(encoding="utf-8"))
    feats = whole_session_features(
        fixed["a10_whole_session"]["rep"],
        {"emg": sample["input"]["signals"]["emg"], "flex": sample["input"]["signals"]["flex"]},
    )
    gold = expected["nodes"]["a07_whole_session_features_and_a10_classification"]["feature_node"]["values"]
    assert np.allclose(np.asarray(feats["values"], dtype=np.float64), np.asarray(gold), rtol=1e-9, atol=1e-12)
    assert feats["names"] == expected["nodes"]["a07_whole_session_features_and_a10_classification"]["feature_node"]["names"]

    block = fixed["a08_causal_streaming"]
    emg = np.asarray(block["emg"], dtype=np.float64)
    imu = np.asarray(block["imu"], dtype=np.float64)
    flex = np.asarray(block["flex"], dtype=np.float64)
    base, rest = build_base_features(emg, imu, flex, n_bins=block["n_bins"])
    mode = "emg_imu"
    F = build_window_features(base, mode, CAUSAL_STREAMING)
    gold_mode = expected["nodes"]["a08_causal_streaming"]["modes"][mode]
    tail = F[50:55].astype(np.float32)
    assert np.array_equal(tail, np.asarray(gold_mode["feature_tail_bins_50_54"], dtype=np.float32))
    det = load_detector_model(E / "models/A08/causal_streaming/1.0.0/deployment_full" / mode)
    probs = det.positive_probability(F)
    assert np.allclose(probs[50:55], np.asarray(gold_mode["probabilities_bins_50_54"]), rtol=1e-12, atol=0)


def test_failure_inputs_and_tie_fixture_are_documented_and_valid():
    fi = read_json("experiments/A17/7a/failure_inputs_7a.json")
    ids = {c["id"] for c in fi["cases"]}
    for need in [
        "dimension_mismatch_13_for_14",
        "feature_order_swapped_first_two",
        "missing_flex_channel",
        "manifest_mdf_profile_tampered_history_bin256",
        "truncated_forest_half",
        "exact_class_tie_fixture",
        "threshold_equality_fixture",
        "threshold_next_float32_fixture",
    ]:
        assert need in ids
    fix = read_json("models/bundles/fixtures/a17_tie_fixture_v1/manifest.json")
    assert fix["evidence_level"] == "synthetic_fixture_not_a_source_model"
    assert fix["deployable"] is False
    assert fix["model"]["classes"] == ["alpha", "beta"]
    fixed_tree = read_json("models/bundles/fixtures/a17_fixed_tree_fixture_v1/manifest.json")
    assert fixed_tree["deployable"] is False
    assert fixed_tree["feature_spec"]["names"] == ["x", "y"]
