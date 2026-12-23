"""Forecast one Borg rating per set from the first five planned repetitions."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer

from . import config as C
from .data import load_rep_table

KEY = ["subject", "exercise", "set"]
OUT = C.RESULTS_DIR / "validation"


def prefix_features(reps):
    rows = []
    for key, group in reps.groupby(KEY):
        group = group.sort_values("rep")
        if group.rep.tolist()[:5] != [1, 2, 3, 4, 5] or len(group) <= 5:
            raise ValueError(f"Invalid forecast horizon: {key}")
        # Do not replace an excluded repetition by a later one.
        front = group.iloc[:5]
        valid = front.loc[~front.flag]
        if len(valid) < 4:
            raise ValueError(f"Insufficient prefix: {key}")
        row = dict(zip(KEY, key))
        for name in ("MDF", "RMS", "gyro", "flex", "period"):
            v = valid[name].to_numpy()
            row[name+"_mean"] = v.mean()
            row[name+"_change"] = v[-2:].mean()/v[:2].mean() - 1
        rows.append(row)
    return pd.DataFrame(rows)


def predict(df, features):
    pred = np.full(len(df), np.nan)
    for subject in C.SUBJECTS:
        test = (df.subject == subject).to_numpy()
        model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=10))
        model.fit(features[~test], df.rpe[~test])
        pred[test] = model.predict(features[test])
    assert np.isfinite(pred).all()
    return pred


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    x = prefix_features(load_rep_table())
    labels = pd.read_csv(C.RAW_ROOT / "五动作_时序与标签/set_rpe.csv")
    df = x.merge(labels[KEY+["rpe_borg_6_20"]], on=KEY, validate="1:1")
    df = df.rename(columns={"rpe_borg_6_20": "rpe"}).sort_values(KEY).reset_index(drop=True)
    assert len(df) == 300 and df.rpe.between(6, 20).all()
    assert all(g.set.tolist() == [1,2,3] for _, g in df.groupby(KEY[:2]))
    df["previous"] = df.groupby(KEY[:2]).rpe.shift()
    protocol = pd.get_dummies(df[["exercise","set"]].astype(str), dtype=float)
    sensors = df[x.columns.difference(KEY)]
    output = df[KEY+["rpe","previous"]].copy()
    for history in (False, True):
        info = protocol.assign(previous=df.previous) if history else protocol
        tag = "history" if history else "protocol"
        output[tag] = predict(df, info)
        output[tag+"_prefix"] = predict(df, pd.concat([info, sensors], axis=1))
    output.to_csv(OUT / "early_rpe_oof.csv", index=False)
    rng = np.random.default_rng(C.SEED)
    draws = rng.integers(0, 20, size=(10000, 20))
    rows = []
    for scope, data in [("all", output), ("sets_2_3", output[output.set > 1])]:
        errors = data.iloc[:, 5:].sub(data.rpe, axis=0).abs().groupby(data.subject).mean().loc[C.SUBJECTS]
        for name in ("protocol","history"):
            errors[name+"_sensor_increment"] = errors[name+"_prefix"] - errors[name]
        errors["history_increment"] = errors.history - errors.protocol
        for name, values in errors.items():
            low, high = np.percentile(values.to_numpy()[draws].mean(1), [2.5,97.5])
            rows.append(dict(scope=scope, n=len(data), metric=name, mae_or_delta=values.mean(),
                             low=low, high=high))
    table = pd.DataFrame(rows)
    print(table.to_string(index=False))
    table.to_csv(OUT / "early_rpe.csv", index=False)


if __name__ == "__main__":
    main()
