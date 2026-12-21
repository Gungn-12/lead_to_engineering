"""E04 retry only. Review candidate pulses before accepting the ordering."""
from steps import *
# Prespecified order from operator prompt. A manual acknowledgement is also required.
names=['左近','左远','右远','右近']
baseline=average(675,681)
amp=np.linalg.norm(x-baseline,axis=1)
smoothed=np.median(np.lib.stride_tricks.sliding_window_view(np.pad(amp,(1,1),mode='edge'),3),axis=1)
start=None
candidates=[]
for i in np.where(np.array([e['condition']=='E04_retry' and not e['exclude_reason'] for e in rows]))[0]:
    if start is None and smoothed[i]>2100:start=i
    elif start is not None and smoothed[i]<1350:
        if t[i]-t[start]>.55:candidates.append((start,i))
        start=None
result=[]
for k,(a,b) in enumerate(candidates):
    ref=average(t[a]-1.0,t[a]-.25)
    on=average(t[a]+min(.4,(t[b]-t[a])*.25),t[b]-.22)
    change=on-ref
    late=average(t[b]-.90,t[b]-.25)-ref
    print(k+1, round(t[a],2),round(t[b]-t[a],2),np.round(change).astype(int))
    row=dict(trial=k+1,host_on=t[a],host_off=t[b],device_duration_s=round(d[b]-d[a],3))
    for j in range(4):row['delta_S'+str(j+1)]=change[j]
    row['largest_absolute_change']='S'+str(int(np.argmax(np.abs(change)))+1)
    for j in range(4):row['late_delta_S'+str(j+1)]=late[j]
    row['late_dominant']='S'+str(int(np.argmax(np.abs(late)))+1)
    result.append(row)
if len(result)==20 and (folder/'corner_order.json').exists():
    order=json.loads((folder/'corner_order.json').read_text())
    assert order==names
    for k,row in enumerate(result):row['position']=order[k//5]
    table(out/'corners.csv',result)
    condensed=[]
    for name in names:
        sub=[r for r in result if r['position']==name]
        row={'position':name,'n':len(sub)}
        for ch in ['S1','S2','S3','S4']:
            values=[r['delta_'+ch] for r in sub]
            row[ch+'_median']=float(np.median(values))
            row[ch+'_min']=min(values);row[ch+'_max']=max(values)
            row[ch+'_dominant_n']=sum(r['largest_absolute_change']==ch for r in sub)
            row[ch+'_late_median']=float(np.median([r['late_delta_'+ch]for r in sub]))
            row[ch+'_late_dominant_n']=sum(r['late_dominant']==ch for r in sub)
        condensed.append(row)
    table(out/'corner_summary.csv',condensed)
