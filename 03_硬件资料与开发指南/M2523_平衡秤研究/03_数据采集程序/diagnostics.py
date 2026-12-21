from steps import *
from collections import Counter
base=np.array([float(r['host_s']) for r in rows])
timing=1000*np.diff(d)
span=d[-1]-d[0]
gaps=timing>156
residual=(t-t[0]-(d-d[0]))*1000
slope,zero=np.polyfit(d-d[0],residual,1)
jitter=residual-slope*(d-d[0])-zero
flags=np.where(~qc)[0]
context=[]
for i in flags:
    ch=rows[i]['isolated_step'].strip()
    for key in ch.split():
        j=int(key[1])-1
        diff=x[i,j]-(x[i-1,j]+x[i+1,j])/2
        power=round(np.log2(abs(diff)))
        context.append(dict(frame=i+1,condition=rows[i]['condition'],channel=key,jump=diff,nearest_power=power,
                            residual_codes=abs(diff)-2**power,next_dt_ms=round(timing[i]),before=rows[i-1]['raw_hex'],
                            raw=rows[i]['raw_hex'],after=rows[i+1]['raw_hex']))
with (out/'frames.csv').open(encoding='utf-8-sig') as f:
    full=list(csv.DictReader(f))
for i,row in enumerate(full):
    if row['segment']=='1' or not row['isolated_step']:continue
    for key in row['isolated_step'].split():
        diff=int(row[key])-(int(full[i-1][key])+int(full[i+1][key]))/2
        power=round(np.log2(abs(diff)))
        context.append(dict(frame=i+1,condition=row['condition'],channel=key,jump=diff,nearest_power=power,
                            residual_codes=abs(diff)-2**power,next_dt_ms=full[i+1]['dt_ms'],before=full[i-1]['raw_hex'],
                            raw=row['raw_hex'],after=full[i+1]['raw_hex']))
table(out/'step_context.csv',context)
r= dict(frames=len(t),span_s=span,rate_hz=(len(t)-1)/span,clock_residual_ms=stat(jitter),
        fitted_relative_slope_ppm=slope*1000,dt_ms_hist=Counter(np.rint(timing).astype(int).tolist()),
        gaps=int(sum(gaps)),flagged_frames=len(flags),flags_with_following_gap=int(sum(gaps[flags])),
        gaps_fraction=float(gaps.mean()),host_dt_sd_ms=float(np.std(np.diff(t)*1000)),
        delta_ms_sd=float(np.std(timing)),possible_skipped_periods=int(sum(np.round(timing[gaps]/104)-1)),
        common_rate_hz=1000/float(np.median(timing)),longest_equal_runs=[])
for y in x.T:
    boundaries=np.flatnonzero(np.r_[True,(np.diff(y)!=0)|gaps,True])
    r['longest_equal_runs'].append(int(max(np.diff(boundaries))))
save(out/'long_run.json',r)
print({k:v for k,v in r.items() if k!='dt_ms_hist'})
