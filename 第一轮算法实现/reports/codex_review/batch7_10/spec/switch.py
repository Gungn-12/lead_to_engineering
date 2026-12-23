"""Simulate accepted A -> accepted B -> exact duplicate of A."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger
p=PhaseLedger()
def session(s):
 rep,_=t._current_case()
 rep=dict(rep,session_id=s)
 h,a=t._next_ledger(rep)
 a.ingest_candidates(main=[h.main_candidate('r',0,4000),h.main_candidate('x',4500,7500)])
 current,nxt=a.active_reps().events
 assert current.session_id==nxt.session_id==s and all(t.validate_record(e.to_record()).valid for e in (current,nxt))
 c=t.turn_candidates(current,t.hold_signals(rep_end=4000),strategy='extended',flex_evidence=t.top_hold_evidence())
 return (current,c,nxt)
a,b=session('A'),session('B')
for (rep,c,nxt),m in [(a,'m1'),(b,'m2'),(a,'m1')]:
 rec=p.observe(rep,c,next_rep=nxt,message_id=m,observed_at_ms=8000)
 print(json.dumps(dict(message_id=m,session_in=rep.session_id,active=[(x.rep_id,x.session_id) for x in rec.active],session_out=p.session_id,reason=rec.reason,changed=rec.changed,accepted=rec.accepted,epoch=p.epoch,watermark=p.watermark_ms)))
