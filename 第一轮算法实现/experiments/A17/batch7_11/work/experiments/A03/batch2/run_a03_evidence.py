#!/usr/bin/env python3
"""A03 第二批证据生成（可重复；只写 experiments/A03/batch2）。

从 E 运行::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A03/batch2/run_a03_evidence.py

它生成 manifest / LOSO / 去标签 inference manifest / 标签摘要，以及
“已有逐次保存预测离线复核” 报告与配对明细。**不重训**、不联网、不改数据。
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from datasets import (  # noqa: E402
    assert_variants_share_fold,
    build_inference_manifest,
    build_manifest,
    label_summary,
    loso_splits,
    write_manifest,
    write_splits,
)
from evaluation import run_saved_prediction_audit, write_bootstrap_history_ci, write_details_csv  # noqa: E402
from evaluation.cli import _write_auto_metrics, _write_checks, _write_given_metrics  # noqa: E402

DEFAULT_DATA_ROOT = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"
DEFAULT_RESEARCH_ROOT = E.parent / "06_算法研究与复算"


def main() -> int:
    out = HERE
    out.mkdir(parents=True, exist_ok=True)
    d = DEFAULT_DATA_ROOT
    r = DEFAULT_RESEARCH_ROOT

    manifest = build_manifest(d)
    write_manifest(manifest, out / "manifest_v1.json")
    splits = loso_splits(manifest)
    write_splits(splits, out / "loso_splits_v1.json")
    im = build_inference_manifest(manifest)
    (out / "inference_manifest_v1.json").write_text(
        json.dumps(im, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    ls = label_summary(manifest)
    (out / "label_summary_v1.json").write_text(
        json.dumps(ls, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 同一场的各 detector/分类 code 变体必须在同一折（用已保存 auto 预测的键验证）。
    sid_by_key = {(e.subject, e.exercise): e.session_id for e in manifest.sessions}
    with open(r / "自动分段逐次预测.csv", "r", encoding="utf-8-sig", newline="") as fh:
        variant_rows = [
            {
                "session_id": sid_by_key[(row["subject"], row["exercise"])],
                "detector": row["detector"],
            }
            for row in csv.DictReader(fh)
        ]
    variant_check = assert_variants_share_fold(splits, variant_rows)
    if not variant_check["ok"]:
        raise SystemExit(f"variant fold check failed: {variant_check['violations'][:5]}")

    report = run_saved_prediction_audit(d, research_root=r, collect_details=True)
    details = report.pop("details")
    write_details_csv(details, out / "historical_match_details.csv")
    (out / "saved_prediction_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    _write_auto_metrics(report, out / "historical_auto_segment_metrics.csv")
    _write_given_metrics(report, out / "historical_given_segment_metrics.csv")
    write_bootstrap_history_ci(report, out / "historical_bootstrap_ci.csv")
    _write_checks(report, out / "historical_checks.csv")

    summary = {
        "ok": report["ok"],
        "checks_summary": report["checks_summary"],
        "evidence_level": report["evidence_level"],
        "retraining_performed": report["retraining"]["performed"],
        "bootstrap_scope": report["bootstrap_scope"],
        "manifest_digest": manifest.manifest_digest,
        "fold_count": splits.fold_count,
        "session_count": splits.session_count,
        "detail_rows": len(details),
        "variant_fold_check": {
            "ok": variant_check["ok"],
            "variant_rows_checked": len(variant_rows),
            "sessions": len(variant_check["fold_by_session"]),
            "violations": len(variant_check["violations"]),
        },
        "required_f1": report["required_numbers"]["f1"],
        "files": sorted(p.name for p in out.iterdir() if p.is_file()),
    }
    (out / "evidence_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
