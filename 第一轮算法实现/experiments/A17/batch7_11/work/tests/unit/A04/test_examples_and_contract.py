"""A04 · 接口样例对拍 + 阈值来自配置（不是硬编码）+ 下游路由约束。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from builders import bottom_cycle_deltas, make_calibration, make_flex_samples
from smartmuscle.calibration import (
    Calibration,
    analyze_flex,
    calibrate,
    default_config,
    summarize_rest,
)

E = Path(__file__).resolve().parents[3]
SAMPLES = E / "experiments" / "A04" / "samples"
if str(SAMPLES.parent) not in sys.path:
    sys.path.insert(0, str(SAMPLES.parent))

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


def _load(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def test_all_interface_samples_exist_and_are_json():
    for name in REQUIRED:
        p = SAMPLES / name
        assert p.is_file(), name
        doc = json.loads(p.read_text(encoding="utf-8"))
        assert doc["contract_version"] == "1.0.0"
        assert "input" in doc and "expected" in doc
    assert len(list(SAMPLES.glob("*.json"))) == len(REQUIRED)


def test_verifier_replays_all_samples_and_matches_expected():
    import verify_interface_samples as V

    results = V.verify()
    assert len(results) == 10
    assert all(isinstance(v, str) and v for v in results.values())


def test_rest_reference_sample_matches_implementation():
    s = _load("01_rest_reference.json")
    rr = summarize_rest(s["input"]["rest"])
    assert rr.to_dict() == s["expected"]
    assert rr.status == "valid"


def test_three_trials_sample_record_is_contract_valid():
    from smartmuscle.core import validate_record

    s = _load("02_three_trials.json")
    inp = s["input"]
    cal = calibrate(inp["rest"], inp["trials"], inp["binding"], **inp.get("call_options", {}))
    assert cal.to_record() == s["expected"]["record"]
    assert validate_record(cal.record, record_type="calibration").valid
    assert cal.flex_polarity == 1
    assert len(cal.trials) == 3
    assert all(t["polarity"] == 1 for t in cal.trials)


def test_two_polarity_samples_both_give_delta_40_and_same_drop():
    pos = _load("03_flex_polarity_positive.json")
    neg = _load("04_flex_polarity_negative.json")
    ev_pos = analyze_flex(pos["input"]["samples"], pos["input"]["calibration"], pos["input"]["interval"])
    ev_neg = analyze_flex(neg["input"]["samples"], neg["input"]["calibration"], neg["input"]["interval"])
    assert ev_pos.to_dict() == pos["expected"]
    assert ev_neg.to_dict() == neg["expected"]
    assert ev_pos.features["delta_peak_adc"] == pytest.approx(40.0)
    assert ev_neg.features["delta_peak_adc"] == pytest.approx(40.0)
    assert ev_pos.features["relative_drop"] == pytest.approx(0.8)
    assert ev_neg.features["relative_drop"] == pytest.approx(0.8)
    assert Calibration.from_record(pos["input"]["calibration"]).flex_polarity == 1
    assert Calibration.from_record(neg["input"]["calibration"]).flex_polarity == -1


def test_uncalibrated_sample_gate_and_null_evidence():
    s = _load("05_flex_uncalibrated.json")
    i = s["input"]
    cal = calibrate(i["rest"], i["trials"], i["binding"], **i.get("call_options", {}))
    assert cal.flex_valid is False
    assert cal.flex_gate() == {"use_flex": False, "reason": "flex_polarity_conflict"}
    ev = analyze_flex(i["samples"], cal, i["interval"])
    assert ev.to_dict() == s["expected"]["evidence"]
    assert ev.decision == "unavailable"
    assert ev.directional_features_available is False
    assert all(v is None for v in ev.features.values())


def test_three_release_decisions_are_kept_separate_and_only_release_splits():
    names = {
        "07_flex_bottom_release.json": ("bottom_release", True, "A09"),
        "08_flex_top_hold.json": ("top_hold", False, "A11"),
        "09_flex_pending_release.json": ("pending_release", False, None),
        "10_flex_low_snr.json": ("unavailable", False, None),
    }
    for name, expected in names.items():
        s = _load(name)
        ev = analyze_flex(s["input"]["samples"], s["input"]["calibration"], s["input"]["interval"])
        assert ev.to_dict() == s["expected"]
        assert (ev.decision, ev.split_allowed, ev.handoff) == expected
    # distinct decision labels for the three cases
    decisions = set()
    for name in list(names)[:3]:
        s = _load(name)
        decisions.add(analyze_flex(s["input"]["samples"], s["input"]["calibration"], s["input"]["interval"]).decision)
    assert decisions == {"bottom_release", "top_hold", "pending_release"}
    # low-SNR explicitly has null relative_drop
    s10 = _load("10_flex_low_snr.json")
    ev10 = analyze_flex(s10["input"]["samples"], s10["input"]["calibration"], s10["input"]["interval"])
    assert ev10.reason == "flex_low_snr" and ev10.features["relative_drop"] is None


def test_decision_thresholds_come_from_config_not_hardcoded_logic():
    cal = make_calibration(1)
    deltas, interval = bottom_cycle_deltas()
    samples = make_flex_samples(deltas)
    default = analyze_flex(samples, cal, interval)
    assert default.decision == "bottom_release"

    stricter = default_config()
    stricter["flex"]["release_depth_min"] = 0.85
    changed = analyze_flex(samples, cal, interval, config=stricter)
    assert changed.decision == "indeterminate"
    assert changed.split_allowed is False

    noisier = default_config()
    noisier["flex"]["low_snr_sigma_k"] = 300.0
    quiet = analyze_flex(samples, cal, interval, config=noisier)
    assert quiet.reason == "flex_low_snr"
    assert quiet.features["relative_drop"] is None


def test_config_version_is_recorded_in_evidence_and_calibration():
    cal = make_calibration(1)
    assert cal.parameters["config_version"] == "A04-CFG-B3-R1"
    samples, interval = _bottom_samples()
    ev = analyze_flex(samples, cal, interval)
    assert ev.config_version == "A04-CFG-B3-R1"
    assert ev.calibration_version == "A04-B3-R1"


def _bottom_samples():
    deltas, interval = bottom_cycle_deltas()
    return make_flex_samples(deltas), interval
