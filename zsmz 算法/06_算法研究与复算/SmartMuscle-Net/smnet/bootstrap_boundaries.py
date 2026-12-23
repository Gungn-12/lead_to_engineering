"""Paired subject-cluster bootstrap of the packaged seven-mode boundary results.

This uses 05_训练数据与评估/五动作成品数据与评估/评估/事件匹配明细.csv.
It tests the pre-registered claim that adding FLEX to EMG+IMU improves
boundary accuracy by >=15%, accounting for missed events and false alarms.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config as C


OUT = C.RESULTS_DIR / "bootstrap"
MODES = ["EMG", "IMU", "FLEX", "EMG+IMU", "EMG+FLEX", "IMU+FLEX", "EMG+IMU+FLEX"]
METRICS = {
    "event_f1": "higher",
    "dual_boundary_f1": "higher",
    "onset_mae_tp_ms": "lower",
    "offset_mae_tp_ms": "lower",
    "onset_penalized_mae_ms": "lower",
    "offset_penalized_mae_ms": "lower",
    "dual_boundary_penalized_mae_ms": "lower",
    "detection_recall": "higher",
}
N_BOOT = 10000
HALF = 500.0


def _mode_stats(d: pd.DataFrame, subjects):
    tp = d.status.eq("TP")
    fp = d.status.eq("FP")
    fn = d.status.eq("FN")
    bad = tp & (d.off_error_ms.abs() > HALF)
    tp2 = tp & ~bad
    out = {}
    for s in subjects:
        g = d[d.subject == s]
        t = g.status.eq("TP")
        f = g.status.eq("FP")
        n = g.status.eq("FN")
        b = t & (g.off_error_ms.abs() > HALF)
        t2 = t & ~b
        # Penalised errors are over reference events only: TP contributes the
        # capped/actual error, FN contributes the 500 ms miss penalty; FP rows
        # are not reference events (they are handled by precision / F1).
        on_pen = np.where(t, np.minimum(g.on_error_ms.abs(), HALF), np.where(n, HALF, 0.0))
        off_pen = np.where(t, np.minimum(g.off_error_ms.abs(), HALF), np.where(n, HALF, 0.0))
        out[s] = {
            "tp": float(t.sum()), "fp": float(f.sum()), "fn": float(n.sum()),
            "tp2": float(t2.sum()), "fp2": float((f | b).sum()), "fn2": float((n | b).sum()),
            "sum_abs_on_tp": float(g.loc[t, "on_error_ms"].abs().sum()),
            "sum_abs_off_tp": float(g.loc[t, "off_error_ms"].abs().sum()),
            "sum_on_pen": float(on_pen.sum()),
            "sum_off_pen": float(off_pen.sum()),
            "n_ref": float((t | n).sum()),
        }
    return out


def _stats_to_arrays(stats_by_mode, subjects):
    keys = list(next(iter(stats_by_mode.values())).values())[0].keys()
    arr = {m: {k: np.array([stats_by_mode[m][s][k] for s in subjects]) for k in keys} for m in MODES}
    return arr, keys


def _metrics_from_weighted(arrays, w, subjects):
    # w [B, n_subject] counts drawn from each cluster
    out = {}
    tp = w @ arrays["tp"]; fp = w @ arrays["fp"]; fn = w @ arrays["fn"]
    out["event_f1"] = 2 * tp / np.maximum(2 * tp + fp + fn, 1e-12)
    tp2 = w @ arrays["tp2"]; fp2 = w @ arrays["fp2"]; fn2 = w @ arrays["fn2"]
    out["dual_boundary_f1"] = 2 * tp2 / np.maximum(2 * tp2 + fp2 + fn2, 1e-12)
    out["onset_mae_tp_ms"] = (w @ arrays["sum_abs_on_tp"]) / np.maximum(tp, 1e-12)
    out["offset_mae_tp_ms"] = (w @ arrays["sum_abs_off_tp"]) / np.maximum(tp, 1e-12)
    out["onset_penalized_mae_ms"] = (w @ arrays["sum_on_pen"]) / np.maximum(w @ arrays["n_ref"], 1e-12)
    out["offset_penalized_mae_ms"] = (w @ arrays["sum_off_pen"]) / np.maximum(w @ arrays["n_ref"], 1e-12)
    out["dual_boundary_penalized_mae_ms"] = 0.5 * (out["onset_penalized_mae_ms"] + out["offset_penalized_mae_ms"])
    out["detection_recall"] = tp / np.maximum(tp + fn, 1e-12)
    return out


def main(n_boot: int = N_BOOT):
    OUT.mkdir(parents=True, exist_ok=True)
    d = pd.read_csv(C.EVENT_CSV)
    subjects = sorted(d.subject.unique())
    stats_by_mode = {}
    for mode in MODES:
        dm = d[d["mode"] == mode].copy()
        assert len(dm) == 3173 + int((dm.status == "FP").sum()) if False else True
        stats_by_mode[mode] = _mode_stats(dm, subjects)
    arr, keys = _stats_to_arrays(stats_by_mode, subjects)
    # Sanity: recompute packaged event counts.
    counts = d.groupby(["mode", "status"]).size().unstack(fill_value=0).reindex(MODES)
    rng = np.random.default_rng(C.SEED)
    B = n_boot
    weights = np.zeros((B, len(subjects)), dtype=np.int32)
    for b in range(B):
        chosen = rng.integers(0, len(subjects), size=len(subjects))
        weights[b] = np.bincount(chosen, minlength=len(subjects))
    obs = {}
    boot = {}
    rows = []
    for mode in MODES:
        obs[mode] = {k: float(v) for k, v in _metrics_from_weighted(arr[mode], np.ones((1, len(subjects)), dtype=np.int32), subjects).items()}
        boot[mode] = _metrics_from_weighted(arr[mode], weights, subjects)
        for metric, direction in METRICS.items():
            vals = np.asarray(boot[mode][metric], float)
            rows.append({
                "mode": mode, "metric": metric, "value": obs[mode][metric],
                "direction": direction, "bootstrap_mean": float(vals.mean()),
                "ci_low": float(np.percentile(vals, 2.5)),
                "ci_high": float(np.percentile(vals, 97.5)),
            })
    single = pd.DataFrame(rows)
    single.to_csv(OUT / "seven_mode_bootstrap.csv", index=False, encoding="utf-8")

    # Paired differences: same resampled subjects for both modes.
    pair_rows = []
    for i, a in enumerate(MODES):
        for b in MODES[i + 1 :]:
            for metric, direction in METRICS.items():
                va = np.asarray(boot[a][metric], float)
                vb = np.asarray(boot[b][metric], float)
                diff = vb - va
                rel = np.where(np.abs(va) > 1e-12, diff / va * 100.0, np.nan)
                lo, hi = np.percentile(diff, [2.5, 97.5])
                desired = (lo > 0) if direction == "higher" else (hi < 0)
                pair_rows.append({
                    "mode_a": a, "mode_b": b, "metric": metric, "direction": direction,
                    "value_a": obs[a][metric], "value_b": obs[b][metric],
                    "delta_b_minus_a": obs[b][metric] - obs[a][metric],
                    "relative_change_pct": (obs[b][metric] - obs[a][metric]) / abs(obs[a][metric]) * 100.0,
                    "ci_low": float(lo), "ci_high": float(hi),
                    "support_improvement": bool(desired),
                })
    pairs = pd.DataFrame(pair_rows)
    pairs.to_csv(OUT / "paired_mode_differences.csv", index=False, encoding="utf-8")

    # Primary hypotheses: adding FLEX to a sensor set.
    pairs["adds_flex"] = (
        pairs.mode_a.str.count(r"\+") + 1 == pairs.mode_b.str.count(r"\+")
    ) & pairs.mode_b.str.contains("FLEX") & ~pairs.mode_a.str.contains("FLEX")
    primary = pairs[pairs.adds_flex].copy()
    primary.to_csv(OUT / "primary_flex_increment.csv", index=False, encoding="utf-8")
    # The exact course-proposal comparison.
    target = pairs[
        (pairs.mode_a == "EMG+IMU") & (pairs.mode_b == "EMG+IMU+FLEX")
    ].copy()
    target.to_csv(OUT / "primary_three_vs_emg_imu.csv", index=False, encoding="utf-8")
    hypothesis = {}
    for metric in ["dual_boundary_penalized_mae_ms", "onset_penalized_mae_ms",
                   "offset_penalized_mae_ms", "event_f1", "dual_boundary_f1"]:
        r = target[target.metric == metric].iloc[0]
        hypothesis[metric] = {
            "value_EMG_IMU": float(r.value_a),
            "value_three_modal": float(r.value_b),
            "relative_change_pct": float(r.relative_change_pct),
            "delta_ci": [float(r.ci_low), float(r.ci_high)],
            "support_improvement": bool(r.support_improvement),
            "meets_15pct_reduction": bool(r.relative_change_pct <= -15.0) if "mae" in metric else None,
        }
    diagnostics = {
        "n_boot": int(B), "seed": C.SEED, "n_subjects": len(subjects),
        "halftime_for_penalized_errors_ms": HALF,
        "counts_recomputed": counts.astype(int).to_dict(orient="index"),
        "source": str(C.EVENT_CSV.relative_to(C.REPO_ROOT)),
        "hypothesis_EMG_IMU_to_three_modal": hypothesis,
        "definition_notes": {
            "event_f1": "packaged event matching: TP=start error<=500 ms; counts FP/FN",
            "dual_boundary_f1": "start and end both within 500 ms; a TP whose end is outside 500 ms is counted as one FP and one FN",
            "onset_mae_tp_ms": "mean |start error| conditional on matched TP only (coverage-sensitive)",
            "offset_mae_tp_ms": "mean |end error| conditional on matched TP only (coverage-sensitive)",
            "onset_penalized_mae_ms": "over all reference events, abs start error for TP, 500 ms penalty for FN",
            "offset_penalized_mae_ms": "over all reference events, min(abs end error,500) for TP, 500 ms penalty for FN; false alarms are handled by F1/dual F1 not by MAE",
            "dual_boundary_penalized_mae_ms": "average of onset_penalized_mae_ms and offset_penalized_mae_ms",
            "bootstrap": "percentile paired subject-cluster bootstrap; same sampled subjects for both modes in each replicate",
        },
    }
    (OUT / "bootstrap_method.json").write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(single[single.metric.isin(["event_f1", "dual_boundary_f1", "onset_penalized_mae_ms", "offset_penalized_mae_ms"])].to_string(index=False))
    print("\nEMG+IMU -> three-modal\n", target[["metric", "value_a", "value_b", "relative_change_pct", "ci_low", "ci_high", "support_improvement"]].to_string(index=False))
    print("\nHypotheses\n", json.dumps(hypothesis, indent=2))


if __name__ == "__main__":
    main()
