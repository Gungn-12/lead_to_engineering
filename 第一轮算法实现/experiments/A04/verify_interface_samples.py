#!/usr/bin/env python3
"""从 E 重新执行 A04 接口样例并逐字段对拍（写入时由真实实现生成的 expected）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_interface_samples import _compact_snapshot, _compact_update  # noqa: E402
from smartmuscle.calibration import (  # noqa: E402
    Calibration,
    CalibrationState,
    analyze_flex,
    calibrate,
    summarize_rest,
    update_calibration,
)

SAMPLES = HERE / "samples"
REQUIRED = (
    "01_rest_reference.json",
    "02_three_trials.json",
    "03_flex_polarity_positive.json",
    "04_flex_polarity_negative.json",
    "05_flex_uncalibrated.json",
    "06_reposition_reset.json",
    "07_flex_bottom_release.json",
    "08_flex_top_hold.json",
    "09_flex_pending_release.json",
    "10_flex_low_snr.json",
)


def load(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def verify() -> dict[str, str]:
    results: dict[str, str] = {}
    for name in REQUIRED:
        assert (SAMPLES / name).is_file(), name

    s01 = load(REQUIRED[0])
    rr = summarize_rest(s01["input"]["rest"])
    assert rr.to_dict() == s01["expected"]
    assert rr.usable and rr.status == "valid"
    results[REQUIRED[0]] = f"RestReference matches; duration={rr.duration_ms}ms; status={rr.status}"

    s02 = load(REQUIRED[1])
    inp = s02["input"]
    opts = inp.get("call_options", {})
    cal = calibrate(inp["rest"], inp["trials"], inp["binding"], **opts)
    assert cal.to_record() == s02["expected"]["record"]
    assert cal.validate().valid
    assert cal.status == "valid" and cal.flex_valid and cal.flex_polarity == 1
    assert len(cal.trials) == 3
    assert all(t["polarity"] == 1 for t in cal.trials)
    assert all(abs(t["amplitude_adc"] - 40.0) < 1e-9 for t in cal.trials)
    results[REQUIRED[1]] = "Calibration matches record; 3 trials, polarity=+1, amplitude=40 ADC, valid"

    for name, pol in ((REQUIRED[2], 1), (REQUIRED[3], -1)):
        s = load(name)
        ev = analyze_flex(s["input"]["samples"], s["input"]["calibration"], s["input"]["interval"])
        assert ev.to_dict() == s["expected"], name
        assert ev.features["delta_peak_adc"] == 40.0
        assert abs(ev.features["relative_drop"] - 0.8) < 1e-9
        cc = Calibration.from_record(s["input"]["calibration"])
        assert cc.flex_polarity == pol
        results[name] = f"analysis matches; flex_polarity={pol:+d}; delta_peak=40 ADC; relative_drop=0.8"

    s05 = load(REQUIRED[4])
    i5 = s05["input"]
    cc = calibrate(i5["rest"], i5["trials"], i5["binding"], **i5.get("call_options", {}))
    assert cc.flex_valid is False and cc.flex_polarity is None
    assert cc.channels["flex"]["reason"] == "flex_polarity_conflict"
    assert cc.flex_gate() == {"use_flex": False, "reason": "flex_polarity_conflict"}
    ev = analyze_flex(i5["samples"], cc, i5["interval"])
    assert ev.to_dict() == s05["expected"]["evidence"]
    assert ev.decision == "unavailable" and ev.directional_features_available is False
    assert all(v is None for v in ev.features.values())
    results[REQUIRED[4]] = "uncalibrated gate matches; use_flex=false; evidence unavailable flex_polarity_conflict"

    s06 = load(REQUIRED[5])
    st = CalibrationState.from_calibration(Calibration.from_record(s06["input"]["calibration"]))
    attach_at = int(s06["input"]["attach_before_chunk_index"])
    for i, (chunk, expected_step) in enumerate(
        zip(s06["input"]["chunks"], s06["expected"]["steps"])
    ):
        if i == attach_at:
            assert st.calibration is None  # after the binding change, no old calibration
            st.attach_calibration(Calibration.from_record(s06["input"]["new_calibration"]))
        u = update_calibration(st, chunk)
        assert _compact_update(u) == expected_step, chunk["message_id"]
    assert st.calibration is not None
    assert st.calibration.calibration_id == "cal-a04-sample-after-move"
    assert st.binding_segment_id == "bind-a04-sample-after-move"
    assert st.snapshot()["features"]["delta_peak_adc"] == 10.0
    assert st.snapshot()["features"]["delta_valley_adc"] == 5.0
    assert st.frozen_calibration_ids == ["cal-a04-sample-three-trials"]
    assert s06["expected"]["final_state"]["flex_snapshot"] == _compact_snapshot(st.snapshot())
    results[REQUIRED[5]] = "reposition replay matches; old calibration frozen; new peak/valley 10/5 (old 100/20 not reused)"

    for name, decision, split, handoff in (
        (REQUIRED[6], "bottom_release", True, "A09"),
        (REQUIRED[7], "top_hold", False, "A11"),
        (REQUIRED[8], "pending_release", False, None),
    ):
        s = load(name)
        ev = analyze_flex(s["input"]["samples"], s["input"]["calibration"], s["input"]["interval"])
        assert ev.to_dict() == s["expected"], name
        assert ev.decision == decision and ev.split_allowed is split and ev.handoff == handoff
        results[name] = f"decision={decision}; split_allowed={split}; handoff={handoff}"

    s10 = load(REQUIRED[9])
    ev = analyze_flex(s10["input"]["samples"], s10["input"]["calibration"], s10["input"]["interval"])
    assert ev.to_dict() == s10["expected"]
    assert ev.decision == "unavailable" and ev.reason == "flex_low_snr"
    assert ev.features["relative_drop"] is None
    results[REQUIRED[9]] = "flex_low_snr; relative_drop=null; no division by zero"

    return results


def main() -> int:
    results = verify()
    print(json.dumps({"samples_verified": len(results), "all_ok": True, "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
