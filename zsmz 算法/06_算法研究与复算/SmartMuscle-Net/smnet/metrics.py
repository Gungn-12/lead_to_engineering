"""Segmentation / boundary metrics and subject-level cluster bootstrap helpers."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from .data import reference_boundaries


def confusion_counts(y_true: np.ndarray, y_pred: np.ndarray) -> np.ndarray:
    """3 x 3 confusion matrix (rows truth, columns prediction), pure NumPy."""
    cm = np.zeros((3, 3), dtype=np.int64)
    idx = y_true.astype(np.int64) * 3 + y_pred.astype(np.int64)
    cm.ravel()[:] = np.bincount(idx, minlength=9)
    return cm


def classification_from_cm(cm: np.ndarray):
    cm = np.asarray(cm, dtype=np.float64)
    tp = np.diag(cm)
    fp = cm.sum(axis=0) - tp
    fn = cm.sum(axis=1) - tp
    f1 = np.divide(2 * tp, 2 * tp + fp + fn, out=np.zeros(3), where=(2 * tp + fp + fn) > 0)
    return {
        "accuracy": float(tp.sum() / cm.sum()),
        "macro_f1": float(f1.mean()),
        "f1_rest": float(f1[0]),
        "f1_concentric": float(f1[1]),
        "f1_eccentric": float(f1[2]),
        "precision_macro": float(
            np.mean(np.divide(tp, tp + fp, out=np.zeros(3), where=(tp + fp) > 0))
        ),
        "recall_macro": float(
            np.mean(np.divide(tp, tp + fn, out=np.zeros(3), where=(tp + fn) > 0))
        ),
        "n_windows": int(cm.sum()),
        "confusion": cm.astype(int).tolist(),
    }


def _transitions(y: np.ndarray):
    idx = reference_boundaries(y)
    types = [(int(y[i - 1]), int(y[i])) for i in idx]
    return idx, types


def boundary_counts(y_true: np.ndarray, y_pred: np.ndarray, tol_steps: int = 5) -> dict:
    """Type-aware one-to-one boundary matching at a tolerance (in 100 ms bins).

    Unmatched predicted boundaries are false positives, unmatched reference
    boundaries are false negatives. Only matched pairs of the same phase
    transition contribute to absolute timing error.
    """
    ref, rt = _transitions(y_true)
    pred, pt = _transitions(y_pred)
    tp = fp = fn = 0
    abs_err_sum = 0.0
    for typ in set(rt) | set(pt):
        r = ref[[i for i, t in enumerate(rt) if t == typ]]
        p = pred[[i for i, t in enumerate(pt) if t == typ]]
        if len(r) == 0 and len(p) == 0:
            continue
        pairs = []
        for ri, rv in enumerate(r):
            for pi, pv in enumerate(p):
                err = abs(int(pv) - int(rv))
                if err <= tol_steps:
                    pairs.append((err, ri, pi))
        pairs.sort(key=lambda x: (x[0], x[1], x[2]))
        used_r = set()
        used_p = set()
        matched = 0
        for err, ri, pi in pairs:
            if ri in used_r or pi in used_p:
                continue
            used_r.add(ri)
            used_p.add(pi)
            matched += 1
            abs_err_sum += err * C.BIN_MS
        tp += matched
        fp += len(p) - matched
        fn += len(r) - matched
    return {"tp": int(tp), "fp": int(fp), "fn": int(fn), "abs_err_ms_sum": float(abs_err_sum)}


def boundary_from_counts(tp: int, fp: int, fn: int, abs_err_sum: float):
    denom = 2 * tp + fp + fn
    return {
        "boundary_f1": float(2 * tp / denom) if denom else 0.0,
        "boundary_precision": float(tp / (tp + fp)) if tp + fp else 0.0,
        "boundary_recall": float(tp / (tp + fn)) if tp + fn else 0.0,
        "boundary_mae_ms": float(abs_err_sum / tp) if tp else float("nan"),
        "boundary_tp": int(tp),
        "boundary_fp": int(fp),
        "boundary_fn": int(fn),
    }


def evaluate_oof(cache, preds: np.ndarray, tolerances=(1, 2, 5)):
    """Compute pooled, per-subject and per-fold metrics for OOF label predictions.

    preds shape [N, N_STEPS] with integer class predictions.
    """
    meta = cache.meta.copy()
    y = np.asarray(cache.label)
    preds = np.asarray(preds)
    assert preds.shape == y.shape
    cm_all = np.zeros((3, 3), np.int64)
    b_all = {t: [0, 0, 0, 0.0] for t in tolerances}
    per_subject = []
    for si, subject in enumerate(C.SUBJECTS):
        idx = meta.index[meta.subject == subject].to_numpy()
        cm = np.zeros((3, 3), np.int64)
        bs = {t: [0, 0, 0, 0.0] for t in tolerances}
        for i in idx:
            cm += confusion_counts(y[i], preds[i])
            for t in tolerances:
                bc = boundary_counts(y[i], preds[i], t)
                for j, k in enumerate(("tp", "fp", "fn", "abs_err_ms_sum")):
                    bs[t][j] += bc[k]
        cm_all += cm
        row = {"subject": subject, **classification_from_cm(cm)}
        for t in tolerances:
            row[f"boundary_f1_{t * 100}ms"] = boundary_from_counts(*bs[t])["boundary_f1"]
            row[f"boundary_mae_{t * 100}ms"] = boundary_from_counts(*bs[t])["boundary_mae_ms"]
            for j, k in enumerate(("tp", "fp", "fn", "abs_err_ms_sum")):
                b_all[t][j] += bs[t][j]
        per_subject.append(row)
    overall = classification_from_cm(cm_all)
    for t in tolerances:
        m = boundary_from_counts(*b_all[t])
        overall[f"boundary_f1_{t * 100}ms"] = m["boundary_f1"]
        overall[f"boundary_precision_{t * 100}ms"] = m["boundary_precision"]
        overall[f"boundary_recall_{t * 100}ms"] = m["boundary_recall"]
        overall[f"boundary_mae_{t * 100}ms"] = m["boundary_mae_ms"]
    per_subject = pd.DataFrame(per_subject)
    return overall, per_subject


def per_fold_rows(cache, preds: np.ndarray):
    rows = []
    y = np.asarray(cache.label)
    for fold in range(C.N_FOLDS):
        idx = cache.meta.index[cache.meta.fold == fold].to_numpy()
        cm = np.zeros((3, 3), np.int64)
        b = [0, 0, 0, 0.0]
        for i in idx:
            cm += confusion_counts(y[i], preds[i])
            bc = boundary_counts(y[i], preds[i], 5)
            for j, k in enumerate(("tp", "fp", "fn", "abs_err_ms_sum")):
                b[j] += bc[k]
        row = {"fold": fold, "n_subjects": len(idx) // 5, **classification_from_cm(cm)}
        row["boundary_f1_500ms"] = boundary_from_counts(*b)["boundary_f1"]
        rows.append(row)
    return pd.DataFrame(rows)


def bootstrap_subject_metric(per_subject_values, rng=None, n_boot=5000):
    """Percentile CI by resampling subjects (the clusters) with replacement."""
    vals = np.asarray(per_subject_values, float)
    vals = vals[np.isfinite(vals)]
    rng = rng or np.random.default_rng(C.SEED)
    idx = rng.integers(0, len(vals), size=(n_boot, len(vals)))
    boot = vals[idx].mean(axis=1)
    return {
        "mean": float(vals.mean()),
        "ci_low": float(np.percentile(boot, 2.5)),
        "ci_high": float(np.percentile(boot, 97.5)),
    }
