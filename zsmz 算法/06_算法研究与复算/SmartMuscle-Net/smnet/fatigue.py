"""Group-level (n=300) RPE benchmark with subject-disjoint CV and cluster bootstrap.

The unit of observation is one set (20 subjects x 5 exercises x 3 sets).
Repeated repetitions/windows are aggregated inside a set and never treated as
independent fatigue labels.  RPE is a subjective rating, not an external
fatigue/criterion measure.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import (
    ExtraTreesRegressor,
    HistGradientBoostingRegressor,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

from . import config as C
from .data import load_rep_table


OUT = C.RESULTS_DIR / "fatigue"
METRIC_COLS = ["RMS", "MDF", "gyro", "flex", "period", "con_RMS", "ecc_RMS"]
DELTA_COLS = ["RMS", "MDF", "gyro", "flex", "period"]


def build_group_table() -> pd.DataFrame:
    rep = load_rep_table()
    groups = pd.read_csv(C.GROUP_CSV)
    records = []
    for (exercise, subject, set_), g in rep.groupby(["exercise", "subject", "set"], sort=False):
        clean = g[~g.flag].sort_values("rep")
        first = clean.head(3)
        last = clean.tail(3)
        rec = {"subject": subject, "exercise": exercise, "set": int(set_)}
        for m in METRIC_COLS:
            rec[f"{m}_mean"] = float(clean[m].mean())
        for m in DELTA_COLS:
            d = float(last[m].mean() - first[m].mean())
            rec[f"{m}_delta"] = d
            rec[f"{m}_rel_delta"] = d / (abs(float(first[m].mean())) + 1e-6)
        rec["n_valid"] = int(len(clean))
        rec["n_flagged"] = int(g.flag.sum())
        records.append(rec)
    feats = pd.DataFrame(records)
    table = groups[["subject", "exercise", "set", "rpe_borg_6_20"]].merge(
        feats, on=["subject", "exercise", "set"], how="left", validate="one_to_one"
    )
    assert len(table) == 300 and table.notna().all().all()
    table = table.sort_values(["subject", "exercise", "set"]).reset_index(drop=True)
    table["previous_rpe"] = (
        table.groupby(["subject", "exercise"])["rpe_borg_6_20"].shift(1)
    )
    # Confirmation against the packaged delta columns (which round to 5 decimals).
    f = lambda s: "".join(ch for ch in s if ch.isalpha())
    chk = []
    for k, row in table.iterrows():
        grow = groups[
            (groups.subject == row.subject)
            & (groups.exercise == row.exercise)
            & (groups["set"] == row["set"])
        ].iloc[0]
        for m in ["RMS", "MDF", "gyro", "period"]:
            chk.append(abs(row[f"{m}_delta"] - float(grow[f"delta_{m}"])))
    if max(chk) > 1e-4:
        raise AssertionError(f"derived deltas differ from packaged table: {max(chk)}")
    return table


def _design(table: pd.DataFrame, feature_set: str, train_mask: np.ndarray | None = None):
    ex = pd.get_dummies(table["exercise"], prefix="ex", drop_first=True, dtype=float)
    st = pd.get_dummies(table["set"], prefix="set", drop_first=True, dtype=float)
    static = pd.concat([ex, st], axis=1)
    sensor_cols = (
        [f"{m}_mean" for m in METRIC_COLS]
        + [f"{m}_delta" for m in DELTA_COLS]
        + [f"{m}_rel_delta" for m in DELTA_COLS]
        + ["n_valid"]
    )
    if feature_set == "protocol":
        cols = list(static.columns)
        return static[cols].astype(float).copy(), cols
    if feature_set == "protocol_history":
        X = static.copy()
        X["previous_rpe"] = table["previous_rpe"].astype(float)
        cols = list(X.columns)
        return X[cols].astype(float).copy(), cols
    cols = list(static.columns) + sensor_cols
    X = pd.concat([static, table[sensor_cols].astype(float)], axis=1)
    if feature_set == "history":
        X["previous_rpe"] = table["previous_rpe"].astype(float)
        cols = cols + ["previous_rpe"]
    elif feature_set != "sensor":
        raise ValueError(feature_set)
    return X[cols].copy(), cols


def _fit_ridge_inner(X: np.ndarray, y: np.ndarray, groups: np.ndarray):
    alphas = np.logspace(-2, 3, 11)
    cv = GroupKFold(n_splits=min(5, len(np.unique(groups))))
    best_alpha, best_mae = None, float("inf")
    for alpha in alphas:
        pred = np.zeros(len(y))
        for tr, va in cv.split(X, y, groups):
            m = Ridge(alpha=float(alpha)).fit(X[tr], y[tr])
            pred[va] = m.predict(X[va])
        mae = np.mean(np.abs(pred - y))
        if mae < best_mae:
            best_mae, best_alpha = mae, float(alpha)
    return Ridge(alpha=best_alpha).fit(X, y), best_alpha


def _model_names():
    names = ["dummy", "ridge", "random_forest", "extra_trees", "hist_gb"]
    try:
        import xgboost  # noqa: F401
        names.append("xgboost")
    except Exception:
        pass
    return names


def _new_model(name: str, seed: int, n_train: int, n_features: int):
    if name == "dummy":
        return DummyRegressor(strategy="mean")
    if name == "ridge":
        return None  # tuned separately with inner grouped CV
    if name == "random_forest":
        return RandomForestRegressor(
            n_estimators=500, min_samples_leaf=3, max_features=0.7,
            random_state=seed, n_jobs=1,
        )
    if name == "extra_trees":
        return ExtraTreesRegressor(
            n_estimators=500, min_samples_leaf=3, max_features=0.8,
            random_state=seed, n_jobs=1,
        )
    if name == "hist_gb":
        return HistGradientBoostingRegressor(
            max_iter=180, learning_rate=0.04, max_leaf_nodes=15,
            min_samples_leaf=12, l2_regularization=2.0, random_state=seed,
        )
    if name == "xgboost":
        from xgboost import XGBRegressor
        return XGBRegressor(
            n_estimators=300, max_depth=3, learning_rate=0.03, subsample=0.8,
            colsample_bytree=0.8, reg_lambda=2.0, min_child_weight=3,
            objective="reg:squarederror", random_state=seed, n_jobs=4,
            tree_method="hist",
        )
    raise ValueError(name)


def run_loso(table: pd.DataFrame, feature_sets=("protocol", "protocol_history", "sensor", "history"), model_names=None):
    subjects = np.asarray(sorted(table.subject.unique()))
    model_names = list(model_names) if model_names is not None else _model_names()
    print("available regressors:", model_names, flush=True)
    prediction_frames = []
    alpha_rows = []
    t0 = time.time()
    for fs in feature_sets:
        X, cols = _design(table, fs)
        y = table["rpe_borg_6_20"].to_numpy(float)
        for model_name in model_names:
            oof = np.zeros(len(table))
            for subject in subjects:
                va = (table.subject.to_numpy() == subject)
                tr = ~va
                # Impute with train median (previous_rpe is missing only for set 1)
                imp = SimpleImputer(strategy="median")
                scaler = StandardScaler()
                Xtr = imp.fit_transform(X.iloc[tr].to_numpy(float))
                Xv = imp.transform(X.iloc[va].to_numpy(float))
                Xtr = scaler.fit_transform(Xtr)
                Xv = scaler.transform(Xv)
                if model_name == "ridge":
                    m, alpha = _fit_ridge_inner(
                        Xtr, y[tr], table.loc[tr, "subject"].to_numpy()
                    )
                    alpha_rows.append(
                        {"feature_set": fs, "held_out_subject": subject, "alpha": alpha}
                    )
                else:
                    m = _new_model(model_name, C.SEED, int(tr.sum()), X.shape[1])
                    m.fit(Xtr, y[tr])
                oof[va] = m.predict(Xv)
            for i, row in table.reset_index(drop=True).iterrows():
                prediction_frames.append(
                    {"feature_set": fs, "model": model_name,
                     "subject": row.subject, "exercise": row.exercise,
                     "set": int(row["set"]), "rpe": float(row.rpe_borg_6_20),
                     "pred": float(oof[i])}
                )
            print(f"{fs:8s} {model_name:14s} done {time.time()-t0:.1f}s", flush=True)
    pred = pd.DataFrame(prediction_frames)
    alpha = pd.DataFrame(alpha_rows)
    return pred, alpha


def point_metrics(y, p):
    y = np.asarray(y, float)
    p = np.asarray(p, float)
    mae = float(np.mean(np.abs(y - p)))
    rmse = float(np.sqrt(np.mean((y - p) ** 2)))
    ss_res = float(np.sum((y - p) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = float(1 - ss_res / ss_tot) if ss_tot > 0 else float("nan")
    # With a constant prediction (Dummy mean) rank correlation is undefined.
    rho = float(spearmanr(y, p).statistic) if (len(y) > 2 and np.std(p) > 1e-12) else float("nan")
    return {"mae": mae, "rmse": rmse, "r2": r2, "spearman": rho,
            "within_1_point": float(np.mean(np.abs(y - p) <= 1.0)),
            "n_sets": int(len(y))}


def evaluate_predictions(pred: pd.DataFrame, n_boot: int = 4000, seed: int = C.SEED):
    rng = np.random.default_rng(seed)
    subjects = sorted(pred.subject.unique())
    # all model frames have the same row order, so one bootstrap index matrix applies
    # A single 300-row model frame defines row alignment for every model.
    base_row = pred[(pred.model == "dummy") & (pred.feature_set == "protocol")].reset_index(drop=True)
    subj_rows = [np.flatnonzero(base_row.subject.to_numpy() == s) for s in subjects]
    boot_rows = []
    for _ in range(n_boot):
        chosen = rng.integers(0, len(subjects), len(subjects))
        boot_rows.append(np.concatenate([subj_rows[i] for i in chosen]))
    rows = []
    metrics_out = {}
    for (fs, model), g in pred.groupby(["feature_set", "model"], sort=False):
        y = g.rpe.to_numpy(float)
        p = g.pred.to_numpy(float)
        m = point_metrics(y, p)
        if model == "dummy":
            # Fold-wise training means vary slightly, so the rank correlation of
            # this baseline is not a meaningful measure of predictive signal.
            m["spearman"] = float("nan")
        boot_mae, boot_rmse, boot_r2, boot_rho = [], [], [], []
        for idx in boot_rows:
            yy, pp = y[idx], p[idx]
            boot_mae.append(np.mean(np.abs(yy - pp)))
            boot_rmse.append(np.sqrt(np.mean((yy - pp) ** 2)))
            ss_tot = np.sum((yy - yy.mean()) ** 2)
            boot_r2.append(1 - np.sum((yy - pp) ** 2) / ss_tot if ss_tot > 0 else np.nan)
        row = {"feature_set": fs, "model": model, **m}
        row["mae_ci_low"], row["mae_ci_high"] = np.percentile(boot_mae, [2.5, 97.5])
        row["rmse_ci_low"], row["rmse_ci_high"] = np.percentile(boot_rmse, [2.5, 97.5])
        row["r2_ci_low"], row["r2_ci_high"] = np.nanpercentile(boot_r2, [2.5, 97.5])
        rows.append(row)
        metrics_out[(fs, model)] = (np.asarray(boot_mae), np.asarray(boot_rmse), np.asarray(boot_r2))
    table = pd.DataFrame(rows)
    # Pre-specified paired cluster comparisons (same resampled subjects).
    comparisons = []
    specs = [
        ("protocol", "ridge", "sensor", "ridge"),
        ("protocol", "ridge", "protocol_history", "ridge"),
        ("protocol_history", "ridge", "history", "ridge"),
        ("sensor", "ridge", "history", "ridge"),
        ("protocol", "ridge", "history", "ridge"),
        ("history", "ridge", "history", "hist_gb"),
        ("history", "ridge", "history", "random_forest"),
        ("sensor", "ridge", "sensor", "set_tcn"),
        ("history", "ridge", "history", "set_tcn"),
        ("sensor", "set_tcn", "sensor", "patchtst_mini"),
        ("history", "set_tcn", "history", "patchtst_mini"),
    ]
    for a, b, c, d in specs:
        if (a, b) not in metrics_out or (c, d) not in metrics_out:
            continue
        ga = pred[(pred.feature_set == a) & (pred.model == b)].reset_index(drop=True)
        gb = pred[(pred.feature_set == c) & (pred.model == d)].reset_index(drop=True)
        # paired error arrays aligned by original row order
        ea = np.abs(ga.rpe.to_numpy() - ga.pred.to_numpy())
        eb = np.abs(gb.rpe.to_numpy() - gb.pred.to_numpy())
        boot = np.asarray([eb[idx].mean() - ea[idx].mean() for idx in boot_rows])
        comparisons.append({
            "model_a": f"{a}/{b}", "model_b": f"{c}/{d}",
            "mae_a": point_metrics(ga.rpe, ga.pred)["mae"],
            "mae_b": point_metrics(gb.rpe, gb.pred)["mae"],
            "delta_mae_b_minus_a": float(np.mean(eb) - np.mean(ea)),
            "delta_ci_low": float(np.percentile(boot, 2.5)),
            "delta_ci_high": float(np.percentile(boot, 97.5)),
            "negative_means_b_better": bool(np.percentile(boot, 97.5) < 0),
        })
    return table, pd.DataFrame(comparisons)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-boot", type=int, default=4000)
    ap.add_argument("--force-train", action="store_true")
    ap.add_argument("--only-models", default="", help="comma-separated model subset to run and append")
    ap.add_argument("--feature-sets", default="", help="comma-separated subset, e.g. protocol_history")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    table = build_group_table()
    table.to_csv(OUT / "group_table.csv", index=False, encoding="utf-8")
    if (OUT / "oof_predictions.csv").exists() and not args.force_train:
        pred = pd.read_csv(OUT / "oof_predictions.csv")
        print("reusing", OUT / "oof_predictions.csv")
        if args.only_models or args.feature_sets:
            names = [x.strip() for x in args.only_models.split(",") if x.strip()] or _model_names()
            fss = [x.strip() for x in args.feature_sets.split(",") if x.strip()] or ["protocol", "sensor", "history"]
            new_pred, new_alpha = run_loso(table, feature_sets=fss, model_names=names)
            pred = pd.concat([pred, new_pred], ignore_index=True).drop_duplicates(
                ["feature_set", "model", "subject", "exercise", "set"], keep="last"
            )
            pred.to_csv(OUT / "oof_predictions.csv", index=False, encoding="utf-8")
            if not new_alpha.empty:
                old_alpha = pd.read_csv(OUT / "ridge_alpha_by_fold.csv")
                pd.concat([old_alpha, new_alpha], ignore_index=True).drop_duplicates(
                    ["feature_set", "held_out_subject"], keep="last"
                ).to_csv(OUT / "ridge_alpha_by_fold.csv", index=False, encoding="utf-8")
    else:
        fss = [x.strip() for x in args.feature_sets.split(",") if x.strip()] or None
        pred, alpha = run_loso(table, feature_sets=fss) if fss else run_loso(table)
        pred.to_csv(OUT / "oof_predictions.csv", index=False, encoding="utf-8")
        alpha.to_csv(OUT / "ridge_alpha_by_fold.csv", index=False, encoding="utf-8")
    metrics, comparisons = evaluate_predictions(pred, n_boot=args.n_boot)
    metrics.to_csv(OUT / "metrics.csv", index=False, encoding="utf-8")
    comparisons.to_csv(OUT / "comparisons.csv", index=False, encoding="utf-8")
    # Supplementary per-exercise errors for the primary ridge models.
    by_ex_rows = []
    for fs in ["protocol", "protocol_history", "sensor", "history"]:
        g = pred[(pred.feature_set == fs) & (pred.model == "ridge")]
        for ex, ge in g.groupby("exercise"):
            by_ex_rows.append({"feature_set": fs, "model": "ridge", "exercise": ex,
                               **point_metrics(ge.rpe, ge.pred)})
    pd.DataFrame(by_ex_rows).to_csv(OUT / "ridge_by_exercise.csv", index=False, encoding="utf-8")
    summary = {
        "n_groups": int(len(table)),
        "n_subjects": int(table.subject.nunique()),
        "n_exercises": int(table.exercise.nunique()),
        "sets_per_subject_exercise": 3,
        "target": "group-end Borg RPE 6-20",
        "split": "leave-one-subject-out, 20 folds; all 15 sets of a held-out subject are test",
        "feature_sets": {
            "protocol": "exercise and set one-hot only; no sensor values",
            "protocol_history": "protocol + previous set RPE only; no sensor values",
            "sensor": "protocol + per-set sensor summary, last3-first3 deltas and relative deltas; no RPE history",
            "history": "sensor + previous set RPE within the same subject/exercise (missing for set 1, train-median imputed)",
        },
        "bootstrap": f"{args.n_boot} resamples of the 20 subjects; 95% percentile intervals",
        "available_models": _model_names(),
        "n_boot": args.n_boot,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(metrics.sort_values(["feature_set", "mae"]).to_string(index=False))
    print("\nPAIRED COMPARISONS\n", comparisons.to_string(index=False))


if __name__ == "__main__":
    main()
