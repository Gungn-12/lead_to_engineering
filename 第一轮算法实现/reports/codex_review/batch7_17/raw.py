"""Independent raw snapshot reordering. No business implementations. Run at E."""
from itertools import product
from copy import deepcopy as cp
import sys,json
sys.path[:0]=['.','experiments/A15']
import reproduce_a09_integration as g
def fixture(flip=False,shift=0):
    a=g.CoordinationLedger(session_id=g.SESSION,set_id=g.SET,limits={'t3_wait_ms':500.,'clock_group_id':g.CLOCK})
    b=g.RepetitionLedger(session_id=g.SESSION,set_id=g.SET)
    events=[]
    for side,prefix,index,t in [('right','Ash',18,1075.),('left','Beech',94,1110.),('right','Cedar',6,3520.)]:
        side=({'right':'left','left':'right'}[side] if flip else side)
        t+=shift
        item=g.event(side,index,t,prefix='rep-'+prefix)
        events.append(item)
        a.ingest(item,message_id='m-'+prefix)
        b.ingest_candidates(main=[dict(id=item['id'][4:],side=side,kind='activity',start_ms=t,end_ms=t+1200,
            event_time_ms=t+1200,available_at_ms=t+1300,source_path='arm-ring',source_ids=['s-'+side],score=1.,revision=1)])
    return a,b,events

def sequence(a,ms):
    a.advance_watermark(ms)
    return cp(list(a.snapshot().finalized_receipts))
def send(b,x,api):
    return b.replan_pairing_receipts(x) if api=='replan' else b.ingest_pairing_receipts(x,replace_existing=True)
def view(b):
    return dict(units=b.counts().event_units,groups=[list(g.member_ids) for g in b.active_reps().bilateral_groups],
        evidence=len(b._evidence),retired=len(b._superseded_receipt_ids),notices=len(b.recompute_notices()))
def attempt(b,x,api):
    before=view(b)
    state=cp(vars(b))
    try:
        out=send(b,x,api)
        record=dict(changed=out.changed,accepted=out.accepted_evidence_ids,notes=out.notes,new_notices=len(out.new_notices))
    except Exception as exc:
        record=dict(error=type(exc).__name__,message=str(exc))
    diff=[k for k in set(state)|set(vars(b)) if state.get(k)!=vars(b).get(k)]
    return dict(before=before,after=view(b),different=sorted(diff),**record)
def refused(r):
    return not r['different'] and not r.get('error') and not r['changed'] and not r['accepted'] and not r['new_notices'] and any('reject' in n for n in r['notes'])
def trial(flip,api,seen,reverse,stage,wire):
    shift=6300 if flip else 950
    a,b,_=fixture(flip,shift)
    old=sequence(a,shift+(2780 if stage=='solo' else 3100))
    assert len(old)==1
    fresh=sequence(a,shift+6710)
    assert len(fresh)==2
    if wire:
        old,fresh=json.loads(json.dumps([old,fresh]))
    if reverse:
        old.reverse()
        fresh.reverse()
    first=attempt(b,cp(old),api) if seen else None
    live=attempt(b,fresh,api)
    assert live['after']['units']==2 and live['after']['groups']
    late=attempt(b,old,api)
    again=attempt(b,fresh[::-1],api)
    ok=refused(late) and not again['different'] and not again.get('error') and not again['accepted'] and not again['changed'] and not any('reject' in n for n in again['notes'])
    return dict(flip=flip,api=api,seen=seen,reverse=reverse,stage=stage,wire=wire,ok=ok,first=first,live=live,late=late,replay=again)
if __name__=='__main__':
    bo=[False,True]
    rows=[trial(*v) for v in product(bo,['replan','replace'],bo,bo,['solo','pair'],bo)]
    print(json.dumps(dict(total=len(rows),passed=sum(x['ok'] for x in rows),rows=rows),indent=2))
    sys.exit(int(not all(x['ok'] for x in rows)))
