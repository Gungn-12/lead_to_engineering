"""Compare two completed signal reviews without consulting any planned labels."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment


def read(path):
    payload=json.loads(Path(path).read_text("utf-8-sig"))
    if payload["schema"]!="blind-signal-1":
        raise ValueError("Unexpected annotation format")
    df=pd.DataFrame(payload["events"])
    if df.empty or df.who.nunique()!=1 or df.isna().any().any() or df.duplicated().any():
        raise ValueError("A unique reviewer and non-duplicate events are required")
    if not df.ms.between(0,359999).all() or not df.kind.isin(["start","ecc","end","uncertain"]).all():
        raise ValueError("Invalid event")
    return df


def agreement(a,b,tolerance=100):
    d=np.abs(np.subtract.outer(np.asarray(a,float),np.asarray(b,float)))
    # Make losing a valid pair cost more than all feasible errors combined.
    cost=np.where(d<=tolerance,d,(min(d.shape)+1)*(tolerance+1))
    i,j=linear_sum_assignment(cost)
    hit=d[i,j]
    hit=hit[hit<=tolerance]
    return dict(n_a=len(a),n_b=len(b),matches=len(hit),
                f1=2*len(hit)/(len(a)+len(b)) if len(a)+len(b) else None,
                mae_ms=float(hit.mean()) if len(hit) else None)


def compare(a,b):
    if a.who.iloc[0]==b.who.iloc[0]:
        raise ValueError("Different reviewers required")
    rows=[]
    for key in sorted(set(a.key)|set(b.key)):
        left,right=a[a.key==key],b[b.key==key]
        if left.empty or right.empty:
            rows.append(dict(session=key,status="one_review_only"))
            continue
        for kind in ("start","ecc","end"):
            rows.append(dict(session=key,status="paired",kind=kind,
                        uncertain_a=int((left.kind=="uncertain").sum()),
                        uncertain_b=int((right.kind=="uncertain").sum()),
                        **agreement(left[left.kind==kind].ms.to_numpy(),right[right.kind==kind].ms.to_numpy())))
    return pd.DataFrame(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("first")
    parser.add_argument("second")
    parser.add_argument("output")
    args=parser.parse_args()
    compare(read(args.first),read(args.second)).to_csv(args.output,index=False)
