"""Build the leak-free-at-evaluation 100 ms tensor cache from the raw CSVs."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C


def load_rep_table() -> pd.DataFrame:
    df = pd.read_csv(C.REP_CSV)
    df["flag"] = df["flag"].astype(bool)
    return df


def session_path(subject: str, exercise: str) -> Path:
    return C.RAW_ROOT / "五动作_时序与标签" / exercise / subject


def _features_and_label(subject: str, exercise: str, reps: pd.DataFrame):
    path = session_path(subject, exercise)
    emg = pd.read_csv(path / "emg.csv", usecols=["emg_uV"])["emg_uV"].to_numpy(
        dtype=np.float32
    )
    imu = pd.read_csv(path / "imu.csv").iloc[:, 1:].to_numpy(dtype=np.float32)
    flex = pd.read_csv(path / "flex.csv", usecols=["flex_adc"])["flex_adc"].to_numpy(
        dtype=np.float32
    )
    assert emg.size == C.N_STEPS * 50, emg.shape
    assert imu.shape == (C.N_STEPS * 10, 9), imu.shape
    assert flex.size == C.N_STEPS * 5, flex.shape

    e = emg.reshape(C.N_STEPS, 50)
    e_rms = np.sqrt((e * e).mean(axis=1))
    e_mav = np.abs(e).mean(axis=1)
    # Sign changes of the (purely AC) EMG signal in each bin.
    e_zcr = (e[:, 1:] * e[:, :-1] < 0).mean(axis=1).astype(np.float32)
    emg_f = np.stack([np.log1p(e_rms), np.log1p(e_mav), e_zcr], axis=1)

    a = imu.reshape(C.N_STEPS, 10, 9)
    gyro = a[:, :, 3:6].mean(axis=1)
    gyro_mag = np.linalg.norm(gyro, axis=1)
    gyro_rms = np.sqrt((a[:, :, 3:6] ** 2).sum(axis=2).mean(axis=1))
    acc = a[:, :, 0:3].mean(axis=1)
    imu_f = np.column_stack([gyro, gyro_mag, gyro_rms, acc])

    f = flex.reshape(C.N_STEPS, 5).mean(axis=1)
    f_delta = np.diff(f, prepend=f[0]) / 1e4
    flex_f = np.column_stack([f, f_delta])
    assert emg_f.shape == (C.N_STEPS, 3) and imu_f.shape == (C.N_STEPS, 8)
    assert flex_f.shape == (C.N_STEPS, 2)

    t = np.arange(1, C.N_STEPS + 1) * C.BIN_MS
    y = np.zeros(C.N_STEPS, dtype=np.int8)
    for r in reps.itertuples(index=False):
        y[(t > r.start_ms) & (t <= r.ecc_start_ms)] = 1
        y[(t > r.ecc_start_ms) & (t <= r.pause_start_ms)] = 2
    out = {
        "emg": emg_f.astype(np.float32),
        "imu": imu_f.astype(np.float32),
        "flex": flex_f.astype(np.float32),
        "label": y,
    }
    assert all(np.isfinite(v).all() for v in out.values())
    return out


def build_cache(cache_dir: Path | None = None, force: bool = False) -> Path:
    cache_dir = Path(cache_dir or C.CACHE_DIR)
    cache_dir.mkdir(parents=True, exist_ok=True)
    done = cache_dir / "DONE.json"
    if done.exists() and not force:
        print(f"cache already present: {done}")
        return cache_dir
    reps = load_rep_table()
    n = len(C.SUBJECTS) * len(C.EXERCISES)
    arrays = {
        "emg": np.empty((n, C.N_STEPS, 3), np.float32),
        "imu": np.empty((n, C.N_STEPS, 8), np.float32),
        "flex": np.empty((n, C.N_STEPS, 2), np.float32),
        "label": np.empty((n, C.N_STEPS), np.int8),
    }
    meta = []
    t0 = time.time()
    for si, subject in enumerate(C.SUBJECTS):
        for ei, exercise in enumerate(C.EXERCISES):
            idx = si * len(C.EXERCISES) + ei
            one = reps[(reps.subject == subject) & (reps.exercise == exercise)]
            if one.empty:
                raise ValueError(f"no reps for {subject}/{exercise}")
            out = _features_and_label(subject, exercise, one)
            for k in arrays:
                arrays[k][idx] = out[k]
            meta.append(
                {
                    "index": idx,
                    "subject": subject,
                    "exercise": exercise,
                    "fold": si % C.N_FOLDS,
                    "reps": int(len(one)),
                    "flagged_reps": int(one.flag.sum()),
                }
            )
            if (idx + 1) % 10 == 0:
                print(
                    f"built {idx + 1}/{n} in {time.time() - t0:.1f}s", flush=True
                )
    for k, v in arrays.items():
        np.save(cache_dir / f"{k}.npy", v)
    meta_df = pd.DataFrame(meta)
    meta_df.to_csv(cache_dir / "meta.csv", index=False)
    info = {
        "version": 1,
        "rows": n,
        "steps": C.N_STEPS,
        "bin_ms": C.BIN_MS,
        "features": C.ALL_FEATURES,
        "class_names": C.CLASS_NAMES,
        "fold_rule": "subject_index(sorted) % 5; all five exercises of a subject stay in one fold",
        "label_rule": "rest=0; planned concentric (start,ecc_start]=1; planned eccentric (ecc_start,pause_start]=2; bottom pause and between-rep intervals are rest",
        "source": "05_训练数据与评估/五动作成品数据与评估",
        "built_seconds": round(time.time() - t0, 2),
    }
    (cache_dir / "meta.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    done.write_text(json.dumps({"ok": True}), encoding="utf-8")
    return cache_dir


class Cache:
    def __init__(self, path: Path | None = None):
        self.dir = Path(path or C.CACHE_DIR)
        self.emg = np.load(self.dir / "emg.npy", mmap_mode="r")
        self.imu = np.load(self.dir / "imu.npy", mmap_mode="r")
        self.flex = np.load(self.dir / "flex.npy", mmap_mode="r")
        self.label = np.load(self.dir / "label.npy", mmap_mode="r")
        self.meta = pd.read_csv(self.dir / "meta.csv")
        self.meta_json = json.loads((self.dir / "meta.json").read_text("utf-8"))

    def modality_arrays(self):
        return {"emg": self.emg, "imu": self.imu, "flex": self.flex}

    def all_features(self, idx: int) -> np.ndarray:
        return np.concatenate(
            [self.emg[idx], self.imu[idx], self.flex[idx]], axis=1
        ).astype(np.float32)

    def fold_indices(self, fold: int):
        test = self.meta.index[self.meta.fold == fold].to_numpy()
        train = self.meta.index[self.meta.fold != fold].to_numpy()
        return train, test


def feature_stats(cache: Cache, train_idx: np.ndarray):
    """Per-channel mean/std from training subjects only (never from held-out subjects)."""
    sums = np.zeros(len(C.ALL_FEATURES), np.float64)
    sq = np.zeros(len(C.ALL_FEATURES), np.float64)
    count = 0
    for i in train_idx:
        x = cache.all_features(int(i)).astype(np.float64)
        sums += x.sum(axis=0)
        sq += (x * x).sum(axis=0)
        count += len(x)
    mean = sums / count
    std = np.sqrt(np.maximum(sq / count - mean * mean, 1e-8))
    return mean.astype(np.float32), std.astype(np.float32)


def standardize_all(cache: Cache, mean, std):
    """Return float32 standardized arrays per modality and clipped to [-6, 6]."""
    out = {}
    for key, arr in cache.modality_arrays().items():
        sl = C.MODALITY_SLICES[key]
        out[key] = np.clip((arr - mean[sl]) / std[sl], -6, 6).astype(np.float32)
    return out


def reference_boundaries(y: np.ndarray) -> np.ndarray:
    """Boundary indices (0-based positions in the 100 ms grid) of a class sequence."""
    return (np.flatnonzero(y[1:] != y[:-1]) + 1).astype(np.int32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", default=str(C.CACHE_DIR))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    build_cache(Path(args.cache_dir), args.force)


if __name__ == "__main__":
    main()
