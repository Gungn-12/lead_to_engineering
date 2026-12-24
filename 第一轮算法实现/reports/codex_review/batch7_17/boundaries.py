"""Independent synthetic orders boundary checks. Run at E with released A00 gate."""
from raw import fixture,attempt,view,refused,cp,json,sys
from smartmuscle.pipeline.pairing_order_16 import submit_pairing_snapshot as submit, ordered_pairing_snapshot_envelope as wrap
from smartmuscle.repetitions.evidence import evidence_digest
from dataclasses import replace
from collections import Counter
rows=[]
def record(case,ok,**kw):
    rows.append(dict(api=api,case=case,ok=bool(ok),**kw))
def accepted(out):
    return not out.get('error') and not any('reject' in n for n in out['notes'])
def check(api):
    a,b,_=fixture()
    pending=a.snapshot()
    before=cp(vars(b))
    wait=submit(b,pending,api=api)
    record('unsettled',wait.status=='waiting_unsettled' and before==vars(b) and b.counts().event_units==3)
    a.advance_watermark(0)
    early=cp(a.snapshot())
    a.advance_watermark(2780)
    solo=cp(a.snapshot())
    u=a.advance_watermark(6710)
    full=cp(a.snapshot())
    early_env,solo_env,env=map(wrap,(early,solo,full))
    record('source',early.snapshot_seq<solo.snapshot_seq<full.snapshot_seq and len(early_env['receipts'])==0 and len(solo_env['receipts'])==1 and len(env['receipts'])==2)
    marked=env['receipts']
    bare=cp(marked)
    for q in bare:q['payload'].pop('pairing_order')
    record('delta_identity',bare==list(u.new_receipts) and all(evidence_digest(x)==evidence_digest(y) for x,y in zip(marked,bare)))
    _,legacy,_=fixture()
    x=attempt(legacy,bare,api)
    y=attempt(legacy,env,api)
    record('legacy_upgrade',accepted(x) and accepted(y) and y['after']==x['after'] and not y['new_notices'] and not y['changed'],legacy=x,ordered=y)
    live=attempt(b,env,api)
    record('full',accepted(live) and live['after']['units']==2,detail=live)
    for k,v in [('generation',False),('snapshot_seq',True),('pending_count',-1),('finalized_set',0),('session_id','other'),('set_id','other'),('watermark_ms',-4),('schema_version','other'),('snapshot_version','wrong')]:
        bad=cp(env)
        for block in [bad['pairing_order']]+[r['payload']['pairing_order'] for r in bad['receipts']]:block[k]=v
        r=attempt(b,bad,api)
        record('invalid_'+k,refused(r),detail=r)
    mixed=cp(marked)
    mixed[0]['payload'].pop('pairing_order')
    other=cp(marked)
    other[0]['payload']['pairing_order']=cp(other[0]['payload']['pairing_order'])
    other[0]['payload']['pairing_order']['snapshot_seq']+=1
    for case,data in [('missing_one',mixed),('mixed_seq',other),('missing_all',bare),('same_seq_subset',marked[-1:]),('late_empty',early_env),('late_solo',solo_env)]:
        r=attempt(b,data,api)
        record(case,refused(r),detail=r)
    for case,data in [('replay',marked[::-1]),('duplicate_receipt',marked+marked[:1])]:
        r=attempt(b,data,api)
        record(case,accepted(r) and not r['different'] and not r['changed'] and not r['new_notices'],detail=r)
    r=attempt(b,[],api)
    record('explicit_withdraw',accepted(r) and r['after']['units']==3,detail=r)
    r=attempt(b,solo_env,api)
    record('late_after_withdraw',refused(r),detail=r)
    a,b,_=fixture()
    a.advance_watermark(6710)
    old=cp(a.snapshot())
    r=submit(b,old,api=api)
    assert r.submitted and view(b)['units']==2
    a.reset_stream()
    b.reset_stream()
    before=cp(vars(b))
    waiting=submit(b,a.snapshot(),api=api)
    record('reset_wait',waiting.status=='waiting_unsettled' and before==vars(b) and view(b)['units']==2)
    a.advance_watermark(0)
    low=cp(a.snapshot())
    r=attempt(b,wrap(low),api)
    record('reset_settled_empty',low.generation>old.generation and accepted(r) and view(b)['units']==3,detail=r)
    r=attempt(b,wrap(old),api)
    record('late_after_reset',refused(r),detail=r)
    a.advance_watermark(6710)
    r=attempt(b,wrap(a.snapshot()),api)
    record('new_generation_restore',accepted(r) and view(b)['units']==2,detail=r)
    for op in ('start_set','start_session'):
        getattr(b,op)('different')
        before=cp(vars(b))
        out=submit(b,old,api=api)
        record(op,out.status=='blocked_precondition' and before==vars(b))
    # Observe the limits of the assembly layer on a truncated, otherwise authentic structure.
    a,b,_=fixture()
    a.advance_watermark(3100)
    assert submit(b,a.snapshot(),api=api).submitted and view(b)['units']==2
    a.advance_watermark(6710)
    bad=replace(a.snapshot(),finalized_receipts=())
    out=submit(b,bad,api=api)
    record('observation_truncated_snapshot',view(b)['units']==2,status=out.status,after=view(b))
for api in ('replan','replace'):
    try:check(api)
    except Exception as exc:record('unexpected_exception',False,exception=repr(exc))
fail=Counter(r['case'] for r in rows if not r['ok'])
print(json.dumps(dict(total=len(rows),failures=fail,rows=rows),ensure_ascii=False,indent=2))
sys.exit(int(bool(fail)))
