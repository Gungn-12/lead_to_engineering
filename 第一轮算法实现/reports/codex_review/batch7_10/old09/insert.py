"""Run from 第一轮算法实现. Real A09 revisions of next_rep and A11 public PhaseLedger.observe."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger, resolve_phases
rep,c=t._current_case()
a,l=t._next_ledger(rep)
p=PhaseLedger()
for idx,(name,start,end) in enumerate([('x',8000,11000),('y',4500,7500)]):
 l.ingest_candidates(main=[a.main_candidate(name,start,end)])
 active=l.active_reps().events
 nxt=min(active,key=lambda e:e.start_ms).to_record()
 assert t.validate_record(nxt).valid
 receipt=p.observe(rep,c,next_rep=nxt,message_id='m'+str(idx),observed_at_ms=11500+idx*100)
 current=receipt.active[0]
 result=resolve_phases(rep,c,next_rep=nxt)
 rest=t._rest_record(current.to_a01_records(rep))
 print(json.dumps(dict(active=[e.id for e in active],next_id=nxt['id'],next_revision=nxt['revision'],next_available=nxt['available_at_ms'],reason=receipt.reason,active_next_id=current.next_rep_ref['rep_id'],ledger_rest_end=rest['end_ms'],direct_rest_end=result.rest_interval.end_ms,rest_valid=t.validate_record(rest).valid)))
