"""Compare published curl summaries and new OOF predictions on a common endpoint."""
import numpy as np
import pandas as pd

from . import config as C
from .ablate import MODES, OUT
from .data import Cache, load_rep_table
from .metrics import confusion_counts, classification_from_cm

HISTORY = C.PKG_ROOT.parents[1] / "工程文档/1. 软件部分/SmartMuscle-source/training/bench/results.csv"
STATS = ["ref", "pred", "tp100", "tp500", "err500"]


def historical(meta):
    # miss_min / false_min are measured at 100 ms, each recording lasts 6 min.
    raw = pd.read_csv(HISTORY)
    assert set(raw.boundary) == {"ecc_start"}
    curl = meta[meta.exercise == "curl"].set_index("subject")
    rows = []
    for code, mode in zip("ABCDEFG", MODES):
        part = raw[raw.model == code].set_index("subject")
        detail = part.loc[curl.index]
        n = curl.reps
        tp = n - np.rint(detail.miss_min * 6)
        pred = tp + np.rint(detail.false_min * 6)
        count = detail.matched500
        assert np.allclose(2 * tp / (n + pred), detail.F1_100)
        assert np.all((0 <= tp) & (tp <= count) & (count <= np.minimum(n, pred)))
        err = detail.MAE500_ms.fillna(0) * count
        assert count.sum() == part.loc["ALL", "matched500"]
        if count.sum():
            assert np.isclose(err.sum()/count.sum(), part.loc["ALL", "MAE500_ms"])
        assert np.isclose(2*tp.sum()/(n+pred).sum(), part.loc["ALL", "F1_100"])
        rows.append(pd.DataFrame(dict(subject=n.index, exercise="curl", model=mode,
                                      ref=n, pred=pred, tp100=tp, tp500=count, err500=err)))
    return pd.concat(rows, ignore_index=True)


def match(ref, pred):
    # The ±500 ms neighborhoods of reference eccentric onsets do not overlap.
    # Thus independent nearest neighbors give maximum cardinality and minimum error.
    ref, pred = np.asarray(ref), np.asarray(pred)
    if np.any(np.diff(ref) <= 1000):
        raise ValueError("Overlapping reference neighborhoods")
    dist = np.abs(ref[:, None] - pred).min(axis=1, initial=np.inf)
    hits = dist <= 500
    return len(ref), len(pred), (dist <= 100).sum(), hits.sum(), dist[hits].sum()


def metrics(counts):
    n, p, t, m, err = np.moveaxis(counts, -1, 0)
    return dict(f1_100=2*t/(n+p), mae500_ms=np.divide(err, m,
                out=np.full_like(err, np.nan, dtype=float), where=m > 0),
                penalized_ms=(err + 500*(n-m))/n)


def percentile(x):
    x = np.asarray(x)
    return np.percentile(x[np.isfinite(x)], [2.5, 97.5]) if np.isfinite(x).any() else (np.nan, np.nan)


def summarize(df, source):
    rng = np.random.default_rng(C.SEED)
    draws = rng.integers(0, len(C.SUBJECTS), size=(10000, len(C.SUBJECTS)))
    stats, rows, comparisons = {}, [], []
    for model, group in df.groupby("model"):
        by_id = group.groupby("subject")[STATS].sum().loc[C.SUBJECTS].to_numpy(float)
        total = by_id.sum(0)
        point, samples = metrics(total), metrics(by_id[draws].sum(1))
        stats[model] = point, samples
        row = dict(source=source, model=model, **dict(zip(STATS, total)), **point)
        row.update(fn100=total[0]-total[2], fp100=total[1]-total[2])
        for k, sample in samples.items():
            row[k+"_low"], row[k+"_high"] = percentile(sample)
        rows.append(row)
    for base, alt in [("EI","EIF"), ("residual","mstcn"), ("cross_aug","qca_sup")]:
        if base not in stats:
            continue
        a, sa = stats[base]
        b, sb = stats[alt]
        for k in a:
            diff = sb[k]-sa[k]
            lo, hi = percentile(diff)
            comparisons.append(dict(source=source, base=base, alt=alt, metric=k,
                                    delta=b[k]-a[k], low=lo, high=hi))
            if k != "f1_100":
                lo, hi = percentile(-100*diff/sa[k])
                comparisons.append(dict(source=source, base=base, alt=alt, metric=k+"_reduction_pct",
                                        delta=100*(1-b[k]/a[k]), low=lo, high=hi))
    return rows, comparisons


def main():
    cache = Cache()
    hist = historical(cache.meta)
    reps = load_rep_table().groupby(["subject", "exercise"])
    preds = dict(np.load(OUT / "oof.npz"))
    for path in (C.RESULTS_DIR / "predictions").glob("*_oof_clean.npy"):
        preds[path.name.split("_oof")[0]] = np.load(path)
    rows, frames = [], []
    for model, pred in preds.items():
        assert pred.shape == cache.label.shape and np.isin(pred, [0, 1, 2]).all()
        cm = confusion_counts(cache.label.ravel(), pred.ravel())
        frames.append(dict(model=model, macro_f1=classification_from_cm(cm)["macro_f1"]))
        for r in cache.meta.itertuples():
            truth = reps.get_group((r.subject, r.exercise)).ecc_start_ms.to_numpy()
            y = pred[r.index]
            # First completed bin classified as eccentric, including rest -> eccentric.
            end_ms = (np.flatnonzero((y == 2) & (np.r_[-1, y[:-1]] != 2)) + 1) * C.BIN_MS
            rows.append(dict(subject=r.subject, exercise=r.exercise, model=model,
                             **dict(zip(STATS, match(truth.astype(float), end_ms)))))
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "event_sessions.csv", index=False)
    hist.to_csv(OUT / "legacy_sessions.csv", index=False)
    summary, pairs = [], []
    for label, part in [("legacy_curl", hist), ("oof_curl", df[df.exercise == "curl"]), ("oof_all", df)]:
        table, contrasts = summarize(part, label)
        summary.extend(table)
        pairs.extend(contrasts)
    pd.DataFrame(summary).to_csv(OUT / "events.csv", index=False)
    pd.DataFrame(pairs).to_csv(OUT / "paired.csv", index=False)
    pd.DataFrame(frames).to_csv(OUT / "frames.csv", index=False)
    print(pd.DataFrame(pairs).query("base == 'EI'").to_string(index=False))


if __name__ == "__main__":
    main()
