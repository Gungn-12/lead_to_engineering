import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger,resolve_phases
from dataclasses import replace
rep,c=t._current_case()
h,a=t._next_ledger(rep)
a.ingest_candidates(main=[h.main_candidate("x",4500,7500)])
orig=a.active_reps().events[0]
a.ingest_candidates(main=[h.main_candidate("x",4500,7500,revision=2)],flex=h.flex_for_gap(5100,5300,start=4500,end=7500))
a.ingest_candidates(evidence=[h.flex_evidence("bottom_release",interval=(5100.,5300.)),h.direction_evidence(True,interval=(5100.,5300.))])
child=a.active_reps().events[0]
print(json.dumps(dict(parent=orig.to_record(),parent_after=a.history_events('rep-x')[-1].to_record(),child=child.to_record())))
p=PhaseLedger()
def test(name,rep,c,p,nxt,ms):
 obs=p.observe(rep,c,next_rep=nxt,message_id=str(ms),observed_at_ms=ms)
 current=obs.active[0]
 rest=t._rest_record(current.to_a01_records(rep))
 print(json.dumps(dict(case=name,valid=t.validate_record(nxt if isinstance(nxt,dict) else nxt.to_record()).valid,accepted=obs.accepted,reason=obs.reason,active=current.next_rep_ref['rep_id'],direct=resolve_phases(rep,c,next_rep=nxt).next_rep_ref['rep_id'],ledger_session=p.session_id,active_next_session=current.next_rep_ref['session_id'],watermark=p.watermark_ms,rest_before=rest['before_rep_id'],rest_valid=t.validate_record(rest).valid)))
test('initial',rep,c,p,orig.to_record(),8000)
test('split',rep,c,p,child.to_record(),9000)
h,b=t._next_ledger(rep)
b.ingest_candidates(main=[h.main_candidate('r',0,4000)])
current=b.active_reps().events[0].to_record()
assert t.validate_record(current).valid
c=t.turn_candidates(current,t.hold_signals(rep_end=4000),strategy="extended",flex_evidence=t.top_hold_evidence())
print(json.dumps(dict(current=current,c_session=c.session_id)))
session=rep["session_id"]
test('wrong-session',current,c,PhaseLedger(session),replace(orig,session_id='different'),8000)
p=PhaseLedger(session)
test('correct-event',current,c,p,orig,8000)
test('same-record',current,c,p,orig.to_record(),8100)
