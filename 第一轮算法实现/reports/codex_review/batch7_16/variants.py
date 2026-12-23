"""Independent receipt tests. Invoke from the implementation root, offline."""
from copy import deepcopy as clone
from itertools import product
import sys,json
sys.path[:0]=['.','experiments/A15']
import reproduce_a09_integration as g

def fixture(mode):
    source={}
    b=g.RepetitionLedger(session_id=g.SESSION,set_id=g.SET)
    for side,label,n,t in [('left','Juniper',31,4100.),('right','Maple',52,4135. if mode=='synchronous' else 5850.)]:
        source[side]=g.event(side,n,t,prefix='rep-'+label)
        b.ingest_candidates(main=[dict(id=label+str(n),side=side,kind='activity',
            start_ms=t,end_ms=t+1200,event_time_ms=t+1200,available_at_ms=t+1300,
            source_path='arm-ring',source_ids=['test-sensor-'+side],score=1.,revision=1)])
    l,r=[source[s] for s in ('left','right')]
    def pair(left,right):
        return clone(g.pair_bilateral(left,right,mode,limits={'clock_group_id':g.CLOCK}).receipts[0])
    both=pair([l],[r])
    single={'left':pair([l],[]),'right':pair([],[r])}
    assert both['payload']['pairing_status']=='paired'
    assert all(x['payload']['pairing_status']=='unpaired' for x in single.values())
    return b,both,single

def send(b,api,items):
    if api=='replace':return b.ingest_pairing_receipts(items,replace_existing=True)
    return b.replan_pairing_receipts(items)

def info(b):
    return dict(units=b.counts().event_units,groups=len(b._groups),alternating=len(b._alternating_relations),
                evidence=len(b._evidence),retired=len(b._superseded_receipt_ids),notices=len(b._notices),
                histories=[len(b._superseded_groups),len(b._superseded_alternating)])
def rejected(r):
    return any('reject' in n and n.split(':')[-1] for n in r.notes)
def reject_case(mode,api,reverse,side,case):
    b,both,singles=fixture(mode)
    # Exercise populated history, inactive evidence and restoration before the malformed input.
    for receipts in ([both],[],[both]):
        assert not rejected(send(b,api,receipts))
    assert len(b._groups)+len(b._alternating_relations)==1
    other=singles['right' if side=='left' else 'left']
    item=singles[side]
    item['id']='ev-0000' if side=='left' else 'ev-zzzz'
    p=item['payload']
    assert p['side_revision']==1
    if 'clear' in case:
        p['member_ids']=[]
        if case=='clear_roles_alone':
            del p['side'],p['side_revision']
        if case=='clear_legacy':del p['pairing_status']
        if case=='clear_empty':p['pairing_status']='empty_pair'
        if case=='clear_wrapped':item={'evidence':item}
        items=[item] if case=='clear_solo' else [other,item]
    else:
        if case=='paired_legacy':del p['pairing_status']
        if case=='paired_status':p['status']=p.pop('pairing_status')
        if case=='paired_result':p['result']=p.pop('pairing_status')
        if case=='paired_wrapped':item={'evidence':item}
        if case=='paired_new_ids':
            both=clone(both)
            both['id']='ev-mid'
            p['pairing_version']=both['payload']['pairing_version']
        items=[item,both]
        if case=='paired_duplicate':items.append(clone(both))
    if reverse:items.reverse()
    before=info(b)
    old=clone(vars(b))
    view=clone(b.snapshot().to_dict())
    r=send(b,api,items)
    diff=[k for k in old.keys()|vars(b).keys() if old.get(k)!=vars(b).get(k)]
    ok=bool(rejected(r) and not diff and view==b.snapshot().to_dict() and not r.changed and not r.accepted_evidence_ids and not r.new_notices)
    return dict(mode=mode,api=api,reverse=reverse,side=side,case=case,before=before,after=info(b),
                diff=diff,accepted=r.accepted_evidence_ids,changed=r.changed,notes=r.notes,ok=ok)

def control(mode,api,case):
    b,both,singles=fixture(mode)
    if case=='append':
        first=b.ingest_pairing_receipts([both])
    else:first=send(b,api,[both,clone(both)])
    start=info(b)
    assert len(first.accepted_evidence_ids)==1 and start['groups']+start['alternating']==1
    assert start['units']==(1 if mode=='synchronous' else 2)
    trace=clone(singles['right'])
    trace.update(id='ev-provenance',source_ids=['rep-Maple52','stream-archive'],payload={'pairing_status':'empty','member_ids':[],'member_roles':{}})
    opts={'withdraw':[],'trace':[trace],'one':[singles['left']],'two':list(singles.values()),
          'replay':[both,clone(both)],'single_duplicate':[singles['right'],clone(singles['right'])]}
    old=clone(vars(b))
    r=b.ingest_pairing_receipts([both]) if case=='append' else send(b,api,opts[case])
    middle=info(b)
    if case in ('replay','append'):
        ok=vars(b)==old and not r.changed and not r.accepted_evidence_ids
    else:
        ok=middle['groups']==middle['alternating']==0 and middle['units']==2
    restore=send(b,api,[both])
    after=info(b)
    ok=ok and not rejected(r) and not rejected(restore) and all(start[k]==after[k] for k in ('groups','alternating','units'))
    return dict(mode=mode,api=api,case=case,start=start,middle=middle,after=after,notes=r.notes,ok=ok)

modes=['synchronous','alternating']
apis=['replan','replace']
bad=['clear_solo','clear_roles_alone','clear_legacy','clear_empty','clear_wrapped','paired_current',
     'paired_legacy','paired_status','paired_result','paired_wrapped','paired_new_ids','paired_duplicate']
good=['withdraw','trace','one','two','replay','single_duplicate','append']
invalid=[reject_case(*x) for x in product(modes,apis,[False,True],['left','right'],bad)]
valid=[control(*x) for x in product(modes,apis,good) if x[2]!='append' or x[1]=='replan']
fails=[v for v in invalid+valid if not v['ok']]
print(json.dumps(dict(invalid=len(invalid),valid=len(valid),failed=len(fails),failures=fails,rows=invalid+valid),indent=2))
sys.exit(int(bool(fails)))
