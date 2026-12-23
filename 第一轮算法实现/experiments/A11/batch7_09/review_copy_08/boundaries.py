"""Run from 第一轮算法实现. Use temporary CSV copies here, leave all upstream files untouched."""
from dataclasses import replace
import sys,json,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=['.','tests/unit/A11']
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import build_offline_assembly,OfflineInputError
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger,resolve_phases
r=Path(__file__).resolve().parent
a,b=datasets.build_manifest().sessions[:2]
data=acquisition.load_session(b.session_source(),mode='csv')
assembly=build_offline_assembly()
def run(entry,via='offline'):
 try:
  z=assembly.run_session(entry,via=via)
 except OfflineInputError as err:
  return {'rejected':True,'reason':str(err)}
 es=z['events']['snapshot']
 cs=z['classification']['items']
 return dict(rejected=False,business=z['input']['session_id'],alias=z['input']['a02_loaded_session_id'],sha=z['input']['input_sha256'],n=len(es),starts={k:q['first_ms'] for k,q in z['input']['clock']['channels'].items()},first=es[0] if es else None,first_path=cs[0]['path'] if cs else None,paths=z['classification']['paths'])
out={'normal01':run(a),'normal02':run(b)}
with tempfile.TemporaryDirectory(dir=r) as td:
 root=Path(td)
 for name in ['emg','imu','flex']:
  q=root/getattr(b,name+'_file')
  q.parent.mkdir(exist_ok=True,parents=True)
  shutil.copyfile(getattr(a,name+'_path'),q)
 entry=replace(b,sessions_dir=root)
 for via in ('offline','chunks'):out['rebound_'+via]=run(entry,via)
for problem in ('local_zero','shift'):
 imu=data.streams['imu']
 if problem=='local_zero':
  imu=replace(imu,values=tuple(tuple(row[:6])+(0.,0.,0.) if 35000<=x<40000 else row for x,row in zip(imu.t_session_ms,imu.values)))
 else:
  imu=replace(imu,t_session_ms=tuple(x+40000 for x in imu.t_session_ms))
 with patch.object(acquisition,'load_session',return_value=replace(data,streams={**data.streams,'imu':imu})):
  for via in ('offline','chunks'):out[problem+'_'+via]=run(b,via)
rep,c=t._current_case()
h,ledger=t._next_ledger(rep)
p=PhaseLedger()
out['revisions']=[]
for idx,(revision,end) in enumerate([(1,7500),(1,7500),(2,8500)]):
 ledger.ingest_candidates(main=[h.main_candidate('x',4500,end,revision=revision)])
 nxt=ledger.active_reps().events[0].to_record()
 assert t.validate_record(nxt).valid
 receipt=p.observe(rep,c,next_rep=nxt,message_id='m'+str(idx),observed_at_ms=nxt['available_at_ms'])
 current=receipt.active[0]
 result=resolve_phases(rep,c,next_rep=nxt)
 rest=t._rest_record(current.to_a01_records(rep))
 out['revisions'].append(dict(next_revision=nxt['revision'],next_available=nxt['available_at_ms'],reason=receipt.reason,active_next_revision=current.next_rep_ref['revision'],ledger_rest_available=rest['available_at_ms'],direct_available=result.available_at_ms,rest_valid=t.validate_record(rest).valid))
print(json.dumps(out,indent=2))
