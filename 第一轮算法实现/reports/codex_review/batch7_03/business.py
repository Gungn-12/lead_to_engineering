"""Synthetic in-memory A09/A16 counterexamples. Run with python3 -B from 第一轮算法实现."""
import copy,json,sys
sys.path[:0]=['.','tests/unit/A09','tests/unit/A16']
import test_pairing_revision as a
import test_a16_review as t
out={}
def review(name,p,q):
 v=t.review_response(p,q)
 out[name]=dict(status=v.status,improved=v.improved,scope=v.scope,mdc_valid=v.mdc_valid,reasons=v.reasons,delta=v.changes['target_deviation_delta'],review_id=v.review_id)
for flat in [False,True]:
 p,q=t._prompt(),t._post()
 if flat:
  for x in q:x.update(x.pop('metrics'))
 review(f'positive_flat_{flat}',p,q)
 q[1]={**copy.deepcopy(q[0]),'rep_id':q[1]['rep_id'],'event_version':q[1]['event_version']}
 review(f'copy_flat_{flat}',p,q)
for rev in [False,True]:
 p,q=t._prompt(),t._post()
 bad=copy.deepcopy(q[0])
 bad['event_version']='rep-11@2'
 bad['metrics']['upper_arm_forward_deg']['value']=42.
 if rev:
  q[0]['revision']=1
  bad['revision']=2
 review(f'new_first_revision_{rev}',p,[bad]+q)
 review(f'new_last_revision_{rev}',p,q+[bad])
for load in (8,99):
 p=t._prompt()
 p['mdc']['conditions']={**p['conditions'],'load_kg':load}
 review(f'mdc_load_{load}',p,t._post())
for k,flag in [('yes',True),('no',False),('text','true'),('missing',None)]:
 q=t._post()
 for x in q:x.update(set_id='set-2',prompted=flag)
 review('next_set_'+k,t._prompt(),q)
def measure(l):
 active=l.active_reps()
 return dict(units=active.counts.event_units,groups=[g.member_ids for g in active.bilateral_groups],history=len(active.superseded_bilateral_groups),notices=len(l.recompute_notices()))
for case in ('stale','missing_group_id','one_member','bad_revision','empty_restore'):
 for api in ('replan','replace'):
  _,l,first,snap=a._ledger_after_l1r2()
  send=l.replan_pairing_receipts if api=='replan' else lambda r:l.ingest_pairing_receipts(r,replace_existing=True)
  z=copy.deepcopy(snap)
  pair=next(r for r in z if r['payload']['pairing_status']=='paired')
  pair['id']='probe-pair'
  if case=='missing_group_id':del pair['payload']['group_event_id']
  elif case=='one_member':pair['payload']['member_ids']=['rep-L1']
  elif case=='bad_revision':pair['payload']['left_revision']=99
  elif case=='stale':z=first.new_receipts
  elif case=='empty_restore':z=[]
  before=measure(l)
  v=send(z)
  result=dict(before=before,after=measure(l),changed=v.changed,notes=v.notes,receipts=[dict(x) for x in v.receipt_results])
  if case=='empty_restore':
   send(snap)
   result['restored']=measure(l)
  out[case+'_'+api]=result
print(json.dumps(out,ensure_ascii=False,indent=2))
