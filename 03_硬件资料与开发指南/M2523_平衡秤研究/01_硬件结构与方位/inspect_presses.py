"""Inspect one physical location at a time. Requires a separate baseline before pressing."""
import argparse, json
from pathlib import Path
import numpy as np

def inspect(source, tag, threshold):
    events=[json.loads(line) for line in source.read_text().splitlines() if line.endswith('}')]
    rows=[]
    for e in events:
        if e.get('condition')!=tag or e['event']!='data':continue
        b=bytes.fromhex(e['hex'])
        if len(b)!=19 or b[:2]!=b'\x02\x11':raise ValueError('Unexpected frame')
        rows.append((e['segment'],e['t'],int.from_bytes(b[2:6],'big'),*[int.from_bytes(b[i:i+3],'big',signed=True) for i in (6,9,12,15)]))
    if not rows:return []
    a=np.array(rows); t=a[:,1]; x=a[:,3:]
    if len(set(a[:,0]))>1:raise ValueError('Label spans multiple connections')
    if t[-1]-t[0]<2: return []
    base=np.median(x[t<t[0]+2],axis=0)
    z=x-base
    score=np.linalg.norm(z,axis=1)
    curve=np.median(np.lib.stride_tricks.sliding_window_view(np.pad(score,1,mode='edge'),3),axis=1)
    output=[]
    start=None
    for i,y in enumerate(curve):
        if y>threshold and start is None:start=i
        elif y<threshold*1350/2100 and start is not None:
            left=t[start]; span=t[i]-left
            if span>.6:
                idx=(t>=left+.22*span)&(t<left+.82*span)
                local=(t>=left-1.2)&(t<left-.25)
                ref=np.median(x[local],axis=0) if local.sum()>=4 else base
                delta=np.median(x[idx],axis=0)-ref
                q=np.sort(np.abs(delta))
                output.append(dict(label=tag,host_s=round(left,3),duration=round(span,3),
                    delta=delta.tolist(),dominant='S'+str(1+np.argmax(np.abs(delta))),
                    ratio=round(float(q[-1]/max(1,q[-2])),2),peak_to_peak=np.ptp(x[idx],axis=0).tolist(),
                    gaps=int(sum(np.diff(a[idx,2])>156))))
            start=None
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('session',type=Path)
    p.add_argument('labels',nargs='+')
    p.add_argument('--threshold',type=float,default=2100)
    args=p.parse_args()
    for label in args.labels:
        for event in inspect(args.session/'events.jsonl',label,args.threshold):
            print(json.dumps(event,ensure_ascii=False))
