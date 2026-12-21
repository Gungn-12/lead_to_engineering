#!/usr/bin/env python3
"""A04 第 3 批接口样例生成器（E 下执行，无网络/无服务/禁写字节码）。

先交付给 A08/A09 的接口样例在 ``experiments/A04/samples/``：

01 静息参考（RestReference）
02 三次标准试做（Calibration record）
03 FLEX 正极性（+1）
04 FLEX 负极性（−1）
05 未标定（极性冲突 → A08 必须走无 FLEX 路径）
06 换位重置（binding 改变 → 旧标定作废、滚动峰谷清空）
07 低位释放（bottom_release → A09 可继续核验拆分）
08 高位停顿（top_hold → A11 单独建段、严禁拆分）
09 待确认（pending_release → 等待再加载；T3 才确认）
10 低信噪比（flex_low_snr，relative_drop=null，不除零）

这些 JSON 是由真实 A04 实现生成的**合成**样例（evidence=substitute），
不是实测数据；可用于下游联调/契约对拍，不能当真实性能证据。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]
sys.path.insert(0, str(E))
sys.path.insert(0, str(E / "tests" / "unit" / "A04"))

import builders as B  # noqa: E402
from smartmuscle.calibration import (  # noqa: E402
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    CalibrationState,
    analyze_flex,
    calibrate,
    summarize_rest,
    update_calibration,
)

OUT = HERE / "samples"


def _write(name: str, doc: dict) -> Path:
    path = OUT / name
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def _compact_snapshot(snap: dict | None) -> dict | None:
    if snap is None:
        return None
    feats = snap.get("features", {})
    return {
        "decision": snap.get("decision"),
        "status": snap.get("status"),
        "reason": snap.get("reason"),
        "split_allowed": snap.get("split_allowed"),
        "handoff": snap.get("handoff"),
        "at_ms": snap.get("at_ms"),
        "features": {
            k: feats.get(k)
            for k in (
                "delta_peak_adc",
                "delta_valley_adc",
                "relative_drop",
                "valley_dwell_ms",
                "plateau_dwell_ms",
                "reload_rise_adc",
                "reload_slope_adc_per_s",
                "n_window_samples",
            )
        },
        "calibration": snap.get("calibration"),
    }


def _compact_events(events) -> list[dict]:
    keep = ("event_type", "reason", "owner", "action", "local_state_reset", "at_ms", "session_id",
            "binding_segment_id", "calibration_id", "detail")
    return [{k: ev.get(k) for k in keep if k in ev} for ev in events]


def _compact_update(u) -> dict:
    return {
        "accepted": u.accepted,
        "duplicate": u.duplicate,
        "reason": u.reason,
        "calibration_status": u.calibration_status,
        "calibration_id": u.calibration.calibration_id if u.calibration else None,
        "split_allowed": u.split_allowed,
        "flex_snapshot": _compact_snapshot(u.flex_snapshot),
        "events": _compact_events(u.events),
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rest = B.make_rest()
    trials = B.make_trials(1)
    binding = B.make_binding()
    rest_ref = summarize_rest(rest)

    # 01 rest reference ------------------------------------------------------
    _write(
        "01_rest_reference.json",
        {
            "sample_id": "A04-B3-SAMPLE-01",
            "title": "静息参考：先查缺口/饱和/运动污染，再估 EMG 噪声、gyro 零偏、FLEX 中位数",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "summarize_rest(rest) -> RestReference",
            "units": {"t_ms": "session ms", "emg": "uV", "gyro": "rad/s", "flex": "ADC raw"},
            "input": {"rest": rest},
            "expected": rest_ref.to_dict(),
            "note": "synthetic substitute; deployment standard rest (3.2 s example), NOT historical first-5s",
        },
    )

    # 02 three standard trials + binding ------------------------------------
    cal_pos = calibrate(
        rest,
        trials,
        binding,
        calibration_id="cal-a04-sample-three-trials",
    )
    _write(
        "02_three_trials.json",
        {
            "sample_id": "A04-B3-SAMPLE-02",
            "title": "三次标准试做 → contract-valid Calibration（FLEX 极性 +1，三次变幅一致）",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "calibrate(rest, trials, binding, calibration_id=...) -> Calibration",
            "input": {
                "rest": rest,
                "trials": trials,
                "binding": binding,
                "call_options": {"calibration_id": "cal-a04-sample-three-trials"},
            },
            "expected": {
                "record_validation": cal_pos.validate().valid,
                "calibration_id": cal_pos.calibration_id,
                "calibration_version": cal_pos.calibration_version,
                "status": cal_pos.status,
                "flex_valid": cal_pos.flex_valid,
                "flex_polarity": cal_pos.flex_polarity,
                "flex_channel": cal_pos.channels["flex"],
                "emg_channel": cal_pos.channels["emg"],
                "gyro_channel": cal_pos.channels["gyro"],
                "mount": {
                    "main_axis_device": cal_pos.channels["mount"]["main_axis_device"],
                    "axis_valid": cal_pos.channels["mount"]["axis_valid"],
                    "rotation_status": cal_pos.channels["mount"]["rotation"]["status"],
                    "rotation_reason": cal_pos.channels["mount"]["rotation"]["reason"],
                },
                "gain": cal_pos.parameters["gain"],
                "record": cal_pos.to_record(),
            },
            "note": "record_type=calibration; binding_segment_id links to the supplied binding; FLEX gate = flex_valid and polarity in {+1,-1}",
        },
    )

    # 03 / 04 two FLEX polarities -------------------------------------------
    scaled_deltas = [d * 0.4 for d in B.bottom_cycle_deltas()[0]]
    interval = [700.0, 1000.0]
    samples_pos = B.make_flex_samples(scaled_deltas, polarity=1, source_ids=["flex-demo-stream"])
    ev_pos = analyze_flex(samples_pos, cal_pos, interval)
    _write(
        "03_flex_polarity_positive.json",
        {
            "sample_id": "A04-B3-SAMPLE-03",
            "title": "FLEX +1 极性：静息 100、加载 140 → ΔF=40",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "analyze_flex(samples, calibration, interval) -> FlexEvidence",
            "input": {"calibration": cal_pos.to_record(), "samples": samples_pos, "interval": interval},
            "expected": ev_pos.to_dict(),
            "note": "delta_peak_adc=40, relative_drop=0.8 (base 0, peak 100, valley 20 in scaled units? peak 40 valley 8 → still 0.8)",
        },
    )

    cal_neg = calibrate(
        rest,
        B.make_trials(-1),
        B.make_binding(binding_id="bind-a04-sample-neg", session_id="sess-a04-sample-neg", device_id="dev-a04-sample-neg"),
        calibration_id="cal-a04-sample-negative-polarity",
    )
    samples_neg = B.make_flex_samples(scaled_deltas, polarity=-1, source_ids=["flex-demo-stream"])
    ev_neg = analyze_flex(samples_neg, cal_neg, interval)
    _write(
        "04_flex_polarity_negative.json",
        {
            "sample_id": "A04-B3-SAMPLE-04",
            "title": "FLEX −1 极性：静息 100、加载 60 → 方向修正后 ΔF 仍为 40",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "analyze_flex(samples, calibration, interval) -> FlexEvidence",
            "input": {"calibration": cal_neg.to_record(), "samples": samples_neg, "interval": interval},
            "expected": ev_neg.to_dict(),
            "note": "flex_polarity=-1; ΔF(t) = -1 * (F(t) − F_rest_median); delta_peak_adc=40",
        },
    )

    # 05 uncalibrated (conflicting polarity) --------------------------------
    conflict_trials = [B.make_trial(1, 40.0), B.make_trial(2, 40.0), B.make_trial(3, -40.0)]
    cal_conflict = calibrate(
        rest,
        conflict_trials,
        binding,
        calibration_id="cal-a04-sample-conflict",
    )
    ev_uncal = analyze_flex(samples_pos, cal_conflict, interval)
    _write(
        "05_flex_uncalibrated.json",
        {
            "sample_id": "A04-B3-SAMPLE-05",
            "title": "未标定：三次试做极性冲突 → FLEX 门关闭，不给方向特征、不许拆分",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "calibrate(...) -> Calibration ; analyze_flex(...) -> FlexEvidence",
            "input": {
                "rest": rest,
                "trials": conflict_trials,
                "binding": binding,
                "call_options": {"calibration_id": "cal-a04-sample-conflict"},
                "samples": samples_pos,
                "interval": interval,
            },
            "expected": {
                "calibration_status": cal_conflict.status,
                "flex_valid": cal_conflict.flex_valid,
                "flex_polarity": None,
                "flex_reason": cal_conflict.channels["flex"]["reason"],
                "gates": {
                    "a08_route": cal_conflict.flex_gate(),
                    "a09_can_split": False,
                },
                "evidence": ev_uncal.to_dict(),
                "record": cal_conflict.to_record(),
            },
            "note": "A08 must route to the non-FLEX paths; evidence features are all null with reason flex_polarity_conflict",
        },
    )

    # 06 reposition reset ----------------------------------------------------
    state = CalibrationState.from_calibration(cal_pos)
    deltas, _ = B.bottom_cycle_deltas()
    chunk1 = B.chunk(message_id="sample-m1-load", deltas=deltas[:35], start_ms=0.0)
    chunk2 = B.chunk(message_id="sample-m2-valley", deltas=deltas[35:50], start_ms=700.0)
    chunk_reposition = B.chunk(
        message_id="sample-m3-reposition",
        deltas=None,
        binding_segment_id="bind-a04-sample-after-move",
    )
    chunk_after = B.chunk(
        message_id="sample-m4-after-move",
        deltas=[0.0, 10.0, 5.0],
        start_ms=0.0,
        binding_segment_id="bind-a04-sample-after-move",
    )
    u1 = update_calibration(state, chunk1)
    u2 = update_calibration(state, chunk2)
    u3 = update_calibration(state, chunk_reposition)
    # 换位后必须为新 binding 重新 calibrate，再 attach；不能复用旧标定
    cal_after_move = calibrate(
        rest,
        trials,
        B.make_binding(binding_id="bind-a04-sample-after-move"),
        calibration_id="cal-a04-sample-after-move",
    )
    state.attach_calibration(cal_after_move)
    u4 = update_calibration(state, chunk_after)
    _write(
        "06_reposition_reset.json",
        {
            "sample_id": "A04-B3-SAMPLE-06",
            "title": "换位重置：binding 改变 → 旧标定冻结、滚动峰谷清空，新绑定需重新 calibrate",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "CalibrationState.from_calibration(cal); update_calibration(state, chunk) -> CalibrationUpdate",
            "input": {
                "calibration": cal_pos.to_record(),
                "chunks": [chunk1, chunk2, chunk_reposition, chunk_after],
                "new_calibration": cal_after_move.to_record(),
                "attach_before_chunk_index": 3,
            },
            "expected": {
                "steps": [_compact_update(u1), _compact_update(u2), _compact_update(u3), _compact_update(u4)],
                "final_state": {
                    "calibration_id": state.calibration.calibration_id if state.calibration else None,
                    "calibration_status": state.calibration_status,
                    "binding_segment_id": state.binding_segment_id,
                    "last_t_ms": state.last_t_ms,
                    "frozen_calibration_ids": list(state.frozen_calibration_ids),
                    "flex_snapshot": _compact_snapshot(state.snapshot()),
                },
                "must_see": [
                    "after step 2: pending_release with valley 20 (old valley)",
                    "after step 3: binding_changed event; calibration is None; flex tracker cleared",
                    "between step 3 and 4: attach new calibration for the new binding",
                    "after step 4: delta_peak_adc=10, delta_valley_adc=5 — old peak 100 / valley 20 NOT reused",
                ],
            },
            "note": "A00 owns ending the old binding; this module only reports the invalidation event and resets local state. After recalibration attach the new calibration before consuming samples for the new binding.",
        },
    )

    # 07 bottom release ------------------------------------------------------
    ev_rel = analyze_flex(B.make_flex_samples(B.bottom_cycle_deltas()[0]), cal_pos, interval)
    _write(
        "07_flex_bottom_release.json",
        {
            "sample_id": "A04-B3-SAMPLE-07",
            "title": "低位释放：回落 + 再加载 → bottom_release（split_allowed=true, handoff=A09）",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "analyze_flex(samples, calibration, interval) -> FlexEvidence",
            "input": {
                "calibration": cal_pos.to_record(),
                "samples": B.make_flex_samples(B.bottom_cycle_deltas()[0]),
                "interval": interval,
            },
            "expected": ev_rel.to_dict(),
        },
    )

    # 08 top hold ------------------------------------------------------------
    top_deltas, top_interval = B.top_hold_deltas()
    ev_top = analyze_flex(B.make_flex_samples(top_deltas), cal_pos, top_interval)
    _write(
        "08_flex_top_hold.json",
        {
            "sample_id": "A04-B3-SAMPLE-08",
            "title": "高位停顿：高平台 + 低回落 → top_hold（split_allowed=false, handoff=A11）",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "analyze_flex(samples, calibration, interval) -> FlexEvidence",
            "input": {
                "calibration": cal_pos.to_record(),
                "samples": B.make_flex_samples(top_deltas),
                "interval": list(top_interval),
            },
            "expected": ev_top.to_dict(),
        },
    )

    # 09 pending release -----------------------------------------------------
    ev_pending = analyze_flex(B.make_flex_samples(deltas[:51]), cal_pos, interval)
    _write(
        "09_flex_pending_release.json",
        {
            "sample_id": "A04-B3-SAMPLE-09",
            "title": "待确认：底部回落已出现但未见再加载 → pending_release（不授权拆分）",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "analyze_flex(samples, calibration, interval) -> FlexEvidence",
            "input": {
                "calibration": cal_pos.to_record(),
                "samples": B.make_flex_samples(deltas[:51]),
                "interval": interval,
            },
            "expected": ev_pending.to_dict(),
            "note": "supply a wider samples window (or later chunks) to confirm the reload at T3; do not split on pending",
        },
    )

    # 10 low SNR -------------------------------------------------------------
    low_snr_samples = B.make_flex_samples([0.0, 0.0, 0.3, 0.6, 0.3, 0.1, 0.0])
    ev_low = analyze_flex(low_snr_samples, cal_pos, (60.0, 120.0))
    _write(
        "10_flex_low_snr.json",
        {
            "sample_id": "A04-B3-SAMPLE-10",
            "title": "近噪声：峰谷幅度 < 3σ_FLEX → flex_low_snr，relative_drop=null（不除零）",
            "contract_version": CONTRACT_VERSION,
            "algorithm_version": ALGORITHM_VERSION,
            "config_version": CONFIG_VERSION,
            "entry": "analyze_flex(samples, calibration, interval) -> FlexEvidence",
            "input": {"calibration": cal_pos.to_record(), "samples": low_snr_samples, "interval": [60.0, 120.0]},
            "expected": ev_low.to_dict(),
        },
    )

    print("wrote", len(list(OUT.glob("*.json"))), "samples to", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
