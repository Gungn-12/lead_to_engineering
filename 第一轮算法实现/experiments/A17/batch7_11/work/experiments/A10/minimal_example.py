#!/usr/bin/env python3
# ruff: noqa: E402  # local scripts insert E on sys.path before importing the package
"""A10 minimal fixed-input example for the A11 predicted-class interface.

This uses one real saved rep and the full-fit BP research candidate.  It is an
interface demonstration only (the full-fit model saw this training rep); it is
NOT a valid generalization/independent performance measurement.  For observed
performance see the leave-one-subject-out evidence in historical_auto_metrics.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/minimal_example.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from smartmuscle.classification import (
    CLASSES,
    extract_features,
    classify_for_a11,
    load_classifier_model,
)

RAW = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估" / "右大臂五动作训练记录" / "五动作_时序与标签"
CARD = ROOT / "models" / "A10" / "auto_segment" / "1.0.0" / "full" / "BP" / "card.json"
OUTPUT = ROOT / "experiments" / "A10" / "minimal_example_output.json"
REP = {"start_ms": 35000.0, "end_ms": 37444.0}
AVAILABILITY = {"imu_available": True, "mag_valid": True, "emg_available": False, "flex_available": False}


def main() -> dict:
    sessions = pd.read_csv(RAW / "sessions.csv")
    session = sessions[(sessions["subject"] == "SIM01") & (sessions["exercise"] == "curl")].iloc[0]
    imu_path = RAW / session.imu_file
    imu = pd.read_csv(imu_path).values[:, 1:]
    model = load_classifier_model(CARD)
    models = {"BP": model}
    payload = classify_for_a11(REP, {"imu": imu}, AVAILABILITY, models)
    expected = {
        "predicted_class": "curl",
        "status": "available",
        "path": "imu9_bp",
        "feature_version": "1.0.0+imu-bp",
    }
    for key, value in expected.items():
        assert payload[key] == value, (key, payload)
    assert payload["class_order"] == list(CLASSES)
    assert payload["conflict"] is False and payload["conflict_flags"] == []

    feature_vector = extract_features(REP, {"imu": imu}, "BP")
    assert len(feature_vector.values) == 43
    assert feature_vector.names == model.spec.names

    # Reserved path: no IMU, no future whole-session model/provider -> explicit unavailable.
    emg = pd.read_csv(RAW / session.emg_file).values[:, 1]
    flex = pd.read_csv(RAW / session.flex_file).values[:, 1]
    reserved = classify_for_a11(
        REP,
        {"emg": emg, "flex": flex},
        {"imu_available": False, "mag_valid": False, "flex_calibrated": True, "emg_artifact": False},
        models,
    )
    assert reserved["predicted_class"] is None and reserved["status"] == "unavailable"
    assert reserved["reason"] == "deployment_backup_model_unavailable"

    output = {
        "schema_version": "a10.minimal_example_output.v1",
        "module_version": "A10-B4-R1",
        "evidence_level": "interface_demo_in_sample_full_fit_not_performance_evidence",
        "warning": (
            "The full-fit BP candidate was trained on all 20 subjects including this rep. "
            "This output demonstrates the A11 payload only; use LOSO metrics for evaluation. "
            "No deployment EMG+FLEX backup is available in batch 4."
        ),
        "input": {
            "rep": REP,
            "availability": AVAILABILITY,
            "model_card": str(CARD.relative_to(ROOT)),
            "imu_source": str(imu_path.relative_to(ROOT.parent)),
            "imu_source_sha256": hashlib.sha256(imu_path.read_bytes()).hexdigest(),
            "imu_shape": list(imu.shape),
            "feature_profile": "BP",
            "feature_dimension": len(feature_vector.values),
        },
        "expected": expected,
        "a11_payload": payload,
        "reserved_no_imu_path": reserved,
        "assertions_passed": True,
    }
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("reserved_no_imu:", json.dumps(reserved, ensure_ascii=False))
    print("wrote", OUTPUT.relative_to(ROOT))
    return output


if __name__ == "__main__":
    main()
