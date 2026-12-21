import sys
from pathlib import Path
import json,numpy as np
p=Path(__file__).resolve().parents[1]/'04_原始实验数据'/'20261220_140834'/'events.jsonl'
rows=[]
for line in p.read_text().splitlines():
    if not line.endswith('}'):continue
    e=json.loads(line)
    if e['event']!='data' or (len(sys.argv)>1 and e['condition']!=sys.argv[1]):continue
    v=bytes.fromhex(e['hex'])
    rows.append([e['t'],*[int.from_bytes(v[j:j+3],'big',signed=True) for j in (6,9,12,15)]])
if not rows:raise SystemExit()
a=np.array(rows)
x=a[:,1:]; t=a[:,0]
base=np.median(x[t<t[0]+2],axis=0)
print(len(t),round(t[-1],1),'base',base)
for s in range(max(int(t[0]),int(t[-1])-int(sys.argv[2] if len(sys.argv)>2 else 23)),int(t[-1])+1):
    sample=x[(t>=s)&(t<s+1)]
    if len(sample):print(s,*np.rint(np.median(sample,axis=0)-base).astype(int))
