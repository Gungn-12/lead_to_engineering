"""Replicate the EI vs EIF contrast without selecting a favorable training seed."""
import numpy as np
import pandas as pd
import torch

from . import config as C
from .ablate import OUT, mask_for, train
from .data import Cache, feature_stats, standardize_all, load_rep_table
from .validate_events import STATS, match, summarize


def replicate(cache, device, seed):
    y = torch.tensor(cache.label, device=device, dtype=torch.long)
    out = {mode: np.full(y.shape, -1, np.int8) for mode in ("EI", "EIF")}
    for fold in range(C.N_FOLDS):
        tr, te = cache.fold_indices(fold)
        inputs = standardize_all(cache, *feature_stats(cache, tr))
        x = torch.tensor(np.concatenate(list(inputs.values()), axis=2), device=device)
        for mode in out:
            masked = x * x.new_tensor(mask_for(mode))
            net = train(masked, y, tr, seed + fold)
            with torch.no_grad():
                out[mode][te] = net(masked[te]).argmax(1).cpu().numpy()
        print(seed, fold, flush=True)
    assert all((p >= 0).all() for p in out.values())
    return out


def main():
    cache = Cache()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.backends.cudnn.deterministic = True
    refs = load_rep_table().groupby(["subject", "exercise"])
    rows = []
    for seed in [C.SEED, C.SEED + 100, C.SEED + 200]:
        if seed == C.SEED:
            archive = np.load(OUT / "oof.npz")
            preds = {k:archive[k] for k in ("EI","EIF")}
        else:
            preds = replicate(cache, device, seed)
            np.savez_compressed(OUT / f"sensitivity_{seed}.npz", **preds)
        records = []
        for mode, pred in preds.items():
            for r in cache.meta.itertuples():
                truth = refs.get_group((r.subject, r.exercise)).ecc_start_ms.to_numpy(float)
                y = pred[r.index]
                t = (np.flatnonzero((y == 2) & (np.r_[-1, y[:-1]] != 2)) + 1) * C.BIN_MS
                records.append(dict(subject=r.subject, exercise=r.exercise, model=mode,
                                    **dict(zip(STATS, match(truth, t)))))
        df = pd.DataFrame(records)
        for scope in ["all", *C.EXERCISES]:
            table, pairs = summarize(df if scope == "all" else df[df.exercise == scope], scope)
            values = {r["model"]:r for r in table}
            improvement = next(p for p in pairs if p["metric"] == "mae500_ms_reduction_pct")
            rows.append(dict(seed=seed, scope=scope, EI=values["EI"]["mae500_ms"],
                             EIF=values["EIF"]["mae500_ms"], pct=improvement["delta"],
                             low=improvement["low"], high=improvement["high"],
                             f1_change=values["EIF"]["f1_100"]-values["EI"]["f1_100"]))
    result = pd.DataFrame(rows)
    result.to_csv(OUT / "sensitivity.csv", index=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
