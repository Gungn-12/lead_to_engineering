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
  p.update(mode="alternating",summary_suggestion="keep_side_counts",counts_as_single_event_suggestion=False)
  if style=='control':p['group_event_id']='bg-independent'
  send=l.replan_pairing_receipts if api=='replan' else lambda r:l.ingest_pairing_receipts(r,replace_existing=True)
  before=state(l)
  v=send([new,orig] if style.endswith('reverse') else [orig,new])
  out[api+'_'+style]=dict(before=before,after=state(l),changed=v.changed,notes=v.notes,receipts=list(map(dict,v.receipt_results)))
import test_a16_batch7_04_review_repair as f
def assess(label,reps):
 v=f.review_response(f._prompt(),reps)
 out[label]=dict(status=v.status,improved=v.improved,post=v.post_window.get('rep_ids'),reasons=list(v.reasons))
for status in ['confirmed','withdrawn','cancelled','retracted']:
 q=f._next_set_reps(valid=True,prompted=True)[:2]
 q[0].update(status=status)
 assess('status_'+status,q)
for other in ['none','other','same']:
 q=f._next_set_reps()
 q[0]['revision']=1
 if other!='none':
  q.append(dict(q[0],revision=2,event_version='rep-21@2',session_id='other' if other=='other' else 'sess-1',prompted=False,set_had_prompt=False))
 for flip in [False,True]:
  assess('session_'+other+'_'+str(flip),list(reversed(q)) if flip else q)
for flag in [False,True]:
 q=f._next_set_reps()
 if flag: q[0].pop('session_id')
 assess('missing_session_'+str(flag),q)
print(json.dumps(out,indent=2))
