"""Validate batch7_13 artifact structure and capture the validation outcome.

This is an evidence-integrity check, not an acceptance rerun or a claim that
all scientific checks passed.  It runs after the probe produced the trace and
after pytest raw outputs exist; it writes only artifact_checks.json.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TRACE = HERE / "pairing_trace.json"
CHECKS: list[dict] = []


def add(name: str, passed: bool, detail: object = None) -> None:
    CHECKS.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> int:
    trace = json.loads(TRACE.read_text(encoding="utf-8"))
    required = {
        "case",
        "step",
        "leaf_ids_revisions",
        "matches",
        "pairing_version",
        "receipt_ids",
        "accepted",
        "rejected_reasons",
        "active_groups",
        "retired_groups",
        "counts",
        "notices",
        "source",
    }
    steps = [step for case in trace["cases"] for step in case["steps"]]
    missing = [
        {"case": step["case"], "step": step["step"], "field": field}
        for step in steps
        for field in sorted(required)
        if field not in step
    ]
    add(
        "required_fields_in_every_step",
        not missing,
        {"missing_count": len(missing), "first": missing[:3]},
    )
    case_names = [case["case"] for case in trace["cases"]]
    add(
        "required_cases_present",
        {"legacy_append", "leaf_then_snapshot", "duplicate", "stale"}.issubset(
            case_names
        ),
        case_names,
    )
    add("case_names_unique", len(case_names) == len(set(case_names)), case_names)

    # Top-level null values in every trace row must have a documented reason.
    unexplained = []
    null_count = 0
    for step in steps:
        for key, value in step.items():
            if value is None:
                null_count += 1
                if not step["null_reasons"].get(key):
                    unexplained.append(
                        {"case": step["case"], "step": step["step"], "field": key}
                    )
    add(
        "observed_null_fields_have_reasons",
        not unexplained,
        {"null_count": null_count, "unexplained": unexplained[:10]},
    )

    counts = trace["summary"]
    add(
        "summary_counts_match_checks",
        counts["checks_total"] == len(trace["checks"]),
        {"summary": counts["checks_total"], "actual": len(trace["checks"])},
    )
    add(
        "summary_passed_failed_sum_to_total",
        counts["checks_passed"] + counts["checks_failed"] == counts["checks_total"],
        {"passed": counts["checks_passed"], "failed": counts["checks_failed"]},
    )
    add(
        "checks_have_expected_actual_first_difference",
        all(
            all(
                key in item
                for key in ("expected", "actual", "passed", "first_difference")
            )
            and (item["passed"] == (item["first_difference"] is None))
            for item in trace["checks"]
        ),
    )
    failed_ids = [item["id"] for item in trace["checks"] if not item["passed"]]
    add(
        "failures_are_only_the_reported_F01_notes_checks",
        set(failed_ids)
        == {
            "B7-13-F01-DUPLICATE-NOTE-CLEAN",
            "B7-13-F01-DUPLICATE-EVENT-NOTE-CLEAN",
            "B7-13-F01-SAME-WATERMARK-NOTE-CLEAN",
            "B7-13-F01-STALE-REVISION-NOTE-CLEAN",
        },
        failed_ids,
    )
    add(
        "blocked_count_consistent",
        counts["blocked"] == len(trace["blocked"]),
        trace["blocked"],
    )
    add(
        "uncovered_count_consistent",
        counts["uncovered"] == len(trace["uncovered"]),
        trace["uncovered"],
    )

    # Key identity checks from the trace: old versus new relation, revisions,
    # R1 unpaired, and no resurrection after stale attempts.
    leaf_case = next(c for c in trace["cases"] if c["case"] == "leaf_then_snapshot")
    leaf_final = next(
        s
        for s in leaf_case["steps"]
        if s["step_name"] == "a09_replan_with_a15_finalized_snapshot"
    )
    leaf_req = next(
        c for c in trace["checks"] if c["id"] == "B7-13-REPLAN-ATOMIC-NEW-MATCH"
    )
    add(
        "leaf_then_snapshot_new_group_members_and_revisions",
        leaf_req["actual"]["member_revisions"] == {"rep-L1": 2, "rep-R2": 1},
        leaf_req["actual"],
    )
    add(
        "leaf_then_snapshot_old_group_retired",
        any(
            g["id"] == "bil-bg-a15-72d584b471db8a008d1ffb15"
            and g["status"] == "superseded"
            for g in leaf_final["retired_groups"]
        ),
        [g["id"] for g in leaf_final["retired_groups"]],
    )
    add(
        "leaf_then_snapshot_r1_not_active_group",
        all("rep-R1" not in g["member_ids"] for g in leaf_final["active_groups"]),
        leaf_final["active_groups"],
    )
    stale_case = next(c for c in trace["cases"] if c["case"] == "stale")
    stale_final = stale_case["steps"][-1]
    add(
        "stale_does_not_resurrect_old_relation",
        [g["member_ids"] for g in stale_final["active_groups"]]
        == [["rep-L1", "rep-R2"]],
        stale_final["active_groups"],
    )

    # Pytest raw XML counts (independent focused runs only; not full suite).
    # Observed collected counts for the exact targeted files under the current
    # tree.  (A09 docs' larger 134 is the whole A09 suite, not this one file.)
    for label, expected_tests in (
        ("pytest_a15_required", 19),
        ("pytest_a09_pairing_revision", 40),
    ):
        xml_path = HERE / "logs" / f"{label}.xml"
        if not xml_path.exists():
            add(f"{label}_xml_present", False, str(xml_path))
            continue
        root = ET.parse(xml_path).getroot()
        suites = list(root) if root.tag == "testsuites" else [root]
        totals = {
            key: sum(int(s.get(key, 0)) for s in suites)
            for key in ("tests", "failures", "errors", "skipped")
        }
        add(
            f"{label}_all_pass",
            totals["failures"] == 0
            and totals["errors"] == 0
            and totals["skipped"] == 0,
            totals,
        )
        add(
            f"{label}_count_matches",
            totals["tests"] == expected_tests,
            {"expected": expected_tests, "actual": totals["tests"]},
        )

    if (HERE / "command_records.json").exists():
        records = json.loads(
            (HERE / "command_records.json").read_text(encoding="utf-8")
        )
        add(
            "readonly_inputs_unchanged_before_after",
            records.get("readonly_inputs_unchanged") is True,
        )
        add(
            "probe_had_expected_four_failed_checks_exit",
            any(
                c["id"] == "a15_batch7_13_probe" and c["exit_code"] == 2
                for c in records["commands"]
            ),
            {c["id"]: c["exit_code"] for c in records["commands"]},
        )
        add(
            "required_pytest_commands_exit_zero",
            all(
                c["exit_code"] == 0
                for c in records["commands"]
                if c["id"].startswith("pytest_")
            ),
            {
                c["id"]: c["exit_code"]
                for c in records["commands"]
                if c["id"].startswith("pytest_")
            },
        )
    # When run as a command before the runner writes command_records/result,
    # those two cross-checks are intentionally not part of this integrity run.

    # result_for_codex is written by runner after this check; verify counts in
    # a light secondary pass when it exists.
    result_path = HERE / "result_for_codex.json"
    if result_path.exists():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        add(
            "result_counts_match_trace",
            (
                result["passed"] == counts["checks_passed"]
                and result["failed"] == counts["checks_failed"]
                and result["blocked"] == counts["blocked"]
                and result["uncovered"] == counts["uncovered"]
            ),
            {k: result[k] for k in ("passed", "failed", "blocked", "uncovered")},
        )

    passed = sum(1 for item in CHECKS if item["passed"])
    failed = len(CHECKS) - passed
    artifact = {
        "role": "A15",
        "batch": "batch7_13",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "purpose": "artifact integrity only; not a substitute for the probe's scientific checks or A18 acceptance",
        "passed": passed,
        "failed": failed,
        "all_integrity_checks_passed": failed == 0,
        "checks": CHECKS,
        "failed_names": [item["name"] for item in CHECKS if not item["passed"]],
    }
    (HERE / "artifact_checks.json").write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "integrity_passed": passed,
                "integrity_failed": failed,
                "failed_names": artifact["failed_names"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
