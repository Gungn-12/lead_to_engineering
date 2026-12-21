"""Inspect the S4-defined load pulses. Human review of count and time order is required."""
import csv,numpy as np,json
from analysis import out,folder,save,table,stat
rows=[r for r in csv.DictReader((out/'frames.csv').open(encoding='utf-8-sig')) if r['segment']=='1']
t=np.array([float(r['host_s']) for r in rows])
d=np.array([int(r['device_ms']) for r in rows])/1000
x=np.array([[int(r['S'+str(i)]) for i in range(1,5)] for r in rows],float)
qc=np.array([not r['isolated_step'] for r in rows])
def window(a,b):
    return (t>=a)&(t<b)&qc
def average(a,b):
    return np.median(x[window(a,b)],axis=0)
def extract(a,b,channel=3):
    def mov(y):
        return np.median(np.lib.stride_tricks.sliding_window_view(np.pad(y,(1,1),mode='edge'),3),axis=1)
    zero=average(199,209)
    scale=average(226,235)-zero
    z=mov(x[:,channel]-zero[channel])/scale[channel]
    start=None;pulses=[]
    for j in np.where((t>=a)&(t<b))[0]:
        if start is None and z[j]>.60:
            start=j
        elif start is not None and z[j]<.30:
            if d[j]-d[start]>=.45:pulses.append((start,j))
            start=None
    results=[]
    for ix,(i,j) in enumerate(pulses):
        left=max(t[i]-.95,t[pulses[ix-1][1]]+.2 if ix else a)
        right=min(t[j]+1.2,t[pulses[ix+1][0]]-.1 if ix+1<len(pulses) else b)
        if left>=t[i]-.15 or right<=t[j]+.3:continue
        base=average(left,t[i]-.15)
        high=average(t[i]+min(.5,(t[j]-t[i])/3),t[j]-.1)
        after=average(t[j]+.3,right)
        amplitude=high-base
        row=dict(id=ix+1,host_on=t[i],host_off=t[j],device_duration_s=round(d[j]-d[i],3))
        for c in range(4):row['delta_S'+str(c+1)]=amplitude[c]
        for c in range(4):row['return_S'+str(c+1)]=after[c]-base[c]
        ch=channel
        if amplitude[ch]==0:continue
        norm=(x[:,ch]-base[ch])/amplitude[ch]
        crossings=[]
        for k,level in enumerate([.1,.9]):
            idx=np.where((t>=t[i]-.7)&(t<t[j])&qc&(norm>=level))[0]
            crossings.append(int(idx[0]) if len(idx) else None)
        row['sampled_10_90_ms']=round((d[crossings[1]]-d[crossings[0]])*1000) if None not in crossings else None
        settled=None
        for k in range(i,j-2):
            if np.all(np.abs(norm[k:k+3]-1)<=.1) and all(qc[k:k+3]) and np.max(np.diff(d[k:k+3]))<.156:
                settled=round((d[k]-d[i])*1000);break
        row['first_3_within_10pct_ms_from_trigger']=settled
        results.append(row)
    print('initial change',scale,'pulses',len(pulses),'complete',len(results))
    for r in results:
        print(r['id'],round(r['host_on'],2),round(r['host_off'],2),[round(r['delta_S'+str(i)]) for i in range(1,5)],r['sampled_10_90_ms'])
    return results
if __name__=='__main__':
    ranges=json.loads((folder/'windows.json').read_text())
    if 'E03' in ranges:
        result=extract(*ranges['E03'][1:])
        table(out/'steps.csv',result)
        save(out/'steps_summary.json',{k:stat([r[k] for r in result if r[k] is not None])for k in result[0]} if result else {})
