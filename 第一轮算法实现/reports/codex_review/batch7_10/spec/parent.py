"""Real A09 late split, adjusted onset parent, then delayed original snapshot."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger
for start in (4500,4200):
 rep,c=t._current_case()
 h,a=t._next_ledger(rep)
 p=PhaseLedger()
 a.ingest_candidates(main=[h.main_candidate('x',start,7500)])
 old=a.active_reps().events[0].to_record()
 a.ingest_candidates(main=[h.main_candidate('x',4500,7500,revision=2)],flex=h.flex_for_gap(5100,5300,start=4500,end=7500),evidence=[h.flex_evidence('bottom_release',interval=(5100.,5300.)),h.direction_evidence(True,interval=(5100.,5300.))])
 child=a.active_reps().events[0].to_record()
 assert a.history_events('rep-x')[-1].status=='superseded' and child['supersedes']==[old['id']]
 for i,n in enumerate([old,child,old]):
  assert t.validate_record(n).valid
  result=p.observe(rep,c,next_rep=n,message_id=str(i),observed_at_ms=8000+i*100)
  r=result.active[0]
  rest=t._rest_record(r.to_a01_records(rep))
  print(json.dumps(dict(original_start=start,index=i,next=n['id'],next_start=n['start_ms'],supersedes=n.get('supersedes'),accepted=result.accepted,reason=result.reason,active_next=r.next_rep_ref['rep_id'],rest_before=rest['before_rep_id'],rest_end=rest['end_ms'],valid=t.validate_record(rest).valid,revision=r.revision,watermark=p.watermark_ms,a09_active=[e.id for e in a.active_reps().events])))
