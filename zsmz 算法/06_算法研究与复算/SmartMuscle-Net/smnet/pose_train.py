"""Per-exercise, subject-disjoint ST-GCN baseline for manually labeled pose1 sets."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import balanced_accuracy_score


def adjacency():
    a = torch.eye(33)
    for chain in [[0,1,2,3,7],[0,4,5,6,8],[9,10],[11,12,24,23,11],
                  [11,13,15,17,19,15,21],[12,14,16,18,20,16,22],
                  [23,25,27,29,31,27],[24,26,28,30,32,28]]:
        for i,j in zip(chain,chain[1:]):
            a[i,j] = a[j,i] = 1
    return a/a.sum(1,keepdim=True)


class STGCN(nn.Module):
    def __init__(self):
        super().__init__()
        self.register_buffer("graph", adjacency())
        self.blocks = nn.ModuleList([
            nn.Sequential(nn.Conv2d(c,d,1), nn.BatchNorm2d(d), nn.ReLU(),
                          nn.Conv2d(d,d,(5,1),padding=(2,0)), nn.ReLU())
            for c,d in [(4,24),(24,48),(48,64)]])
        self.head = nn.Linear(64,2)

    def forward(self, x):
        for block in self.blocks:
            x = block(x @ self.graph.T)
        return self.head(x.mean((2,3)))


def sample(record):
    if record.get("schema") != "pose1" or not str(record.get("subject") or "").strip():
        raise ValueError("Missing anonymous subject or wrong schema")
    if record.get("quality") not in ("acceptable","deviation") or not record.get("visit"):
        raise ValueError("Manual quality label and visit required")
    frames = record["frames"]
    t = np.array([r["ms"] for r in frames])
    if len(t)<32 or np.any(np.diff(t)<=0) or np.max(np.diff(t))>500:
        raise ValueError("Short or interrupted sequence")
    pose = np.array([r["joints"] for r in frames],dtype=np.float32)
    if pose.shape!=(len(t),33,4) or not np.isfinite(pose).all():
        raise ValueError("Invalid pose")
    selected = pose[np.searchsorted(t,np.linspace(t[0],t[-1],64))]
    if (selected[:,[23,24],3]<.65).any():
        raise ValueError("Hip reference obscured")
    selected[:,:,:3] -= selected[:,[23,24],:3].mean(1,keepdims=True)
    selected[selected[:,:,3]<.65]=0
    return selected.transpose(2,0,1)


def fit(x,y,idx):
    torch.manual_seed(20261223)
    model = STGCN()
    opt = torch.optim.AdamW(model.parameters(),lr=.002)
    for _ in range(30):
        for batch in torch.as_tensor(idx)[torch.randperm(len(idx))].split(8):
            loss=nn.functional.cross_entropy(model(x[batch]),y[batch])
            opt.zero_grad()
            loss.backward()
            opt.step()
    return model.eval()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--exercise",type=int,choices=range(5),required=True)
    args=parser.parse_args()
    records=[json.loads(p.read_text("utf-8-sig")) for p in sorted(args.folder.glob("pose-*.json"))]
    records=[r for r in records if r["exercise"]==args.exercise]
    if len({r.get("subject") for r in records})<3:
        raise ValueError("At least three labeled subjects required for LOSO")
    x=torch.tensor(np.stack([sample(r) for r in records]))
    y=torch.tensor([int(r["quality"]=="deviation") for r in records])
    groups=[str(r["subject"]) for r in records]
    pred=np.full(len(records),-1)
    for tr,te in LeaveOneGroupOut().split(x,y,groups):
        if len(y[tr].unique())!=2:
            raise ValueError("Both labels must occur in every training fold")
        model=fit(x,y,tr)
        with torch.no_grad():
            pred[te]=model(x[te]).argmax(1).numpy()
    print("LOSO balanced accuracy",balanced_accuracy_score(y,pred))
    path=Path(f"pose-{args.exercise}")
    np.savez_compressed(path.with_suffix(".npz"),target=y.numpy(),prediction=pred,subject=groups)
    torch.save(fit(x,y,np.arange(len(records))).state_dict(),path.with_suffix(".pt"))


if __name__=="__main__":
    main()
