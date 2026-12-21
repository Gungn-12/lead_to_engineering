"""A03 命令行：从 E 直接执行，不重训、不联网、只读输入。

示例::

    cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
    PYTHONDONTWRITEBYTECODE=1 python3 -B -m evaluation audit-saved \\
        --out-dir experiments/A03/batch2

退出码 0 = 所有核对通过；2 = 有用例不通过（细节见 JSON/checks）。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from .historical import (
    DEFAULT_DATA_ROOT,
    DEFAULT_RESEARCH_ROOT,
    run_saved_prediction_audit,
    write_bootstrap_history_ci,
    write_details_csv,
)

AUTO_METRIC_COLUMNS = (
    "detector",
    "code",
    "n_ref",
    "n_pred",
    "start_matched",
    "start_f1",
    "double_boundary_tp",
    "double_boundary_f1",
    "tail",
    "joint_tp",
    "joint_f1",
    "joint_precision",
    "joint_recall",
    "count_mae_per_session",
)


def _write_auto_metrics(report: dict[str, Any], path: Path) -> None:
    rows = []
    for r in report["auto_segment"]["results"]:
        rows.append({k: r.get(k) for k in AUTO_METRIC_COLUMNS})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(AUTO_METRIC_COLUMNS))
        w.writeheader()
        w.writerows(rows)


def _write_given_metrics(report: dict[str, Any], path: Path) -> None:
    cols = ["mode", "n", "accuracy", "macro_f1", "coverage", "ap_macro", "ap_macro_reason"]
    rows = []
    for r in report["given_segment"]["results"]:
        cov = r.get("coverage", {})
        rows.append(
            {
                "mode": r["mode"],
                "n": r["n"],
                "accuracy": r["accuracy"],
                "macro_f1": r["macro_f1"],
                "coverage": cov.get("value") if isinstance(cov, dict) else cov,
                "ap_macro": r["ap_macro"],
                "ap_macro_reason": r["ap_macro_reason"],
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _write_checks(report: dict[str, Any], path: Path) -> None:
    rows = []
    for c in report["checks"]:
        rows.append({"check": c["check"], "pass": c["pass"], "detail": json.dumps(c.get("detail"), ensure_ascii=False)})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["check", "pass", "detail"])
        w.writeheader()
        w.writerows(rows)


def cmd_audit_saved(args: argparse.Namespace) -> int:
    report = run_saved_prediction_audit(
        args.data_root,
        research_root=args.research_root,
        bootstrap_seed=args.bootstrap_seed,
        bootstrap_draws=args.bootstrap_draws,
        collect_details=not args.no_details,
    )
    details = report.pop("details", None)
    if args.out_dir is not None:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "saved_prediction_audit.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if details is not None:
            write_details_csv(details, out / "historical_match_details.csv")
        _write_auto_metrics(report, out / "historical_auto_segment_metrics.csv")
        _write_given_metrics(report, out / "historical_given_segment_metrics.csv")
        write_bootstrap_history_ci(report, out / "historical_bootstrap_ci.csv")
        _write_checks(report, out / "historical_checks.csv")
    summary = {
        "ok": report["ok"],
        "evidence_level": report["evidence_level"],
        "retraining_performed": report["retraining"]["performed"],
        "checks_summary": report["checks_summary"],
        "required_numbers": report.get("required_numbers", {}).get("numbers", {}),
        "f1": report.get("required_numbers", {}).get("f1", {}),
        "out_dir": str(args.out_dir) if args.out_dir else None,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["ok"] else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python3 -m evaluation", description="A03 evaluation (offline, no retraining)")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("audit-saved", help="recompute historical saved-prediction results independently")
    a.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT))
    a.add_argument("--research-root", default=str(DEFAULT_RESEARCH_ROOT))
    a.add_argument("--out-dir", default=None)
    a.add_argument("--bootstrap-seed", type=int, default=20261219)
    a.add_argument("--bootstrap-draws", type=int, default=10000)
    a.add_argument("--no-details", action="store_true", help="skip the ~29k-row CSV detail list")
    a.set_defaults(func=cmd_audit_saved)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
