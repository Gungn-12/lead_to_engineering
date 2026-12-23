"""Offline plan check using archived predictions. No training or production writes."""
import csv
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
Z = ROOT / 'zsmz 算法/06_算法研究与复算/SmartMuscle-Net/results/validation'
A = ROOT / '第一轮算法实现/experiments/A08/causal_predictions.csv'
REF = ROOT / '05_训练数据与评估/五动作成品数据与评估/右大臂五动作训练记录/五动作_分析结果/逐次动作指标.csv'
MODES = dict(E='emg', I='imu', F='flex', EI='emg_imu', EF='emg_flex',
             IF='imu_flex', EIF='emg_imu_flex')

def read(p):
    with p.open(encoding='utf-8-sig') as f:
        yield from csv.DictReader(f)

def key(r):
    return r['subject'], r['exercise']

def runs(y):
    assert y[-1] == 0 and np.isin(y,[0,1,2]).all()
    d = np.diff((y != 0).astype(int), prepend=0, append=0)
    return [(int(a)*100,int(b)*100) for a,b in zip(np.where(d==1)[0],np.where(d==-1)[0])
            if np.any(np.diff(y[a:b])==1)]

def split(main, helper):
    # Same structural test as historical A09, never a deployment authorization.
    gaps = [(b,c) for (_,b),(c,_) in zip(helper,helper[1:]) if b<c]
    out = []
    for a,b in main:
        for u,v in gaps:
            if a+500 <= u < v <= b-500:
                out.append((a,u))
                a=v
        out.append((a,b))
    return out

def matched(ref, hyp, tol):
    pairs = sorted((abs(a-c),i,j) for i,(a,_) in enumerate(ref)
                   for j,(c,_) in enumerate(hyp) if abs(a-c)<=tol)
    seen,used,hits = set(),set(),0
    for _,i,j in pairs:
        if i not in seen and j not in used:
            seen.add(i)
            used.add(j)
            hits += abs(ref[i][1]-hyp[j][1])<=tol
    return hits

def main():
    table=defaultdict(list)
    for r in read(A):
        assert r['fold_id']=='LOSO-'+r['subject']
        table[key(r),r['mode']].append((float(r['start_ms']),float(r['end_ms'])))
    sessions=list(read(Z/'sessions.csv'))
    ids=sorted(set(r['subject'] for r in sessions))
    assert len(ids)==20 and len(set(map(key,sessions)))==len(sessions)==100
    preds={}
    for seed,archive in [(20261223,'oof.npz'),(20261323,'sensitivity_20261323.npz'),
                         (20261423,'sensitivity_20261423.npz')]:
        with np.load(Z/archive) as data:
            assert set(data.files)==(set(MODES) if seed==20261223 else {'EI','EIF'})
            for m,ys in data.items():
                assert ys.shape==(100,3600)
                for r in sessions:
                    k=key(r)
                    assert int(r['fold'])==ids.index(k[0])%5
                    base=sorted(table[k,MODES[m]])
                    tcn=runs(ys[int(r['index'])])
                    preds[m,'A08','',k]=base
                    preds[m,'TCN_pair',seed,k]=tcn
                    preds[m,'split_TCN',seed,k]=split(base,tcn)
                    if m=='EIF':
                        preds[m,'split_FLEX','',k]=split(base,sorted(table[k,'flex']))
    # No labels seen during candidate generation.
    ref=defaultdict(list)
    for r in read(REF):
        ref[key(r)].append((int(r['start_ms']),int(r['pause_start_ms'])))
    assert set(ref)==set(map(key,sessions)) and sum(map(len,ref.values()))==3173
    groups=defaultdict(dict)
    for (m,variant,seed,k),out in preds.items():
        truth=sorted(ref[k])
        groups[m,variant,seed][k]=[len(truth),len(out),abs(len(truth)-len(out)),
                                    matched(truth,out,100),matched(truth,out,500)]
    draws=np.random.default_rng(20261223).integers(0,len(ids),(10000,len(ids)))
    def summary(rows):
        assert set(rows)==set(ref)
        x=np.array([np.sum([v for k,v in rows.items() if k[0]==s],axis=0) for s in ids])
        n,p,e,h1,h5=x.sum(axis=0)
        boot=x[draws].sum(axis=1)
        return [n,p,e/100,h1,h5,2*h1/(n+p),2*h5/(n+p)], 2*boot[:,3:]/boot[:,:2].sum(axis=1,keepdims=True)
    with Path(__file__).with_name('相对柔性拆分.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['seed','metric','difference','lo','hi','better_sessions','worse_sessions','equal_sessions'])
        flex=groups['EIF','split_FLEX','']
        for seed in (20261223,20261323,20261423):
            tcn=groups['EIF','split_TCN',seed]
            def scores(g):
                v=np.array([np.sum([value for k,value in g.items() if k[0]==sub],axis=0) for sub in ids])
                n,p,e,h1,h5=np.vstack([v.sum(axis=0),v[draws].sum(axis=1)]).T
                return np.stack([200*h1/(n+p),200*h5/(n+p),e/100])
            diff=scores(tcn)-scores(flex)
            for metric,row in zip(['f1_100_pp','f1_500_pp','count_mae'],diff):
                local=[]
                for k in flex:
                    def one(g):
                        n,p,e,h1,h5=g[k]
                        return {'f1_100_pp':2*h1/(n+p),'f1_500_pp':2*h5/(n+p),'count_mae':-e}[metric]
                    local.append(np.sign(one(tcn)-one(flex)))
                w.writerow([seed,metric,row[0],*np.percentile(row[1:],[2.5,97.5]),
                            local.count(1),local.count(-1),local.count(0)])
    with Path(__file__).with_name('候选拆分试验.csv').open('w',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['mode','variant','tcn_seed','reference','predicted','count_mae',
                         'hits100','hits500','f1_100','f1_500','delta100_pp_lo','delta100_pp_hi',
                         'delta500_pp_lo','delta500_pp_hi'])
        for label,rows in sorted(groups.items()):
            point,boot=summary(rows)
            base=summary(groups[label[0],'A08',''])[1]
            ci=np.percentile((boot-base)*100,[2.5,97.5],axis=0).T.flatten()
            writer.writerow([*label,*point,*ci])

if __name__=='__main__':
    main()
