#!/usr/bin/env python3
from __future__ import annotations
import json, shutil, sys, tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parent
E=Path(__file__).resolve().parents[3]
if str(E) not in sys.path: sys.path.insert(0,str(E))
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline import build_offline_assembly, OfflineInputError
A,B=datasets.build_manifest().sessions[:2]
loaded=acquisition.load_session(B.session_source(),mode='csv')
out={}
def check(label, fn):
    hit={'detector':0,'ledger':0}
    def bomb_detect(*a,**k): hit['detector']+=1; raise AssertionError('A08 must not be called')
    def bomb_ledger(*a,**k): hit['ledger']+=1; raise AssertionError('A09 must not be called')
    try:
        with patch('smartmuscle.detection.predict_offline',bomb_detect), \
             patch('smartmuscle.detection.push_samples',bomb_detect), \
             patch('smartmuscle.repetitions.RepetitionLedger',bomb_ledger):
            fn()
    except OfflineInputError as e:
        out[label]={'rejected':True,'reason':str(e),'a08_or_a09_called':bool(hit['detector'] or hit['ledger']),'hit':hit}
    except AssertionError as e:
        out[label]={'rejected':False,'reason':str(e),'a08_or_a09_called':True,'hit':hit}
    else:
        out[label]={'rejected':False,'reason':'unexpected success','a08_or_a09_called':bool(hit['detector'] or hit['ledger']),'hit':hit}
with tempfile.TemporaryDirectory(dir=D/'tmp') as td:
    root=Path(td)
    for name in ('emg','imu','flex'):
        q=root/getattr(B,name+'_file'); q.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(getattr(A,name+'_path'),q)
    for via in ('offline','chunks'):
        check('named_copy_'+via,lambda via=via: build_offline_assembly().run_session(replace(B,sessions_dir=root),via=via))
with tempfile.TemporaryDirectory(dir=D/'tmp') as td:
    root=Path(td)
    for name in ('emg','imu','flex'):
        q=root/getattr(B,name+'_file'); q.parent.mkdir(parents=True,exist_ok=True); q.symlink_to(getattr(A,name+'_path'))
    for via in ('offline','chunks'):
        check('other_symlink_'+via,lambda via=via: build_offline_assembly().run_session(replace(B,sessions_dir=root),via=via))
imu=loaded.streams['imu']
shifted={**loaded.streams,'imu':replace(imu,t_session_ms=tuple(x+40000.0 for x in imu.t_session_ms))}
with patch.object(acquisition,'load_session',return_value=replace(loaded,streams=shifted)):
    for via in ('offline','chunks'):
        check('shifted_origin_'+via,lambda via=via: build_offline_assembly().run_session(B,via=via))
out['all_rejected_before_downstream']=all(v['rejected'] and not v['a08_or_a09_called'] for v in out.values())
(D/'negative_guard_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
print(json.dumps(out['all_rejected_before_downstream']))
