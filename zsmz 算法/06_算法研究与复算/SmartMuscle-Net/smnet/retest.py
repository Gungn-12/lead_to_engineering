"""Two-way random, absolute agreement, single measurement ICC(A,1)."""
import sys
import numpy as np
import pandas as pd


def icc(x):
    x=np.asarray(x,float)
    n,k=x.shape
    if n<2 or k<2 or not np.isfinite(x).all():
        raise ValueError("Complete paired measurements required")
    rows=x.mean(1,keepdims=True)
    cols=x.mean(0,keepdims=True)
    msr=k*rows.var(ddof=1)
    msc=n*cols.var(ddof=1)
    mse=((x-rows-cols+x.mean())**2).sum()/((n-1)*(k-1))
    denom=msr+(k-1)*mse+k*(msc-mse)/n
    return (msr-mse)/denom if denom>0 else np.nan


if __name__=="__main__":
    df=pd.read_csv(sys.argv[1])
    if df.empty or df.isna().any().any():
        raise ValueError("Empty or incomplete input")
    for key,g in df.groupby(["exercise","load","metric"]):
        x=g.pivot(index="subject",columns="visit",values="value").to_numpy()
        print(key,len(x),icc(x))
