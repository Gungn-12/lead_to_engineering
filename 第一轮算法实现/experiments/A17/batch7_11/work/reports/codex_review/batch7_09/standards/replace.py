"""Run from 第一轮算法实现. Real A09 revisions of next_rep and A11 public PhaseLedger.observe."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger, resolve_phases
rep,c=t._current_case()
a,l=t._next_ledger(rep)
p=PhaseLedger()
for idx in range(2):
 if idx==0:l.ingest_candidates(main=[a.main_candidate('x',4500,7500)])
 if idx==1:
  l.ingest_candidates(main=[a.main_candidate('x',4500,7500,revision=2)],flex=a.flex_for_gap(5100,5300,start=4500,end=7500),evidence=[a.flex_evidence("bottom_release",interval=(5100.,5300.)),a.direction_evidence(True,interval=(5100.,5300.))])
 active=l.active_reps().events
 nxt=min(active,key=lambda e:e.start_ms).to_record()
 assert t.validate_record(nxt).valid
 receipt=p.observe(rep,c,next_rep=nxt,message_id='m'+str(idx),observed_at_ms=8000+idx*100)
 current=receipt.active[0]
 result=resolve_phases(rep,c,next_rep=nxt)
 rest=t._rest_record(current.to_a01_records(rep))
 print(json.dumps(dict(active=[(e.id,e.status,e.revision,e.supersedes) for e in active],next_id=nxt['id'],parent_status=l.history_events("rep-x")[-1].status,direct_next_id=result.next_rep_ref["rep_id"],next_revision=nxt['revision'],next_available=nxt['available_at_ms'],reason=receipt.reason,active_next_id=current.next_rep_ref['rep_id'],ledger_rest_end=rest['end_ms'],direct_rest_end=result.rest_interval.end_ms,rest_valid=t.validate_record(rest).valid)))
