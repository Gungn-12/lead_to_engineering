"""Run with python3 -B from the implementation root. In-memory fixtures, no source changes."""
import sys,json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
sys.path[:0]=['.','tests/unit/A11','tests/unit/A09']
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import build_offline_assembly,load_offline_assembly_config,validate_offline_clock
from smartmuscle.repetitions import RepetitionLedger
from a09_helpers import flex_for_gap,main_candidate
import test_a11_state_contract as t
out={}
def test(label,fn):
 try:out[label]=fn()
 except Exception as exc:out[label]={'error':type(exc).__name__,'reason':str(exc)[:200]}
def next_case(refused):
 rep=t.base_rep(end_ms=4000)
 cand=t.turn_candidates(rep,t.hold_signals(rep_end=4000),strategy='extended',flex_evidence=t.top_hold_evidence())
 ledger=RepetitionLedger(session_id=rep['session_id'],set_id=rep['set_id'])
 args={'flex':flex_for_gap(5100,5300,start=4500,end=7500)} if refused else {}
 ledger.ingest_candidates(main=[main_candidate('x',4500,7500)],**args)
 if refused:ledger.resolve_pending(None)
 now=ledger.active_reps()
 nxt=(now.refused_events if refused else now.events)[0].to_record()
 res=t.resolve_phases(rep,cand,next_rep=nxt)
 rows=res.to_a01_records(rep,next_rep=nxt)
 rest=[{**{k:a.get(k) for k in ['start_ms','end_ms','available_at_ms','before_rep_id','status']},'valid':t.validate_record(a).valid} for a in rows if a['record_type']=='rest_interval']
 return dict(next_record_valid=t.validate_record(nxt).valid,nxt={k:nxt.get(k) for k in ['id','status','countable','available_at_ms','session_id','set_id']},resolution=res.status,rest=rest)
for f in (True,False):test('A11_refused_'+str(f),lambda:next_case(f))
def config():
 a=build_offline_assembly(dict(load_offline_assembly_config(),pairing_mode='mixed',single_session_only=False))
 return dict(pairing_mode=a.config['pairing_mode'],single_session_only=a.config['single_session_only'],events=len(a.run_session(b)['events']['snapshot']))
test('A00_grid',lambda:validate_offline_clock({'imu':SimpleNamespace(t_session_ms=(0,10,110,111),sample_rate_hz=100)},allow_verified_positive_jump=True,verified_positive_jumps_ms=(100,)))
a,b=datasets.build_manifest().sessions[:2]
data=acquisition.load_session(b.session_source(),mode='csv')
def summary(res):
 ev=res['events']['snapshot']
 return dict(source=res['input']['a02_loaded_session_id'],business=res['input']['session_id'],n=len(ev),classes=res['classification']['paths'],statuses=res['classification']['statuses'],crossing=[{k:e.get(k) for k in ('id','start_ms','end_ms','status','countable','session_id')}for e in ev if e['start_ms']<37000 and e['end_ms']>37000],clock=res['input']['clock'].get('mode'))
def modified(gap=False,zero=False,verified=False):
 streams={}
 for k,v in data.streams.items():
  times=tuple(t+1000 if t>=37000 else t for t in v.t_session_ms) if gap else v.t_session_ms
  vals=tuple(tuple(row[:6])+(0.,0.,0.) for row in v.values) if zero and k=='imu' else v.values
  streams[k]=replace(v,t_session_ms=times,values=vals)
 with patch.object(acquisition,'load_session',return_value=replace(data,streams=streams)):
  return summary(build_offline_assembly().run_session(b,verified_positive_jumps_ms=(1002.,1010.,1020.) if verified else ()))
test('A00_custom_config',config)
test('A00_normal',lambda:summary(build_offline_assembly().run_session(b)))
test('A00_swap',lambda:summary(build_offline_assembly().run_session(replace(b,session_id=a.session_id))))
test('A00_undeclared',lambda:modified(gap=True))
test('A00_gap',lambda:modified(gap=True,verified=True))
test('A00_zero_mag',lambda:modified(zero=True))
print(json.dumps(out,indent=2,ensure_ascii=False))
