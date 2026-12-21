"""Batch-5 replay of the unchanged historical single-turn baseline.

Loads the immutable batch-4 replay script as code, redirects its output directory
to batch5/, and records an exact comparison with the batch-4 evidence.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent
E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.phase import MODULE_VERSION  # noqa: E402


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    script = E / "experiments/A11/reproduce_historical.py"
    spec = importlib.util.spec_from_file_location("a11_batch4_historical_replay", script)
    if spec is None or spec.loader is None:
        raise RuntimeError("batch-4 replay script missing")
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    replay.OUT = OUT
    rc = int(replay.main())
    if rc != 0:
        return rc

    current_path = OUT / "historical_single_turn_metrics.json"
    current = json.loads(current_path.read_text(encoding="utf-8"))
    previous_path = E / "experiments/A11/historical_single_turn_metrics.json"
    previous = json.loads(previous_path.read_text(encoding="utf-8"))
    predictions_path = OUT / "historical_single_turn_predictions.csv"
    previous_predictions = E / "experiments/A11/historical_single_turn_predictions.csv"
    same_actual = current["actual"] == previous["actual"]
    same_predictions = _sha256(predictions_path) == _sha256(previous_predictions)

    current.update(
        {
            "schema_version": "a11.batch5.historical_single_turn.v1",
            "batch": 5,
            "module_version": MODULE_VERSION,
            "command": (
                "PYTHONDONTWRITEBYTECODE=1 python3 -B "
                "experiments/A11/batch5/reproduce_historical_b5.py"
            ),
            "prediction_csv": "experiments/A11/batch5/historical_single_turn_predictions.csv",
            "prediction_csv_sha256": _sha256(predictions_path),
            "upstream_versions": {
                "A09": "A09-B5-R1",
                "A10": "A10-B5-R1",
                "A13": "A13-B5-R1",
            },
            "comparison_to_batch4": {
                "batch4_metrics": "experiments/A11/historical_single_turn_metrics.json",
                "batch4_metrics_sha256": _sha256(previous_path),
                "batch4_module_version": previous["module_version"],
                "same_actual_metrics": same_actual,
                "same_prediction_csv_sha256": same_predictions,
                "batch4_prediction_csv_sha256": _sha256(previous_predictions),
                "batch5_prediction_csv_sha256": _sha256(predictions_path),
            },
            "non_curl_historical_regression": {
                "status": "pass" if same_actual and same_predictions else "fail",
                "n": current["actual"]["non_curl"]["n"],
                "mae_ms": current["actual"]["non_curl"]["mae_ms"],
                "same_as_batch4": same_actual and same_predictions,
                "note": "unchanged historical formula; batch-5 evidence is a new snapshot",
            },
            "status": "pass"
            if current.get("status") == "pass" and same_actual and same_predictions
            else "fail",
        }
    )
    current_path.write_text(
        json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"batch5 historical status={current['status']} same_actual={same_actual} "
        f"same_predictions={same_predictions} non_curl_n={current['actual']['non_curl']['n']} "
        f"non_curl_mae={current['actual']['non_curl']['mae_ms']:.9f}"
    )
    return 0 if current["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
