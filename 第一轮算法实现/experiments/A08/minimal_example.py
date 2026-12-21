#!/usr/bin/env python3
"""A08 最小输入输出例（从 E 可执行，使用已交付的因果部署模型 + 合成固定输入）。

输出写到 experiments/A08/minimal_example_output.json；不是性能结论，仅证明
公开入口的参数/返回形状、warmup、概率一致性和候选输出。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.detection import (
    CAUSAL_STREAMING, MODE_COMPONENTS, MODEL_VERSION, PERIOD_MS, SAMPLES_PER_BIN,
    DetectorState, build_base_features, feature_version, load_detector_model,
    predict_offline, push_samples,
)

OUT = ROOT / "experiments" / "A08" / "minimal_example_output.json"


def _chunk(k: int, emg, imu, flex, session_id: str):
    chans = {}
    for ch in MODE_COMPONENTS["emg_imu_flex"]:
        n = int(SAMPLES_PER_BIN[ch]); per = float(PERIOD_MS[ch])
        if ch == "emg":
            v = emg[k * n:(k + 1) * n]
        elif ch == "imu":
            v = imu[k * n:(k + 1) * n]
        else:
            v = flex[k * n:(k + 1) * n]
        chans[ch] = {
            "t_ms": k * 100.0 + np.arange(n, dtype=np.float64) * per,
            "values": v,
            "coverage_right_ms": (k + 1) * 100.0,
            "available_at_ms": (k + 1) * 100.0,
            "sample_index_start": k * n,
            "continuity_id": "c1", "grid_known": False,
        }
    return {"session_id": session_id, "message_id": f"minimal-bin-{k}",
            "arrival_ms": (k + 1) * 100.0, "channels": chans}


def main() -> int:
    n = 55  # 50 warmup bins + 5 prediction bins
    rng = np.random.default_rng(20261220)
    emg = rng.normal(60.0, 10.0, n * 50)
    imu = rng.normal(0.0, 1.0, (n * 10, 9))
    flex = rng.normal(1000.0, 20.0, n * 5)
    base, rest = build_base_features(emg, imu, flex, n_bins=n)
    model = load_detector_model(
        ROOT / "models" / "A08" / CAUSAL_STREAMING / "1.0.0" / "deployment_full" / "emg_imu_flex"
    )
    streams = {"emg": emg, "imu": imu, "flex": flex, "session_id": "sess-minimal"}
    pred = predict_offline(streams, model)
    state = DetectorState(model=model, session_id="sess-minimal", warmup_bins=50)
    boxes = []
    candidates = []
    for k in range(n):
        o = push_samples(_chunk(k, emg, imu, flex, "sess-minimal"), state)
        boxes.extend(b.to_dict() for b in o.boxes)
        candidates.extend(c.to_dict() for c in o.candidates)
    fl = state.flush()
    candidates.extend(c.to_dict() for c in fl.candidates)
    prob = np.array([np.nan if b["probability"] is None else b["probability"] for b in boxes])
    same = bool(np.array_equal(np.isnan(prob), np.isnan(pred.probabilities)) and
                np.allclose(prob[~np.isnan(prob)], pred.probabilities[~np.isnan(prob)],
                            rtol=0, atol=0))
    out = {
        "example": "A08 minimal causal streaming + predict_offline (synthetic fixed input)",
        "module_version": "A08-B3-R1",
        "model_id": model.model_id,
        "model_version": MODEL_VERSION,
        "profile": CAUSAL_STREAMING,
        "mode": model.mode,
        "feature_version": feature_version(CAUSAL_STREAMING),
        "input": {"n_bins": n, "bin_ms": 100.0, "samples_per_bin": dict(SAMPLES_PER_BIN),
                  "rng_seed": 20261220},
        "rest_reference": rest.to_dict(),
        "base_feature_shapes": {k: list(v.shape) for k, v in base.items()},
        "output": {
            "n_boxes": len(boxes),
            "box_index_range": [boxes[0]["box_index"], boxes[-1]["box_index"]],
            "warmup_box_count": sum(1 for b in boxes if b["status"] == "warmup"),
            "first_probability_box": next(b["box_index"] for b in boxes if b["probability"] is not None),
            "probability_bins": int(np.sum(~np.isnan(prob))),
            "state_vs_offline_probabilities_exactly_equal": same,
            "offline_n_candidates": len(pred.candidates),
            "stream_n_candidates": len(candidates),
            "stream_candidates": candidates,
            "flush": {"complete": fl.complete, "coverage_complete": fl.coverage_complete},
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "model_id": out["model_id"], "n_boxes": len(boxes),
        "first_probability_box": out["output"]["first_probability_box"],
        "state_vs_offline_probabilities_exactly_equal": same,
        "stream_n_candidates": len(candidates), "output": str(OUT.relative_to(ROOT)),
    }, ensure_ascii=False, indent=2))
    assert same and len(boxes) == n and out["output"]["warmup_box_count"] == 50
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
