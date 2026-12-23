"""Exploratory set-level neural baselines: light TCN and PatchTST-inspired tiny encoder.

Each input is the ordered sequence of clean repetitions in ONE set; one target
(that set's end-of-set Borg RPE) is predicted.  Windows/repetitions are never
treated as independent labels.  Only 300 sets from 20 subjects are available,
so this is deliberately a small, clearly exploratory experiment.
"""

from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd
import torch
from torch import nn
import torch.nn.functional as F

from . import config as C
from .data import load_rep_table
from .fatigue import (
    DELTA_COLS,
    METRIC_COLS,
    OUT,
    build_group_table,
    evaluate_predictions,
    point_metrics,
)
from .models import CausalResidualBlock


MAX_REPS = 12
N_SEEDS = 3
EPOCHS = {"set_tcn": 160, "patchtst_mini": 220}
SEQUENCE_COLS = METRIC_COLS


class LightSetTCN(nn.Module):
    def __init__(self, in_dim=7, static_dim=6, d=32, dropout=0.15):
        super().__init__()
        self.in_proj = nn.Conv1d(in_dim, d, 1)
        self.blocks = nn.ModuleList([CausalResidualBlock(d, x, dropout) for x in (1, 2, 4)])
        self.head = nn.Sequential(
            nn.Linear(d + static_dim, d),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(d, 1),
        )

    def forward(self, x, mask, static):
        h = self.in_proj(x.transpose(1, 2))
        for block in self.blocks:
            h = block(h)
        m = mask.to(h.dtype).unsqueeze(1)
        pooled = (h * m).sum(dim=2) / m.sum(dim=2).clamp_min(1)
        return self.head(torch.cat([pooled, static], dim=1)).squeeze(-1)


class PatchTSTInspiredSetEncoder(nn.Module):
    """Small transformer over repetition patches (not an exact PatchTST reproduction)."""

    def __init__(
        self, in_dim=7, static_dim=6, d=32, patch_len=3, stride=2,
        heads=4, n_layers=2, dropout=0.2,
    ):
        super().__init__()
        self.patch_len = patch_len
        self.stride = stride
        self.n_patches = (MAX_REPS - patch_len) // stride + 1
        self.patch = nn.Linear(patch_len * in_dim, d)
        self.pos = nn.Parameter(torch.zeros(1, self.n_patches, d))
        layer = nn.TransformerEncoderLayer(
            d_model=d, nhead=heads, dim_feedforward=d * 2, dropout=dropout,
            activation="gelu", batch_first=True, norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=n_layers, enable_nested_tensor=False)
        self.norm = nn.LayerNorm(d)
        self.head = nn.Sequential(
            nn.Linear(d + static_dim, d), nn.GELU(), nn.Dropout(dropout), nn.Linear(d, 1)
        )

    def forward(self, x, mask, static):
        # x [B,L,F] already zero-padded. Build sliding patches.
        B, L, Fdim = x.shape
        pieces = []
        valid = []
        for start in range(0, L - self.patch_len + 1, self.stride):
            pieces.append(x[:, start : start + self.patch_len, :].reshape(B, -1))
            # A patch is valid if its first repetition exists (partial last patch
            # contains zero-padded missing repetitions but still has real signal).
            valid.append(mask[:, start])
            if len(pieces) >= self.n_patches:
                break
        emb = self.patch(torch.stack(pieces, dim=1)) + self.pos
        valid = torch.stack(valid, dim=1)
        enc = self.encoder(emb, src_key_padding_mask=~valid)
        v = valid.to(enc.dtype).unsqueeze(-1)
        pooled = (enc * v).sum(1) / v.sum(1).clamp_min(1)
        return self.head(torch.cat([self.norm(pooled), static], dim=1)).squeeze(-1)


def build_sequences(table):
    rep = load_rep_table()
    seqs, masks, lengths = [], [], []
    for r in table.itertuples(index=False):
        g = rep[
            (rep.subject == r.subject) & (rep.exercise == r.exercise) & (rep["set"] == r.set) & (~rep.flag)
        ].sort_values("rep")
        arr = g[SEQUENCE_COLS].to_numpy(np.float32)
        n = len(arr)
        if n > MAX_REPS:
            raise AssertionError((n, r))
        pad = np.zeros((MAX_REPS, len(SEQUENCE_COLS)), np.float32)
        pad[:n] = arr
        m = np.zeros(MAX_REPS, bool)
        m[:n] = True
        seqs.append(pad)
        masks.append(m)
        lengths.append(n)
    X = np.stack(seqs)
    M = np.stack(masks)
    static = pd.concat(
        [pd.get_dummies(table.exercise, prefix="ex", drop_first=True, dtype=float),
         pd.get_dummies(table["set"], prefix="set", drop_first=True, dtype=float)],
        axis=1,
    )
    return X, M, static, np.asarray(lengths)


