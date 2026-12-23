"""Train seven capacity-matched causal networks and save held-out predictions."""
import json
import time

import numpy as np
import torch
from torch.nn import functional as F

from . import config as C
from .data import Cache, feature_stats, standardize_all
from .models import TinyCausalTCN

OUT = C.RESULTS_DIR / "validation"
MODES = ("E", "I", "F", "EI", "EF", "IF", "EIF")
EPOCHS = 60


def mask_for(mode):
    return np.array([letter in mode for letter in "EEEIIIIIIIIFF"], np.float32)


def train(x, y, train_idx, seed):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    net = TinyCausalTCN(13).to(x.device)
    opt = torch.optim.AdamW(net.parameters(), lr=.007, weight_decay=.01)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, EPOCHS)
    weights = x.new_tensor([.22, 1., 1.])
    for _ in range(EPOCHS):
        for idx in np.array_split(rng.permutation(train_idx), len(train_idx) // 8):
            opt.zero_grad(set_to_none=True)
            loss = F.cross_entropy(net(x[idx]), y[idx], weight=weights)
            loss.backward()
            opt.step()
        sched.step()
    return net.eval()


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    cache = Cache()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.backends.cudnn.deterministic = True
    y = torch.tensor(cache.label, device=device, dtype=torch.long)
    predictions = {m: np.full(cache.label.shape, -1, np.int8) for m in MODES}
    start = time.monotonic()
    for fold in range(C.N_FOLDS):
        tr, te = cache.fold_indices(fold)
        assert set(cache.meta.subject[tr]).isdisjoint(cache.meta.subject[te])
        mu, sd = feature_stats(cache, tr)
        inputs = standardize_all(cache, mu, sd)
        x = torch.tensor(np.concatenate(list(inputs.values()), axis=2), device=device)
        for mode in MODES:
            masked = x * x.new_tensor(mask_for(mode))
            net = train(masked, y, tr, C.SEED + fold)
            with torch.no_grad():
                predictions[mode][te] = net(masked[te]).argmax(1).cpu().numpy()
            print(f"{fold} {mode} {time.monotonic()-start:.1f}s", flush=True)
    assert all((p >= 0).all() for p in predictions.values())
    np.savez_compressed(OUT / "oof.npz", **predictions)
    cache.meta.to_csv(OUT / "sessions.csv", index=False)
    # Deployment candidate is fitted separately. Never use it in OOF scoring.
    all_idx = np.arange(len(cache.meta))
    mu, sd = feature_stats(cache, all_idx)
    x = np.concatenate(list(standardize_all(cache, mu, sd).values()), axis=2)
    net = train(torch.tensor(x, device=device), y, all_idx, C.SEED)
    layers = [*net.blocks, net.head]
    data = dict(mean=mu.tolist(), std=sd.tolist(), features=C.ALL_FEATURES,
                layers=[dict(w=l.weight.tolist(), b=l.bias.tolist(), d=l.dilation[0])
                        for l in layers], classes=C.CLASS_NAMES, bin_ms=C.BIN_MS)
    (OUT / "tiny.json").write_text(json.dumps(data, separators=(",", ":")), "utf8")
    with torch.no_grad():
        # Export a short cross-runtime check, covering rest and movement.
        raw = cache.all_features(0)[328:400]
        z = torch.tensor(x[0:1, 328:400], device=device)
        logits = net(z)[0].T.cpu().tolist()
        (OUT / "parity.json").write_text(json.dumps(dict(x=raw.tolist(), logits=logits)), "utf8")
    print(device, torch.__version__, flush=True)


if __name__ == "__main__":
    main()
