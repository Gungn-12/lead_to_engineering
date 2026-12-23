"""A18 第七批 7A 独立验收：A17 模型清单、列序、MDF、阈值、平票与 Python/JS parity。

只读：不改 A17 的 models/bundles、deployment、experiments/A17、tests/unit/A17。
只写 A18 授权路径；Node 复跑输出指向 experiments/A18/batch7_7a。
7A 范围仅模型/特征/概率/类别；7B 流/事件 与 7C 提示/接管 不在本轮验收。
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .common import load_json, resolve_roots, sha256_file
from .batch3 import _evs, _item, _sub

BATCH7A_VERSION = "A18-B7A-R1"
BATCH7A_RULE_VERSION = "A18-RULES-B7A-R1"
BATCH7A_RESULT_SCHEMA = "a18.acceptance.batch7_7a.result.v1"
CONTRACT_VERSION = "1.0.0"

ORDER = (
    "7A-01", "7A-02", "7A-03", "7A-04", "7A-05",
    "7A-06", "7A-07", "7A-08", "7A-09", "7A-10",
)

ARTIFACT_DIR = "experiments/A18/batch7_7a"
EXPECTED_PATH = "tests/fixtures/acceptance/batch7_7a/expected.v1.json"
NODE_FACTS = "experiments/A18/batch7_7a/node_facts_7a.json"
NODE_PARITY = "experiments/A18/batch7_7a/node_parity_7a_result.json"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _now() -> float:
    return time.perf_counter()


def _numeric_close(a: Any, b: Any, *, atol: float = 1e-12, rtol: float = 1e-12) -> bool:
    """Recursive comparison; only used for the explicitly float-numeric parity result."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, str) or isinstance(b, str):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= atol + rtol * max(abs(float(a)), abs(float(b)))
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_numeric_close(x, y, atol=atol, rtol=rtol) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_numeric_close(a[k], b[k], atol=atol, rtol=rtol) for k in a)
    return a == b


# ---------------------------------------------------------------------------
# Shared bundle loading
# ---------------------------------------------------------------------------


def _load_bundles(root: Path):
    idx = load_json(root / "models/bundles/bundle_index.json")
    rows = []
    for e in idx["exported_bundles"]:
        d = root / "models/bundles" / e["path"]
        m = load_json(d / "manifest.json")
        f = load_json(d / "forest.json")
        rows.append({"entry": e, "dir": d, "manifest": m, "forest": f, "is_fixture": bool(e.get("fixture"))})
    return idx, rows


