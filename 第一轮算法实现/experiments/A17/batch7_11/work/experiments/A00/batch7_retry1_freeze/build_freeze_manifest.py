#!/usr/bin/env python3
"""A00-B7-RETRY1-FREEZE-1: narrow freeze from A18-B7-RETRY1-R1 (not overall pass)."""
from __future__ import annotations
import hashlib, json
from pathlib import Path

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
ACC = E / "reports/acceptance/A18_batch7_retry1_round1"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


r = load(ACC / "batch7_retry1_result.json")
by_id = r["by_id"]
vcfg = {
    "A17": ("A17-B7-ROUND2-R1", "configs/A17/round2.config.json"),
    "A16": ("A16-B7FIX-R1", "configs/A16/coaching.v1.json"),
    "A11": ("A11-B5-R1", "configs/A11/phase.v2.json"),
    "A09": ("A09-B7-R1", "configs/A09/repetition_config.v1.json"),
}
def namespace(k: str) -> str:
    if k.startswith("S") or k.startswith("A17-"): return "A17"
    if k in ("P2", "P3", "A16-02"): return "A16"
    if k == "A11-P6": return "A11"
    if k == "A09-P4": return "A09"
    return "A00"

frozen = []
blocked = []
for k, v in by_id.items():
    ns = namespace(k)
    if ns in vcfg:
        version, cpath = vcfg[ns]
        config = {"path": cpath, "sha256": sha(E / cpath)}
    else:
        version, config = "A00-B7-RETRY1-PREP-1", {
            "path": "configs/runtime/no_scale_candidate.v1.json",
            "sha256": sha(E / "configs/runtime/no_scale_candidate.v1.json"),
        }
    item = {
        "id": k, "title": v["title"], "owner": v["owner"], "status": v["status"],
        "version": version, "config": config,
        "requirement": v.get("requirement"),
        "old_observed": v.get("old_observed"),
        "current_observed": v.get("current_observed"),
        "evidence": v.get("evidence", []),
    }
    if v["status"] == "pass":
        frozen.append(item)
    else:
        blocked.append(item)

# Independently recheck every evidence hash cited by this latest A18 result.
ev_all = [e for v in by_id.values() for e in v.get("evidence", [])]
ev_bad = [("missing", e["path"]) for e in ev_all if not (E / e["path"]).is_file()]
ev_bad += [("sha", e["path"]) for e in ev_all if (E / e["path"]).is_file()
           and sha(E / e["path"]) != e["sha256"]]

