"""Single-field declaration probes. No writes, no import from the implementation under review beyond its public API."""
import json,sys
from itertools import product
from copy import deepcopy
sys.path[:0]=['.','experiments/A15']
import reproduce_a09_integration as g

def run(api,kind,field,value):
    b=g.make_a09(2110.,2140.)
    pair=deepcopy(g.pair_bilateral([g.event('left',1,2110.,prefix='rep-L')],[g.event('right',1,2140.,prefix='rep-R')]).receipts[0])
    def apply(x):
        if api=='replace':return b.ingest_pairing_receipts([x],replace_existing=True)
        return b.replan_pairing_receipts([x])
    assert apply(pair).counts.event_units==1
    one=deepcopy(pair)
    one['id']='ev-no-member-'+field
    one['payload']={'member_ids':[],'member_roles':{},'pairing_status':kind,field:value}
    before=deepcopy(vars(b))
    out=apply(one)
    return dict(api=api,kind=kind,field=field,units=out.counts.event_units,reason=out.notes,
        ok=before==vars(b) and not out.changed and not out.accepted_evidence_ids and any('reject' in n for n in out.notes))
fields=dict(side='right',side_revision=1,member_roles={'rep-R1':'right'},left_id='rep-L1',
    left_revision=1,right_id='rep-R1',right_revision=1)
rows=[run(a,k,f,fields[f]) for a,k,f in product(('replan','replace'),('empty','unpaired','empty_pair'),fields)]
print(json.dumps(dict(passed=sum(x['ok'] for x in rows),total=len(rows),rows=rows),indent=2))
sys.exit(int(not all(x['ok'] for x in rows)))
