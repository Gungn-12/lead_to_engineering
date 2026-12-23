"""From 第一轮算法实现. All states are synthetic and in memory."""
import copy,json,sys
sys.path[:0]=['.','tests/unit/A09','tests/unit/A16']
import test_pairing_revision as a
import test_a16_review as t
out={}
def state(l):
 s=l.active_reps()
 return dict(units=s.counts.event_units,groups=[g.member_ids for g in s.bilateral_groups],history=len(s.superseded_bilateral_groups),notices=len(l.recompute_notices()),evidence=len(l._evidence))
for api in ('replan','replace'):
 for style in ('control','conflict','conflict_reverse'):
  _,l,first,snap=a._ledger_after_l1r2()
  l.ingest_candidates(main=[a.candidate('left','L2',1000.,2200.)])
  orig=next(r for r in snap if r['payload']['pairing_status']=='paired')
  new=copy.deepcopy(orig)
  ids=['rep-L2','rep-R1']
  new.update(id='aaa',source_ids=ids,interval=dict(start_ms=1000.,end_ms=2200.))
  p=new['payload']
  p.update(member_ids=ids,member_roles=dict(zip(ids,['left','right'])),left_id=ids[0],right_id=ids[1],left_revision=1,right_revision=1,left_index=1,right_index=0,left_minus_right_onset_ms=0.,interval_overlap_ms=1200.,interval_iou=1.,match_cost=0.)
  if style=='control':p['group_event_id']='bg-independent'
  send=l.replan_pairing_receipts if api=='replan' else lambda r:l.ingest_pairing_receipts(r,replace_existing=True)
  before=state(l)
  v=send([new,orig] if style.endswith('reverse') else [orig,new])
  out[api+'_'+style]=dict(before=before,after=state(l),changed=v.changed,notes=v.notes,receipts=list(map(dict,v.receipt_results)))
def review(k,p,q):
 v=t.review_response(p,q)
 out[k]=dict(status=v.status,improved=v.improved,scope=v.scope,mdc_valid=v.mdc_valid,reasons=v.reasons,delta=v.changes['target_deviation_delta'])
for valid in (False,True):
 for prompted in (False,True):
  q=[t.make_review_rep('rep-'+str(i),forward=25.,lean=8.,rom=100.) for i in [11,12,13]]
  for r in q:r.update(set_id='set-2',prompted=False)
  q[0].update(valid=valid,prompted=prompted,set_had_prompt=prompted)
  review(f'valid_{valid}_prompted_{prompted}',t._prompt(),q)
for detail in ('match','mismatch','broken'):
 p=t._prompt()
 p['mdc']['conditions']='broken' if detail=='broken' else dict(p['conditions'],load_kg=8. if detail=='match' else 99.)
 review('mdc_'+detail,p,t._post())
print(json.dumps(out,ensure_ascii=False,indent=2))
