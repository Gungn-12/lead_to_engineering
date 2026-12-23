"""Cross-check revision and duplicate handling using real A09 objects or A01 records."""
import sys, json, itertools, copy
sys.path[:0]=['.','tests/unit/A11']
from test_a11_batch7_10_replay import _session_case,elbow_trajectory
from smartmuscle.phase import PhaseLedger
a,b=_session_case('A'),_session_case('B')
def put(p,x,mid,time,fmt,turn=None,rev=None):
    r,c,n=x
    if fmt: r,n=r.to_record(),n.to_record()
    opt={} if turn is None else dict(predicted_class='curl',vision=elbow_trajectory(turn_ms=turn,end_ms=3000.0))
    return p.observe(r,c,next_rep=n,observed_at_ms=time,message_id=mid,revision=rev,**opt)
rows=[]
for formal,reset,mid,turn,at in itertools.product([False,True],[False,True],['new',None],[None,800.,750.],[8000,8600]):
    p=PhaseLedger()
    for i,t in enumerate([None,800.,750.]):
        z=put(p,a,'m'+str(i),8000+100*i,formal,t)
        assert z.accepted and z.revision==i+1
    assert put(p,b,'b',8500,False).accepted
    if reset: p.reset_stream('gap')
    prior=copy.deepcopy(p._checkpoint())
    z=put(p,a,mid,at,not formal,turn)
    keep=not z.accepted and not z.changed and not z.session_switched and z.session_id=='B' and prior==p._checkpoint()
    fresh=put(p,a,mid,8800,not formal,700.)
    rows.append(dict(initial_record=formal,reset=reset,mid=mid,replayed_turn=turn,arrival=at,reason=z.reason,unchanged=keep,reuse_fresh=fresh.accepted and fresh.session_switched and fresh.session_id=='A' and fresh.revision==4))
p=PhaseLedger()
put(p,a,'a1',8000,False)
put(p,a,'a2',8100,False,800.)
put(p,b,'b',8500,False)
explicit=[]
for rev in [1,2,5]:
    before=copy.deepcopy(p._checkpoint())
    z=put(p,a,'explicit'+str(rev),8600,True,rev=rev)
    explicit.append([rev,z.reason,z.accepted,z.revision,z.session_id,before==p._checkpoint()])
success=sum(x['unchanged'] and x['reuse_fresh'] for x in rows)
print(json.dumps(dict(passed=success,total=len(rows),explicit=explicit,rows=rows),indent=2))
assert success==len(rows)==48 and [x[1] for x in explicit]==['stale_revision','revision_conflict','session_switch'] and explicit[-1][2:5]==[True,5,'A']
