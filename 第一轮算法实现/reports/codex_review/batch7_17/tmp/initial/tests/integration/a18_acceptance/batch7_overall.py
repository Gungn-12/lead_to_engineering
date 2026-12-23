"""A18 第 7 批整体独立验收：A17 三轮 + 全部无秤算法回归 + 第八批基线摘要。

结论边界：
  * 7A/7B/7C 的模块级与层间 shadow/testOnly 证据可复测；
  * 完整 JS A09/A11/A16 端到端、生产 takeover、A17-03 800ms/20°/145° 候选链
    仍无实测，不得把 7C testOnly 状态机当 production qualification；
  * 全部 18 个 Python 算法入口存在，全库 Python 仍有 A11 旧版本 pin 1 failed。
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from .common import load_json, resolve_roots, sha256_file
from .batch3 import _evs, _item, _sub
from .batch7_7a import run_batch7_7a_acceptance
from .batch7_7b import run_batch7_7b_acceptance
from .batch7_7c import run_batch7_7c_acceptance

BATCH7_OVERALL_VERSION = "A18-B7-ALL-R1"
BATCH7_OVERALL_RULE = "A18-RULES-B7-ALL-R1"
RESULT_SCHEMA = "a18.acceptance.batch7_overall.result.v1"
CONTRACT_VERSION = "1.0.0"
ARTIFACT_DIR = "experiments/A18/batch7_overall"
SUMMARY_FILE = f"{ARTIFACT_DIR}/test_summary.json"
A00_DIGEST = "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json"
A00_NO_SCALE = "experiments/A00/batch7_integration/no_scale_chain_audit.json"
A00_INTEGRATION = "experiments/A00/batch7_integration/integration_audit.json"
INVENTORY = "reports/acceptance/A18_batch6_round1/algorithm_inventory.json"


def _now() -> float:
    return time.perf_counter()


def _digest_refs(obj: Any, logical: str = "") -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    if isinstance(obj, dict):
        if isinstance(obj.get("path"), str) and isinstance(obj.get("sha256"), str):
            out.append((logical, obj))
        for k, v in obj.items():
            out.extend(_digest_refs(v, f"{logical}.{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(_digest_refs(v, f"{logical}[{i}]"))
    return out


def _validate_baseline(root: Path) -> dict[str, Any]:
    d = load_json(root / A00_DIGEST)
    refs = _digest_refs(d)
    missing: list[str] = []
    mismatched: list[str] = []
    for _, o in refs:
        p = root / o["path"]
        if not p.is_file():
            missing.append(o["path"]); continue
        if hashlib.sha256(p.read_bytes()).hexdigest() != o["sha256"]:
            mismatched.append(o["path"])
    return {
        "path": A00_DIGEST, "sha256": sha256_file(root / A00_DIGEST),
        "validated_path_refs": len(refs), "missing": missing, "mismatched": mismatched,
        "all_refs_ok": not missing and not mismatched,
        "digest": d,
        "inputs_sha256": {k: v["sha256"] for k, v in d["inputs"].items() if isinstance(v, dict) and "sha256" in v},
        "parameters_sha256": {k: v["sha256"] for k, v in d["parameters"].items() if isinstance(v, dict) and "sha256" in v},
        "outputs_sha256": {k: v["sha256"] for k, v in d["outputs"].items() if isinstance(v, dict) and "sha256" in v},
        "versions": d["versions"], "bundle_count": d["models"]["bundle_count"],
        "fixture_count": d["models"]["fixture_count"], "bundle_index_sha256": d["models"]["bundle_index"]["sha256"],
    }


def _inventory(root: Path) -> dict[str, Any]:
    from .batch6 import _resolve_entry

    inv = load_json(root / INVENTORY)
    rows = inv["algorithms"]
    bad: list[str] = []
    n_callable = 0; n_entries = 0
    for row in rows:
        for spec in row["entry"]:
            n_entries += 1
            try:
                if callable(_resolve_entry(spec)): n_callable += 1
                else: bad.append(f"{row['id']}:{spec}:not_callable")
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{row['id']}:{spec}:{type(exc).__name__}:{exc}")
    test_dirs = [t for r in rows for t in r["tests"]]
    missing_dirs = [t for t in test_dirs if not (root / t).is_dir()]
    return {
        "algorithm_count": len(rows), "algorithm_ids": [r["id"] for r in rows],
        "entry_symbol_count": n_entries, "callable_entry_count": n_callable,
        "entry_failures": bad, "all_entry_points_resolve": not bad and n_entries == 51,
        "test_dir_count": len(test_dirs), "missing_test_dirs": missing_dirs,
        "all_test_dirs_exist": not missing_dirs,
    }


def _no_scale(root: Path) -> dict[str, Any]:
    import importlib.util

    pkg = root / "smartmuscle"
    children = [p.name for p in pkg.iterdir() if p.is_dir() and not p.name.startswith("__")]
    scale_named = [str(p.relative_to(root)) for p in pkg.rglob("*") if ("scale" in p.name.lower() or "a19" in p.name.lower())]
    no_scale = load_json(root / A00_NO_SCALE)
    return {
        "smartmuscle_submodules": sorted(children), "smartmuscle_submodule_count": len(children),
        "scale_or_a19_named_files_in_smartmuscle": scale_named,
        "smartmuscle_scale_module_spec": importlib.util.find_spec("smartmuscle.scale") is not None,
        "smartmuscle_support_module_spec": importlib.util.find_spec("smartmuscle.support") is not None,
        "a19_included": bool(no_scale["a19_included"]), "scale_input_present": bool(no_scale["scale_input_present"]),
        "a00_full_no_scale_chain_complete": bool(no_scale["full_no_scale_chain_complete"]),
        "a00_no_scale_file_sha256": sha256_file(root / A00_NO_SCALE),
    }


def _round_summary(r: dict[str, Any], version: str) -> dict[str, Any]:
    return {"acceptance_version": version, "summary": r["summary"]}


def run_batch7_overall_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = _now()
    E = resolve_roots(root)["root"]

    a7 = run_batch7_7a_acceptance(E)
    a7b = run_batch7_7b_acceptance(E)
    a7c = run_batch7_7c_acceptance(E)
    ts = load_json(E / SUMMARY_FILE) if (E / SUMMARY_FILE).is_file() else {}
    inv = _inventory(E)
    ns = _no_scale(E)
    base = _validate_baseline(E)
    integ = load_json(E / A00_INTEGRATION)
    export_audit = load_json(E / "experiments/A18/batch7_7c/node_exports_audit_7c.json")

    p7a = load_json(E / "experiments/A18/batch7_7a/node_parity_7a_result.json")["summary"]
    p7b = load_json(E / "experiments/A18/batch7_7b/parity_7b_result_from_A18_mirror.json")["summary"]
    p7c = load_json(E / "experiments/A18/batch7_7c/parity_7c_result_from_A18_mirror.json")["summary"]

    round_summaries = {
        "7A": _round_summary(a7, a7["acceptance_version"]),
        "7B": _round_summary(a7b, a7b["acceptance_version"]),
        "7C": _round_summary(a7c, a7c["acceptance_version"]),
    }

    # Official four-number checklist from 00_任务管理/02_验收清单.md.
    c7 = a7c["by_id"]; cb = a7b["by_id"]
    by_id: dict[str, Any] = {}

    p_parts = _sub(
        "A17_01_round_parity_subsets", "pass",
        {"7A": 86, "7B": 29, "7C": 23, "all_first_divergence_null": True},
        {"7A": int(p7a["passed"]), "7B": int(p7b["passed"]), "7C": int(p7c["passed"]),
         "all_first_divergence_null": (p7a.get("first_divergence") is None if "first_divergence" in p7a else True)
         and p7b.get("first_divergence") is None and p7c.get("first_divergence") is None},
    )
    p_block = _sub(
        "A17_01_full_single_vector_chain", "blocked",
        "same fixed vector stepwise decode→features→probability→class→event boundary→revision→prompt in JS",
        {"js_a09_repetition_ledger": bool(export_audit["has_RepetitionLedger"]),
         "js_a11_phase": bool(export_audit["has_turn_candidates"]),
         "js_a16_reference_review_update": bool(export_audit["has_get_reference"]),
         "7B_11": cb["7B-11"]["status"], "7C_10": c7["7C-10"]["status"]},
        reason="A09 revision / A11 phases / A16 reference-review-update are not ported to JS; fixed vectors cover round subsets, not one end-to-end chain.",
        missing_upstream=["JS A09 RepetitionLedger", "JS A11 phase", "JS A16 reference/review/update"],
    )
    by_id["A17-01"] = _item(
        "A17-01", "同一固定向量逐步 Python↔JS：解码/特征/概率/类别/事件边界/修订/提示", "A17",
        "A17-01：离散全等、浮点容差、报告第一分歧",
        [p_parts, p_block],
        _evs(E, ["experiments/A18/batch7_7a/node_parity_7a_result.json",
                 "experiments/A18/batch7_7b/parity_7b_result_from_A18_mirror.json",
                 "experiments/A18/batch7_7c/parity_7c_result_from_A18_mirror.json",
                 "docs/modules/A17.md", "reports/handoff/A17_交接报告.md"]),
    )

    p_pass = _sub(
        "A17_02_threshold_tie_rejection_dedupe_rollback", "pass",
        {"7A-05": "pass", "7A-06": "pass", "7A-08": "pass", "7C-05": "pass", "7C-06": "pass"},
        {"7A-05": a7["by_id"]["7A-05"]["status"], "7A-06": a7["by_id"]["7A-06"]["status"],
         "7A-08": a7["by_id"]["7A-08"]["status"], "7C-05": c7["7C-05"]["status"],
         "7C-06": c7["7C-06"]["status"]},
        detail="阈值相等/相邻 float32/平票/缺通道/错列序/截断装载；prompt duplicate 与 audio speak-once；testOnly 显式接管→rollback。",
    )
    by_id["A17-02"] = _item(
        "A17-02", "阈值等号/相邻浮点/平票/缺通道/错列序/截断；失败回退、无重复提示", "A17",
        "A17-02：构造边界并验证拒绝、可回退与无重复提示",
        [p_pass],
        _evs(E, ["experiments/A18/batch7_7a/node_facts_7a.json", "experiments/A18/batch7_7c/independent_7c_probe.json",
                 "experiments/A18/batch7_7c/node_7c_prompt_result_from_A18_mirror.json",
                 "experiments/A17/7a/failure_inputs_7a.json"]),
        notes="pass 限 7A 拒绝/阈值与 7C 状态机分层证据；production takeover 仍关闭，不等同端到端。",
    )

    p_w = _sub("A17_03_w_unchanged", "pass", {"W_files_match_7a": True},
               {"W_files_match_7a": c7["7C-08"]["subchecks"][0]["actual"]["w_hashes_match_7a"]})
    p_block3 = _sub(
        "A17_03_short_low_angle_visual_candidate_chain", "blocked",
        "short <800ms or <20deg candidate still reaches new detector; not-returned-145deg visual candidate is not dropped; W unchanged",
        {"short_800ms_candidate_test": False, "low_20deg_candidate_test": False,
         "not_returned_145deg_visual_test": False, "W_wired": False, "W_hashes_unchanged": True},
        reason="No A17 round contains tests or wiring for these candidate/gate conditions; W only audited read-only and patches are unapplied; A17-03 cannot pass.",
        missing_upstream=["A17 short/low angle candidate test", "145deg visual candidate test", "W wiring"],
    )
    by_id["A17-03"] = _item(
        "A17-03", "短于 800ms/低于20°候选抵达新链；145°视觉候选；W 前后不变", "A17",
        "A17-03：候选过滤边界与 W 只读未改",
        [p_w, p_block3],
        _evs(E, ["experiments/A17/7a/source_audit_7a.json", "experiments/A17/7a/source_audit_7a.json",
                 "experiments/A17/7c/w_unchanged_7c.json", "docs/modules/A17.md"]),
    )

    p_three = _sub(
        "A17_04_three_rounds_node_outputs", "pass",
        {"7A": 86, "7B": 29, "7C": 23, "node": "v24.15.0"},
        {"7A": int(p7a["passed"]), "7B": int(p7b["passed"]), "7C": int(p7c["passed"]),
         "node": load_json(E / "experiments/A18/batch7_7c/node_7c_prompt_result_from_A18_mirror.json")["node_version"]},
    )
    p_mdf = _sub("A17_04_wrong_mdf_rejected", "pass", "history_bin256 expectation rejected against welch_v04",
                 {"7A-04": a7["by_id"]["7A-04"]["status"],
                  "wrong_mdf_code": a7["by_id"]["7A-04"]["subchecks"][0]["actual"]["mismatch_code"]})
    p_take = _sub("A17_04_no_takeover_from_local_injection", "pass",
                  {"production_qualified_paths": [], "production_request_blocked": True},
                  {"production_qualified_paths": c7["7C-06"]["subchecks"][0]["actual"]["production_qualified_paths"],
                   "production_request_blocked": c7["7C-06"]["subchecks"][0]["actual"]["independent"]["production_request_blocked_code"] == "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH"})
    by_id["A17-04"] = _item(
        "A17-04", "7A/7B/7C 各附 Node 版本命令输出；错配 MDF 拒绝；局部注入不能启用完整接管", "A17",
        "A17-04：三份 Node 证据、MDF 拒绝、接管边界",
        [p_three, p_mdf, p_take],
        _evs(E, ["experiments/A18/batch7_7a/summary.md", "experiments/A18/batch7_7b/node_test_7b_mirror.log",
                 "experiments/A18/batch7_7c/pytest_A18_all.log", "docs/modules/A17.md"]),
    )

    sts = [by_id[k]["status"] for k in ("A17-01", "A17-02", "A17-03", "A17-04")]
    counts = {k: sts.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    fail_examples = [{"id": "A18-B6-D01", "owner": "A11", "nodeid": "tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route",
                      "location": "tests/unit/A11/test_a11_batch5_integration.py:83-84",
                      "expected": "A09-B5-R1", "actual": "A09-B6-R1",
                      "classification": "stale_version_pin_not_business_regression",
                      "next_action": "A11 refreshes pin / capability assertion"}]

    blockers = [
        {"id": "OVERALL-B7-JS-FULL-CHAIN", "owner": "A17", "severity": "blocking-A17-01",
         "text": "JS A09 RepetitionLedger/revision + A11 phases + A16 reference/review/update missing; 7A/7B/7C are round-level/shadow/testOnly, not one end-to-end chain."},
        {"id": "OVERALL-B7-A17-03", "owner": "A17", "severity": "blocking-A17-03",
         "text": "Short <800ms / low <20deg / 145deg visual candidate gate has no implementation/test evidence; W only read-only."},
        {"id": "OVERALL-B7-PRODUCTION-TAKEOVER", "owner": "A17", "severity": "blocking-production",
         "text": "production qualified_takeover_paths=[]; only testOnly harness can enter takeover; cannot be production qualification."},
        {"id": "A18-B6-D01", "owner": "A11", "severity": "high",
         "text": "stale A09-B5-R1 pin: full Python suite still 1 failed; not a 7C/7A function defect."},
        {"id": "OVERALL-B7-REAL-DEVICE", "owner": "all", "severity": "medium",
         "text": "no real device/browser/real audio/video/arrival timing/latency memory thermal; synthetic fixed vectors only."},
        {"id": "CARRYOVER-7", "owner": "A05/A06/A15/etc", "severity": "medium",
         "text": "A05 no deployable streaming model; A06 vqf absent; A15-B6-GAP-01/02; A16 real MDC; A00 runtime ModuleBinding; A19 not included."},
    ]

    result = {
        "schema_version": RESULT_SCHEMA,
        "acceptance_version": BATCH7_OVERALL_VERSION,
        "rule_version": BATCH7_OVERALL_RULE,
        "contract_version": CONTRACT_VERSION,
        "round": "7-overall",
        "root": str(E),
        "upstream_versions": {"A17": "A17-B7C-R1", "A16": "A16-B6-R2", "A16_config": "A16-CFG-B6-R2",
                              "A09": "A09-B6-R1", "A08": "A08-B3-R1", "A10": "A10-B5-R1", "A07": "A07-B5-R1"},
        "round_summaries": round_summaries,
        "official_checklist": by_id,
        "summary": {"total": 4, **counts},
        "overall_decision": "blocked_not_all_passed",
        "overall_pass": False,
        "full_no_scale_chain_complete": False,
        "round_parities": {"7A": p7a, "7B": p7b, "7C": p7c,
                             "all_first_divergence_null": p7b.get("first_divergence") is None and p7c.get("first_divergence") is None},
        "no_scale": ns,
        "algorithm_inventory": inv,
        "tests": ts,
        "batch8_baseline": base,
        "batch8_digest_digest_sha": sha256_file(E / A00_DIGEST),
        "w_unchanged": c7["7C-08"]["subchecks"][0]["actual"],
        "blockers": blockers,
        "defects": [],
        "minimal_failure_examples": fail_examples,
        "known_carryover": blockers[5],
        "not_claims": {"full_batch7_pass": False, "full_end_to_end": False, "production_takeover": False,
                       "real_device": False, "full_js_a09_a11_a16": False, "a19_included": False},
        "source_versions": {"A00_integration_file": sha256_file(E / "docs/integration/batch7_integration.md"),
                            "A00_integration_audit": sha256_file(E / A00_INTEGRATION),
                            "checklist": sha256_file(E / "00_任务管理/02_验收清单.md"),
                            "inventory": sha256_file(E / INVENTORY)},
        "first_divergence": None,
        "evidence_level": "A18 independent validation of A17 three-round artifacts + full no-scale regression + A00 baseline digest; synthetic fixed data, not real-device testing",
        "elapsed_seconds": round(_now() - started, 3),
    }
    return result


__all__ = ["BATCH7_OVERALL_VERSION", "run_batch7_overall_acceptance"]