def _fit_one(arch, Xtr, Mtr, Str, ytr, Xv, Mv, Sv, seed, epochs, device="cpu"):
    torch.manual_seed(seed)
    np.random.seed(seed)
    torch.set_num_threads(4)
    static_dim = Str.shape[1]
    if arch == "set_tcn":
        model = LightSetTCN(static_dim=static_dim)
    else:
        model = PatchTSTInspiredSetEncoder(static_dim=static_dim)
    model = model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=(0.003 if arch == "set_tcn" else 0.0015),
                            weight_decay=(0.03 if arch == "set_tcn" else 0.05))
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs, eta_min=1e-4)
    Xt = torch.from_numpy(Xtr).to(device); Mt = torch.from_numpy(Mtr).to(device); St = torch.from_numpy(Str).to(device)
    yt = torch.from_numpy(ytr).to(device)
    Xvt = torch.from_numpy(Xv).to(device); Mvt = torch.from_numpy(Mv).to(device); Svt = torch.from_numpy(Sv).to(device)
    model.train()
    for _ in range(epochs):
        opt.zero_grad()
        pred = model(Xt, Mt, St)
        loss = F.mse_loss(pred, yt)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        opt.step()
        sched.step()
    model.eval()
    with torch.no_grad():
        return model(Xvt, Mvt, Svt).cpu().numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=N_SEEDS)
    ap.add_argument("--epochs", type=int, default=0, help="0 uses per-architecture defaults")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()
    out_csv = OUT / "neural_oof_predictions.csv"
    if out_csv.exists() and not args.force:
        print("reuse", out_csv)
        neural = pd.read_csv(out_csv)
    else:
        table = build_group_table().reset_index(drop=True)
        X, M, static, lengths = build_sequences(table)
        print("sequences", X.shape, "length range", int(lengths.min()), int(lengths.max()))
        y = table.rpe_borg_6_20.to_numpy(float)
        records = []
        t0 = time.time()
        for fs in ["sensor", "history"]:
            for arch in ["set_tcn", "patchtst_mini"]:
                for subject in C.SUBJECTS:
                    va = (table.subject.to_numpy() == subject)
                    tr = ~va
                    # Fold-only normalisation: valid timesteps of training subjects.
                    valid_tr = X[tr][M[tr]]
                    fmean = valid_tr.mean(0); fstd = valid_tr.std(0) + 1e-6
                    Xtr = ((X[tr] - fmean) / fstd) * M[tr, :, None]
                    Xv = ((X[va] - fmean) / fstd) * M[va, :, None]
                    # Static protocol features are kept on their 0/1 scale; add
                    # prior RPE only in the history variant (median impute from train).
                    Str = static.iloc[tr].to_numpy(np.float32)
                    Sv = static.iloc[va].to_numpy(np.float32)
                    if fs == "history":
                        prev = table.previous_rpe.to_numpy(float)
                        med = np.nanmedian(prev[tr])
                        ptrain = np.where(np.isnan(prev[tr]), med, prev[tr])
                        pvalid = np.where(np.isnan(prev[va]), med, prev[va])
                        pm, ps = float(ptrain.mean()), float(ptrain.std() + 1e-6)
                        Str = np.column_stack([Str, (ptrain - pm) / ps]).astype(np.float32)
                        Sv = np.column_stack([Sv, (pvalid - pm) / ps]).astype(np.float32)
                    ytr = y[tr]; ym, ys = float(ytr.mean()), float(ytr.std() + 1e-6)
                    preds = []
                    for s in range(args.seeds):
                        epoch_n = args.epochs or EPOCHS[arch]
                        pn = _fit_one(
                            arch, Xtr.astype(np.float32), M[tr], Str.astype(np.float32),
                            ((ytr - ym) / ys).astype(np.float32),
                            Xv.astype(np.float32), M[va], Sv.astype(np.float32),
                            C.SEED + s, epoch_n, device=args.device,
                        )
                        preds.append(pn * ys + ym)
                    pred = np.mean(preds, axis=0)
                    for local_i, global_i in enumerate(np.flatnonzero(va)):
                        row = table.iloc[global_i]
                        records.append({
                            "feature_set": fs, "model": arch,
                            "subject": row.subject, "exercise": row.exercise,
                            "set": int(row["set"]), "rpe": float(row.rpe_borg_6_20),
                            "pred": float(pred[local_i]),
                        })
                    print(f"{fs:7s} {arch:14s} {subject} done {time.time()-t0:.1f}s", flush=True)
        neural = pd.DataFrame(records)
        neural.to_csv(out_csv, index=False, encoding="utf-8")
    base = pd.read_csv(OUT / "oof_predictions.csv")
    all_pred = pd.concat([base, neural], ignore_index=True)
    all_pred.to_csv(OUT / "oof_predictions_all.csv", index=False, encoding="utf-8")
    metrics, comparisons = evaluate_predictions(all_pred, n_boot=4000)
    metrics.to_csv(OUT / "metrics.csv", index=False, encoding="utf-8")
    comparisons.to_csv(OUT / "comparisons.csv", index=False, encoding="utf-8")
    # Compact neural-only table.
    metrics[metrics.model.isin(["set_tcn", "patchtst_mini"])].to_csv(
        OUT / "neural_metrics.csv", index=False, encoding="utf-8"
    )
    print(metrics[metrics.model.isin(["set_tcn", "patchtst_mini"])].to_string(index=False))
    print(comparisons.to_string(index=False))


if __name__ == "__main__":
    main()
