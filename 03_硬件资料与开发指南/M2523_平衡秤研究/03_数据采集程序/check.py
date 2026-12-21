"""Live check of group timing and relative channels. No device access."""
from analysis import folder,decode
from collections import defaultdict
import json,sys,numpy as np
data=defaultdict(list)
for line in (folder/'events.jsonl').read_text().splitlines():
    e=json.loads(line)
    if e['event']=='data':
        data[e['segment']].append([e['t'],*decode(bytes.fromhex(e['hex'])[:19])[:5]])
    if e['event']=='label':print(e['condition'],round(e['t'],1),end='  ')
print()
arr=np.asarray(data[1])
base=np.median(arr[(arr[:,0]>=30)&(arr[:,0]<190),2:],axis=0)
print('Reference',base)
duration=int(sys.argv[1]) if len(sys.argv)>1 else 25
step=float(sys.argv[2]) if len(sys.argv)>2 else 1
last=arr[-1,0]
for a in np.arange(max(0,int(last)-duration),last,step):
    vals=arr[(arr[:,0]>=a)&(arr[:,0]<a+step)]
    if not len(vals):continue
    v=vals[:,2:]-base
    print('%6.1f'%a,len(v),*np.round(np.median(v,axis=0)).astype(int),'span',round(np.max(np.ptp(v,axis=0))))
print('latest',last,'counts',[(i,len(l)) for i,l in data.items()])
