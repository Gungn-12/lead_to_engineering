"""Train one segmentation model on fixed subject-disjoint folds.

Examples (run from the SmartMuscle-Net directory):
  python -m smnet.train_seg --run tiny --folds 0,1,2,3,4
  python -m smnet.train_seg --run qca --folds 0

Every run writes fold-level predictions/metrics so long runs can be resumed
fold by fold.  Held-out subjects are never used for standardisation or model
selection; hyper-parameters are fixed in RUN_SPECS below.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

from . import config as C
from .data import Cache, feature_stats, standardize_all
from .metrics import classification_from_cm, confusion_counts
from .models import (
    CausalMSTCNPlusPlus,
    QualityAwareCrossModalNet,
    ResidualTCN,
    TinyCausalTCN,
    count_parameters,
)


STRESS_CONDITIONS = [
    "clean",
    "missing_emg",
    "missing_imu",
    "missing_flex",
    "only_emg",
    "only_imu",
    "only_flex",
    "noise_emg",
    "noise_imu",
    "noise_flex",
]
STRESS_RUNS = {"residual", "early_aug", "cross_aug", "qca", "qca_sup"}
NOISE_STD = 1.0

# These values were fixed before inspecting the held-out folds.  They are not
# selected separately per subject or per outer fold.
RUN_SPECS = {
    "tiny": dict(
        arch="tiny", epochs=60, batch=8, lr=0.007, weight_decay=0.01, augment=False
    ),
    "residual": dict(
        arch="residual", epochs=35, batch=8, lr=0.002, weight_decay=0.01, augment=False
    ),
    "mstcn": dict(
        arch="mstcn",
        epochs=35,
        batch=4,
        lr=0.0012,
        weight_decay=0.01,
        augment=False,
        stage_weights=(1.0, 0.6, 0.4),
    ),
    "early_aug": dict(
        arch="residual", epochs=35, batch=8, lr=0.002, weight_decay=0.01, augment=True
    ),
    "cross_aug": dict(
        arch="cross",
        epochs=35,
        batch=6,
        lr=0.0015,
        weight_decay=0.01,
        augment=True,
    ),
    "qca": dict(
        arch="qca",
        epochs=35,
        batch=6,
        lr=0.0015,
        weight_decay=0.01,
        augment=True,
    ),
    # Same network/training as qca plus a small auxiliary BCE loss that asks
    # the quality head to recognize the synthetic corruption applied in training
    # (clean=1, missing=0, Gaussian-corrupted=1/(1+sigma^2)).
    "qca_sup": dict(
        arch="qca",
        epochs=35,
        batch=6,
        lr=0.0015,
        weight_decay=0.01,
        augment=True,
        aux_quality_weight=0.15,
    ),
}

PRED_DIR = C.RESULTS_DIR / "predictions"
FOLD_DIR = C.RESULTS_DIR / "segmentation" / "folds"


def set_seed(seed: int):
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def build_model(run: str, channels: int | None = None, n_layers: int | None = None):
    arch = RUN_SPECS[run]["arch"]
    if arch == "tiny":
        model = TinyCausalTCN(len(C.ALL_FEATURES))
    elif arch == "residual":
        model = ResidualTCN(
            len(C.ALL_FEATURES),
            channels=channels or 48,
            n_layers=n_layers or 6,
            dropout=0.2,
        )
    elif arch == "mstcn":
        model = CausalMSTCNPlusPlus(
            len(C.ALL_FEATURES),
            channels=channels or 48,
            n_layers=n_layers or 6,
            n_stages=3,
            dropout=0.2,
        )
    elif arch in ("cross", "qca"):
        dims = [len(C.EMG_FEATURES), len(C.IMU_FEATURES), len(C.FLEX_FEATURES)]
        model = QualityAwareCrossModalNet(
            dims,
            channels=channels or 48,
            encoder_layers=4,
            attention_layers=2,
            heads=4,
            dropout=0.15,
            use_quality=(arch == "qca"),
        )
    else:
        raise ValueError(arch)
    return model


def _augment(xs, avail, rng: torch.Generator, p_missing=0.12, p_noise=0.20,
             return_targets=False):
    """Per-sample modality dropout and Gaussian inflation during training only."""
    B = next(iter(xs.values())).shape[0]
    targets = torch.ones((B, len(C.MODALITIES)), device=avail.device)
    for j, name in enumerate(C.MODALITIES):
        device = xs[name].device
        miss = (torch.rand(B, generator=rng) < p_missing).to(device)
        # Do not add Gaussian noise on top of an already missing modality.
        noisy = (torch.rand(B, generator=rng) < p_noise).to(device) & (~miss)
        if miss.any():
            xs[name][miss] = 0.0
            avail[miss, j] = 0.0
            targets[miss, j] = 0.0
        if noisy.any():
            sigma = (0.3 + torch.rand(B, generator=rng) * 0.9).to(device)
            eps = torch.randn(xs[name].shape, generator=rng, dtype=xs[name].dtype).to(device)
            xs[name][noisy] = xs[name][noisy] + eps[noisy] * sigma[noisy, None, None]
            targets[noisy, j] = 1.0 / (1.0 + sigma[noisy] ** 2)
    if return_targets:
        return xs, avail, targets
    return xs, avail


def _batch(cache: Cache, arrays: dict, ids: np.ndarray, device):
    xs = {m: torch.from_numpy(np.ascontiguousarray(arrays[m][ids])).to(device) for m in C.MODALITIES}
    y = torch.from_numpy(np.ascontiguousarray(cache.label[ids].astype(np.int64))).to(device)
    return xs, y


def _flat(xs):
    return torch.cat([xs[m] for m in C.MODALITIES], dim=-1)


def _prediction_from_condition(xs, ids, condition: str, arrays: dict):
    avail = torch.ones((len(ids), len(C.MODALITIES)), device=next(iter(xs.values())).device)
    if condition == "clean":
        return xs, avail
    if condition.startswith("missing_"):
        m = condition.split("_", 1)[1]
        j = C.MODALITIES.index(m)
        xs[m] = torch.zeros_like(xs[m])
        avail[:, j] = 0.0
        return xs, avail
    if condition.startswith("only_"):
        keep = condition.split("_", 1)[1]
        for j, m in enumerate(C.MODALITIES):
            if m != keep:
                xs[m] = torch.zeros_like(xs[m])
                avail[:, j] = 0.0
        return xs, avail
    if condition.startswith("noise_"):
        m = condition.split("_", 1)[1]
        # Deterministic per-session noise.  Same held-out signal, same seed for
        # every model, so differences are due to the model not the draw.
        noises = []
        for idx in ids:
            rng = np.random.default_rng(700000 + int(idx))
            noises.append(rng.normal(0.0, NOISE_STD, size=xs[m][0].shape).astype(np.float32))
        xs[m] = xs[m] + torch.from_numpy(np.stack(noises)).to(xs[m].device)
        return xs, avail
    raise ValueError(condition)


@torch.no_grad()
def predict(model, run, arrays: dict, indices, cache: Cache, device, condition="clean", batch_size=8):
    model.eval()
    arch = RUN_SPECS[run]["arch"]
    fusion = arch in ("cross", "qca")
    preds = []
    cms = []
    gate_sum = np.zeros(len(C.MODALITIES), np.float64)
    gate_n = 0
    for start in range(0, len(indices), batch_size):
        ids = np.asarray(indices[start : start + batch_size])
        xs, y = _batch(cache, arrays, ids, device)
        xs, avail = _prediction_from_condition(xs, ids, condition, arrays)
        if fusion:
            out = model(xs, avail, return_aux=True)
            logits = out["logits"]
            q = out["quality"].float().mean(dim=1)  # [B,3]
            gate_sum += q.sum(dim=0).cpu().numpy()
            gate_n += len(ids)
        else:
            logits = model(_flat(xs))
        pred = logits.argmax(dim=1).cpu().numpy().astype(np.int8)
        preds.append(pred)
        cms.append(confusion_counts(y.cpu().numpy().ravel(), pred.ravel()))
    return {
        "pred": np.concatenate(preds, axis=0),
        "cm": np.sum(cms, axis=0),
        "gate_mean": (gate_sum / max(gate_n, 1)).tolist() if fusion else None,
    }


def run_fold(run: str, fold: int, device: str = "cpu", epochs: int | None = None,
             batch: int | None = None, force: bool = False, threads: int = 12):
    torch.set_num_threads(threads)
    spec = dict(RUN_SPECS[run])
    if epochs is not None:
        spec["epochs"] = epochs
    if batch is not None:
        spec["batch"] = batch
    FOLD_DIR.mkdir(parents=True, exist_ok=True)
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    out_json = FOLD_DIR / f"{run}_fold{fold}.json"
    out_npy = PRED_DIR / f"{run}_fold{fold}_clean.npy"
    if out_json.exists() and out_npy.exists() and not force:
        print(f"skip existing {out_json}")
        return json.loads(out_json.read_text("utf-8"))
    cache = Cache()
    train, test = cache.fold_indices(fold)
    mean, std = feature_stats(cache, train)
    arrays = standardize_all(cache, mean, std)
    torch.manual_seed(C.SEED + fold)
    np.random.seed(C.SEED + fold)
    rng = torch.Generator().manual_seed(C.SEED + fold)
    model = build_model(run).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=spec["lr"], weight_decay=spec["weight_decay"])
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(
        opt, T_max=spec["epochs"], eta_min=spec["lr"] * 0.05
    )
    cw = torch.tensor([0.22, 1.0, 1.0], device=device)
    t0 = time.time()
    losses = []
    aug = spec.get("augment", False)
    for epoch in range(spec["epochs"]):
        model.train()
        order = np.random.permutation(train)
        total = 0.0
        nb = 0
        for st in range(0, len(order), spec["batch"]):
            ids = order[st : st + spec["batch"]]
            xs, y = _batch(cache, arrays, ids, device)
            avail = torch.ones((len(ids), 3), device=device)
            quality_targets = None
            if aug:
                if spec.get("aux_quality_weight"):
                    xs, avail, quality_targets = _augment(xs, avail, rng, return_targets=True)
                else:
                    xs, avail = _augment(xs, avail, rng)
            if RUN_SPECS[run]["arch"] == "mstcn":
                all_logits = model(_flat(xs), return_all=True)
                ws = spec["stage_weights"]
                loss = sum(w * F.cross_entropy(l, y, weight=cw) for w, l in zip(ws, all_logits)) / sum(ws)
                logits = all_logits[-1]
            else:
                if RUN_SPECS[run]["arch"] in ("qca", "cross"):
                    if spec.get("aux_quality_weight"):
                        aux_out = model(xs, avail, return_aux=True)
                        logits = aux_out["logits"]
                        q = aux_out["quality"].clamp(1e-4, 1 - 1e-4)
                        q_target = quality_targets[:, None, :].expand_as(q)
                        aux_loss = F.binary_cross_entropy(q, q_target)
                    else:
                        logits = model(xs, avail)
                else:
                    logits = model(_flat(xs))
                loss = F.cross_entropy(logits, y, weight=cw)
                if spec.get("aux_quality_weight"):
                    loss = loss + float(spec["aux_quality_weight"]) * aux_loss
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            total += float(loss.detach())
            nb += 1
        sched.step()
        losses.append(total / max(nb, 1))
        if epoch == 0 or (epoch + 1) % 5 == 0 or epoch == spec["epochs"] - 1:
            print(
                f"[{run} fold{fold}] epoch {epoch + 1}/{spec['epochs']} loss {total / max(nb,1):.4f} "
                f"elapsed {time.time()-t0:.1f}s",
                flush=True,
            )
    elapsed_train = time.time() - t0
    clean = predict(model, run, arrays, test, cache, device, "clean")
    np.save(out_npy, clean["pred"])
    stress = {}
    if run in STRESS_RUNS:
        for cond in STRESS_CONDITIONS:
            r = clean if cond == "clean" else predict(
                model, run, arrays, test, cache, device, cond
            )
            stress[cond] = {
                "cm": np.asarray(r["cm"]).astype(int).tolist(),
                "gate_mean": r["gate_mean"],
            }
    result = {
        "run": run,
        "fold": fold,
        "device": device,
        "parameters": count_parameters(model),
        "epochs": spec["epochs"],
        "batch": spec["batch"],
        "lr": spec["lr"],
        "seed": C.SEED + fold,
        "elapsed_train_s": round(elapsed_train, 2),
        "first_loss": losses[0],
        "last_loss": losses[-1],
        "test_metrics": {k: v for k, v in classification_from_cm(clean["cm"]).items() if k != "confusion"},
        "test_cm": np.asarray(clean["cm"]).astype(int).tolist(),
        "stress": stress,
    }
    tmp = out_json.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out_json)
    print(f"[{run} fold{fold}] DONE in {time.time()-t0:.1f}s test Macro-F1={result['test_metrics']['macro_f1']:.4f}", flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", choices=list(RUN_SPECS), required=True)
    ap.add_argument("--folds", default="0,1,2,3,4")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--batch", type=int, default=None)
    ap.add_argument("--threads", type=int, default=12)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    else:
        device = args.device
    print("device", device, "torch", torch.__version__, "cuda", torch.cuda.is_available(), flush=True)
    if device == "cuda":
        print(torch.cuda.get_device_name(0), flush=True)
    for f in [int(x) for x in args.folds.split(",") if x.strip()]:
        run_fold(args.run, f, device, args.epochs, args.batch, args.force, args.threads)


if __name__ == "__main__":
    main()
