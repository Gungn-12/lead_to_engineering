"""Offline, set-level quality classification and forward-in-time Borg validation."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch import nn
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import f1_score
from .pose_train import sample, STGCN
from .retest import icc


def paired(record):
    pose=sample(record)
    frames=record["frames"]
    # Calibration must come from two or more external simultaneous markers.
    anchors=np.asarray(record.get("sync_markers",[]),float)
    if anchors.ndim!=2 or anchors.shape[1]!=2 or len(anchors)<2 or not np.isfinite(anchors).all():
        raise ValueError("Missing independent camera/device timing markers")
    if np.any(np.diff(anchors,axis=0)<=0):
        raise ValueError("Clock markers must increase")
    clock=np.asarray([f["ms"] for f in frames],float)
    if anchors[0,0]>clock[0] or anchors[-1,0]<clock[-1]:
        raise ValueError("Markers must span the set")
    if any(f.get("sensor") is None or f.get("valid") is not True for f in frames):
        raise ValueError("Missing signals or unverified signal quality")
    sensor=np.asarray([f["sensor"] for f in frames],float)
    if sensor.shape!=(len(clock),4) or not np.isfinite(sensor).all() or np.any(np.diff(sensor[:,0])<=0):
        raise ValueError("Invalid or duplicated sensor windows")
    device=np.interp(clock,anchors[:,0],anchors[:,1])
    if np.max(np.abs(sensor[:,0]-device))>100:
        raise ValueError("Camera/device discrepancy exceeds 100 ms")
    idx=np.searchsorted(clock,np.linspace(clock[0],clock[-1],64))
    return pose,sensor[idx,1:].T.astype('float32')


class Joint(nn.Module):
    def __init__(self):
        super().__init__()
        self.pose=STGCN()
        self.pose.head=nn.Linear(64,32)
        self.branches=nn.ModuleList([nn.Sequential(nn.Conv1d(1,16,5,padding=2),nn.ReLU(),
            nn.Conv1d(16,32,3,padding=1),nn.AdaptiveAvgPool1d(1)) for _ in range(3)])
        self.attn=nn.MultiheadAttention(32,4,batch_first=True)
        self.head=nn.Sequential(nn.LayerNorm(32),nn.Linear(32,2))

    def forward(self,pose,signals,mode):
        tokens=[self.pose(pose)]
        for i in range({'H':0,'I':2,'J':3}[mode]):
            tokens.append(self.branches[i](signals[:,i:i+1]).squeeze(-1))
        x=torch.stack(tokens,1)
        return self.head((x+self.attn(x,x,x,need_weights=False)[0]).mean(1))


def train(records,out):
    if len(set(r["exercise"] for r in records))!=1:
        raise ValueError("Use one exercise per training run")
    pairs=[paired(r) for r in records]
    people=[str(r["subject"]) for r in records]
    if len(set(people))<3:
        raise ValueError("At least three subjects required")
    x,s=[torch.tensor(np.stack(v)) for v in zip(*pairs)]
    y=torch.tensor([int(r["quality"]=="deviation") for r in records])
    table=pd.DataFrame(dict(subject=people,truth=y.numpy()))
    for mode in "HIJ":
        pred=np.full(len(records),-1)
        for fold,(tr,te) in enumerate(LeaveOneGroupOut().split(x,y,people)):
            if len(y[tr].unique())<2:
                raise ValueError("Both quality classes required within each training fold")
            mean=s[tr].mean((0,2),keepdim=True)
            sd=s[tr].std((0,2),keepdim=True).clamp_min(1e-6)
            z=(s-mean)/sd
            torch.manual_seed(42+fold)
            model=Joint()
            opt=torch.optim.AdamW(model.parameters(),lr=.002)
            for _ in range(20):
                for b in torch.as_tensor(tr)[torch.randperm(len(tr))].split(8):
                    opt.zero_grad()
                    loss=nn.functional.cross_entropy(model(x[b],z[b],mode),y[b])
                    loss.backward()
                    opt.step()
            model.eval()
            with torch.no_grad():
                pred[te]=model(x[te],z[te],mode).argmax(1).numpy()
            torch.save(dict(weights=model.state_dict(),mean=mean,sd=sd,held_out=people[te[0]]),
                       out/f"{mode}-{fold}.pt")
        table[mode]=pred
        print(mode,"quality macro F1",f1_score(y,pred,average="macro"))
    table.to_csv(out/"quality_oof.csv",index=False)


def across_days(df):
    keys=["subject","exercise","kg","set"]
    required=keys+["date","rpe","rms","mdf","speed","flex"]
    df=df[required].copy()
    df["date"]=pd.to_datetime(df.date,format="%Y-%m-%d",errors="raise").dt.normalize()
    if df.isna().any().any() or df.duplicated(keys+["date"]).any() or not df.rpe.between(6,20).all():
        raise ValueError("Missing, duplicate or invalid daily observations")
    pairs=[]
    for _,g in df.sort_values("date").groupby(keys):
        if len(g)>=2:
            pairs.append((g.iloc[0],g.iloc[1]))
    if not pairs:
        raise ValueError("No two dates for the same person, exercise, load and set")
    rows=[]
    for first,second in pairs:
        # Only previous dates and other people for population fitting.
        past=df[(df.date<second.date)&(df.subject!=second.subject)&
                (df.exercise==second.exercise)&(df.kg==second.kg)&(df["set"]==second["set"])]
        if past.subject.nunique()<2:
            continue
        features=["rms","mdf","speed","flex"]
        model=make_pipeline(StandardScaler(),Ridge(alpha=10)).fit(past[features],past.rpe)
        expected,estimate=model.predict(pd.DataFrame([first,second])[features])
        rows.append({**{k:first[k] for k in keys},"first":first.date,"second":second.date,
                     "previous":first.rpe,"truth":second.rpe,"population":estimate,
                     "personal":np.clip(estimate+first.rpe-expected,6,20)})
    if not rows:
        raise ValueError("No eligible prior-day population baseline")
    return pd.DataFrame(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("task",choices=["quality","retest"])
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    if args.task=="quality":
        train([json.loads(p.read_text("utf8")) for p in sorted(args.source.glob("pose-*.json"))],args.out)
    else:
        results=across_days(pd.read_csv(args.source))
        results.to_csv(args.out/"day2.csv",index=False)
        for key,g in results.groupby(["exercise","kg","set"]):
            print(key,"n",len(g),"ICC(A,1)",icc(g[["previous","truth"]]) if len(g)>1 else None,
                  "MAE",g[["previous","population","personal"]].sub(g.truth,axis=0).abs().mean().to_dict())
