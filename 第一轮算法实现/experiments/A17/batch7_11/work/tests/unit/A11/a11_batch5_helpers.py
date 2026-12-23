"""Read-only bridges to the real A13/A09/A10 batch-5 outputs for A11 tests."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
from typing import Any

import numpy as np

from smartmuscle.repetitions import RepetitionLedger
from smartmuscle.vision import extract_trajectory, visual_candidates

E = Path(__file__).resolve().parents[3]


def _load_a13_helpers():
    path = E / "tests/unit/A13/a13_helpers.py"
    spec = importlib.util.spec_from_file_location("a11_b5_a13_helpers", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("A13 helper fixture is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HELPERS = _load_a13_helpers()


def a13_curl(
    amplitudes: list[tuple[float, float]] | None = None,
    *,
    occluded_cycles: tuple[int, ...] = (),
    **frame_kwargs: Any,
) -> tuple[list[dict[str, Any]], Any, Any]:
    frames = HELPERS.curl_series(
        amplitudes or [(45.0, 165.0)],
        occluded_cycles=occluded_cycles,
        **frame_kwargs,
    )
    trajectory = extract_trajectory(frames, "side", "right")
    found = visual_candidates(trajectory)
    return frames, trajectory, found


def a09_visual_event(found: Any, *, set_id: str = "a11-b5", session_id: str = "sess-a13-synth"):
    ledger = RepetitionLedger(session_id=session_id, set_id=set_id)
    result = ledger.ingest_visual_candidates(list(found.candidates), list(found.evidence))
    if not result.events:
        raise AssertionError(f"real A13 output produced no A09 event: {found.status}/{found.reason}")
    return ledger, result, result.events[0]


def a09_main_event(
    *,
    set_id: str = "a11-b5-main",
    session_id: str = "sess-a13-synth",
    start_ms: float = 0.0,
    end_ms: float = 1200.0,
):
    main = {
        "id": "a11-b5-main-candidate",
        "side": "right",
        "kind": "activity",
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
        "event_time_ms": float(start_ms),
        "available_at_ms": float(end_ms),
        "source_path": "arm-ring",
        "source_device_id": "arm-ring",
        "source_ids": ["arm-ring"],
        "score": 1.0,
    }
    ledger = RepetitionLedger(session_id=session_id, set_id=set_id)
    result = ledger.ingest_candidates(main=[main])
    return ledger, result, result.events[0]


def zero_axis_signals(end_ms: int = 1200) -> dict[str, Any]:
    t_count = end_ms // 10
    imu = np.zeros((t_count, 9), dtype=float)
    flex = np.linspace(50.0, 100.0, end_ms // 20 + 1)
    return {"imu": imu, "flex": flex}


def fallback_signals(end_ms: int = 1200) -> dict[str, Any]:
    """A tiny independent IMU direction signal for no-vision/occluded fallback."""

    t = np.arange(0, end_ms, 10)
    gyro = np.zeros((len(t), 3), dtype=float)
    gyro[:, 0] = np.where(t < end_ms / 2, 1.0, -0.3)
    imu = np.column_stack([np.zeros((len(t), 3)), gyro])
    ft = np.arange(0, end_ms + 20, 20)
    flex = np.interp(ft, [0, end_ms / 2, end_ms * 0.8, end_ms], [50.0, 100.0, 75.0, 60.0])
    return {"imu": imu, "flex": flex}


def actual_a10_curl_output() -> dict[str, Any]:
    path = E / "experiments/A10/batch5/deployment_backup_loso_predictions.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["predicted_class"] == "curl":
                return {
                    "predicted_class": row["predicted_class"],
                    "confidence": float(row["confidence"]),
                    "subject": row["subject"],
                    "row_id": row["row_id"],
                    "saved_start_ms": float(row["start_ms"]),
                    "saved_end_ms": float(row["end_ms"]),
                    "source": str(path.relative_to(E)),
                    "evidence_level": "saved_A10_B5_LOSO_prediction_not_independent_measurement",
                }
    raise AssertionError("A10-B5 saved predictions contain no curl row")


def actual_a10_noncurl_payload() -> dict[str, Any]:
    path = E / "experiments/A10/batch5/minimal_example_output.json"
    payload = json.loads(path.read_text(encoding="utf-8"))["a11_payload"]
    if payload["predicted_class"] == "curl":
        raise AssertionError("A10-B5 minimal example unexpectedly predicts curl")
    return payload
