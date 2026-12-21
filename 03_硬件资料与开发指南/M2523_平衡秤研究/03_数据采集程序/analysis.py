"""Decode original recorder JSONL, preserve clock discontinuities and export offline tables."""
import json, csv, sys, hashlib
from pathlib import Path
import numpy as np
from collections import Counter
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
raw = ROOT/'04_原始实验数据'
folder = Path(sys.argv[1]).resolve() if len(sys.argv)>1 and Path(sys.argv[1]).is_dir() else sorted(raw.glob('20*'))[-1]
out = ROOT/'06_测量性能评估'/folder.name
info = ROOT/'02_蓝牙设备完整信息'/folder.name
for d in (out, info): d.mkdir(parents=True,exist_ok=True)
def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
def table(path,rows):
    if not rows:return
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader();w.writerows(rows)
def stat(x):
    a=np.asarray(x,dtype=float)
    if not len(a):return {}
    return {k:float(v) for k,v in zip(['min','p05','median','p95','p99','max','mean','sd'],[*np.percentile(a,[0,5,50,95,99,100]),a.mean(),a.std()])}
def decode(b):
    assert len(b)==19 and b[:2]==b'\x02\x11'
    return (int.from_bytes(b[2:6],'big'),*[int.from_bytes(b[j:j+3],'big',signed=True) for j in (6,9,12,15)],b[18])
