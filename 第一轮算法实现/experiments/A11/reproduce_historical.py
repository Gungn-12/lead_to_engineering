"""Read-only A09-saved-prediction + raw IMU/FLEX single-turn reproduction.

Run from E:

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/reproduce_historical.py

This is an offline evaluation.  Plan boundaries are used only to construct the
question and score the answer; ``turn_candidates`` receives only the
repetition's [start_ms,end_ms) and raw signals.  No upstream file is modified.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.phase import MODULE_VERSION, turn_candidates  # noqa: E402

OUT = Path(__file__).resolve().parent
ROOT = E.parent
D = ROOT / "05_训练数据与评估/五动作成品数据与评估"
RAW = D / "右大臂五动作训练记录/五动作_时序与标签"
SOURCE = D / "右大臂五动作训练记录/五动作_分析结果/逐次动作指标.csv"
R = ROOT / "06_算法研究与复算"
ORIGINAL_PREDICTIONS = R / "自动分段逐次预测.csv"
TARGET = {
    "overall": (3106, 13.46),
    "non_curl": (2478, 7.38),
    "curl": (628, 37.42),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    started = time.perf_counter()
    reps = pd.read_csv(SOURCE)
    sessions = pd.read_csv(RAW / "sessions.csv")
    predictions = pd.read_csv(ORIGINAL_PREDICTIONS)
    split = predictions[predictions["detector"] == "三路加FLEX拆分"].copy()
    if len(split) != 3139 or int(split["boundary_ok"].sum()) != 3106:
        raise AssertionError("saved detector identities changed; refusing to relabel")

    rows: list[dict[str, object]] = []
    session_cache: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}
    for session in sessions.itertuples(index=False):
        subject, exercise = str(session.subject), str(session.exercise)
        sub = split[(split["subject"] == subject) & (split["exercise"] == exercise)]
        reference = reps[(reps["subject"] == subject) & (reps["exercise"] == exercise)]
        used: set[int] = set()
        for row in sub.to_dict("records"):
            error = (reference["start_ms"] - row["start"]).abs()
            if int((error <= 500).sum()) != 1:
                raise AssertionError("historical start match is not unique within 500 ms")
            index = int(error.idxmin())
            if index in used:
                raise AssertionError("historical start match reused a reference rep")
            used.add(index)
            ref = reference.loc[index]
            expected_boundary = abs(float(ref.pause_start_ms) - float(row["stop"])) <= 500.0
            if bool(row["boundary_ok"]) != bool(expected_boundary):
                raise AssertionError("saved boundary_ok disagrees with the supplied matching rule")
            if not bool(row["boundary_ok"]):
                continue
            key = (subject, exercise)
            if key not in session_cache:
                imu = pd.read_csv(RAW / session.imu_file).values[:, 1:].astype(np.float64)
                flex = pd.read_csv(RAW / session.flex_file).values[:, 1].astype(np.float64)
                session_cache[key] = (imu, flex)
            imu, flex = session_cache[key]
            a, b = int(row["start"]), int(row["stop"])
            # No plan boundary, eccentric reference, class label or file path is
            # passed into the predictor.  Only the activity interval and arrays.
            rep = {
                "id": f"{subject}-{exercise}-{a}",
                "session_id": f"{subject}-{exercise}",
                "set_id": f"{subject}-{exercise}",
                "source_ids": [f"{subject}-{exercise}-raw"],
                "start_ms": a,
                "end_ms": b,
            }
            candidates = turn_candidates(rep, {"imu": imu, "flex": flex})
            chosen = candidates.candidate("axis_plus_flex")
            if candidates.status != "available" or chosen is None or chosen.time_ms is None:
                raise AssertionError(
                    f"historical candidate unavailable for {subject}/{exercise} [{a},{b}): "
                    f"{candidates.status}/{candidates.reasons}"
                )
            pred_ms = float(chosen.time_ms)
            rows.append(
                {
                    "subject": subject,
                    "exercise": exercise,
                    "set": int(ref["set"]),
                    "rep": int(ref["rep"]),
                    "start_ms": a,
                    "end_ms": b,
                    "reference_ecc_start_ms": float(ref.ecc_start_ms),
                    "predicted_turn_ms": pred_ms,
                    "absolute_error_ms": abs(pred_ms - float(ref.ecc_start_ms)),
                }
            )

    frame = pd.DataFrame(rows)
    if len(frame) != 3106:
        raise AssertionError(f"expected 3,106 double-boundary matches, got {len(frame)}")
    frame.to_csv(OUT / "historical_single_turn_predictions.csv", index=False, encoding="utf-8")

    def summary(part: pd.DataFrame) -> dict[str, object]:
        return {
            "n": int(len(part)),
            "mae_ms": float(part["absolute_error_ms"].mean()),
            "median_ms": float(part["absolute_error_ms"].median()),
            "p95_ms": float(part["absolute_error_ms"].quantile(0.95)),
            "over_100ms": int((part["absolute_error_ms"] > 100.0).sum()),
        }

    curl = frame[frame["exercise"] == "curl"]
    non_curl = frame[frame["exercise"] != "curl"]
    overall = summary(frame)
    by_exercise = {
        str(exercise): summary(part)
        for exercise, part in sorted(frame.groupby("exercise"))
    }
    by_subject = {
        str(subject): summary(part)
        for subject, part in sorted(frame.groupby("subject"))
    }
    target_checks = {
        "overall_n": overall["n"] == TARGET["overall"][0],
        "non_curl_n": len(non_curl) == TARGET["non_curl"][0],
        "curl_n": len(curl) == TARGET["curl"][0],
        "overall_mae_rounded_2dp": round(overall["mae_ms"], 2) == TARGET["overall"][1],
        "non_curl_mae_rounded_2dp": round(summary(non_curl)["mae_ms"], 2) == TARGET["non_curl"][1],
        "curl_mae_rounded_2dp": round(summary(curl)["mae_ms"], 2) == TARGET["curl"][1],
    }
    metrics = {
        "schema_version": "a11.historical_single_turn.v1",
        "module_version": MODULE_VERSION,
        "evidence_level": "saved_prediction_selection_plus_raw_waveform_offline_recomputation",
        "is_online_causal": False,
        "is_independent_measurement": False,
        "is_four_stage_validation": False,
        "command": "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A11/reproduce_historical.py",
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "runtime_seconds": None,
        "source": {
            "reference_metrics_csv": str(SOURCE.relative_to(ROOT)),
            "reference_metrics_sha256": _sha256(SOURCE),
            "sessions_csv": str((RAW / "sessions.csv").relative_to(ROOT)),
            "sessions_sha256": _sha256(RAW / "sessions.csv"),
            "saved_auto_predictions_csv": str(ORIGINAL_PREDICTIONS.relative_to(ROOT)),
            "saved_auto_predictions_sha256": _sha256(ORIGINAL_PREDICTIONS),
            "saved_split_rows": int(len(split)),
            "saved_split_boundary_ok": int(split["boundary_ok"].sum()),
            "raw_imu_files": 100,
            "raw_flex_files": 100,
        },
        "matching": {
            "detector": "三路加FLEX拆分",
            "method": (
                "nearest planned start within 500 ms per session, unique and unused; "
                "saved boundary_ok asserted from |planned pause_start - predicted stop| <= 500 ms"
            ),
            "reference_boundary_for_score": "逐次动作指标.csv:pause_start_ms minus ecc_start_ms is not used; "
            "only ecc_start_ms is the reference turn time",
            "n_double_boundary_matches": 3106,
        },
        "formula": {
            "strategy": "historical",
            "selected_candidate": "axis_plus_flex",
            "t": "arange(ceil(a/10),ceil(b/10))*10",
            "phase": "(t-a)/(b-a), candidate phase in [0.2,0.8] inclusive",
            "axis": "mean(gyro,0.1<=phase<0.3)-mean(gyro,0.7<=phase<0.9)",
            "smooth": "convolve(x,ones(7)/7,'same') on full grid; abs after smoothing projection",
            "cost": "norm(abs(smooth(projected))[candidate]) + 1 - norm(smooth(FLEX_interp)[candidate])",
            "argmin_tie": "first",
        },
        "targets_from_taskbook": {
            "overall": {"n": 3106, "mae_ms": 13.46},
            "non_curl": {"n": 2478, "mae_ms": 7.38},
            "curl": {"n": 628, "mae_ms": 37.42},
        },
        "actual": {
            "overall": overall,
            "non_curl": summary(non_curl),
            "curl": summary(curl),
            "by_exercise": by_exercise,
            "by_subject": by_subject,
        },
        "target_checks": target_checks,
        "prediction_csv": "experiments/A11/historical_single_turn_predictions.csv",
        "prediction_csv_sha256": _sha256(OUT / "historical_single_turn_predictions.csv"),
        "four_stage_validation": {
            "status": "not_run",
            "reason": (
                "the supplied historical dataset has plan start/turn/pause boundaries, but no "
                "independent top-hold enter/leave or next-onset four-stage reference labels"
            ),
            "historical_single_turn_mae_is_not_a_four_stage_metric": True,
        },
    }
    metrics["runtime_seconds"] = round(time.perf_counter() - started, 3)
    metrics["status"] = "pass" if all(target_checks.values()) else "fail"
    (OUT / "historical_single_turn_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        "status={status} overall={on} n={n}, mae={overall:.6f} ms; "
        "non_curl={nc:.6f} ms (n={nn}); curl={c:.6f} ms (n={cn})".format(
            status=metrics["status"],
            on=overall["n"],
            n=overall["n"],
            overall=overall["mae_ms"],
            nc=summary(non_curl)["mae_ms"],
            nn=len(non_curl),
            c=summary(curl)["mae_ms"],
            cn=len(curl),
        )
    )
    return 0 if metrics["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
