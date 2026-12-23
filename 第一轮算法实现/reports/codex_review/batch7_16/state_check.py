"""Replay published cases with full state comparisons at the second submit boundary."""
import contextlib,io,runpy,json
from copy import deepcopy
from itertools import product
with contextlib.redirect_stdout(io.StringIO()):
    suite=runpy.run_path('reports/codex_review/batch7_15/extra.py')
trial=suite['trial']
original=suite['submit']
def capture(b,api,items):
    prior=deepcopy(vars(b))
    view=deepcopy(b.snapshot().to_dict())
    out=original(b,api,items)
    current=vars(b)
    calls.append(dict(changed_attributes=sorted(k for k in set(prior)|set(current) if prior.get(k)!=current.get(k)),
                      state_same=prior==current,public_same=view==b.snapshot().to_dict(),
                      units=out.counts.event_units,changed=out.changed,accepted=list(out.accepted_evidence_ids),
                      notes=list(out.notes),new_notices=len(out.new_notices)))
    return out
trial.__globals__['submit']=capture
rows=[]
for name,api,rev in product(suite['cases'],('replan','replace'),(False,True)):
    calls=[]
    row=trial(api,rev,name)
    assert len(calls)==2
    last=calls[-1]
    kind='withdraw' if name in ('empty_withdraw','empty_memberless','legit_empty_trace','current_unpaired','valid_unpaired') else 'replay' if name=='replay' else 'reject'
    refused=any('reject' in x for x in last['notes'])
    ok=refused==(kind=='reject') and row['ok']
    if kind!='withdraw':
        ok=ok and last['state_same'] and last['public_same'] and not (last['accepted'] or last['changed'] or last['new_notices']) and last['units']==1
    else:
        ok=ok and last['units']==2 and not row['groups']
    rows.append(dict(case=name,api=api,reverse=rev,expected=kind,ok=ok,**last))
print(json.dumps(dict(total=len(rows),passed=sum(x['ok'] for x in rows),kinds={
    kind:sum(x['expected']==kind for x in rows) for kind in ('reject','withdraw','replay')},rows=rows),indent=2))
raise SystemExit(int(not all(x['ok'] for x in rows)))