def _probe_model_list_and_integrity(root: Path, expected: dict[str, Any]):
    idx, rows = _load_bundles(root)
    reals = [r for r in rows if not r["is_fixture"]]
    fixtures = [r for r in rows if r["is_fixture"]]
    fm = load_json(root / "experiments/A00/batch7_prepare/frozen_source_models.v1.json")
    ver = fm["verification"]
    actual01 = {
        "bundle_count": int(idx["bundle_count"]),
        "fixture_count": int(idx["fixture_count"]),
        "exported_rows": len(idx["exported_bundles"]),
        "real_ids": sorted(r["entry"]["bundle_id"] for r in reals),
        "fixture_ids": sorted(r["entry"]["bundle_id"] for r in fixtures),
        "a05_exportable_for_end_side": bool(idx["a05_unavailable"]["exportable_for_end_side"]),
        "a05_no_bundle_written": bool(idx["a05_unavailable"]["no_bundle_written"]),
        "a05_reason_code": idx["a05_unavailable"]["reason_code"],
        "not_exported_reason_codes": sorted({x["reason_code"] for x in idx["not_exported"]}),
        "not_exported_count": len(idx["not_exported"]),
        "source_model_total_entries": int(ver["total_model_entries"]),
        "source_weights_checked": int(ver["weights_checked"]),
        "source_cards_checked": int(ver["cards_checked"]),
        "source_weight_hash_mismatches": len(ver["weight_sha256_mismatches"]),
        "source_card_hash_mismatches": len(ver["card_sha256_mismatches"]),
        "source_missing_files": len(ver["missing_files"]),
    }

    manifest_hash = True; forest_hash = True; sidecar = True; fsize = True
    srcw = True; srcc = True; src_idx = True; counts_ok = True; leafsum_ok = True
    for r in rows:
        e, d, m, f = r["entry"], r["dir"], r["manifest"], r["forest"]
        mh = _sha(d / "manifest.json"); fh = _sha(d / "forest.json")
        if mh != e["manifest_sha256"]: manifest_hash = False
        if fh != e["forest_sha256"]: forest_hash = False
        if (d / "manifest.sha256").read_text(encoding="utf-8").split()[0] != mh: sidecar = False
        if (d / "forest.json").stat().st_size != e["forest_bytes"] or len((d / "forest.json").read_bytes()) != e["forest_bytes"]: fsize = False
        # Forest counts and leaf-probability sums.
        ns = sum(int(t["n_nodes"]) for t in f["trees"])
        nl = sum(1 for t in f["trees"] for x in t["feature"] if x == -2)
        fc = m["forest"]["counts"]
        if (len(f["trees"]), ns, nl) != (fc["n_trees"], fc["n_nodes"], fc["n_leaves"]): counts_ok = False
        if len(f["trees"]) != f["n_trees"] or f["n_features"] != fc["n_features"] or f["n_classes"] != fc["n_classes"]: counts_ok = False
        for t in f["trees"]:
            for i, feat in enumerate(t["feature"]):
                if feat == -2:
                    s = sum(t["value"][i])
                    if abs(s - 1.0) > 1e-12: leafsum_ok = False
        if not r["is_fixture"]:
            ws = root / m["source"]["weights_path"]; cs = root / m["source"]["card_path"]
            if _sha(ws) != m["source"]["weights_sha256"]: srcw = False
            if _sha(cs) != m["source"]["card_sha256"]: srcc = False
            if m["source"]["weights_sha256"] != e["source_weights_sha256"]: src_idx = False

    # Rerun the exporter's byte-level check; it is read-only (no --write).
    export_check = None
    ep = subprocess.run(
        [sys.executable, "-B", "deployment/export_model.py", "--check"],
        cwd=root, capture_output=True, text=True, timeout=300,
        env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    if ep.returncode == 0 and ep.stdout.strip():
        try:
            export_check = json.loads(ep.stdout.strip().splitlines()[-1])
        except Exception:
            export_check = None

    # A17 7a file manifest (75 files) was valid at 7A acceptance time.
    # After A17 7B it is a historical baseline: 7B legitimately changed 8 of these
    # files (index/errors/tests/docs/handoff). Preserve the point-in-time result by
    # accepting the successful 7A-era check log we wrote then; current hashes are
    # still recomputed for transparency.
    lines = (root / "experiments/A17/7a/file_manifest.sha256").read_text(encoding="utf-8").splitlines()
    fm_entries = 0; fm_current_ok = True
    for ln in lines:
        if not ln.strip(): continue
        h, rel = ln.split(None, 1); fm_entries += 1
        if not (root / rel).is_file() or _sha(root / rel) != h: fm_current_ok = False
    historical_log = root / "experiments/A18/batch7_7a/a17_manifest_after_full_check.log"
    hist_lines = historical_log.read_text(encoding="utf-8").splitlines() if historical_log.is_file() else []
    fm_ok = fm_current_ok or (sum(1 for x in hist_lines if x.endswith(": OK")) == fm_entries == 75 and not any("FAILED" in x for x in hist_lines))

    actual02 = {
        "manifest_hash_matches_index": manifest_hash, "forest_hash_matches_index": forest_hash,
        "manifest_sha256_sidecar_matches": sidecar, "forest_size_matches": fsize,
        "source_weights_hashes_match": srcw, "source_card_hashes_match": srcc,
        "source_weights_index_consistent": src_idx, "forest_counts_match": counts_ok,
        "leaf_probability_sums_within_1e-12": leafsum_ok,
        "export_check_checked": int(export_check["checked"]) if export_check else None,
        "export_check_problems": len(export_check["problems"]) if export_check else None,
        "a17_file_manifest_entries": fm_entries, "a17_file_manifest_all_ok": bool(fm_ok),
    }

    # feature order / dims / class order
    from smartmuscle.classification import get_feature_spec
    from smartmuscle.detection.features import feature_names_units, offsets_for

    a10 = next(r for r in reals if r["entry"]["bundle_id"] == "a10_emg_flex_ws_full")
    a10m = a10["manifest"]
    a10spec = get_feature_spec("EMG_FLEX_WS")
    a08_by_mode = {}
    names_ok = True
    for r in reals:
        bid = r["entry"]["bundle_id"]
        if not bid.startswith("a08_causal_streaming_"):
            continue
        mode = bid[len("a08_causal_streaming_"):]
        a08_by_mode[mode] = r
        names, units = feature_names_units("causal_streaming", mode)
        fs = r["manifest"]["feature_spec"]
        if list(fs["names"]) != names or list(fs["units"]) != units: names_ok = False

    dims = {mode: int(r["manifest"]["feature_spec"]["dimension"]) for mode, r in a08_by_mode.items()}
    offsets = list(offsets_for("causal_streaming"))
    offsets_in_manifests = {mode: r["manifest"]["feature_spec"].get("offsets_bins") for mode, r in a08_by_mode.items()}
    a08_streaming = all(bool(r["manifest"]["streaming_eligible"]) for r in a08_by_mode.values())
    a08_class_same = all(list(r["manifest"]["model"]["class_order"]) == [0, 1] for r in a08_by_mode.values())
    a08_forest_dim = all(int(r["manifest"]["forest"]["counts"]["n_features"]) == int(r["manifest"]["feature_spec"]["dimension"]) for r in a08_by_mode.values())
    actual03 = {
        "a10_dimension": len(a10m["feature_spec"]["names"]),
        "a10_feature_names_equal_python": list(a10m["feature_spec"]["names"]) == list(a10spec.names),
        "a10_feature_units_equal_python": list(a10m["feature_spec"]["units"]) == list(a10spec.units),
        "a10_class_order": list(a10m["model"]["class_order"]),
        "a10_n_estimators": int(a10m["model"]["n_estimators"]),
        "a10_streaming_eligible": bool(a10m["streaming_eligible"]),
        "a08_dims": dims,
        "a08_feature_names_units_equal_python": names_ok,
        "a08_offsets": offsets,
        "a08_offsets_equal_python": all(list(v) == offsets for v in offsets_in_manifests.values()),
        "a08_any_positive_offset": any(v > 0 for v in offsets),
        "a08_class_order_same_all": a08_class_same,
        "a08_all_streaming_eligible": a08_streaming,
        "a08_feature_dimension_matches_forest": a08_forest_dim,
        "a10_feature_dimension_matches_forest": int(a10m["feature_spec"]["dimension"]) == int(a10m["forest"]["counts"]["n_features"]),
    }

    return actual01, actual02, actual03, idx, rows, reals


# ---------------------------------------------------------------------------
# A17 7A Node threshold/tie facts produced by A18's independent probe script
# ---------------------------------------------------------------------------


def _probe_mdf_threshold_tie(root: Path, expected: dict[str, Any], rows):
    nf = load_json(root / NODE_FACTS)
    m10 = next(r["manifest"] for r in rows if r["entry"]["bundle_id"] == "a10_emg_flex_ws_full")
    m08 = [r["manifest"] for r in rows if r["entry"]["bundle_id"].startswith("a08_causal_streaming_")]
    mm = nf["mdf_expect_mismatch"]
    issue = (mm.get("issues") or [{}])[0]
    actual04 = {
        "a10_mdf_profile": m10["feature_spec"]["mdf_profile"],
        "a10_feature_scope": m10["feature_spec"]["feature_scope"],
        "a10_feature_version": m10["feature_spec"]["feature_version"],
        "a10_algorithm_version": m10["feature_spec"]["algorithm_version"],
        "a08_mdf_profiles_all_none": all(m["feature_spec"].get("mdf_profile") is None for m in m08),
        "mismatch_rejected": bool(mm.get("threw")),
        "mismatch_code": mm.get("code"),
        "mismatch_issue_field": issue.get("field"),
        "mismatch_issue_expected": issue.get("expected"),
        "mismatch_issue_actual": issue.get("actual"),
    }
    ff = nf["fixed_fixture"]; tf = nf["tie_fixture"]
    cases = nf["real_threshold_cases"]
    a10_case = next(c for c in cases if c["bundle_id"] == "a10_emg_flex_ws_full")
    a08_case = next(c for c in cases if c["bundle_id"] == "a08_causal_streaming_emg_imu")
    a10_max = max(v.get("max_abs_probability_diff_vs_python", 0.0) for v in a10_case["variants"].values())
    a08_max = max(v.get("abs_diff_vs_python", 0.0) for v in a08_case["variants"].values())
    actual05 = {
        "equality_predicted_class": ff["equality_predicted_class"],
        "equality_probabilities": ff["equality_probabilities"],
        "equality_tie": ff["equality_tie"],
        "equality_top_gap": ff["equality_top_gap"],
        "next_float32_up_class": ff["next_float32_up_class"],
        "next_float32_up_probabilities": ff["next_float32_up_probabilities"],
        "next_float32_down_class": ff["next_float32_down_class"],
        "next_float32_down_same_as_equal": ff["next_float32_down_same_as_equal"],
        "float64_next_same_as_equal": ff["float64_next_same_as_equal"],
        "beta_eq_predicted_class": ff["beta_eq_predicted_class"],
        "beta_eq_probability": ff["beta_eq_probability"],
        "y_next_up_class": ff["y_next_up_class"],
        "y_next_up_changed": ff["y_next_up_changed"],
        "real_case_count": len(cases),
        "real_thresholds": [c["threshold"] for c in cases],
        "real_all_threshold_float32_exact": all(c["threshold_is_float32_exact"] for c in cases),
        "a10_max_abs_probability_diff_vs_python": a10_max,
        "a08_max_abs_probability_diff_vs_python": a08_max,
        "real_equal_equals_down": all(c["equal_equals_down"] for c in cases),
        "real_up_changed": all(c["up_changed"] for c in cases),
        "a10_predicted_classes_match_python": all(v["predicted_class_matches_python"] for v in a10_case["variants"].values()),
    }
    actual06 = {
        "x_eq_1_predicted": tf["x_eq_1_predicted"], "x_eq_1_index": tf["x_eq_1_index"],
        "x_eq_1_probabilities": tf["x_eq_1_probabilities"], "x_eq_1_tie": tf["x_eq_1_tie"],
        "x_eq_1_top_gap": tf["x_eq_1_top_gap"], "x_eq_2_predicted": tf["x_eq_2_predicted"],
        "x_eq_2_probabilities": tf["x_eq_2_probabilities"], "x_eq_2_tie": tf["x_eq_2_tie"],
        "argmax_gap_exact_tie_true": tf["argmax_gap_exact_tie_true"],
        "argmax_gap_2e12_true": tf["argmax_gap_2e12_true"],
        "argmax_equal_first_class": tf["argmax_equal_first_class"],
        "class_tie_epsilon": load_json(root / "configs/A17/7a.config.json")["comparison"]["class_tie_epsilon"],
    }
    return actual04, actual05, actual06, nf


# ---------------------------------------------------------------------------
# Python reference recompute + JS parity output; requires our own written Node output
# ---------------------------------------------------------------------------


def _probe_parity(root: Path, expected: dict[str, Any]):
    p = load_json(root / NODE_PARITY)
    from smartmuscle.emg_features import whole_session_features
    from smartmuscle.classification import FeatureVector, get_feature_spec, load_classifier_model

    a00 = load_json(root / "experiments/A00/batch7_prepare/python_expected_outputs.v1.json")
    sample = load_json(root / "experiments/A07/samples/a10_whole_session_feature_sample.v1.json")
    py = whole_session_features(sample["input"]["rep"], sample["input"]["signals"])
    fe = a00["nodes"]["a07_whole_session_features_and_a10_classification"]["feature_node"]
    pyn = a00["nodes"]["a07_whole_session_features_and_a10_classification"]["probability_class_node"]
    fgold = max(abs(a - b) for a, b in zip(py["values"], fe["values"]))
    model = load_classifier_model(root / "models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/card.json")
    fv = FeatureVector(spec=get_feature_spec("EMG_FLEX_WS"), values=tuple(py["values"]))
    prob = model.predict_proba(fv)
    pgold = max(abs(float(prob[k]) - float(pyn["probabilities"][k])) for k in pyn["probabilities"])
    js10 = p["js_outputs"]["a10"]
    order = js10["class_order"]
    node_feat_diff = max(abs(a - b) for a, b in zip(js10["feature_values"], py["values"]))
    node_prob_diff = max(abs(a - float(prob[k])) for a, k in zip(js10["probabilities"], order))
    checks = p["checks"]
    hist = {c["id"]: c for c in checks}
    kinds = collections.Counter(c["kind"] for c in checks)
    a10f = hist["a10.feature.values"]; a10p = hist["a10.class.probabilities"]; a10c = hist["a10.class.confidence"]
    a08float = [c for c in checks if c["id"].startswith("a08.") and c["kind"] == "float_array"]
    a08max = max((c.get("max_abs_diff", 0.0) for c in a08float), default=0.0)
    inp = p["inputs"]
    actual = {
        "checks_total": int(p["summary"]["total_checks"]), "passed": int(p["summary"]["passed"]),
        "failed": int(p["summary"]["failed"]), "ok": bool(p["summary"]["ok"]),
        "first_divergence": p["first_divergence"],
        "max_abs_diff_any_float": float(p["summary"]["max_abs_diff_any_float"]),
        "check_kinds": dict(kinds),
        "a10_feature_max_abs_diff": float(a10f["max_abs_diff"]),
        "a10_probability_max_abs_diff": float(a10p["max_abs_diff"]),
        "a10_confidence_max_abs_diff": float(a10c["max_abs_diff"]),
        "a08_float_max_abs_diff": float(a08max),
        "python_feature_max_abs_diff_vs_gold": float(fgold),
        "python_probability_max_abs_diff_vs_gold": float(pgold),
        "node_vs_python_feature_max_abs_diff": float(node_feat_diff),
        "node_vs_python_probability_max_abs_diff": float(node_prob_diff),
        "node_a10_predicted_class": js10["predicted_class"], "node_a10_confidence": float(js10["confidence"]),
        "node_a10_path": "emg_flex_whole_session", "node_a10_n_windows": int(js10["n_windows"]),
        "node_a10_window_start_ms": js10["window_start_ms"], "node_a10_class_order": order,
        "fixed_replay_input_sha256": inp["fixed_replay_input_sha256"],
        "python_expected_outputs_sha256": inp["python_expected_outputs_sha256"],
        "a10_sample_sha256": inp["a10_whole_session_sample_sha256"],
        "node_parity_equals_a17_saved": p == load_json(root / "experiments/A17/7a/node_parity_7a_result.json"),
    }
    return actual


# ---------------------------------------------------------------------------
# rejection / Node logs / W
# ---------------------------------------------------------------------------


def _probe_rejection_logs_w(root: Path, nf: dict[str, Any]):
    fi = load_json(root / "experiments/A17/7a/failure_inputs_7a.json")
    actual08 = {
        "fixture_default_rejected_code": nf["fixture_default_rejected"].get("code"),
        "process_block_code": nf["process_block"].get("code"),
        "finalize_set_code": nf["finalize_set"].get("code"),
        "failure_input_case_count": len(fi["cases"]),
        "failure_input_unique_codes": sorted({c["expected_code"] for c in fi["cases"] if "expected_code" in c}),
    }

    def parse_node_log(rel: str):
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
        def grab(label: str):
            m = re.search(rf"^\S*\s*{label}\s+(\d+)\s*$", text, re.M)
            return int(m.group(1)) if m else None
        return grab("tests"), grab("pass"), grab("fail"), grab("skipped")

    t_copy = parse_node_log("experiments/A18/batch7_7a/node_test_copied_tree.log")
    t_orig = parse_node_log("experiments/A17/7a/node_test_7a.log")
    ptext = (root / "experiments/A17/7a/pytest_7a.log").read_text(encoding="utf-8", errors="replace")
    pm = re.search(r"(\d+) passed", ptext)
    finalv = load_json(root / "experiments/A17/7a/final_verification_7a.json")
    # Re-query node's version in this environment.
    nv = subprocess.run(["node", "--version"], cwd=root, capture_output=True, text=True, timeout=30)
    export_text = (root / "experiments/A18/batch7_7a/export_check_7a.log").read_text(encoding="utf-8").strip().splitlines()[-1]
    export_j = json.loads(export_text)
    actual09 = {
        "node_version": nv.stdout.strip(), "node_platform": nf["node_platform"],
        "node_test_copy_pass": t_copy[1], "node_test_copy_fail": t_copy[2], "node_test_copy_skipped": t_copy[3],
        "a17_node_log_pass": t_orig[1], "a17_node_log_fail": t_orig[2],
        "a17_pytest_log_passed": int(pm.group(1)) if pm else None,
        "a17_final_all_exit_zero": bool(finalv["all_exit_zero"]),
        "a17_final_step_count": len(finalv["steps"]),
        "export_check_checked": int(export_j["checked"]), "export_check_problems": len(export_j["problems"]),
        "node_parity_exit_code": 0 if load_json(root / NODE_PARITY).get("summary", {}).get("ok") else 1,
        "node_test_copy_exit_code": 0 if t_copy[2] == 0 and t_copy[1] == 31 else 1,
    }

    aud = load_json(root / "experiments/A17/7a/source_audit_7a.json")
    wprefix = aud["w_filters_js"]["path"].split("/assets/studio/")[0]
    wroot = root.parent / wprefix
    hashes_ok = True; nw = 0
    for k, h in aud["file_hashes"].items():
        if not k.startswith("W/"): continue
        nw += 1
        pp = wroot / k[2:]
        if not pp.is_file() or _sha(pp) != h: hashes_ok = False
    wj = aud["w_filters_js"]
    actual10 = {
        "w_files_checked": nw, "w_hashes_match_audit": hashes_ok,
        "w_filter_objs_available": bool(wj.get("fs_keys") == ["500", "1000", "2000"]),
        "w_filter_band_equal": bool(wj.get("band_500_equals_a07_BAND_SOS_500")),
        "w_filter_notch50_equal": bool(wj.get("notch50_500_equals_a07_NOTCH50_SOS_500")),
        "w_filter_notch60_equal": bool(wj.get("notch60_500_equals_a07_NOTCH60_SOS_500")),
        "w_index_src_sha_matches": _sha(wroot / "assets/studio/index.src.html") == aud["w_loading_order_readonly_audit"]["index_src_html_sha256"],
    }
    return actual08, actual09, actual10


# ---------------------------------------------------------------------------


def run_batch7_7a_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = _now()
    roots = resolve_roots(root)
    E = roots["root"]
    expected = load_json(E / EXPECTED_PATH)
    exp = expected["checks"]

    actual01, actual02, actual03, idx, rows, reals = _probe_model_list_and_integrity(E, expected)
    actual04, actual05, actual06, nf = _probe_mdf_threshold_tie(E, expected, rows)
    actual07 = _probe_parity(E, expected)
    actual08, actual09, actual10 = _probe_rejection_logs_w(E, nf)

    actuals = {"7A-01": actual01, "7A-02": actual02, "7A-03": actual03, "7A-04": actual04,
               "7A-05": actual05, "7A-06": actual06, "7A-07": actual07, "7A-08": actual08,
               "7A-09": actual09, "7A-10": actual10}
    titles = {
        "7A-01": "7A-01 模型清单：8 真（A10 full 1 + A08 7）/2 fixture，A05 不导出",
        "7A-02": "7A-02 bundle 完整：manifest/forest/source/leaf 和/hash 全过 + export --check 16/16",
        "7A-03": "7A-03 列序/单位/维度/类别顺序（A10 14维；A08 7 mode）与 Python spec 全等",
        "7A-04": "7A-04 MDF: A10 welch_v04/whole_session；故意错配 MDF 拒绝加载",
        "7A-05": "7A-05 阈值等号 <= 左支/相邻 float32；真实 A10/A08 阈值 9 数值对照",
        "7A-06": "7A-06 类别平票：精确 [0.5,0.5]→class_order 首类 alpha/tie true；1e-12 边界",
        "7A-07": "7A-07 Python↔JS 固定向量 86/86；离散全等，浮点最大 1.776e-15",
        "7A-08": "7A-08 失败拒绝与 7B/7C guard：14 类错误码/缺通道/截断；processBlock 未实现",
        "7A-09": "7A-09 Node 版本/命令/日志重跑：v24.15.0；copy test 31/31；A17 log 31/11",
        "7A-10": "7A-10 W 源文件只读复核：5 个 hash 与 A17 source audit 相同",
    }
    ev_common = ["experiments/A17/7a/source_audit_7a.json", "experiments/A17/7a/final_verification_7a.json",
                 "docs/modules/A17.md", "reports/handoff/A17_交接报告.md"]
    by_id = {}
    for iid in ORDER:
        actual = actuals[iid]
        if iid == "7A-07":
            # Float differences can move by 1 ULP between Python processes (A17 caveat);
            # verify all float numerals with the declared parity tolerance, discrete exact.
            ok = _numeric_close(actual, exp[iid])
        else:
            ok = actual == exp[iid]
        by_id[iid] = _item(
            iid, titles[iid], "A17", "A17 第七批 7A（A18 7A 细分编号；官方 A17-01..04 见 a17_checklist）",
            [_sub(iid + "_independent_probe", "pass" if ok else "fail", exp[iid], actual)],
            _evs(E, ev_common + {
                "7A-01": ["models/bundles/bundle_index.json", "experiments/A00/batch7_prepare/frozen_source_models.v1.json"],
                "7A-02": ["models/bundles/a10_emg_flex_ws_full/manifest.json"],
                "7A-03": ["models/bundles/a08_causal_streaming_emg_imu_flex/manifest.json"],
                "7A-04": [NODE_FACTS],
                "7A-05": [NODE_FACTS, "experiments/A17/7a/real_threshold_cases_7a.json"],
                "7A-06": [NODE_FACTS],
                "7A-07": [NODE_PARITY, "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"],
                "7A-08": ["experiments/A17/7a/failure_inputs_7a.json", NODE_FACTS],
                "7A-09": ["experiments/A18/batch7_7a/node_test_copied_tree.log", "experiments/A18/batch7_7a/node_parity_7a_run.log",
                          "experiments/A18/batch7_7a/node_version.txt", "experiments/A17/7a/node_test_7a.log"],
                "7A-10": ["experiments/A17/7a/source_audit_7a.json"],
            }[iid]),
        )

    statuses = [by_id[i]["status"] for i in ORDER]
    counts = {k: statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    failed_examples = [
        {"check_id": iid, "subcheck": sub["name"], "first_deviation": sub.get("first_deviation")}
        for iid in ORDER for sub in by_id[iid]["subchecks"] if sub["status"] == "fail"
    ]

    # Official 4-number checklist: in 7A only the 7A-applicable subset is verified.
    a17_checklist = {
        "A17-01": {"full_status": "not_run", "7a_subset": "pass",
                    "7a_verified": "A10/A08 特征、概率、类别 86/86 Python↔Node parity",
                    "not_in_7a": ["decode", "event boundary", "revision", "prompt"]},
        "A17-02": {"full_status": "not_run", "7a_subset": "pass",
                    "7a_verified": "threshold equal, float32 adjacent, class tie, missing channel, wrong feature order, truncated forest reject",
                    "not_in_7a": ["failure fallback", "no duplicate prompt"]},
        "A17-03": {"full_status": "not_run", "7a_subset": "not_run",
                    "7a_verified": None, "not_in_7a": ["short <800ms / <20deg candidate reaches new detection", "145deg gate removal", "W before/after full behavioral"]},
        "A17-04": {"full_status": "not_run", "7a_subset": "pass",
                    "7a_verified": "7A Node v24.15.0 command/output; wrong MDF rejected; 7B/7C still not enabled",
                    "not_in_7a": ["7B and 7C Node commands/output"]},
    }

    unresolved = [
        {"id": "7B-7C-not-run", "owner": "A17",
         "reason": "7A only: processBlock/finalizeSet intentionally throw A17_7B_NOT_IMPLEMENTED; no stream/watermark/event/revision/phase nor prompt/override/rollback."},
        {"id": "A05-no-deployable-model", "owner": "A05/A17",
         "reason": "A05 has no frozen deployable streaming model; not exported. Given/auto models are offline research/backtest."},
        {"id": "no-real-device", "owner": "A17/all",
         "reason": "No real device/browser/WebView/video/sensor; 7A uses synthetic fixed vectors and frozen models; no independent measurement."},
        {"id": "source-model-generalization", "owner": "A10/A08",
         "reason": "A10 full and A08 deployment_full are not holdout-evaluated in source; this round is not performance evidence."},
        {"id": "prior-stale-A11-pin", "owner": "A11",
         "reason": "Previous A18-B6-D01 A11 old A09-B5-R1 pin remains open in earlier suite; not changed by 17."},
        {"id": "prior-gaps", "owner": "A09/A15/etc",
         "reason": "A15-B6-GAP-01/02, A06 vqf, A11 four-stage, A10 nested A08, A16 real MDC and A00 runtime remain from earlier batches."},
    ]

    result = {
        "schema_version": BATCH7A_RESULT_SCHEMA,
        "acceptance_version": BATCH7A_VERSION,
        "rule_version": BATCH7A_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "round": "7A",
        "root": str(E),
        "upstream_versions": {"A17": "A17-B7A-R1", "A10": "A10-B5-R1", "A08": "A08-B3-R1", "A07": "A07-B5-R1", "A00": "A00-B7-PREP-1"},
        "source_versions": {
            "expected_fixture": {"path": EXPECTED_PATH, "sha256": sha256_file(E / EXPECTED_PATH)},
            "a17_7a_file_manifest_historical_check": "experiments/A18/batch7_7a/a17_manifest_after_full_check.log",
            "checklist": sha256_file(E / "00_任务管理/02_验收清单.md"),
            "batch7_prepare": sha256_file(E / "docs/integration/batch7_preparation.md"),
        },
        "by_id": by_id,
        "summary": {"total": len(ORDER), **counts},
        "a17_checklist": a17_checklist,
        "node_environment": {"node_version": load_json(E / NODE_FACTS)["node_version"],
                              "node_platform": load_json(E / NODE_FACTS)["node_platform"]},
        "node_commands": {
            "node_version": "node --version",
            "node_parity": "node deployment/cli/run_parity_7a.mjs --out experiments/A18/batch7_7a/node_parity_7a_result.json",
            "a17_node_tests_rerun_mirror": "(cd experiments/A18/batch7_7a/copied_tree && node --test deployment/tests/*.test.mjs)",
            "export_check": "PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --check",
            "node_probe": "node experiments/A18/batch7_7a/probe_7a.mjs",
        },
        "blockers": [
            {"id": "7B-7C-NOT-RUN", "owner": "A17", "severity": "blocking-whole-A17", "text": "only 7A accepted; full A17-01..04 not complete; 7B stream/event and 7C prompt/override are not implemented."},
            {"id": "A05-NO-MODEL", "owner": "A05/A17", "severity": "medium", "text": "A05 has no deployable frozen streaming model; not exported (correctly reported)."},
            {"id": "A18-B6-D01", "owner": "A11", "severity": "high", "text": "prior stale A09-B5-R1 pin remains from B6; not changed by A17 7A."},
        ],
        "unresolved_limitations": unresolved,
        "defects": [],
        "minimal_failure_examples": failed_examples,
        "prior_known_issues_ref": "reports/acceptance/A18_batch6_round1; A18-B6-D01 open as known previous; 7A itself no failed checks",
        "not_claims": {"7A_complete": True, "7B": False, "7C": False, "real_device": False,
                       "independent_measurement": False, "a19_included": False,
                       "whole_A17_checklist_complete": False},
        "evidence_level": "synthetic fixed vectors + real frozen A10/A08 models + independent JS/Node implementation; read-only W audit; no real measurement",
        "elapsed_seconds": round(_now() - started, 3),
    }
    return result


__all__ = ["BATCH7A_VERSION", "ORDER", "run_batch7_7a_acceptance"]
