"""Separate zero-return audit, using only live session tags and frozen coefficients."""
from relative import here,load,read,current,table,dump,root
import numpy as np, json, hashlib
fit=json.loads((here/'现场候选系数.json').read_text())
w=np.array(fit['relative_per_code'])
full=load(current)
source=root/'04_原始实验数据'/current/'events.jsonl'
digest=hashlib.sha256(source.read_bytes()).hexdigest()
assert digest==json.loads((root/'06_测量性能评估'/current/'summary.json').read_text())['source_sha256']
assert len(full)==2846
out=[];test={}
for tag,endtag in [('check1','postcheck'),('check2','endzero')]:
    a=load(current,tag); t=a[:,0]; b=np.median(a[t<t[0]+8,1:5],axis=0)
    assert len(set(a[:,6]))==1 and a[0,6]==4
    rows=read(here/f'固定零点明细_{tag}.csv')
    def save(name,lo,hi):
        s=full[(full[:,0]>=lo)&(full[:,0]<hi)&(full[:,6]==4)]
        assert len(s)>5
        med=np.median(s[:,1:5],axis=0)
        out.append(dict(round=tag,stage=name,from_s=lo,to_s=hi,n=len(s),**{f'S{i+1}':v for i,v in enumerate(med)},offset_U=float((med-b)@w)))
    save('起始空秤',t[0],t[0]+8)
    assert len(rows)==6
    for r in rows:
        l,h=map(float,[r['host_on'],r['host_off']])
        save(r['position']+'前',l-1.75,l-.35);save(r['position']+'后',h+.6,h+2)
        pred=np.array([float(r['fixed_S'+str(i)])for i in range(1,5)])@w
        assert abs(float(r['candidate_U'])-pred)<1e-10
    end=load(current,endtag)
    save('后续空秤末45帧',end[-45,0],end[-1,0]+1e-5)
    test[tag]={'start_zero_codes':b.tolist(),'end_offset_U':out[-1]['offset_U']}
table('空秤回零核对.csv',out)
dump('核验结果.json',dict(raw_digest=digest,frame_count=len(full),zero_checks=test,
    status='仅限单件物品的相对重复性实验，当前禁用',enabled=False,kg_calibration=None,newton_calibration=None))
print(test)
