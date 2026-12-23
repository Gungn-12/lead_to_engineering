"""Paired subject-cluster bootstrap for the new segmentation models."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from .data import Cache
from .metrics import boundary_counts, classification_from_cm, confusion_counts
from .train_seg import PRED_DIR


OUT = C.RESULTS_DIR / "segmentation"
ORDER = ["tiny", "residual", "mstcn", "early_aug", "cross_aug", "qca", "qca_sup"]
COMPARISONS = [
    ("residual", "tiny"),
    ("mstcn", "residual"),
    ("early_aug", "residual"),
    ("cross_aug", "early_aug"),
    ("cross_aug", "residual"),
    ("qca", "early_aug"),
    ("qca", "cross_aug"),
    ("qca", "residual"),
    ("qca_sup", "qca"),
    ("qca_sup", "cross_aug"),
    ("qca_sup", "residual"),
]
N_BOOT = 5000


def _subject_counts(cache: Cache, preds: np.ndarray):
    y = np.asarray(cache.label)
    cms, b1, b5 = [], [], []
    for s in C.SUBJECTS:
        idx = cache.meta.index[cache.meta.subject == s].to_numpy()
        cm = np.zeros((3, 3), np.int64)
        x1 = np.zeros(4); x5 = np.zeros(4)
        for i in idx:
            cm += confusion_counts(y[i], preds[i])
            c = boundary_counts(y[i], preds[i], 1)
            d = boundary_counts(y[i], preds[i], 5)
            x1 += [c["tp"], c["fp"], c["fn"], c["abs_err_ms_sum"]]
            x5 += [d["tp"], d["fp"], d["fn"], d["abs_err_ms_sum"]]
        cms.append(cm.ravel())
        b1.append(x1); b5.append(x5)
    return np.asarray(cms, float), np.asarray(b1, float), np.asarray(b5, float)


def _boot_metrics(cms, b1, b5, weights):
    # weights [B, 20], counts per sampled subject
    cm = np.einsum("bs,sij->bij", weights, cms.reshape(20, 3, 3))
    tp = np.diagonal(cm, axis1=1, axis2=2)
    fp = cm.sum(axis=1) - tp
    fn = cm.sum(axis=2) - tp
    f1 = 2 * tp / np.maximum(2 * tp + fp + fn, 1e-12)
    out = {"macro_f1": f1.mean(axis=1), "accuracy": tp.sum(1) / cm.sum((1, 2))}
    for name, counts in (("100ms", b1), ("500ms", b5)):
        bb = np.einsum("bs,sk->bk", weights, counts)
        t, f, n, err = bb[:, 0], bb[:, 1], bb[:, 2], bb[:, 3]
        out[f"boundary_f1_{name}"] = 2 * t / np.maximum(2 * t + f + n, 1e-12)
        out[f"boundary_mae_{name}"] = err / np.maximum(t, 1e-12)
    return out


def main():
    cache = Cache()
    rng = np.random.default_rng(C.SEED + 7)
    B = N_BOOT
    W = np.zeros((B, 20), dtype=np.float64)
    for b in range(B):
        W[b] = np.bincount(rng.integers(0, 20, 20), minlength=20)
    one = np.ones((1, 20))
    boot = {}
    obs = {}
    single_rows = []
    for run in ORDER:
        p = PRED_DIR / f"{run}_oof_clean.npy"
        if not p.exists():
            print("missing", run)
            continue
        oof = np.load(p)
        cms, b1, b5 = _subject_counts(cache, oof)
        boot[run] = _boot_metrics(cms, b1, b5, W)
        obs[run] = {k: float(v[0]) for k, v in _boot_metrics(cms, b1, b5, one).items()}
        for metric in ["macro_f1", "accuracy", "boundary_f1_100ms", "boundary_f1_500ms", "boundary_mae_500ms"]:
            v = boot[run][metric]
            single_rows.append({"run": run, "metric": metric, "value": obs[run][metric],
                                "ci_low": float(np.percentile(v, 2.5)),
                                "ci_high": float(np.percentile(v, 97.5))})
    single = pd.DataFrame(single_rows)
    single.to_csv(OUT / "segmentation_bootstrap_ci.csv", index=False, encoding="utf-8")
    rows = []
    # Tuples below are written (candidate, baseline), e.g. mstcn vs residual.
    for cand, base in COMPARISONS:
        if base not in boot or cand not in boot:
            continue
        for metric in ["macro_f1", "accuracy", "boundary_f1_100ms", "boundary_f1_500ms", "boundary_mae_500ms"]:
            d = boot[cand][metric] - boot[base][metric]
            lo, hi = np.percentile(d, [2.5, 97.5])
            direction = "lower" if "mae" in metric else "higher"
            support = (lo > 0) if direction == "higher" else (hi < 0)
            rows.append({
                "baseline": base, "candidate": cand, "metric": metric, "direction": direction,
                "value_baseline": obs[base][metric], "value_candidate": obs[cand][metric],
                "delta_candidate_minus_baseline": obs[cand][metric] - obs[base][metric],
                "relative_change_pct": (obs[cand][metric] - obs[base][metric]) / abs(obs[base][metric]) * 100,
                "ci_low": float(lo), "ci_high": float(hi), "support_improvement": bool(support),
            })
    pairs = pd.DataFrame(rows)
    pairs.to_csv(OUT / "paired_bootstrap.csv", index=False, encoding="utf-8")
    print(single.pivot(index="run", columns="metric", values="value").round(4).to_string())
    print("\n", pairs[["baseline", "candidate", "metric", "delta_candidate_minus_baseline", "ci_low", "ci_high", "support_improvement"]].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
