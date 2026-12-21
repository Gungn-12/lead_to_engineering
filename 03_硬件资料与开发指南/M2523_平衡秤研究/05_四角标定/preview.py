"""Read-only summary of a selected section of one M2523 recording."""
from pathlib import Path
import numpy as np,json,sys
root=Path(__file__).resolve().parents[1]
def load(session,tag=None):
    p=root/'04_原始实验数据'/session/'events.jsonl'
    rows=[]
    for line in p.read_text().splitlines():
        if not line.endswith('}'): continue
        r=json.loads(line)
        if r['event']!='data' or (tag and r['condition']!=tag):continue
        b=bytes.fromhex(r['hex'])
        assert len(b)==19 and b[:2]==b'\x02\x11'
        rows.append([r['t'],*[int.from_bytes(b[j:j+3],'big',signed=True) for j in (6,9,12,15)],int.from_bytes(b[2:6],'big'),r['segment'],r['n'],b[18]])
    return np.array(rows)
if __name__=='__main__':
    a=load(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else None)
    if not len(a):sys.exit('no samples')
    t=a[:,0];x=a[:,1:5]
    ref=np.median(x[t<t[0]+2],axis=0)
    print('n',len(a),'t',np.round(t[[0,-1]],2),'ref',ref)
    window=float(sys.argv[3]) if len(sys.argv)>3 else 1
    for start in np.arange(int(t[0]),t[-1]+.01,window):
        v=x[(t>=start)&(t<start+window)]
        if len(v):
            print('%6.1f'%start,*np.rint(np.median(v,axis=0)-ref).astype(int),'sum',round(np.median(np.sum(v-ref,axis=1))))
