#!/usr/bin/env python3
"""A00-B7-RETRY1-PREP-1: write diagnostics-only evidence, no chain execution."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.pipeline import build_candidate_assembly, build_pipeline
HERE = Path(__file__).resolve().parent
EXPECTED_BASELINE = "1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    candidate = build_candidate_assembly()
    report = candidate.diagnostics()
    empty = build_pipeline().diagnostics().as_dict()
    baseline = E / "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json"
    config = E / "configs/runtime/no_scale_candidate.v1.json"
    payload = {
        "schema_version": "a00.batch7_retry1_prep.evidence.v1",
        "owner": "A00",
        "preparation_id": "A00-B7-RETRY1-PREP-1",
        "status": "prepared_not_integrated",
        "candidate_config": {"path": str(config.relative_to(E)), "sha256": sha(config)},
        "candidate_diagnostics": report,
        "empty_bootstrap_diagnostics": empty,
        "baseline_digest": {
            "path": str(baseline.relative_to(E)),
            "sha256": sha(baseline),
            "expected_unchanged_sha256": EXPECTED_BASELINE,
            "unchanged": sha(baseline) == EXPECTED_BASELINE,
        },
        "prefetched_reads": [
            "reports/codex_review/batch7_01/返修指令.md",
            "reports/codex_review/batch7_01/第七批独立核验.md P1/P4",
            "00_任务管理/DeepSeek任务书/A00_主控与工程集成.md",
            "reports/handoff/A00_交接报告.md",
        ],
        "not_done": [
            "未注册真实 ModuleBinding；未运行真实单场/百场/分块全链；未记录 A09 A11 A16 A17 返修确认。",
            "未最终冻结；未改 batch8 baseline；未开放 production takeover；未接 A19。",
        ],
    }
    (HERE / "preparation_evidence.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (HERE / "empty_bootstrap_diagnostics.json").write_text(
        json.dumps(empty, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (HERE / "candidate_assembly_diagnostics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"ready": report["ready"], "dispatch_enabled": report["dispatch_enabled"],
                      "node_count": report["node_count"], "handoff_count": report["handoff_count"],
                      "empty_state": empty["state"], "baseline_unchanged": payload["baseline_digest"]["unchanged"]},
                     ensure_ascii=False))
    return 0 if payload["baseline_digest"]["unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
