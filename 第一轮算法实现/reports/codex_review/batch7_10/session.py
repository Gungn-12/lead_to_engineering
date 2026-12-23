"""Public A09 -> A11, formal current record without a session, known ledger session."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger,PhaseInputError
rep,_=t._current_case()
h,src=t._next_ledger(rep)
src.ingest_candidates(main=[h.main_candidate('r',0,4000)])
current=src.active_reps().events[0].to_record()
assert t.validate_record(current).valid and 'session_id' not in current
c=t.turn_candidates(current,t.hold_signals(rep_end=4000),strategy='extended',flex_evidence=t.top_hold_evidence())
def event(session):
 h,a=t._next_ledger(dict(rep,session_id=session))
 a.ingest_candidates(main=[h.main_candidate('x',4500,7500)])
 e=a.active_reps().events[0]
 assert e.session_id==session and t.validate_record(e.to_record()).valid
 return e
def observe(p,nxt,i):
 before=p.snapshot()
 try:
  o=p.observe(current,c,next_rep=nxt,message_id=str(i),observed_at_ms=8000+i*100)
  reason=o.reason
  accepted=o.accepted
 except PhaseInputError as e:
  reason=e.code
  accepted=False
 active=p.active_phases()
 rest=t._rest_record(active[0].to_a01_records(current)) if active else None
 return dict(accepted=accepted,reason=reason,ledger_session=p.session_id,next_session=active[0].next_rep_ref['session_id'] if active else None,state_unchanged=before==p.snapshot(),revision=active[0].revision if active else None,watermark=p.watermark_ms,rest_valid=bool(rest and t.validate_record(rest).valid))
session=rep['session_id']
e=event(session)
result={'other':observe(PhaseLedger(session),event('other-session'),0)}
for name,pair in [('event_record',(e,e.to_record())),('record_event',(e.to_record(),e))]:
 p=PhaseLedger(session)
 result[name]=[observe(p,n,i) for i,n in enumerate(pair)]
print(json.dumps(result,indent=2))
