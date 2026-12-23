"""A18 第七批 7C 独立验收：A16 prompt 抑制/历史/发声去重/模式与回退。

只验证 A17-B7C-R1 的 7C 层；生产 takeover 必须 fail-closed，JS A09/A11/A16
reference/review/update 未移植，绝非完整端到端或真机/真实 audio。
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .common import load_json, resolve_roots, sha256_file
from .batch3 import _evs, _item, _sub
from .batch7_7b import _first_difference, _parse_node_log

BATCH7C_VERSION = "A18-B7C-R1"
BATCH7C_RULE_VERSION = "A18-RULES-B7C-R1"
BATCH7C_RESULT_SCHEMA = "a18.acceptance.batch7_7c.result.v1"
CONTRACT_VERSION = "1.0.0"

ORDER = tuple(f"7C-{i:02d}" for i in range(1, 12))
EXPECTED_PATH = "tests/fixtures/acceptance/batch7_7c/expected.v1.json"
ARTIFACT_DIR = "experiments/A18/batch7_7c"
MIRROR = f"{ARTIFACT_DIR}/copied_tree"
NODE_PROMPT = f"{ARTIFACT_DIR}/node_7c_prompt_result_from_A18_mirror.json"
PARITY = f"{ARTIFACT_DIR}/parity_7c_result_from_A18_mirror.json"
MODE = f"{ARTIFACT_DIR}/mode_controller_7c_result_from_A18_mirror.json"
PROBE = f"{ARTIFACT_DIR}/independent_7c_probe.json"
NODE_TEST_LOG = f"{ARTIFACT_DIR}/node_tests_7c_mirror.log"
PYTEST_LOG = f"{ARTIFACT_DIR}/pytest_A17_mirror.log"
EXPORT_LOG = f"{ARTIFACT_DIR}/export_check_7c_mirror.log"
EXPORT_AUDIT = f"{ARTIFACT_DIR}/node_exports_audit_7c.json"


def _now() -> float:
    return time.perf_counter()


def _counter_dict(counter) -> dict[str, int]:
    return {("none" if k is None else k): int(v) for k, v in counter.items()}


def _decision_summary(e: dict[str, Any]) -> dict[str, Any]:
    cd = e.get("cooldown") or {}
    hits = cd.get("hits") or []
    return {
        "status": e["status"], "reason": e["reason"], "selected": e.get("selected"),
        "duplicate": bool(e.get("duplicate")), "feedback_present": e.get("feedback") is not None,
        "feedback_id": (e.get("feedback") or {}).get("id"),
        "selected_evidence_ids": e.get("selected_evidence_ids"),
        "cooldown_active": cd.get("active"),
        "cooldown_elapsed_ms": hits[0].get("elapsed_ms") if hits else None,
        "cooldown_window_ms": hits[0].get("window_ms") if hits else None,
        "cooldown_hit_count": len(hits),
    }


def _audio_static_hits(root: Path) -> tuple[int, int]:
    audio_re = re.compile(r"new\s+Audio\b|AudioContext|speechSynthesis|\.play\s*\(|createOscillator|navigator\.mediaDevices")
    write_re = re.compile(r"writeFileSync|appendFileSync|createWriteStream|promise\.writeFile|writeFile\(")
    audio_hits = write_hits = 0
    for p in (root / "deployment/src").glob("*.mjs"):
        text = p.read_text(encoding="utf-8")
        audio_hits += len(audio_re.findall(text))
        write_hits += len(write_re.findall(text))
    return audio_hits, write_hits


def _probe_7c(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    cfg = load_json(root / "configs/A17/7c.config.json")
    a16 = load_json(root / "configs/A16/coaching.v1.json")
    ref = load_json(root / "experiments/A17/7c/python_reference_7c.v1.json")
    node = load_json(root / NODE_PROMPT)
    parity = load_json(root / PARITY)
    mode = load_json(root / MODE)
    probe = load_json(root / PROBE)

    th = cfg["thresholds_from_a16"]
    actual01 = {
        "delivery_version": cfg["delivery_version"], "contract_version": cfg["contract_version"],
        "config_sha256": sha256_file(root / "configs/A17/7c.config.json"),
        "a16_config_sha256": sha256_file(root / "configs/A16/coaching.v1.json"),
        "a16_config_version": a16["config_version"], "a16_algorithm_version": a16["algorithm_version"],
        "thresholds": th, "thresholds_equal_a16": th == {k: a16["values"].get(k) for k in th},
        "qualified_takeover_paths": cfg["qualified_takeover_paths"],
        "test_only_qualification_path": cfg["test_only_qualification_path"],
        "parity_check_count": cfg["parity_check_count"], "mode_controller_check_count": cfg["mode_controller_check_count"],
    }

    expmap = {c["id"]: c["expected"] for c in ref["cases"]}
    dec = node["decisions"]
    diffs = [cid for cid in expmap if _first_difference(dec.get(cid), expmap[cid], f"decisions.{cid}") is not None]
    first = None
    if diffs:
        first = _first_difference(dec.get(diffs[0]), expmap[diffs[0]], f"decisions.{diffs[0]}")
    status_counts = _counter_dict(collections.Counter(e["status"] for e in expmap.values()))
    selected_counts = _counter_dict(collections.Counter(e.get("selected") for e in expmap.values()))
    pc = parity["checks"]
    actual02 = {
        "decision_count": len(ref["cases"]), "case_ids": [c["id"] for c in ref["cases"]],
        "node_equals_python_deep": not diffs, "decision_deep_equal_count": len(expmap) - len(diffs),
        "decision_first_difference": first, "status_counts": status_counts, "selected_counts": selected_counts,
        "parity_summary": parity["summary"],
        "decision_parity_check_count": sum(1 for c in pc if c["id"].startswith("decision.")),
        "non_decision_parity_check_count": sum(1 for c in pc if not c["id"].startswith("decision.")),
    }
    actual03 = {cid: _decision_summary(dec[cid]) for cid in expmap}

    flow = [{k: row[k] for k in ["id", "status", "reason", "selected", "duplicate", "feedback_id",
                                   "decision_log_len", "feedback_log_len"]} for row in node["ledger_flow"]]
    hist_ids = [c["id"] for c in pc if c["id"] in ("history_archive_survives_session_switch",
                                                     "history_read_is_deep_copy",
                                                     "read_history_old_session_after_switch")]
    actual04 = {
        "ledger_flow_summary": flow,
        "ledger_flow_equals_reference": node["ledger_flow"] == ref["ledger_flow"],
        "ledger_before_switch": node["ledger_before_switch"], "ledger_after_switch": node["ledger_after_switch"],
        "archive_survives_session_switch": node["ledger_before_switch"] == node["ledger_after_switch"],
        "readonly_message_after_mutate": ref["ledger_readonly_message_after_mutate"],
        "history_check_ids": hist_ids,
        "history_checks_all_ok": all(c["ok"] for c in pc if c["id"] in hist_ids),
    }

    a_hits, w_hits = _audio_static_hits(root)
    audio_ids = [c["id"] for c in pc if c["id"].startswith("audio_")]
    actual05 = {
        "audio_log": node["audio_log"], "spoken_ids": node["audio_spoken_ids"],
        "audio_check_ids": audio_ids, "audio_checks_all_ok": all(c["ok"] for c in pc if c["id"] in audio_ids),
        "static_audio_api_symbol_hits": a_hits, "static_file_write_symbol_hits": w_hits,
    }

    key_ids = [
        "production_takeover_blocked_no_qualified_path", "production_mode_unchanged_after_block",
        "qualification_override_without_testOnly_forbidden", "takeover_needs_explicit_true",
        "takeover_needs_outlet_functions", "testOnly_explicit_takeover_entered",
        "takeover_emit_uses_only_a09_equiv_outlet", "takeover_emit_uses_only_a16_equiv_outlet",
        "legacy_writer_not_called_during_takeover", "old_session_still_readable_during_takeover",
        "rollback_returns_to_previous_shadow", "after_rollback_outlets_not_called",
        "old_session_readable_after_rollback", "rollback_from_shadow_closes", "rollback_when_closed_throws",
        "re_takeover_still_requires_explicit",
    ]
    key_checks = {c["id"]: bool(c["ok"]) for c in mode["checks"] if c["id"] in key_ids}
    t = probe["testonly"]; p = probe["production"]
    ind = {
        "production_default_mode": p["default_mode"], "production_qualified_paths": p["qualified_paths"],
        "production_request_blocked_code": p["request_blocked_code"], "production_mode_after": p["mode_after"],
        "override_forbidden_code": probe["override_forbidden_code"],
        "shadow_mode_after_enable": t["shadow_mode_after_enable"], "non_explicit_code": t["non_explicit_code"],
        "mode_after_non_explicit": t["mode_after_non_explicit"], "missing_outlets_code": t["missing_outlets_code"],
        "mode_after_missing_outlets": t["mode_after_missing_outlets"], "takeover_mode": t["takeover_mode"],
        "emit_repetition": t["emit_repetition"], "emit_feedback": t["emit_feedback"],
        "read_old_session": t["read_old_session"], "outlet_calls_before_rollback": t["outlet_calls_before_rollback"],
        "rollback": t["rollback"], "calls_after_rollback": t["calls_after_rollback"],
        "emit_after_rollback": t["emit_after_rollback"],
        "re_takeover_non_explicit_code": t["re_takeover_non_explicit_code"],
        "mode_after_re_non_explicit": t["mode_after_re_non_explicit"],
        "second_takeover_mode": t["second_takeover_mode"],
        "enable_shadow_in_takeover_code": t["enable_shadow_in_takeover_code"],
        "mode_after_second_rollback": t["mode_after_second_rollback"],
        "final_rollback_mode": t["final_rollback_mode"], "final_mode": t["final_mode"],
        "rollback_when_closed_code": t["rollback_when_closed_code"], "calls": probe["calls"],
    }
    actual06 = {
        "mode_summary": mode["summary"], "first_failure": mode["first_failure"],
        "testOnlyHarness": mode["testOnlyHarness"], "production_qualified_paths": mode["production_qualified_paths"],
        "calls": mode["calls"], "key_checks": key_checks, "independent": ind,
    }

    node_tests = _parse_node_log((root / NODE_TEST_LOG).read_text(encoding="utf-8", errors="replace"))
    pm = re.search(r"(\d+) passed", (root / PYTEST_LOG).read_text(encoding="utf-8", errors="replace"))
    p7a = load_json(root / MIRROR / "experiments/A17/7a/node_parity_7a_result.json")["summary"]
    p7b = load_json(root / MIRROR / "experiments/A17/7b/parity_7b_result.json")["summary"]
    loc = load_json(root / MIRROR / "experiments/A17/7b/local_injection_7b_result.json")["summary"]
    e_raw = json.loads((root / EXPORT_LOG).read_text(encoding="utf-8").strip().splitlines()[-1])
    e = {"checked": int(e_raw["checked"]), "problems": len(e_raw["problems"]), "ok": bool(e_raw["ok"])}
    pairs = [
        (root / MIRROR / "experiments/A17/7a/node_parity_7a_result.json", root / "experiments/A17/7a/node_parity_7a_result.json"),
        (root / MIRROR / "experiments/A17/7b/parity_7b_result.json", root / "experiments/A17/7b/parity_7b_result.json"),
        (root / MIRROR / "experiments/A17/7b/node_7b_replay_result.json", root / "experiments/A17/7b/node_7b_replay_result.json"),
        (root / MIRROR / "experiments/A17/7b/local_injection_7b_result.json", root / "experiments/A17/7b/local_injection_7b_result.json"),
        (root / MIRROR / "experiments/A17/7c/node_7c_prompt_result.json", root / "experiments/A17/7c/node_7c_prompt_result.json"),
        (root / MIRROR / "experiments/A17/7c/parity_7c_result.json", root / "experiments/A17/7c/parity_7c_result.json"),
        (root / MIRROR / "experiments/A17/7c/mode_controller_7c_result.json", root / "experiments/A17/7c/mode_controller_7c_result.json"),
    ]
    equal_orig = all(load_json(a) == load_json(b) for a, b in pairs)
    rebuilt_ref = (root / MIRROR / "experiments/A17/7c/python_reference_7c.v1.json").read_bytes() == (root / "experiments/A17/7c/python_reference_7c.v1.json").read_bytes()
    actual07 = {
        "node_version": load_json(root / NODE_PROMPT)["node_version"],
        "node_tests": node_tests,
        "pytest_a17_passed": int(pm.group(1)) if pm else None,
        "7a_parity": p7a, "7b_parity": p7b, "local_injection_7b": loc, "export_check": e,
        "mirror_results_equal_a17_original": equal_orig,
        "rebuilt_python_reference_equals_original": rebuilt_ref,
    }

    aud = load_json(root / "experiments/A17/7a/source_audit_7a.json")
    wprefix = aud["w_filters_js"]["path"].split("/assets/studio/")[0]
    wroot = root.parent / wprefix
    wmatch = True; nw = 0
    for k, h in aud["file_hashes"].items():
        if not k.startswith("W/"): continue
        nw += 1
        if not (wroot / k[2:]).is_file() or sha256_file(wroot / k[2:]) != h: wmatch = False
    patches = [
        "第一轮算法实现/deployment/patches/w_shadow_wiring.proposed.patch",
        "第一轮算法实现/deployment/patches/w_prompt_takeover_wiring.proposed.patch",
    ]
    codes = []
    for pth in patches:
        res = subprocess.run(
            ["git", "apply", "--check", "--directory=工程文档/1. 软件部分/SmartMuscle-source", pth],
            cwd=str(root.parent), capture_output=True, text=True, timeout=120,
        )
        codes.append(res.returncode)
    wrec = load_json(root / "experiments/A17/7c/w_unchanged_7c.json")
    actual08 = {
        "w_files_checked": nw, "w_hashes_match_7a": wmatch,
        "w_record_all_unchanged": bool(wrec["all_unchanged"]),
        "patch_shadow_dryrun_exit": codes[0], "patch_prompt_dryrun_exit": codes[1],
    }

    return {"7C-01": actual01, "7C-02": actual02, "7C-03": actual03, "7C-04": actual04,
            "7C-05": actual05, "7C-06": actual06, "7C-07": actual07, "7C-08": actual08}, cfg, ref, node, parity, mode, probe


def run_batch7_7c_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = _now()
    E = resolve_roots(root)["root"]
    expected = load_json(E / EXPECTED_PATH)
    actuals, cfg, ref, node, parity, mode, probe = _probe_7c(E, expected)

    titles = {
        "7C-01": "7C-01 版本/阈值/config SHA：A17-B7C-R1 + A16-CFG-B6-R2 阈值一致；qualification=[]",
        "7C-02": "7C-02 14 个固定 A16 decision Python↔JS 全字段 deep-equal；parity 23/23 first=null",
        "7C-03": "7C-03 抑制/优先级：cooldown only suppressed；fallback lowering_fast；frozen/pending/缺幅度无提示",
        "7C-04": "7C-04 PromptLedger 5 步、重复幂等、切场 archive、旧 session 读取、深复制",
        "7C-05": "7C-05 AudioPromptScheduler speak-once 5 checks；无真实 audio API/文件写调用",
        "7C-06": "7C-06 mode 30/30：生产 takeover fail-closed；testOnly 显式接管→rollback→shadow→closed",
        "7C-07": "7C-07 回归：Node65/65、pytest22、7A86/86、7B29/29、local18/18、export16/16",
        "7C-08": "7C-08 W 5 文件 hash 未变；两个提案 patch dry-run exit0，未应用",
    }
    common_ev = ["experiments/A17/7c/parity_7c_result.json", "experiments/A17/7c/mode_controller_7c_result.json",
                 "experiments/A17/7c/python_reference_7c.v1.json", "docs/modules/A17.md",
                 "reports/handoff/A17_交接报告.md", PROBE, NODE_PROMPT, PARITY, MODE]
    by_id: dict[str, Any] = {}
    for iid in ORDER[:8]:
        a = actuals[iid]
        d = _first_difference(a, expected[iid], iid)
        by_id[iid] = _item(
            iid, titles[iid], "A17", "A18 7C 独立验收 " + iid,
            [_sub(iid + "_independent_probe", "pass" if d is None else "fail", expected[iid], a,
                  tolerance="discrete exact; floats rtol=1e-9/atol=1e-12",
                  first_deviation=d)],
            _evs(E, common_ev + ["experiments/A17/7c/node_7c_prompt_result.json",
                                  "experiments/A17/7c/w_unchanged_7c.json",
                                  f"{ARTIFACT_DIR}/a16_threshold_source_sha.json"]),
        )

    by_id["7C-09"] = _item(
        "7C-09", "7C-09 生产 takeover 未开放（有意 fail-closed）：qualifiedPaths=[]", "A17",
        "7C 任务书：只对实际已移植并端到端测试通过的路径开放接管；未实现保持关闭",
        [_sub("7C-09_production_takeover_blocked", "blocked",
              "one qualified end-to-end JS A09/A16 path", {
                  "qualified_takeover_paths": cfg["qualified_takeover_paths"],
                  "production_request_blocked_code": probe["production"]["request_blocked_code"],
                  "production_qualified_paths": mode["production_qualified_paths"],
                  "testOnlyHarness": mode["testOnlyHarness"],
                  "note": "testOnly fixture successful takeover is not production qualification",
              }, reason="No JS A09 RepetitionLedger/A11 phase/A16 reference/review/update end-to-end outlet; production request fails closed by design.")],
        _evs(E, ["experiments/A17/7c/mode_controller_7c_result.json", "configs/A17/7c.config.json",
                 PROBE, "docs/modules/A17.md"]),
    )
    by_id["7C-10"] = _item(
        "7C-10", "7C-10 完整端侧链仍缺 JS A09 修订 / A11 分相 / A16 reference/review/update", "A17",
        "若宣称完整端到端/生产接管需这些 JS 等价出口",
        [_sub("7C-10_missing_js_end_to_end_ports", "not_run",
              "JS RepetitionLedger + A11 phases + A16 reference/review/update available",
              {"has_RepetitionLedger": load_json(E / EXPORT_AUDIT)["has_RepetitionLedger"],
               "has_turn_candidates": load_json(E / EXPORT_AUDIT)["has_turn_candidates"],
               "has_get_reference": load_json(E / EXPORT_AUDIT)["has_get_reference"],
               "has_update_reference": load_json(E / EXPORT_AUDIT)["has_update_reference"],
               "has_review_response": load_json(E / EXPORT_AUDIT)["has_review_response"]},
              reason="7B-11/7C A17 handoff explicitly lists JS A09/A11/A16 reference/review/update as not ported.",
              missing_upstream=["JS A09 RepetitionLedger", "JS A11 phase", "JS A16 reference/review/update"])],
        _evs(E, [EXPORT_AUDIT, "docs/modules/A17.md", "reports/handoff/A17_交接报告.md"]),
    )
    by_id["7C-11"] = _item(
        "7C-11", "7C-11 无真实 audio/设备/浏览器/视频实测；A19 未接", "A17",
        "真实环境与第八批 A19 另行验证",
        [_sub("7C-11_real_device_not_run", "not_run", "real device/browser/audio measurement",
              {"real_audio": False, "browser_webview": False, "real_serial_stream": False,
               "real_video": False, "thermal_memory_latency": False, "a19_included": False},
              reason="Only synthetic fixed A16/A17 vectors on Node; no real audio device or browser.")],
        _evs(E, ["configs/A17/7c.config.json", "docs/modules/A17.md"]),
    )

    statuses = [by_id[i]["status"] for i in ORDER]
    counts = {k: statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    fail_examples = [{"check_id": iid, "subcheck": s["name"], "first_deviation": s.get("first_deviation")}
                     for iid in ORDER for s in by_id[iid]["subchecks"] if s["status"] == "fail"]
    first_div = parity["summary"].get("first_divergence")

    result = {
        "schema_version": BATCH7C_RESULT_SCHEMA,
        "acceptance_version": BATCH7C_VERSION,
        "rule_version": BATCH7C_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "round": "7C",
        "root": str(E),
        "upstream_versions": {"A17": "A17-B7C-R1", "A16": "A16-B6-R2", "A16_config": "A16-CFG-B6-R2",
                              "A09": "A09-B6-R1", "A10": "A10-B5-R1", "A08": "A08-B3-R1", "A07": "A07-B5-R1"},
        "source_versions": {"expected_fixture": {"path": EXPECTED_PATH, "sha256": sha256_file(E / EXPECTED_PATH)},
                            "A17_7c_config": sha256_file(E / "configs/A17/7c.config.json"),
                            "A16_coaching_config": sha256_file(E / "configs/A16/coaching.v1.json")},
        "by_id": by_id,
        "summary": {"total": len(ORDER), **counts},
        "full_7c_complete": False,
        "7c_prompt_and_rollback_layer_verified": True,
        "production_takeover_open": False,
        "first_divergence": first_div,
        "difference_audit": {"parity_7c_first_divergence": first_div,
                             "node_decisions_deep_equal_python": actuals["7C-02"]["node_equals_python_deep"],
                             "decision_first_difference": actuals["7C-02"]["decision_first_difference"]},
        "a17_checklist_note": "A17-01/02/03 still not fully close (see overall); 7C provides prompt parity, dedupe, testOnly rollback only.",
        "blockers": [
            {"id": "7C-09-PRODUCTION-ONLY-TESTONLY", "owner": "A17", "severity": "blocking-production",
             "text": "production qualified_takeover_paths=[]; only testOnly harness can enter takeover; cannot use it as production qualification."},
            {"id": "7C-10-JS-A09-A11-A16", "owner": "A17", "severity": "blocking-end-to-end",
             "text": "JS A09 RepetitionLedger, A11 phases and A16 reference/review/update not ported; prompt parity is not full end-to-end."},
            {"id": "7C-11-real-device", "owner": "all", "severity": "medium",
             "text": "No real audio/device/browser/video measurement; A19 not included."},
            {"id": "A18-B6-D01", "owner": "A11", "severity": "high",
             "text": "stale A09-B5-R1 pin remains in prior full-suite; not a 7C failure."},
        ],
        "unresolved_limitations": [
            {"id": "JS-A09-A11-A16", "owner": "A17", "text": "not ported; JS ends at A08 candidate/A16 prompt static cases."},
            {"id": "production-takeover", "owner": "A17", "text": "qualified_paths empty; production fail-closed."},
            {"id": "real-device-audio", "owner": "A17/all", "text": "no actual audio output/device/browser/real data."},
            {"id": "A05-no-model", "owner": "A05/A17", "text": "A05 has no deployable frozen streaming model."},
            {"id": "A11-stale-pin", "owner": "A11", "text": "A18-B6-D01 remains open in prior suite."},
        ],
        "defects": [],
        "minimal_failure_examples": fail_examples,
        "not_claims": {"7c_prompt_layer_verified": True, "full_7c_complete": False, "production_takeover": False,
                       "full_end_to_end": False, "real_audio": False, "real_device": False, "a19_included": False},
        "evidence_level": "synthetic fixed A16 decisions + real Python A16 reference + independent Node 7C + A18 testOnly rollback probe; no real device/audio",
        "elapsed_seconds": round(_now() - started, 3),
    }
    return result


__all__ = ["BATCH7C_VERSION", "ORDER", "run_batch7_7c_acceptance"]
