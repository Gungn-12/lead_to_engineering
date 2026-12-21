#!/usr/bin/env python3
"""A08 真实数据前缀隔离/泄漏检查（causal_state vs predict_offline）。

使用 LOSO-SIM01 的留出场 SIM01/curl（session index 0）：重训模型 + A02
InferenceView 原始数值；截断点 K=480 箱（48.0 s，恰在一次活动候选内）。
比较：同一前缀接原始/篡改后缀，截止点前实际发出的 T1 消息逐字段一致；
历史前瞻模型被 DetectorState 拒绝；causal_state 概率与 predict_offline 相同。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.detection import (
    CAUSAL_STREAMING, MODE_COMPONENTS, OFFLINE_BASELINE, PERIOD_MS,
    SAMPLES_PER_BIN, DetectorState, DetectorStateError, arrays_from_native_view,
    load_detector_model, predict_offline,
)

OUT = ROOT / "experiments" / "A08"
CUTOFF_BIN = 480
FOLD_ID = "LOSO-SIM01"
MODE = "emg_imu_flex"


def _chunk(k: int, arrays, session_id: str):
    comps = MODE_COMPONENTS[MODE]
    chans = {}
    for ch in comps:
        n = int(SAMPLES_PER_BIN[ch]); per = float(PERIOD_MS[ch])
        t = k * 100.0 + np.arange(n, dtype=np.float64) * per
        if ch == "emg":
            v = np.asarray(arrays.emg[k * n:(k + 1) * n], dtype=np.float64)
        elif ch == "imu":
            v = np.asarray(arrays.imu[k * n:(k + 1) * n], dtype=np.float64)
        else:
            v = np.asarray(arrays.flex[k * n:(k + 1) * n], dtype=np.float64)
        chans[ch] = {
            "t_ms": t, "values": v,
            "coverage_right_ms": (k + 1) * 100.0,
            "available_at_ms": (k + 1) * 100.0,
            "sample_index_start": k * n,
            "continuity_id": "c1", "grid_known": False,
        }
    return {"session_id": session_id, "message_id": f"bin-{k}",
            "arrival_ms": (k + 1) * 100.0, "channels": chans}


def _state(model, session_id):
    return DetectorState(model=model, session_id=session_id,
                         warmup_bins=int(model.training.get("warmup_bins") or 50))


def _feed_prefix(state, arrays, session_id, k_end):
    return [state.push_samples(_chunk(k, arrays, session_id)) for k in range(k_end)]


def _feed_suffix(state, arrays, session_id, k_start, n_bins):
    return [state.push_samples(_chunk(k, arrays, session_id)) for k in range(k_start, n_bins)]


def _digest(objs):
    s = json.dumps(objs, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(s.encode()).hexdigest(), len(s)


def main() -> int:
    from datasets import build_manifest, iter_sessions, load_inference_view
    manifest = build_manifest()
    entries = list(iter_sessions(manifest))
    entry = entries[0]  # sessions.csv original row -> SIM01/curl, LOSO-SIM01 held out
    view = load_inference_view(entry)
    arrays = arrays_from_native_view(view)
    session_id = entry.session_id
    model = load_detector_model(
        ROOT / "models" / "A08" / CAUSAL_STREAMING / "1.0.0" / "loso" / FOLD_ID / MODE
    )
    n_bins = 3600
    # sanity: named held-out fold test rows include this session (by session_id)
    fold_test_ids = {entries[int(x) - 2].session_id for x in (2, 22, 42, 62, 82)}
    assert session_id in fold_test_ids

    # Same prefix to three independent states: full original, prefix only, mutated suffix.
    st_full = _state(model, session_id)
    st_prefix = _state(model, session_id)
    st_mut = _state(model, session_id)
    prefix_full = _feed_prefix(st_full, arrays, session_id, CUTOFF_BIN)
    prefix_only = _feed_prefix(st_prefix, arrays, session_id, CUTOFF_BIN)
    # mutated suffix: change EMG sign/scale, zero IMU, force FLEX to a constant
    mut = type(arrays)(emg=np.array(arrays.emg, copy=True),
                       imu=np.array(arrays.imu, copy=True),
                       flex=np.array(arrays.flex, copy=True),
                       session_id=session_id)
    mut.emg[CUTOFF_BIN * 50:] = -mut.emg[CUTOFF_BIN * 50:] * 0.37 + 42.0
    mut.imu[CUTOFF_BIN * 10:] = 0.0
    mut.flex[CUTOFF_BIN * 5:] = 1234.0
    prefix_mut = _feed_prefix(st_mut, mut, session_id, CUTOFF_BIN)

    pf = [o.to_dict() for o in prefix_full]
    pp = [o.to_dict() for o in prefix_only]
    pm = [o.to_dict() for o in prefix_mut]
    digest_pf, size_pf = _digest(pf)
    digest_pp, _ = _digest(pp)
    digest_pm, _ = _digest(pm)
    prefix_equal = (digest_pf == digest_pp == digest_pm)

    # Continue original vs mutated suffix; prefix messages (already emitted) must not change.
    suffix_full = _feed_suffix(st_full, arrays, session_id, CUTOFF_BIN, n_bins)
    suffix_mut = _feed_suffix(st_mut, mut, session_id, CUTOFF_BIN, n_bins)
    after_equal = _digest(pf)[0] == digest_pf
    suffix_full_candidates = sum(len(o.candidates) for o in suffix_full)
    suffix_mut_candidates = sum(len(o.candidates) for o in suffix_mut)
    suffix_diff = (suffix_full_candidates != suffix_mut_candidates)
    # Compare probability sequences from the first post-cutoff box.
    probs_full = [b.probability for o in suffix_full for b in o.boxes if b.probability is not None]
    probs_mut = [b.probability for o in suffix_mut for b in o.boxes if b.probability is not None]
    suffix_prob_equal = (len(probs_full) == len(probs_mut) and
                         all(abs(a - b) <= 1e-15 for a, b in zip(probs_full, probs_mut)))

    # Flush both completed streams to be explicit about tail semantics.
    fl_full = st_full.flush(); fl_mut = st_mut.flush()
    # Full-run probability vs predict_offline causal (same model, same raw data).
    pred = predict_offline(view, model)
    state_probs = np.full(3600, np.nan)
    for o in prefix_full:
        for b in o.boxes:
            if b.probability is not None:
                state_probs[b.box_index] = b.probability
    for o in suffix_full:
        for b in o.boxes:
            if b.probability is not None:
                state_probs[b.box_index] = b.probability
    valid = np.isfinite(state_probs) & np.isfinite(pred.probabilities)
    prob_diff = float(np.max(np.abs(state_probs[valid] - pred.probabilities[valid]))) if valid.any() else None
    same_prob_count = int(np.sum(valid))
    assert same_prob_count == 3550, same_prob_count

    # predict_offline prefix probabilities / active mask must be identical under mutated future
    pred_mut = predict_offline({"emg": mut.emg, "imu": mut.imu, "flex": mut.flex}, model)
    prefix_prob_max_diff = float(np.nanmax(np.abs(pred.probabilities[:CUTOFF_BIN] -
                                                   pred_mut.probabilities[:CUTOFF_BIN])))
    prefix_mask_same = bool(np.array_equal(pred.active_mask[:CUTOFF_BIN],
                                           pred_mut.active_mask[:CUTOFF_BIN]))
    # Prefix candidates (completed before cutoff) are the same set.
    c_pre = sorted((c.start_ms, c.end_ms) for c in pred.candidates if c.end_ms <= CUTOFF_BIN * 100)
    c_pre_mut = sorted((c.start_ms, c.end_ms) for c in pred_mut.candidates if c.end_ms <= CUTOFF_BIN * 100)

    # Offline historical model must be rejected by causal state constructor.
    off_model = load_detector_model(
        ROOT / "models" / "A08" / OFFLINE_BASELINE / "1.0.0" / "loso" / FOLD_ID / MODE
    )
    offline_reject_code = None
    try:
        DetectorState(model=off_model, session_id=session_id, warmup_bins=50)
    except DetectorStateError as exc:
        offline_reject_code = exc.code

    result = {
        "schema_version": "a08.leakage_checks.v1",
        "module_version": "A08-B3-R1",
        "profile": CAUSAL_STREAMING,
        "evidence_level": "retrained_causal_streaming_replay_coverage_right_assumed",
        "model_id": model.model_id,
        "model_profile": model.profile,
        "fold_id": FOLD_ID,
        "session_id": session_id,
        "exercise": entry.exercise if hasattr(entry, "exercise") else None,
        "cutoff_bin": CUTOFF_BIN,
        "cutoff_ms": CUTOFF_BIN * 100.0,
        "prefix_message_count": len(pf),
        "prefix_messages_sha256": digest_pf,
        "prefix_messages_json_bytes": size_pf,
        "prefix_messages_identical_full_vs_prefix_only_vs_mutated_suffix": bool(prefix_equal),
        "prefix_messages_unchanged_after_suffix": bool(after_equal),
        "suffix_original_vs_mutated_candidate_count": [suffix_full_candidates, suffix_mut_candidates],
        "suffix_original_vs_mutated_probabilities_equal": bool(suffix_prob_equal),
        "suffix_is_not_the_same_after_cutoff": bool(suffix_diff),
        "state_flush_complete_original": [fl_full.complete, fl_full.coverage_complete],
        "state_flush_complete_mutated": [fl_mut.complete, fl_mut.coverage_complete],
        "state_vs_predict_offline_common_probability_bins": same_prob_count,
        "state_vs_predict_offline_max_abs_probability_diff": prob_diff,
        "predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix": prefix_prob_max_diff,
        "predict_offline_prefix_active_mask_equal_under_mutated_suffix": prefix_mask_same,
        "predict_offline_prefix_completed_candidates_equal": c_pre == c_pre_mut,
        "predict_offline_prefix_completed_candidates": [list(x) for x in c_pre],
        "offline_baseline_model_rejected_by_stream_state": {
            "code": offline_reject_code,
            "expected": "offline_model_not_streamable",
            "model_id": off_model.model_id,
        },
        "rest_reference_note": (
            "causal features use only first 50 closed bins of the current continuous segment; "
            "before that warmup bins carry probability=None and no state transitions; "
            "no label, subject/exercise, path or plan boundary enters inference"
        ),
    }
    (OUT / "leakage_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: result[k] for k in (
        "prefix_messages_identical_full_vs_prefix_only_vs_mutated_suffix",
        "prefix_messages_unchanged_after_suffix",
        "suffix_original_vs_mutated_probabilities_equal",
        "suffix_is_not_the_same_after_cutoff",
        "state_vs_predict_offline_max_abs_probability_diff",
        "predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix",
        "offline_baseline_model_rejected_by_stream_state",
    )}, ensure_ascii=False, indent=2))
    assert prefix_equal and after_equal and suffix_diff
    assert prob_diff is not None and prob_diff <= 1e-12
    assert prefix_prob_max_diff <= 1e-15 and prefix_mask_same and c_pre == c_pre_mut
    assert offline_reject_code == "offline_model_not_streamable"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