basis_rel = [
    "reports/acceptance/A18_batch7_retry1_round1/summary.md",
    "reports/acceptance/A18_batch7_retry1_round1/batch7_retry1_result.json",
    "reports/acceptance/A18_batch7_retry1_round1/official_checklist.json",
    "reports/acceptance/A18_batch7_retry1_round1/level_matrix.json",
    "reports/acceptance/A18_batch7_retry1_round1/blockers.json",
    "reports/acceptance/A18_batch7_retry1_round1/counterexamples.json",
    "experiments/A18/batch7_retry1/test_summary.json",
    "reports/codex_review/batch7_01/第七批独立核验.md",
    "reports/codex_review/batch7_01/返修指令.md",
    "reports/codex_review/batch7_01/probes.mjs",
    "reports/codex_review/batch7_01/probes.py",
]
old_rel = [
    "reports/acceptance/A18_batch7_overall_round1/summary.md",
    "reports/acceptance/A18_batch7_overall_round1/batch7_overall_result.json",
    "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json",
    "experiments/A00/batch7_closeout/closeout_audit.json",
    "experiments/A00/batch7_retry1_prepare/preparation_evidence.json",
]
next_files = [
    {"path": "smartmuscle/pipeline/candidate_assembly.py", "why": "A00候选入口；A00-04仍需真实ModuleBinding/数据交接，而非ready=false"},
    {"path": "configs/runtime/no_scale_candidate.v1.json", "why": "16节点/25 handoff/8降级；只声明未注册"},
    {"path": "tests/pipeline/test_candidate_assembly.py", "why": "候选guardrail/空配置12测试"},
    {"path": "experiments/A00/batch7_retry1_prepare/candidate_assembly_diagnostics.json", "why": "A00-04 blocked的实际candidate诊断"},
    {"path": "experiments/A00/batch7_prepare/python_expected_outputs.v1.json", "why": "A16-B7FIX-R1后旧anchor过期；未改旧baseline，待新轮重算"},
    {"path": "tests/pipeline/test_batch7_prepare.py", "why": "当前全库10个已知失败之一：A00旧anchor"},
    {"path": "deployment/src/repetition_ledger.mjs", "why": "A17-01窄JS A09端口，非完整链"},
    {"path": "deployment/src/phase_stage.mjs", "why": "A17-01窄A11端口，extended/vision未移植"},
    {"path": "deployment/src/coaching_reference.mjs", "why": "A17-01窄A16 pure-mode；非完整outlet"},
    {"path": "deployment/src/runtime_mode.mjs", "why": "S1/S2已修；production takeover仍须qualified_paths=[]"},
    {"path": "deployment/src/shadow_session.mjs", "why": "S3已修；JS全链/真实视频仍缺"},
    {"path": "deployment/src/ingest_state.mjs", "why": "S4已修；时钟/缺口真实到达未验证"},
    {"path": "smartmuscle/repetitions/ledger.py", "why": "A09-P4已修；GAP-02上下文包装仍未修"},
    {"path": "smartmuscle/coordination", "why": "GAP-02校准/测点/参考/clock上下文需A04/A15/A00包装"},
    {"path": "experiments/A11/batch7_01/upstream_snapshot.json", "why": "A11-SNAPSHOT-REFRESH: 记录A09-B6而实际A09-B7；测试69过但快照待刷新"},
    {"path": "tests/unit/A11/test_a11_batch5_integration.py", "why": "P6旧pin已移除，69 pass；不再是失败入口"},
    {"path": "tests/unit/A18/test_batch6_acceptance.py", "why": "A18旧R1快照过期失败组之一；需下一轮动态重算"},
    {"path": "tests/unit/A18/test_batch7_7c_acceptance.py", "why": "A18旧R1快照过期失败组之一"},
    {"path": "tests/unit/A18/test_batch7_overall_acceptance.py", "why": "A18旧R1快照过期失败组之一"},
    {"path": "tests/regression/test_a18_acceptance_regression.py", "why": "A18旧R1快照过期失败组之一"},
    {"path": "experiments/A18/batch7_retry1/test_summary.json", "why": "当前完整隔离测试1362 passed/10 failed的nodeid清单"},
    {"path": "reports/acceptance/A18_batch7_retry1_round1/blockers.json", "why": "3个顶层blocked、GAP02、A11 snapshot、stale full、real device/A19"},
]
payload = {
    "schema_version": "a00.batch7_retry1_freeze.v1",
    "freeze_id": "A00-B7-RETRY1-FREEZE-1",
    "owner": "A00", "date": "2026-12-21",
    "status": "limited_freeze_overall_not_passed",
    "overall_pass": r["overall_pass"],
    "overall_decision": r["overall_decision"],
    "a19_joint_baseline_approved": False,
    "production_takeover_allowed": False,
    "basis": {"acceptance_version": r["acceptance_version"], "rule_version": r["rule_version"],
              "contract_version": r["contract_version"], "generated_at_utc": r["generated_at_utc"],
              "files": [{"path": p, "sha256": sha(E / p)} for p in basis_rel]},
    "contract": {"version": "1.0.0", "freeze_tag": "A00-FREEZE-B1-R2",
                 "INTERFACES.md": sha(E / "contracts/v1/INTERFACES.md"),
                 "mdf_profiles.json": sha(E / "contracts/v1/mdf_profiles.json")},
    "a18_summary": r["summary"], "official_a17": r["official_a17"], "related": r["related"],
    "frozen_capabilities": frozen, "blocked_not_frozen": blocked,
    "blockers": r["blockers"],
    "level_matrix": r["level_matrix"],
    "tests_current": r["tests_current"],
    "replay100": r.get("replay100"),
    "evidence_hash_check": {"entries": len(ev_all), "mismatches": ev_bad,
                            "all_match": not ev_bad},
    "old_snapshots_preserved": [{"path": p, "sha256": sha(E / p)} for p in old_rel],
    "next_check_files": next_files,
    "prior_candidate_file": "experiments/A00/batch7_retry1_prepare/candidate_assembly_diagnostics.json",
    "not_claims": [
        "not overall acceptance", "not production takeover qualification",
        "not real-device/real-video/audio/latency evidence", "not A19 joint baseline",
        "not full source->event->prompt chain", "not A00 real assembly",
    ],
}
(HERE / "freeze_manifest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
print(json.dumps({"frozen": [v["id"] for v in frozen], "blocked": [v["id"] for v in blocked],
                  "evidence_entries": len(ev_all), "evidence_mismatches": len(ev_bad),
                  "overall_pass": r["overall_pass"]}, ensure_ascii=False))
raise SystemExit(0 if not ev_bad else 1)
