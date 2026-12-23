import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_07_next_rep as t
from smartmuscle.phase import PhaseLedger,resolve_phases
from dataclasses import replace
rep,c=t._current_case()
print(rep)
h,a=t._next_ledger(rep)
x=h.main_candidate("x",4500,7500)
a.ingest_candidates(main=[x])
orig=a.active_reps().events[0]
print(orig)
def show(label):
 print(label,[(e.id,e.status,e.revision,e.supersedes) for e in a.active_reps().events])
show('initial')
a.ingest_candidates(main=[h.main_candidate("x",4500,7500,revision=2)],flex=h.flex_for_gap(5100,5300,start=4500,end=7500))
show("after_flex")
a.ingest_candidates(evidence=[h.flex_evidence("bottom_release",interval=(5100.,5300.)),h.direction_evidence(True,interval=(5100.,5300.))])
show("after_evidence")
p=PhaseLedger()
for m,e in enumerate([orig,a.active_reps().events[0]]):
 nxt=e.to_record()
 print('rev',nxt,t.validate_record(nxt).valid)
 obs=p.observe(rep,c,next_rep=nxt,message_id=str(m),observed_at_ms=8000+1000*m)
 print(obs.accepted,obs.reason,obs.active[0].next_rep_ref,resolve_phases(rep,c,next_rep=nxt).next_rep_ref)
del rep["session_id"]
p=PhaseLedger(c.session_id)
wrong=replace(orig,session_id='different')
print('wrong-session',p.observe(rep,c,next_rep=wrong,message_id='other',observed_at_ms=8000).accepted,p.session_id,p.active_phases()[0].next_rep_ref)
p=PhaseLedger(c.session_id)
for m,e in enumerate([orig,orig.to_record()]):
 obs=p.observe(rep,c,next_rep=e,message_id='dup'+str(m),observed_at_ms=8100+m)
 print('session_omitted',obs.accepted,obs.reason,obs.active[0].next_rep_ref)
