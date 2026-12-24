"""Read-only retrospective audit. Use python -B by_exercise.py > by_exercise.csv."""
import sys, csv, collections
from pathlib import Path
import numpy as np
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/'06_算法研究与复算/zsmz_3.4_可行性核查'))
from pilot import A,Z,REF,read,key,runs,split,matched,MODES

table = collections.defaultdict(list)
for r in read(A):
    assert r['fold_id']=='LOSO-'+r['subject']
    table[key(r),r['mode']].append((float(r['start_ms']),float(r['end_ms'])))
ref=collections.defaultdict(list)
for r in read(REF):
    ref[key(r)].append((int(r['start_ms']),int(r['pause_start_ms'])))
sessions=list(read(Z/'sessions.csv'))
assert len(sessions)==len(ref)==100 and sum(map(len,ref.values()))==3173
gold={(r['mode'],r['variant'],r['tcn_seed']):r for r in read(root/'06_算法研究与复算/zsmz_3.4_可行性核查/候选拆分试验.csv')}
w=csv.writer(sys.stdout,lineterminator='\n')
w.writerow(['mode','seed','exercise','method','reference','predicted','count_mae','net_excess','sum_positive_count_errors','sum_negative_count_errors_abs','f1_100_pct','f1_500_pct','improved_count_sessions','worse_count_sessions','tied_count_sessions'])
for mode in ['EI','EIF']:
    for seed in ['20261223','20261323','20261423']:
        with np.load(Z/('oof.npz' if seed=='20261223' else f'sensitivity_{seed}.npz')) as f:
            y=f[mode]
        stats=collections.defaultdict(list)
        for s in sessions:
            k=key(s)
            base=sorted(table[k,MODES[mode]])
            t=runs(y[int(s['index'])])
            t_end=[(a+100,b+100) for a,b in t]
            candidates={'A08':base,'TCN_pair':t,'split_TCN':split(base,t),
                        'TCN_pair_end':t_end,'split_TCN_end':split(base,t_end)}
            if mode=='EIF':
                candidates['split_FLEX']=split(base,sorted(table[k,'flex']))
            truth=sorted(ref[k])
            old=abs(len(candidates.get('split_FLEX',base))-len(truth))
            for m,p in candidates.items():
                d=len(p)-len(truth)
                val=[len(truth),len(p),abs(d),max(0,d),max(0,-d),matched(truth,p,100),matched(truth,p,500),abs(d)<old,abs(d)>old,abs(d)==old]
                for ex in [s['exercise'],'ALL']:
                    stats[ex,m].append(val)
        for (ex,m),v in sorted(stats.items()):
            n,p,err,pos,neg,h1,h5,win,loss,tie=np.sum(v,axis=0)
            if ex=='ALL' and not m.endswith('_end'):
                g=gold[mode,m,seed if 'TCN' in m else '']
                assert [p,h1,h5]==[int(g[col]) for col in ('predicted','hits100','hits500')]
                assert abs(err/len(v)-float(g['count_mae']))<1e-8
            w.writerow([mode,seed,ex,m,n,p,err/len(v),p-n,pos,neg,round(200*h1/(n+p),3),round(200*h5/(n+p),3),win,loss,tie])
