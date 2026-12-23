#!/usr/bin/env python3
"""A00-B7-CLOSE-1: ingest A18 7C/overall verdict into an A00 closeout record."""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
ACC = E / "reports/acceptance/A18_batch7_overall_round1"
ACC7C = E / "reports/acceptance/A18_batch7_7c_round1"
BASE = E / "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json"
REF = ACC / "batch8_baseline_reference.v1.json"


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def jt(p: Path):
    root = ET.parse(p).getroot()
    s = root.find("testsuite") if root.tag == "testsuites" else root
    return {"tests": int(s.attrib["tests"]), "failures": int(s.attrib["failures"]),
            "errors": int(s.attrib["errors"]), "skipped": int(s.attrib["skipped"]),
            "time_s": float(s.attrib["time"])}


def main() -> int:
    overall = load(ACC / "batch7_overall_result.json")
    c7 = load(ACC7C / "batch7_7c_result.json")
    ref = load(REF)
    allj = jt(HERE / "test_results_all.xml")
    excj = jt(HERE / "test_results_all_excluding_a11_stale.xml")
    official = {k: v["status"] for k, v in overall["official_checklist"].items()}
    blocks = overall["blockers"]
    a11 = next(b for b in blocks if b["id"] == "A18-B6-D01")
    baseline_sha = sha(BASE)
    ok = {
        "a18_overall_not_pass": overall["overall_pass"] is False and overall["overall_decision"] == "blocked_not_all_passed",
        "a18_7c_available": (ACC7C / "summary.md").is_file(),
        "baseline_digest_sha_matches_a18": baseline_sha == overall["batch8_digest_digest_sha"],
        "baseline_reference_source_matches": ref["source_sha256"] == baseline_sha,
        "baseline_all_refs_checked": overall["batch8_baseline"]["all_refs_ok"] is True,
        "full_suite_rerun": allj["tests"] == 1316 and allj["failures"] == 1,
        "excluding_stale_all_pass": excj["tests"] == 1315 and excj["failures"] == 0,
        "no_scale_not_claimed_complete": overall["full_no_scale_chain_complete"] is False,
        "a19_not_included": overall["no_scale"]["a19_included"] is False,
        "w_unchanged": overall["w_unchanged"]["w_hashes_match_7a"] is True,
    }
    payload = {
        "schema_version": "a00.batch7.closeout.v1",
        "owner": "A00",
        "closeout_id": "A00-B7-CLOSE-1",
        "date": "2026-12-21",
        "basis": {
            "a18_overall": "reports/acceptance/A18_batch7_overall_round1/batch7_overall_result.json",
            "a18_overall_sha256": sha(ACC / "batch7_overall_result.json"),
            "a18_overall_summary_sha256": sha(ACC / "summary.md"),
            "a18_7c": "reports/acceptance/A18_batch7_7c_round1/batch7_7c_result.json",
            "a18_7c_sha256": sha(ACC7C / "batch7_7c_result.json"),
            "a18_acceptance_version": overall["acceptance_version"],
            "a18_rule_version": overall["rule_version"],
            "generated_at_utc": overall["generated_at_utc"],
        },
        "verdict": {
            "overall_pass": overall["overall_pass"],
            "overall_decision": overall["overall_decision"],
            "mark_pass": False,
            "statement": "A18-B7-ALL-R1 判 blocked_not_all_passed；A00 不标记第七批整体通过。模块级通过范围保留，JS A09/A11/A16 主链、A17-03、生产接管仍阻塞。",
            "first_divergence": overall.get("first_divergence"),
            "round_parities_first_divergence_null": overall["round_parities"]["all_first_divergence_null"],
        },
        "official_a17_checklist": official,
        "rounds": {
            "7A": {"acceptance_version": overall["round_summaries"]["7A"]["acceptance_version"], **overall["round_summaries"]["7A"]["summary"]},
            "7B": {"acceptance_version": overall["round_summaries"]["7B"]["acceptance_version"], **overall["round_summaries"]["7B"]["summary"]},
            "7C": {"acceptance_version": overall["round_summaries"]["7C"]["acceptance_version"], **overall["round_summaries"]["7C"]["summary"]},
            "7C_summary": c7.get("summary") if isinstance(c7.get("summary"), dict) else None,
        },
        "passed_scope": [
            "7A 模型/推理：10/10；8 真 bundle +2 fixture；阈值/平票/错配 MDF/拒绝/缺通道；7A parity 86/86",
            "7B 只读影子到 A08 candidate：29/29；75 SMB1/75 boxes/1 candidate/零 ledger-count-prompt-audio writes；B-11 未运行",
            "7C prompt 抑制/优先级/账本/历史/audio speak-once 14 decisions、23/23 parity；testOnly 接管/rollback 30/30",
            "A17-02、A17-04 通过；拒绝/阈值/平票/缺通道/错列序/截断；Node/Python 命令与错配MDF拒绝",
            "W 5文件未改、两提案patch未应用；Python 18算法入口 51/51 callable；无 A19/scale 模块",
        ],
        "still_disabled_or_blocked": [
            {"id": "OVERALL-B7-JS-FULL-CHAIN", "owner": "A17", "severity": "blocking-A17-01",
             "text": "JS A09 RepetitionLedger/revision + A11 phases + A16 reference/review/update 未移植；7A/7B/7C 是分层/影子/testOnly，不是一条端到端链"},
            {"id": "OVERALL-B7-A17-03", "owner": "A17", "severity": "blocking-A17-03",
             "text": "短于800ms/低于20°候选、145°视觉候选过滤链无实现/测试证据"},
            {"id": "OVERALL-B7-PRODUCTION-TAKEOVER", "owner": "A17", "severity": "blocking-production",
             "text": "production takeover 未开放；qualifiedPaths=[]；只能 testOnly，不能算资格"},
            {"id": "A18-B6-D01", "owner": "A11", "severity": "high",
             "text": "A11-B5 旧 A09 pin：tests/unit/A11/test_a11_batch5_integration.py:83-84 断言 A09-B5-R1，实得 A09-B6-R1"},
            {"id": "OVERALL-B7-REAL-DEVICE", "owner": "all", "severity": "medium",
             "text": "无真实设备/浏览器/audio/视频/到达时延/内存/热；仅合成固定向量"},
            {"id": "CARRYOVER-7", "owner": "A05/A06/A15/etc", "severity": "medium",
             "text": "A05 无 deployable streaming model；A06 vqf 缺失；A15-B6-GAP-01/02；A16 真 MDC；A00 runtime ModuleBinding；A19 未接"},
        ],
        "repair_order": [
            {"owner": "A11", "item": "A18-B6-D01 stale A09 version pin", "high": True},
            {"owner": "A17", "item": "OVERALL-B7-JS-FULL-CHAIN (A17-01)", "high": True},
            {"owner": "A17", "item": "OVERALL-B7-A17-03 (候选过滤链)", "high": True},
            {"owner": "A17", "item": "OVERALL-B7-PRODUCTION-TAKEOVER", "high": True},
            {"owner": "A05/A06/A15/A16/A00/etc", "item": "CARRYOVER-7", "high": False},
        ],
        "no_scale_snapshot": {
            "actual_path": str(BASE.relative_to(E)),
            "sha256": baseline_sha,
            "a18_reference_path": str(REF.relative_to(E)),
            "a18_reference_sha256": sha(REF),
            "a18_validated_path_refs": overall["batch8_baseline"].get("validated_path_refs"),
            "a18_missing": overall["batch8_baseline"].get("missing"),
            "a18_mismatched": overall["batch8_baseline"].get("mismatched"),
            "all_refs_ok": overall["batch8_baseline"].get("all_refs_ok"),
            "a19_included": overall["no_scale"]["a19_included"],
            "scale_input_present": overall["no_scale"]["scale_input_present"],
            "full_no_scale_chain_complete": overall["full_no_scale_chain_complete"],
            "a00_no_scale_audit": "experiments/A00/batch7_integration/no_scale_chain_audit.json",
            "a00_no_scale_audit_sha256": overall["no_scale"]["a00_no_scale_file_sha256"],
            "anchor_inputs": {
                "fixed_replay_input": "experiments/A00/batch7_prepare/fixed_replay_input.v1.json",
                "python_expected_outputs": "experiments/A00/batch7_prepare/python_expected_outputs.v1.json",
                "frozen_source_models": "experiments/A00/batch7_prepare/frozen_source_models.v1.json",
                "bundle_index": "models/bundles/bundle_index.json",
            },
        },
        "rerun_tests": {
            "full_all": allj, "full_all_excluding_a11_stale": excj,
            "full_failure": "tests.unit.A11.test_a11_batch5_integration::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route",
            "a18_reported_combined": overall["tests"]["combined_coverage"],
        },
        "checks": ok,
        "all_checks_ok": all(ok.values()),
    }
    (HERE / "closeout_audit.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"all_checks_ok": all(ok.values()), "verdict": payload["verdict"]["overall_decision"], "base_sha": baseline_sha, "checks": ok}, ensure_ascii=False, indent=2))
    return 0 if all(ok.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
