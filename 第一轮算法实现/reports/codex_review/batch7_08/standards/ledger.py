"""Run from 第一轮算法实现. Real A09 revisions of next_rep and A11 public PhaseLedger.observe."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger, resolve_phases
rep,c=t._current_case()
a,l=t._next_ledger(rep)
p=PhaseLedger()
for idx,(revision,end) in enumerate([(1,7500),(1,7500),(2,8500)]):
 l.ingest_candidates(main=[a.main_candidate('x',4500,end,revision=revision)])
 nxt=l.active_reps().events[0].to_record()
 assert t.validate_record(nxt).valid
 receipt=p.observe(rep,c,next_rep=nxt,message_id='m'+str(idx),observed_at_ms=nxt['available_at_ms'])
 current=receipt.active[0]
 result=resolve_phases(rep,c,next_rep=nxt)
 rest=t._rest_record(current.to_a01_records(rep))
 print(json.dumps(dict(next_revision=nxt['revision'],next_available=nxt['available_at_ms'],reason=receipt.reason,active_next_revision=current.next_rep_ref['revision'],ledger_rest_available=rest['available_at_ms'],direct_available=result.available_at_ms,rest_valid=t.validate_record(rest).valid)))
