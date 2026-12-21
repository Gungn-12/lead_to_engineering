#!/usr/bin/env python3
"""A00-B2-I1 read-only integration audit for the second batch.

Reads the delivered A02/A03/A18 implementations and local sources/fixtures.
It writes only its own evidence directory (via stdout redirection and the
explicit ``a18_acceptance_rerun.json`` path below).
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

import datasets  # noqa: E402
import evaluation  # noqa: E402
import smartmuscle  # noqa: E402
import smartmuscle.acquisition as acquisition  # noqa: E402
import tests.integration.a18_acceptance as a18  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
DATA_ROOT = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"


def _flatten_numeric(values: Any):
    for value in values:
        if isinstance(value, (tuple, list)):
            yield from _flatten_numeric(value)
        else:
            yield float(value)


def _max_abs(a: Any, b: Any) -> float:
    left = list(_flatten_numeric(a))
    right = list(_flatten_numeric(b))
    if len(left) != len(right):
        raise AssertionError(f"length mismatch: {len(left)} != {len(right)}")
    return max(abs(x - y) for x, y in zip(left, right))


def _check_loso() -> dict[str, Any]:
    manifest = datasets.build_manifest(DATA_ROOT)
    splits = datasets.loso_splits(manifest)
    sessions = list(manifest.sessions)
    line_to_subject = {entry.sessions_csv_line: entry.subject for entry in sessions}
    expected_test_rows = set(range(2, 102))

    fold_checks: list[dict[str, Any]] = []
    seen_test_rows: set[int] = set()
    held_out_subjects: list[str] = []
    for fold in splits.folds:
        test_rows = list(fold["test_rows"])
        train_rows = list(fold["train_rows"])
        held_out = fold["held_out_subject"]
        held_out_subjects.append(held_out)
        seen_test_rows.update(test_rows)
        expected_for_subject = sorted(
            entry.sessions_csv_line
            for entry in sessions
            if entry.subject == held_out
        )
        fold_checks.append(
            {
                "fold_id": fold["fold_id"],
                "held_out_subject": held_out,
                "train_count": fold["train_count"],
                "test_count": fold["test_count"],
                "train_test_rows_disjoint": not (set(train_rows) & set(test_rows)),
                "train_test_subjects_disjoint": not (
                    set(fold["train_subjects"]) & set(fold["test_subjects"])
                ),
                "test_rows_all_from_held_out_subject": (
                    test_rows == expected_for_subject
                ),
                "counts_95_5": fold["train_count"] == 95 and fold["test_count"] == 5,
                "rows_sorted": test_rows == sorted(test_rows)
                and train_rows == sorted(train_rows),
            }
        )

    expected_subjects = sorted({entry.subject for entry in sessions})
    loso_ok = (
        splits.fold_count == 20
        and splits.session_count == 100
        and splits.subject_count == 20
        and len(fold_checks) == 20
        and all(
            all(
                value
                for key, value in check.items()
                if key.endswith(("disjoint", "subject", "95_5", "sorted"))
            )
            for check in fold_checks
        )
        and sorted(held_out_subjects) == expected_subjects
        and seen_test_rows == expected_test_rows
        and {line_to_subject[row] for row in seen_test_rows} == set(expected_subjects)
    )
    summary = manifest.summary
    return {
        "manifest": {
            "session_count": summary["session_count"],
            "subject_count": summary["subject_count"],
            "exercise_counts": summary["exercise_counts"],
            "total_sets": summary["total_sets"],
            "total_duration_s": summary["total_duration_s"],
            "sessions_csv_first_line": summary["sessions_csv_first_line"],
            "sessions_csv_last_line": summary["sessions_csv_last_line"],
            "row_order_matches_sessions_csv": summary["row_order_matches_sessions_csv"],
            "manifest_digest": manifest.manifest_digest,
        },
        "loso": {
            "ok": loso_ok,
            "fold_count": splits.fold_count,
            "session_count": splits.session_count,
            "subject_count": splits.subject_count,
            "total_train_rows": sum(fold["train_count"] for fold in splits.folds),
            "total_test_rows": sum(fold["test_count"] for fold in splits.folds),
            "all_100_rows_are_test_exactly_once": seen_test_rows
            == expected_test_rows,
            "fold0_held_out_subject": fold_checks[0]["held_out_subject"],
            "fold0_test_rows": splits.folds[0]["test_rows"],
            "folds": fold_checks,
        },
    }


def _check_three_sources() -> dict[str, Any]:
    sources = acquisition.load_index(DATA_ROOT / "场次索引.csv")
    source = next(
        item
        for item in sources
        if item.subject == "SIM01" and item.exercise == "curl"
    )
    loaded = {
        mode: acquisition.load_session(source, mode=mode)
        for mode in ("csv", "log", "replay")
    }
    sample_counts = {
        mode: dict(session.sample_counts) for mode, session in loaded.items()
    }
    channel_diffs: dict[str, dict[str, float]] = {}
    for channel in ("emg", "imu", "flex"):
        csv_values = loaded["csv"].streams[channel].values
        log_values = loaded["log"].streams[channel].values
        replay_values = loaded["replay"].streams[channel].values
        channel_diffs[channel] = {
            "csv_vs_log_max_abs": _max_abs(csv_values, log_values),
            "log_vs_replay_max_abs": _max_abs(log_values, replay_values),
        }
    expected = {"emg": 180000, "imu": 36000, "flex": 18000}
    identical_counts = all(counts == expected for counts in sample_counts.values())
    log_replay_zero = all(
        diff["log_vs_replay_max_abs"] == 0.0
        for diff in channel_diffs.values()
    )
    return {
        "ok": identical_counts and log_replay_zero,
        "session": "SIM01:curl",
        "modes": ["csv", "log", "replay"],
        "sample_counts": sample_counts,
        "expected_sample_counts": expected,
        "identical_counts": identical_counts,
        "log_vs_replay_exact_equal": log_replay_zero,
        "channel_max_abs_differences": channel_diffs,
        "note": (
            "csv/log values are compared at observed scale; full 100-session "
            "half-LSB/column checks are in a02_full_audit/full_audit.json"
        ),
    }


def _check_saved_predictions() -> tuple[dict[str, Any], dict[str, Any]]:
    audit = evaluation.run_saved_prediction_audit(DATA_ROOT)
    required = audit["required_numbers"]
    numbers = required["numbers"]
    f1 = required["f1"]
    main_result = next(
        item
        for item in audit["auto_segment"]["results"]
        if item["detector"] == "三路加FLEX拆分" and item["code"] == "BP"
    )
    a03 = {
        "ok": bool(audit["ok"]),
        "checks_summary": audit["checks_summary"],
        "retraining": audit["retraining"],
        "Nref": numbers["3173"]["value"],
        "Npred": numbers["3139"]["value"],
        "double_boundary_tp": numbers["3106"]["value"],
        "joint_tp": numbers["3052"]["value"],
        "tail": main_result["tail"],
        "f1": {
            "start": f1["start_match"]["f1"],
            "double_boundary": f1["double_boundary"]["f1"],
            "joint_BP": f1["joint_BP"]["f1"],
        },
        "fractions": {
            "start": [f1["start_match"]["numerator"], f1["start_match"]["denominator"]],
            "double_boundary": [
                f1["double_boundary"]["numerator"],
                f1["double_boundary"]["denominator"],
            ],
            "joint_BP": [
                f1["joint_BP"]["numerator"],
                f1["joint_BP"]["denominator"],
            ],
        },
    }

    ref = [
        {
            "reference_id": "r",
            "start_ms": 1000,
            "end_ms": 2000,
            "class_label": "curl",
        }
    ]
    pred_ok = [
        {
            "prediction_id": "p",
            "start_ms": 1500,
            "end_ms": 2500,
            "predicted_class": "curl",
        }
    ]
    pred_tail = [
        {
            "prediction_id": "p",
            "start_ms": 1500,
            "end_ms": 2500.001,
            "predicted_class": "curl",
        }
    ]
    a03_ok = evaluation.match_events(ref, pred_ok)
    a18_ok = a18.match_events_independent(ref, pred_ok)
    a03_tail = evaluation.match_events(ref, pred_tail)
    a18_tail = a18.match_events_independent(ref, pred_tail)
    boundary = {
        "case_500ms_inclusive": {
            "a03_status": a03_ok.rows[0]["status"],
            "a18_status": a18_ok.rows[0]["status"],
            "a03_start_error_ms": a03_ok.rows[0]["start_error_ms"],
            "a03_end_error_ms": a03_ok.rows[0]["end_error_ms"],
        },
        "case_500_001ms_end": {
            "a03_status": a03_tail.rows[0]["status"],
            "a18_status": a18_tail.rows[0]["status"],
            "a03_start_error_ms": a03_tail.rows[0]["start_error_ms"],
            "a03_end_error_ms": a03_tail.rows[0]["end_error_ms"],
        },
        "agreement": (
            a03_ok.rows[0]["status"]
            == a18_ok.rows[0]["status"]
            == "tp"
            and a03_tail.rows[0]["status"]
            == a18_tail.rows[0]["status"]
            == "tail"
        ),
    }
    return a03, boundary


def _check_a18() -> tuple[dict[str, Any], dict[str, Any]]:
    rerun = a18.run_acceptance(
        root=E,
        scopes=None,
        data_root=DATA_ROOT,
        include_timestamp=False,
    )
    rerun_path = OUT_DIR / "a18_acceptance_rerun.json"
    rerun_path.write_text(
        json.dumps(rerun, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    published = json.loads(
        (
            E
            / "reports"
            / "acceptance"
            / "A18_batch2_round1"
            / "acceptance_result.json"
        ).read_text(encoding="utf-8")
    )
    checks = {
        check["id"]: check
        for check in rerun["scopes"]["baseline"]["checks"]
    }
    summary = {
        "totals": rerun["totals"],
        "scope_status": rerun["scope_status"],
        "defect_count": rerun.get("defect_count"),
        "exit_code": rerun.get("exit_code"),
        "matches_published_totals": rerun["totals"] == published["totals"],
        "matches_published_scope_status": rerun["scope_status"]
        == published["scope_status"],
        "matches_published_defect_count": rerun.get("defect_count")
        == published.get("defect_count"),
        "baseline_BL03_actual": checks["BL-03"]["actual"],
        "baseline_BL04_actual": checks["BL-04"]["actual"],
        "baseline_BL07_actual": checks["BL-07"]["actual"],
        "baseline_BL08_actual": checks["BL-08"]["actual"],
        "baseline_BL09_actual": {
            key: checks["BL-09"]["actual"].get(key)
            for key in ("modes_compared", "mismatches")
        },
        "baseline_BL10_actual": {
            key: checks["BL-10"]["actual"].get(key)
            for key in ("a03_ok", "auto_results_a03", "auto_results_expected")
        },
        "rerun_file": str(rerun_path.relative_to(E)),
    }
    return summary, rerun


def _check_rate_doc_conflict() -> dict[str, Any]:
    """Record the A01 English rate-wording discrepancy as a documentation issue."""

    fit = acquisition.fit_clock(
        [
            (0.0, 30.0),
            (1000.0, 1030.1),
            (4000.0, 4030.4),
            (25000.0, 25032.5),
        ],
        t_device_unit="ms",
        t_session_unit="ms",
    )
    return {
        "severity": "low_documentation",
        "owner_to_fix": "A01",
        "a01_dictionary_file": "contracts/v1/OBJECT_DICTIONARY.md",
        "a01_dictionary_claim": "rate: Device seconds per session second",
        "a01_formula_source": "contracts/v1/INTERFACES.md §4.2 + smartmuscle/core/timing.py",
        "observed_rate": fit.rate,
        "observed_session_ms_for_1s_device_us": acquisition.map_time(
            fit, 1_000_000
        ),
        "first_divergence": (
            "A01 English dictionary wording implies the reciprocal direction; "
            "INTERFACES/core formula and A02 implementation use "
            "session_ms=origin_ms+(device_us-origin_us)*rate/1000. "
            "A00 uses the formula/implementation as precedence requires."
        ),
        "reproducibility": (
            "Run experiments/A00/batch3/integration_audit.py and read "
            "rate_doc_conflict; same result as A02 clock tests."
        ),
    }


def main() -> int:
    loso = _check_loso()
    three_sources = _check_three_sources()
    a03, boundary = _check_saved_predictions()
    a18_summary, a18_rerun = _check_a18()
    rate_conflict = _check_rate_doc_conflict()
    full_path = OUT_DIR / "a02_full_audit" / "full_audit.json"
    full = json.loads(full_path.read_text(encoding="utf-8"))
    full_summary = {
        "all_ok": full["all_ok"],
        "totals": full["totals"],
        "index_inventory": full["index_inventory"],
        "sessions_audited": full["sessions_audited"],
        "elapsed_s": full["elapsed_s"],
        "column_max_abs_diff": {
            name: {
                "n": stat["n"],
                "max_abs_diff": stat["max_abs_diff"],
                "n_over_tolerance": stat["n_over_tolerance"],
            }
            for name, stat in full["columns"].items()
        },
    }

    golden = json.loads(
        (
            E
            / "tests"
            / "fixtures"
            / "acceptance"
            / "expected"
            / "baseline_golden.v1.json"
        ).read_text(encoding="utf-8")
    )
    config_digests = {
        relative: hashlib.sha256((E / relative).read_bytes()).hexdigest()
        for relative in (
            "configs/A02/acquisition.json",
            "configs/A03/evaluation.json",
            "configs/A18/acceptance_rules.v1.json",
            "configs/runtime/bootstrap.json",
        )
    }

    bl03 = a18_summary["baseline_BL03_actual"]
    bl04 = a18_summary["baseline_BL04_actual"]
    cross_checks = {
        "Nref": a03["Nref"] == bl03["n_ref"] == 3173,
        "Npred": a03["Npred"] == bl03["n_pred"] == 3139,
        "double_boundary_tp": a03["double_boundary_tp"]
        == bl03["double_boundary_tp"]
        == 3106,
        "joint_tp": a03["joint_tp"] == bl03["joint_tp"] == 3052,
        "tail": bl03["tail"] == 33,
        "f1_double": math.isclose(
            a03["f1"]["double_boundary"],
            bl04["double_boundary"]["value"],
            rel_tol=0.0,
            abs_tol=1e-15,
        ),
        "f1_joint": math.isclose(
            a03["f1"]["joint_BP"],
            bl04["joint"]["value"],
            rel_tol=0.0,
            abs_tol=1e-15,
        ),
        "fold0": loso["loso"]["fold0_test_rows"]
        == a18_summary["baseline_BL07_actual"]["fold0_test_rows"]
        == [2, 22, 42, 62, 82],
        "loso_fold_count": loso["loso"]["fold_count"]
        == a18_summary["baseline_BL07_actual"]["fold_count"]
        == 20,
        "a03_ok": a03["ok"] is True,
        "contracts_plus_baseline": (
            a18_summary["totals"]["checks"] == 66
            and a18_summary["totals"]["pass"] == 22
            and a18_summary["totals"]["fail"] == 0
            and a18_summary["totals"]["blocked"] == 0
            and a18_summary["totals"]["not_run"] == 44
            and a18_summary["totals"]["not_applicable"] == 0
            and a18_summary["defect_count"] == 0
        ),
        "a18_rerun_matches_published": (
            a18_summary["matches_published_totals"]
            and a18_summary["matches_published_scope_status"]
            and a18_summary["matches_published_defect_count"]
        ),
    }
    checks = {
        "loso": loso["loso"]["ok"],
        "three_sources": three_sources["ok"],
        "saved_prediction_audit": (
            a03["ok"]
            and a03["checks_summary"]["total"] == 35
            and a03["checks_summary"]["passed"] == 35
            and a03["checks_summary"]["failed"] == 0
            and a03["retraining"]["performed"] is False
        ),
        "boundary_matcher_agreement": boundary["agreement"],
        "a02_full_audit": full["all_ok"] is True,
        "cross_checks": all(cross_checks.values()),
    }
    result = {
        "audit": "A00-B2-I1 batch-two integration",
        "versions": {
            "smartmuscle": getattr(smartmuscle, "__version__", None),
            "contract": getattr(smartmuscle, "__contract_version__", None),
            "a02": getattr(acquisition, "__version__", None),
            "a03_datasets": getattr(datasets, "__version__", None),
            "a03_evaluation": getattr(evaluation, "__version__", None),
            "a18": getattr(a18, "__version__", None),
        },
        "checks": checks,
        "all_ok": all(checks.values()),
        "loso": loso,
        "three_sources": three_sources,
        "a03_saved_prediction_audit": a03,
        "boundary_example": boundary,
        "a18_acceptance_rerun_summary": a18_summary,
        "cross_checks": cross_checks,
        "a02_full_audit_summary": full_summary,
        "fixed_input_hashes": golden["inputs"],
        "config_digests": config_digests,
        "rate_doc_conflict": rate_conflict,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
