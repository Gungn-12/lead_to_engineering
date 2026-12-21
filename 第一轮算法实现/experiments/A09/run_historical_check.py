"""Read-only historical baseline check: 3079 -> 3139, double-boundary TP 3106.

Run from E:

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/run_historical_check.py

Reads the saved prediction detail CSV under the read-only materials root and
writes only ``experiments/A09/historical_split_check.json``.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.repetitions.historical import (  # noqa: E402
    HISTORICAL_EVENT_DETAIL,
    HISTORICAL_SPLIT_CSV,
    check_expected,
    read_event_detail,
    replay_historical_split,
)

OUT = Path(__file__).resolve().parent / "historical_split_check.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    detail = E.parent / HISTORICAL_EVENT_DETAIL
    split_csv = E.parent / HISTORICAL_SPLIT_CSV
    if not detail.exists():
        payload = {
            "status": "not_run",
            "reason": "missing_saved_prediction_detail",
            "path": str(detail),
        }
        OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("not_run: missing", detail)
        return 2
    rows = read_event_detail(detail)
    result = replay_historical_split(rows)
    result["status"] = "pass" if check_expected(result) else "fail"
    result["evidence_level"] = "saved_prediction_replay_no_retraining"
    result["source_csv"] = HISTORICAL_EVENT_DETAIL
    result["source_csv_sha256"] = _sha256(detail)
    if split_csv.exists():
        result["comparison_csv"] = HISTORICAL_SPLIT_CSV
        result["comparison_csv_sha256"] = _sha256(split_csv)
    result["command"] = "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/run_historical_check.py"
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(
        "status={status} before_n_pred={b} after_n_pred={a} after_double_boundary_tp={g} "
        "after_f1={f:.6f} after_double_f1={d:.6f}".format(
            status=result["status"],
            b=result["before"]["n_pred"],
            a=result["after"]["n_pred"],
            g=result["after"]["double_boundary_tp"],
            f=result["after"]["start_f1"],
            d=result["after"]["double_boundary_f1"],
        )
    )
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
