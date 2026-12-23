"""Run from 第一轮算法实现 with python3 -B. Synthetic fixtures only."""
import sys,json,copy
sys.path[:0]=['.','tests/unit/A09','tests/unit/A16']
import test_pairing_revision as a
import test_a16_review as t
out={}
state,ledger,first,_=a._initial_flow()
ledger.ingest_candidates(main=[a.candidate('left','L1',3020.,4220.,revision=2)])
latest=state.snapshot().finalized_receipts
for key,snapshot in [('current',latest),('repeat',latest),('old_after_new',first.new_receipts),('restore',latest)]:
    v=ledger.replan_pairing_receipts(snapshot)
    out[key]=dict(changed=v.changed,units=v.counts.event_units,groups=[g.member_ids for g in v.bilateral_groups],receipts=[dict(x) for x in v.receipt_results])
def check(key,p,q):
    v=t.review_response(p,q)
    out[key]=dict(status=v.status,scope=v.scope,improved=v.improved,review_id=v.review_id,mdc_valid=v.mdc_valid,reasons=v.reasons,delta=v.changes['target_deviation_delta'])
check('positive',t._prompt(),t._post())
p,q=t._prompt(),t._post()
for rep in q:rep.update(set_id='set-2',prompted=True)
check('prompted_cross_set',p,q)
del p['set_id']
check('prompted_cross_set_no_prompt_set_id',p,q)
p,q=t._prompt(),t._post()
q[1]={**copy.deepcopy(q[0]),'rep_id':q[1]['rep_id'],'event_version':q[1]['event_version']}
check('same_evidence_twice',p,q)
p,q=t._prompt(),t._post()
bad=copy.deepcopy(q[0])
bad['metrics']['upper_arm_forward_deg']['value']=42.
check('conflict_first',p,[bad]+q)
check('conflict_last',p,q+[bad])
p,q=t._prompt(),t._post()
for rep in [p]+p['pre_reps']+q:rep['conditions']['load_kg']=99
check('load99_key_and_mdc8',p,q)
print(json.dumps(out,indent=2,ensure_ascii=False))
