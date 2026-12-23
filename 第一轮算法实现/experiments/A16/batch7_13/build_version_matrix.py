#!/usr/bin/env python3
"""batch7_13 A16 version/config/evidence matrix — reads only, writes D JSON."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
D = Path(__file__).resolve().parent
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.coaching import ALGORITHM_VERSION, CONFIG_VERSION, MODULE_VERSION, load_config


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_sha(relpath: str) -> dict:
    p = E / relpath
    return {"path": relpath, "exists": p.is_file(), "sha256": sha(p) if p.is_file() else None}


def main() -> int:
    config_path = E / "configs/A16/coaching.v1.json"
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    expected = json.loads((E / "tests/fixtures/acceptance/batch7_7c/expected.v1.json").read_text(encoding="utf-8"))["7C-01"]
    expected_anchor = json.loads((E / "experiments/A00/batch7_prepare/python_expected_outputs.v1.json").read_text(encoding="utf-8"))["nodes"]["downstream_anchors"]["a16_prompt_reference_write_order"]
    old_versions = expected_anchor["round2_versions"]
    old_sha = expected_anchor["source_round2_evidence_sha256"]
    new_evidence = json.loads((E / "experiments/A16/round2/round2_integration_evidence.json").read_text(encoding="utf-8"))
    six_keys = sorted(expected["thresholds"])
    old_six = expected["thresholds"]
    new_six = {key: cfg["values"].get(key) for key in six_keys}

    config_candidates = sorted(
        p.relative_to(E).as_posix() for p in E.rglob("coaching.v1.json")
    )
    candidate_hashes = {rel: sha(E / rel) for rel in config_candidates if (E / rel).is_file()}

    source_paths = [
        "configs/A16/coaching.v1.json",
        "smartmuscle/coaching/config.py",
        "experiments/A16/round2/round2_integration_evidence.json",
        "experiments/A16/round2/environment.txt",
        "experiments/A16/round2/file_manifest.sha256",
        "experiments/A00/batch7_prepare/python_expected_outputs.v1.json",
        "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json",
        "tests/fixtures/acceptance/batch7_7c/expected.v1.json",
        "configs/A17/7c.config.json",
        "experiments/A16/batch7_fix/probe_diff_summary.json",
        "experiments/A16/batch7_02/edge_diff_summary.json",
        "experiments/A16/batch7_03/business_diff_summary.json",
        "experiments/A16/batch7_04/business_diff_summary.json",
        "experiments/A16/batch7_06/extra_diff_summary.json",
        "reports/codex_review/batch7_13/anchor.log",
        "reports/codex_review/batch7_13/audit.json",
        "experiments/A00/batch7_12/historical_failures.json",
    ]
    behaviour_changes = [
        {
            "round": "batch7_fix (B7FIX-R1)",
            "change": "review_response rejects pre-window load mismatch, post availability before prompt, and non-deg lean/ROM evidence instead of showing improvement",
            "before": "load/time/unit probes returned improved=true",
            "after": "control still improves; load/time not_comparable; unit pending",
            "evidence": "experiments/A16/batch7_fix/probe_diff_summary.json",
        },
        {
            "round": "batch7_02",
            "change": "requires prompt set_id; rejects same-version conflicts and duplicated evidence IDs; rebuilds condition_key before MDC validation",
            "before": "missing set id / duplicate evidence / stale key cases could pass",
            "after": "pending/not_comparable/observed_change_only with controls preserved",
            "evidence": "experiments/A16/batch7_02/edge_diff_summary.json",
        },
        {
            "round": "batch7_03",
            "change": "normalizes flat vs nested metrics for evidence checks; refuses ambiguous revisions; validates MDC details; requires boolean next-set prompt flag",
            "before": "4 A16 edge assertions failed",
            "after": "all A16 edge checks true (verify batch7_03 exit 0 after repair)",
            "evidence": "experiments/A16/batch7_03/business_diff_summary.json",
        },
        {
            "round": "batch7_04",
            "change": "group-level prompt facts survive valid=False action; malformed MDC conditions types are invalid",
            "before": "2 A16 assertions failed",
            "after": "both true with controls preserved",
            "evidence": "experiments/A16/batch7_04/business_diff_summary.json",
        },
        {
            "round": "batch7_06",
            "change": "withdrawn/cancelled are excluded from measurement like retracted/superseded; dedupe is scoped by session+set+rep_id; missing session in target group is pending",
            "before": "withdrawn/cancelled and cross-session same-rep-id cases could confirm no-prompt maintenance",
            "after": "both orders and controls handled; batch7_06 verify exit 0",
            "evidence": "experiments/A16/batch7_06/extra_diff_summary.json",
        },
    ]
    output = {
        "schema_version": "a16.batch7_13.version_matrix.v1",
        "role": "A16",
        "batch": "batch7_13",
        "checked_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cwd": os.getcwd(),
        "old_b6_r2": {
            "label": "A16-B6-R2",
            "algorithm_version": old_versions["algorithm"],
            "module_version": old_versions["module"],
            "config_version": old_versions["config"],
            "contract_version": old_versions.get("contract", "1.0.0"),
            "config_sha256": expected["a16_config_sha256"],
            "round2_evidence_sha256": old_sha,
            "referenced_thresholds_six": old_six,
            "config_full_file_available": False,
            "provenance": [
                "experiments/A00/batch7_prepare/python_expected_outputs.v1.json nodes.downstream_anchors.a16_prompt_reference_write_order.round2_versions",
                "tests/fixtures/acceptance/batch7_7c/expected.v1.json 7C-01.a16_* fields and thresholds",
                "experiments/A16/round2/file_manifest.sha256 (old config sha entry; a01aa... line)",
                "experiments/A16/round2/environment.txt (module/config A16-B6-R2 / A16-CFG-B6-R2)",
                "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json parameters.A16_threshold_source (old config sha entry)",
            ],
            "limits": [
                "Old B6-R2 full coaching.v1.json content is not present in the current worktree (only sha references and six 7C-referenced threshold literals are available).",
                "Old round2 evidence full content is not present; only its expected sha256 and anchor fields are recorded.",
                "Do not reconstruct old config from the current file; conclusions are limited to recorded digests/versions and the six referenced thresholds.",
            ],
        },
        "current_b7fix_r5": {
            "label": "A16-B7FIX-R5",
            "algorithm_version": cfg["algorithm_version"],
            "module_version": MODULE_VERSION,
            "config_version": cfg["config_version"],
            "contract_version": cfg["contract_version"],
            "config_sha256": sha(config_path),
            "round2_evidence_sha256": sha(E / "experiments/A16/round2/round2_integration_evidence.json"),
            "evidence_versions": new_evidence["versions"],
            "module_exports": {"ALGORITHM_VERSION": ALGORITHM_VERSION, "CONFIG_VERSION": CONFIG_VERSION, "MODULE_VERSION": MODULE_VERSION},
            "all_config_values": cfg["values"],
            "referenced_thresholds_six": new_six,
            "condition_profiles": cfg["condition_profiles"],
            "candidate_codes": [candidate["code"] for candidate in cfg["candidates"]],
            "parameter_registry_count": len(cfg.get("parameter_registry", {})),
        },
        "comparison": {
            "changed_versions": {
                "algorithm": {"old": old_versions["algorithm"], "new": cfg["algorithm_version"]},
                "module": {"old": old_versions["module"], "new": MODULE_VERSION},
                "config": {"old": old_versions["config"], "new": cfg["config_version"]},
            },
            "contract_unchanged": old_versions.get("contract", "1.0.0") == cfg["contract_version"] == "1.0.0",
            "config_sha_changed": expected["a16_config_sha256"] != sha(config_path),
            "round2_evidence_sha_changed": old_sha != sha(E / "experiments/A16/round2/round2_integration_evidence.json"),
            "thresholds_six_equal": old_six == new_six,
            "thresholds_six_differences": {
                key: {"old_expected": old_six[key], "current": new_six[key]}
                for key in six_keys if old_six[key] != new_six[key]
            },
            "other_seven_config_values_old_known": False,
            "full_config_field_by_field_equality": "not_determined",
            "interpretation": (
                "Six threshold literals referenced by 7C-01 are equal to the old expected values; versions/config sha and "
                "round2 evidence sha differ. The old full config/evidence bytes are unavailable, so no full field-by-field or "
                "all-behaviour equivalence claim is made. Six-threshold equality does not imply behavioural equivalence."
            ),
        },
        "behaviour_change_evidence": behaviour_changes,
        "tests_to_rerun": [
            "tests/unit/A16/test_a16_config_conditions.py",
            "tests/unit/A16/test_a16_batch7_06_review_repair.py",
            "tests/unit/A16/ (190 tests)",
            "tests/unit/A14/ tests/unit/A13/ tests/unit/A15/ (207 tests)",
        ],
        "source_integrity": {
            "input_hashes": [rel_sha(path) for path in source_paths],
            "coaching_json_candidates": config_candidates,
            "coaching_json_candidate_hashes": candidate_hashes,
            "only_current_config_hash_present": all(h == sha(config_path) for h in candidate_hashes.values()),
        },
        "what_to_preserve": [
            "Historical expected vectors H-1 (A00 anchor), H-4..H-8 (A18 historical baseline) remain frozen for historical records.",
            "Do not replace old golden files or expectations; create a new versioned baseline after A00/A18 review.",
            "Re-run current A16 targeted configuration/feedback/reference/B7 tests before accepting a new baseline.",
        ],
        "proposed_new_baseline_fields_for_review": {
            "a16_algorithm_version": cfg["algorithm_version"],
            "a16_module_version": MODULE_VERSION,
            "a16_config_version": cfg["config_version"],
            "a16_config_sha256": sha(config_path),
            "a16_round2_evidence_sha256": sha(E / "experiments/A16/round2/round2_integration_evidence.json"),
            "a16_thresholds_six": new_six,
            "note": "Candidate values only; not written to any formal baseline. A18/A00 must review and version them.",
        },
        "uncovered": [
            "No old full B6-R2 config/round2 evidence bytes; cannot perform full old/new field-by-field comparison.",
            "No A18 formal rerun, no replacement of expected fixtures, no A00 baseline update, no A00/A18 full-suite rerun in this task.",
            "No real device, audio, video, measured MDC, freeze, production takeover or A19.",
        ],
    }
    (D / "version_matrix.json").write_text(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Save a plain source hash list separately; sha256sum -c compatible.
    lines = []
    for rel in source_paths:
        p = E / rel
        if p.is_file():
            lines.append(f"{sha(p)}  {rel}")
    (D / "source_snapshot.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "old": old_versions,
        "new": new_evidence["versions"],
        "thresholds_six_equal": old_six == new_six,
        "config_sha_changed": output["comparison"]["config_sha_changed"],
        "round2_sha_changed": output["comparison"]["round2_evidence_sha_changed"],
        "only_current_config_hash_present": output["source_integrity"]["only_current_config_hash_present"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
