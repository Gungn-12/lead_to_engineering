"""Read stored predictions only. Run with NumPy and pandas."""
from pathlib import Path
import pandas as pd
import numpy as np
root = Path(__file__).resolve().parents[2]
ours = root/'第一轮算法实现/experiments'
their = root/'zsmz 算法/06_算法研究与复算/SmartMuscle-Net/results/validation'
data = root/'05_训练数据与评估/五动作成品数据与评估/右大臂五动作训练记录'
keys = ['subject','exercise']
refs = pd.read_csv(data/'五动作_分析结果/逐次动作指标.csv').groupby(keys)
a08 = pd.read_csv(ours/'A08/causal_predictions.csv').groupby(['mode']+keys)
a11 = pd.read_csv(ours/'A11/historical_single_turn_predictions.csv').groupby(keys)
pred = np.load(their/'oof.npz')
meta = pd.read_csv(their/'sessions.csv')
assert len(meta)==100 and meta.groupby('subject').fold.nunique().max()==1

def match(ref, hyp, tol):
    # Same ordering as A08: closest starts first, then check end on matched pair.
    dist = abs(ref[:,None,0]-hyp[None,:,0])
    order = sorted((dist[i,j],i,j) for i,j in zip(*np.where(dist<=tol)))
    used_r, used_h, hits = set(), set(), 0
    for _,i,j in order:
        if i in used_r or j in used_h:
            continue
        used_r.add(i)
        used_h.add(j)
        hits += int(abs(ref[i,1]-hyp[j,1])<=tol)
    return hits

extra = {seed:np.load(their/f'sensitivity_{seed}.npz')['EIF'] for seed in (20261323,20261423)}

def extract(y):
    edges = np.diff((y!=0).astype(int), prepend=0, append=0)
    assert y[-1]==0
    z=np.column_stack([np.flatnonzero(edges==v) for v in (1,-1)])*100
    paired=z[[bool(np.any(np.diff(y[a//100:b//100])==1)) for a,b in z]]
    return z,paired

rows, turns = [], []
for r in meta.itertuples():
    key = r.subject,r.exercise
    ref = refs.get_group(key).sort_values('start_ms')
    spans = ref[['start_ms','pause_start_ms']].to_numpy()
    assert len(spans)==r.reps
    for inputs,mode in [('EI','emg_imu'),('IF','imu_flex'),('EIF','emg_imu_flex')]:
        raw = a08.get_group((mode,*key))
        assert set(raw.fold_id)=={'LOSO-'+r.subject}
        y = pred[inputs][r.index]
        # Collapse consecutive active phases. Each zsmz label is timed at bin END.
        z,paired=extract(y)
        tests={'A08':raw[['start_ms','end_ms']].to_numpy(),
               'A08_confirmation':raw[['onset_available_at_ms','available_at_ms']].to_numpy(),
               'TCN_end':z+100,'TCN_pair':paired+100,
               'TCN_left_sensitivity':z,'TCN_pair_left':paired}
        if inputs=='EIF':
            for seed,ys in extra.items():
                _,p=extract(ys[r.index])
                tests[f'TCN_pair_left_{seed}']=p
                tests[f'TCN_pair_{seed}']=p+100
        for method,h in tests.items():
            for tol in (100,500):
                rows.append([*key,inputs,method,tol,len(spans),len(h),match(spans,h,tol)])
    # Conditional accuracy: retain the same A11 historical segments on both sides.
    hist = a11.get_group(key)
    t = hist.reference_ecc_start_ms.to_numpy()
    assert np.isin(t,ref.ecc_start_ms).all() and np.min(np.diff(np.sort(t)))>1000
    y = pred['EIF'][r.index]
    onsets = (1+np.flatnonzero(np.diff((y==2).astype(int),prepend=0)==1))*100
    errors = abs(t[:,None]-onsets).min(axis=1)
    assert errors.max()<=500
    turns.extend(zip([r.exercise]*len(t),hist.absolute_error_ms,errors))
df=pd.DataFrame(rows,columns=keys+['inputs','method','tol_ms','n_ref','n_pred','tp'])
def f1(a):
    return 2*a[...,2]/(a[...,0]+a[...,1])
totals=[]
for (m,algo,tol),g in df.groupby(['inputs','method','tol_ms']):
    counts=g.groupby('subject')[['n_ref','n_pred','tp']].sum().to_numpy()
    n,p,t=counts.sum(axis=0)
    assert n==3173
    totals.append([m,algo,tol,n,p,t,p-t,n-t,abs(g.n_pred-g.n_ref).mean(),2*t/(n+p)])
print(pd.DataFrame(totals,columns=['inputs','method','tol_ms','ref','pred','tp','fp','fn','count_mae','f1']).to_csv(index=False,float_format='%.6f'),end='')
import sys
for tol in [100,500]:
    s=df[(df.inputs=='EIF')&(df.tol_ms==tol)]
    draws=np.random.default_rng(20261223).integers(0,20,(10000,20))
    scores={a:f1(g.groupby('subject')[['n_ref','n_pred','tp']].sum().to_numpy()[draws].sum(1)) for a,g in s.groupby('method')}
    for label in ['TCN_end','TCN_pair','TCN_pair_left']:
        print('EIF paired 95% interval',label,'minus A08 (pp)',tol,np.percentile(100*(scores[label]-scores['A08']),[2.5,97.5]),file=sys.stderr)
t=pd.DataFrame(turns,columns=['exercise','A11','TCN_end'])
print('MAE on historical subset',len(t),t[['A11','TCN_end']].mean(),t.groupby('exercise').agg(['mean','size']),file=sys.stderr)
