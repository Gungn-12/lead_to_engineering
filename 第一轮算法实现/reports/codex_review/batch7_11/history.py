"""Old A observation duplicated with another envelope after a later observation."""
import sys,json
sys.path[:0]=['.','tests/unit/A11']
import test_a11_batch7_10_replay as t
def test(mode):
    p=t.PhaseLedger()
    a,b=t._session_case('A'),t._session_case('B')
    rows=[]
    def step(x,mid,at,extra=False):
        rep,c,n=x
        prior=p._checkpoint()
        data=dict(predicted_class='curl',vision=t.elbow_trajectory(turn_ms=800.,end_ms=3000.)) if extra else {}
        result=p.observe(rep,c,next_rep=n,message_id=mid,observed_at_ms=at,**data)
        rows.append(dict(incoming=rep.session_id,message=mid,extra_evidence=extra,arrival=at,accepted=result.accepted,changed=result.changed,reason=result.reason,active=[(q.session_id,q.rep_id,q.revision) for q in result.active],ledger=p.session_id,epoch=p.epoch,watermark=p.watermark_ms,unchanged=prior==p._checkpoint()))
    step(a,'m1',8000)
    if mode not in ('latest','fresh'):step(a,'m2',8100,True)
    step(b,'b',8500)
    step(a,'m1' if mode=='original_id' else 'm3',8000 if mode=='original_time' else 8600, mode=='fresh')
    return dict(mode=mode,steps=rows)
print(json.dumps([test(m) for m in ['latest','original_id','fresh','old_content_new_id','original_time']],indent=2))