assert decode(bytes.fromhex('0211000003E8FFFC00000800000C0000100000'))==(1000,-1024,2048,3072,4096,0)
def run():
    source=(folder/'events.jsonl').read_bytes()
    events=[json.loads(line) for line in source.splitlines() if line]
    labels=folder/'invalid.json'
    invalid=json.loads(labels.read_text()) if labels.exists() else {}
    stream=[]; rssi={};gatt=[];res=[];others=[]
    counters=Counter()
    last=None; epoch=0
    for e in events:
        k=e['event'];seg=e['segment'];counters[k]+=1
        if k not in ('data','rssi','progress'):others.append(e)
        if k=='rssi' and not e['error'] and e['value']!=127:rssi[seg]=e
        if k in ['services','included','characteristic','descriptors','read','descriptor','notify','advertisement','connected','bluetooth']:gatt.append(e)
        if k=='write' and e['hex']=='0200':epoch+=1
        if k!='data':continue
        b=bytes.fromhex(e['hex'])
        assert len(b)%19==0
        for i in range(0,len(b),19):
            packet=b[i:i+19]
            ms,*adc,flag=decode(packet)
            same=last and last['segment']==seg and last['run_id']==epoch
            dt=ms-last['device_ms'] if same else None
            hdt=round((e['t']-last['host_s'])*1000,4) if same else None
            signal=rssi.get(seg)
            row=dict(session=folder.name,segment=seg,run_id=epoch,frame_index=len(stream)+1,condition=e['condition'],exclude_reason=invalid.get(e['condition'],''),
                host_utc=datetime.fromtimestamp(e['unix'],timezone.utc).isoformat(timespec='microseconds'),
                host_s=e['t'],device_ms=ms,dt_ms=dt,arrival_dt_ms=hdt,
                S1=adc[0],S2=adc[1],S3=adc[2],S4=adc[3],status=flag,
                RSSI_dBm=signal['value'] if signal else None,
                rssi_age_s=round(e['t']-signal['t'],3) if signal else None,raw_hex=packet.hex().upper())
            stream.append(row);last=row
        assert len(stream)==e['n']
    assert stream
    suspect=[]
    for j,r in enumerate(stream):
        r["isolated_step"]=""
        if not 0<j<len(stream)-1:continue
        a,b=stream[j-1],stream[j+1]
        if not (a["run_id"]==r["run_id"]==b["run_id"] and a["segment"]==r["segment"]==b["segment"]):continue
        for c in ["S1","S2","S3","S4"]:
            if abs(a[c]-b[c])<2000 and min(abs(r[c]-a[c]),abs(r[c]-b[c]))>10000:
                r["isolated_step"]+=c+" "
                suspect.append(dict(frame_index=j+1,segment=r["segment"],condition=r["condition"],host_s=r["host_s"],channel=c,prev=a[c],observed=r[c],following=b[c],raw_hex=r["raw_hex"]))
    table(out/'isolated_steps.csv',suspect)
    table(out/'frames.csv',stream)
    save(info/'gatt.json',gatt)
    save(out/'events_without_samples.json',others)
    table(out/'rssi.csv',[e for e in events if e['event']=='rssi'])
    summary={'session':folder.name,'source_sha256':hashlib.sha256(source).hexdigest(),'events':dict(counters),
             'total':len(stream),'status':dict(Counter(e['status'] for e in stream)),
             'rssi_dBm':stat([e['value'] for e in events if e['event']=='rssi' and not e['error'] and e['value']!=127]),
             'timing':{},'static':{}}
    for seg in sorted({r['segment'] for r in stream}):
        s=[e for e in stream if e['segment']==seg]
        for tag,rows in [('ALL',s)]+[(label,[r for r in s if r['condition']==label]) for label in dict.fromkeys(e['condition'] for e in s)]:
            if len(rows)<2:continue
            key=f'{seg}_{tag}'
            t=np.array([r['device_ms'] for r in rows]);h=np.array([r['host_s'] for r in rows]);dt=np.diff(t)
            host=np.diff(h)*1000
            valid=(np.diff([r['frame_index'] for r in rows])==1)&(np.diff([r['run_id'] for r in rows])==0)
            if not valid.any(): continue
            gap=(dt>1.5*np.median(dt[valid]))&valid
            x=np.array([[r[f'S{i}'] for i in range(1,5)] for r in rows])
            tt={'frames':len(rows),'host_s':float(h[-1]-h[0]),'device_s':float((t[-1]-t[0])/1000),
                'rate_hz':float(valid.sum()*1000/dt[valid].sum()) if np.all(dt[valid]>0) else None,
                'device_dt_ms':stat(dt[valid]),'host_dt_ms':stat(host[valid]),
                'nonpositive':int(sum(valid&(dt<=0))),'gaps':int(sum(gap)),
                'duplicate_vectors':int(sum(valid&np.all(np.diff(x,axis=0)==0,axis=1))),
                'arrival_minus_device_dt_ms':stat((host-dt)[valid])}
            if tag=='ALL':
                for j in np.where(gap|(dt<=0))[0]:res.append(rows[j+1])
            summary['timing'][key]=tt
    table(out/'gaps.csv',res)
    ranges=folder/'windows.json'
    if ranges.exists():
        for name,w in json.loads(ranges.read_text()).items():
            if name.removesuffix('_QC') not in ('empty','loaded'):continue
            rows=[r for r in stream if r['segment']==w[0] and w[1]<=r['host_s']<w[2]]
            if name.endswith("_QC"):rows=[r for r in rows if not r["isolated_step"]]
            if len(rows)<3:continue
            x=np.array([[r[f'S{i}'] for i in range(1,5)] for r in rows]);t=np.array([r['device_ms'] for r in rows])/1000
            t-=t[0];good=(np.diff(t)>0)&(np.diff(t)<.156)
            stats=[]
            for i,y in enumerate(x.T,1):
                diff=np.diff(y)[good]
                slope,offset=np.polyfit(t,y,1)
                stats.append(dict(window=name,channel=f'S{i}',**stat(y),drift_10s=float(y[t>=t[-1]-10].mean()-y[t<10].mean()),
                       slope_per_min=slope*60,detrended_sd=float(np.std(y-offset-t*slope)),adjacent_sd=float(diff.std()/np.sqrt(2)),
                       repeated_fraction=float((diff==0).mean())))
            summary['static'][name]=dict(window=w,n=len(rows),span_s=float(t[-1]),channels=stats,
                    corr=np.corrcoef(x.T).tolist(),diff_corr=np.corrcoef(np.diff(x,axis=0)[good].T).tolist())
        table(out/'static.csv',[s for v in summary['static'].values() for s in v['channels']])
    save(out/'summary.json',summary)
    print('frames',len(stream),'segments',stream[-1]['segment'],'last time',round(stream[-1]['host_s'],2))
    for key,v in summary['timing'].items():
        if key.endswith('_ALL') or v['frames']>50:
            print(key,v['frames'],round(v['device_s'],2),round(v['rate_hz'] or 0,4),'gaps',v['gaps'])
    return summary
if __name__=='__main__':run()
