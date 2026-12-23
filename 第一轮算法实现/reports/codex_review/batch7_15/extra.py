"""Read-only review. Run from 第一轮算法实现. Input generation is synthetic."""
import sys,json,copy
sys.path[:0]=['.','experiments/A15']
import reproduce_a09_integration as g
def event(side,start,rev):
 return g.event(side,7 if side=='left' else 8,start,revision=rev,prefix='rep-X' if side=='left' else 'rep-Y')
def cand(side,t,rev):
 return dict(id='X7' if side=='left' else 'Y8',side=side,kind='activity',start_ms=t,end_ms=t+1200,event_time_ms=t+1200,available_at_ms=t+1300,source_path='arm-ring',source_ids=['stream-'+side+'-arm'],score=1.,revision=rev)
def init():
 a=g.CoordinationLedger(session_id=g.SESSION,set_id=g.SET,limits={'t3_wait_ms':500.,'clock_group_id':g.CLOCK})
 b=g.RepetitionLedger(session_id=g.SESSION,set_id=g.SET)
 a.ingest(event('left',3000.,1),message_id='X')
 a.ingest(event('right',1000.,1),message_id='Y')
 b.ingest_candidates(main=[cand('left',3000.,1),cand('right',1000.,1)])
 a.advance_watermark(9000)
 old=copy.deepcopy(list(a.snapshot().finalized_receipts))
 a.ingest(event('right',3020.,2),message_id='Y2')
 b.ingest_candidates(main=[cand('right',3020.,2)])
 fresh=copy.deepcopy(list(a.snapshot().finalized_receipts))
 return a,b,old,fresh
def submit(b,api,rs):
 return b.replan_pairing_receipts(rs) if api=='replan' else b.ingest_pairing_receipts(rs,replace_existing=True)
def view(b):
 return copy.deepcopy([b.active_reps().to_dict(),{k:v.evidence.to_dict() for k,v in b._evidence.items()},b.recompute_notices()])
def trial(api,reverse,variant):
 a,b,old,fresh=init()
 submit(b,api,fresh)
 before=view(b)
 assert b.counts().event_units==1
 right=next(x for x in old if x['payload']['side']=='right')
 p=right['payload']
 if variant.startswith('clear_member_ids'):
  p['member_ids']=[]
  if variant=='clear_member_ids_fresh_id':
   right['id']='ev-review-cleared-members'
   old=[right]
 if variant=='clear_roles_only':p['member_roles']={}
 if variant=='legit_empty_trace':
  old=[right]
  right['id']='ev-review-cleared-members'
  right['payload']={'pairing_status':'empty','member_ids':[],'member_roles':{}}
  right['source_ids']=['trace']
 if variant=='current_unpaired':
  old=[next(x for x in old if x['payload']['side']=='left')]

 if variant=='roles_conflict':p['member_roles']={'rep-Y8':'left'}
 if variant=='no_side_revision':del p['side_revision']
 if variant=='bool_revision':p['side_revision']=True
 if variant=='stale_plus_fresh':old=[*fresh,*old]
 if variant=='legacy_stale':del p['pairing_status']
 if variant=='empty_withdraw':old=[]
 if variant=='valid_unpaired':
  a.ingest(event('right',6000.,3),message_id='Y3')
  b.ingest_candidates(main=[cand('right',6000.,3)])
  old=list(a.snapshot().finalized_receipts)
 if variant=='empty_memberless':
  old=[right]
  right['payload']={'pairing_status':'empty','member_ids':[],'member_roles':{}}
  right['source_ids']=['trace']
 if variant=='paired_plus_unpaired':
  old=[*fresh,next(x for x in old if x['payload']['side']=='left')]
 if variant=='replay':old=fresh
 prior_units=b.counts().event_units
 prior_groups=[g.member_ids for g in b.active_reps().bilateral_groups]
 r=submit(b,api,old[::-1] if reverse else old)
 units=b.counts().event_units
 unchanged=view(b)==before
 rejected=unchanged and not r.changed and not r.accepted_evidence_ids and any('reject' in n for n in r.notes)
 if variant=='replay':ok=unchanged and not r.changed and not r.accepted_evidence_ids
 elif variant in ('empty_withdraw','empty_memberless','valid_unpaired','legit_empty_trace','current_unpaired'):ok=units==2 and not any('reject' in n for n in r.notes)
 else:ok=rejected
 return dict(api=api,reverse=reverse,case=variant,ok=ok,units=units,changed=r.changed,unchanged=unchanged,accepted=r.accepted_evidence_ids,notes=r.notes,groups=[g.member_ids for g in b.active_reps().bilateral_groups],results=[x['status'] for x in r.receipt_results],input=[dict(id=i['id'],source_ids=i['source_ids'],payload=i['payload']) for i in old],prior_units=prior_units,prior_groups=prior_groups)
def sequence():
 a,b,old,fresh=init()
 rows=[]
 for rev,t,expected in [(3,3010.,True),(4,6020.,True),(5,3010.,False),(6,3030.,True)]:
  x=event('right',t,rev)
  u=a.ingest(x,message_id='y'+str(rev))
  def replay(v):return any(n.startswith('requires_replay') for n in v.notes)
  def silent(v):return not replay(v) and not v.new_receipts
  repeats=[a.ingest(x,message_id='y'+str(rev)),a.ingest(x,message_id='alt'+str(rev)),a.advance_watermark(9000)]
  rows.append(dict(revision=rev,expected=expected,observed=replay(u),silent=all(map(silent,repeats)),pairs=len(a.snapshot().finalized_pairing.matches)))
 a.reset_stream()
 pending=a.snapshot().finalized_pairing is None
 same=a.advance_watermark(9000)
 a.reset_stream()
 a.ingest(event('right',6050.,7),message_id='after-reset')
 removed=a.advance_watermark(9000)
 return dict(rows=rows,pending=pending,same_silent=silent(same),real_withdrawal=replay(removed),repeat_silent=silent(a.advance_watermark(9000)))
cases=['right_revision','legacy_stale','roles_conflict','no_side_revision','bool_revision','stale_plus_fresh','valid_unpaired','empty_withdraw','empty_memberless','replay','legit_empty_trace','current_unpaired','clear_roles_only','clear_member_ids','clear_member_ids_fresh_id','paired_plus_unpaired']
print(json.dumps(dict(rows=[trial(api,rev,k) for k in cases for api in ('replan','replace') for rev in (True,False)],alerts=sequence()),indent=2))
