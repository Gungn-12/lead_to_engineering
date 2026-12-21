"""Recompute the device-specific corner mapping from labelled baseline/press windows."""
import csv, json, hashlib
from pathlib import Path
from inspect_presses import inspect
import numpy as np

here = Path(__file__).resolve().parent
session = '20261220_140834'
source = here.parent / '04_原始实验数据' / session / 'events.jsonl'
export = here.parent / '06_测量性能评估' / session
with (export/'frames.csv').open(encoding='utf-8-sig') as f:
    frames=list(csv.DictReader(f))
source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
assert source_hash==json.loads((export/'summary.json').read_text())['source_sha256']
with (export.parent/'20261220_132440'/'corners.csv').open(encoding='utf-8-sig') as f:
    previous=list(csv.DictReader(f))
tested=[('A','redo_A','左近','右下',-1,-1),('B','redo_B','左远','右上',-1,1),
        ('C','foot_C','右远','左上',1,1),('D','foot_D','右近','左下',1,-1)]
layout={}; evidence=[]
for corner,tag,front,back,sx,sy in tested:
    trials=inspect(source,tag,2100)
    assert len(trials)==3 and len({r['dominant'] for r in trials})==1
    ch=trials[0]['dominant']
    old=[r for r in previous if r['position']==front]
    assert len(old)==5 and all(r['late_dominant']==ch for r in old)
    for n,r in enumerate(trials,1):
        a,d=r['host_s'],r['duration']
        chosen=[f for f in frames if f['condition']==tag and a+.22*d<=float(f['host_s'])<a+.82*d]
        assert len(chosen)>=6 and all(not f['exclude_reason'] and not f['isolated_step'] for f in chosen)
        assert 1<d<3.5 and r['ratio']>10
        evidence.append(dict(corner=corner,top=front,underside=back,tag=tag,trial=n,host_s=a,duration_s=d,
            first_central_frame=chosen[0]['frame_index'],last_central_frame=chosen[-1]['frame_index'],
            **{f'delta_S{i}':v for i,v in enumerate(r['delta'],1)},dominant=ch,ratio=r['ratio'],gaps=r['gaps']))
    layout[corner]=dict(top_view=front,bottom_view=back,channel=ch,adc_index=int(ch[1])-1,
        x_sign=sx,y_sign=sy,support_center_mm=None,direct_confirmations=3,previous_late_confirmations=5)
    print(corner,ch,np.median([r['delta'] for r in trials],axis=0))
assert sorted(c['adc_index'] for c in layout.values())==list(range(4))
with (here/'逐脚按压证据.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=evidence[0])
    writer.writeheader();writer.writerows(evidence)
record=dict(device='WSD-Scale',firmware='3.1.05_18',session=session,sha256=source_hash,
    scope='仅限本次实测秤。正面朝上，指示灯边靠近观察者，X向右、Y朝远端。底面视图保持灯边在下。',
    channel_order=['S1','S2','S3','S4'],corners=layout,spacing_mm={'horizontal':None,'longitudinal':None},
    force_calibrated=False,metric_cop_available=False)
(here/'四角通道映射.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
