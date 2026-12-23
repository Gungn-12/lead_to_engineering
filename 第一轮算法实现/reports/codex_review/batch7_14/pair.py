"""Offline review from 第一轮算法实现, using the original synthetic A15 context."""
import sys,json
from pathlib import Path
sys.path[:0]=['.','experiments/A15']
import reproduce_a09_integration as g
def cand(side,i,t,rev=1):
 return dict(id=side[0].upper()+str(i),side=side,kind='activity',start_ms=t,end_ms=t+1200,event_time_ms=t+1200,available_at_ms=t+1300,source_path='arm-ring',source_ids=['stream-'+side+'-arm'],score=1.,revision=rev)
def init(single=False):
 a=g.CoordinationLedger(session_id=g.SESSION,set_id=g.SET,limits={'t3_wait_ms':500.,'clock_group_id':g.CLOCK})
 t=3000. if single else 1000.
 b=g.make_a09(1020.,t)
 a.ingest(g.event('right',1,t,prefix='rep-R'),message_id='r1')
 if not single:
  a.ingest(g.event('right',2,3000.,prefix='rep-R'),message_id='r2')
  b.ingest_candidates(main=[cand('right',2,3000.)])
 a.ingest(g.event('left',1,1020.,prefix='rep-L'),message_id='l1')
 return a,b
def sync(b):return b.ingest_candidates(main=[cand('left',1,3020.,2)])
def change(a,mid='l1-rev2'):return a.ingest(g.event('left',1,3020.,revision=2,prefix='rep-L'),message_id=mid,seq=10)
def submit(b,rs,method):
 return b.replan_pairing_receipts(rs) if method=='replan' else b.ingest_pairing_receipts(rs,replace_existing=True)
def state(b):
 v=b.active_reps()
 return dict(groups=[list(x.member_ids) for x in v.bilateral_groups],ids=[x.id for x in v.bilateral_groups],old=[list(x.member_ids) for x in v.superseded_bilateral_groups],revs={x.id:x.revision for x in v.side_leaves},units=v.counts.event_units,complete=v.counts.completed_roundtrip,retired=sorted(v.superseded_pairing_receipt_ids),notices=len(b.recompute_notices()))
def window(a):
 s=a.snapshot()
 return dict(pending=list(s.pending_event_ids),ids=sorted(x['id'] for x in s.finalized_receipts),version=s.finalized_pairing.pairing_version if s.finalized_pairing else None,matches=[[m.left_id,m.left_revision,m.right_id,m.right_revision] for m in s.finalized_pairing.matches] if s.finalized_pairing else [])
def normal(method,rev):
 a,b=init()
 a.advance_watermark(5000)
 old=a.snapshot().finalized_receipts
 b.ingest_pairing_receipts(old)
 initial=state(b)
 u=change(a)
 new=a.snapshot().finalized_receipts
 if rev:new=new[::-1]
 early=submit(b,new,method)
 early_ok=not early.changed and state(b)==initial and not early.accepted_evidence_ids
 sync(b)
 middle=state(b)
 ok=submit(b,new,method)
 after=state(b)
 dup=submit(b,new[::-1],method)
 repeat=not dup.changed and after==state(b)
 stale=submit(b,old,method)
 stale_ok=not stale.changed and after==state(b) and any('rejected' in n for n in stale.notes)
 assert early_ok and repeat and stale_ok and middle['units']==3 and not middle['groups'] and after['units']==2 and after['complete']==3 and after['groups']==[['rep-L1','rep-R2']] and after['old']==[['rep-L1','rep-R1']] and after['revs']['rep-L1']==2
 assert len(ok.new_notices)==1 and ok.new_notices[0].earliest_affected_ms==3000
 cases=[]
 for name,run in [('duplicate_message',lambda:change(a)),('duplicate_event',lambda:change(a,'alt')),('same_watermark',lambda:a.advance_watermark(5000)),('stale_revision',lambda:a.ingest(g.event('left',1,1020.,prefix='rep-L'),message_id='v1-late'))]:
  before=a.snapshot().to_dict()
  rr=run()
  cases.append(dict(case=name,changed=rr.changed,new=len(rr.new_receipts),same=before==a.snapshot().to_dict(),notes=rr.notes,replay=any('requires_replay' in n for n in rr.notes)))
 return dict(api=method,reverse=rev,initial=initial,early=early_ok,middle=middle,after=after,A15=window(a),replay_ok=repeat,stale_rejected=stale_ok,revision_notes=u.notes,noops=cases)
def delayed(api,single,seen,reverse):
 a,b=init(single)
 a.advance_watermark(5000 if single else 2700)
 prev=window(a)
 old=a.snapshot().finalized_receipts
 if seen:submit(b,old,api)
 if single:
  change(a)
  sync(b)
 else:a.advance_watermark(5000)
 current=window(a)
 fresh=a.snapshot().finalized_receipts
 submit(b,fresh,api)
 before=state(b)
 view=b.active_reps().to_dict()
 late=submit(b,old[::-1] if reverse else old,api)
 unchanged=view==b.active_reps().to_dict()
 after=state(b)
 retry=submit(b,fresh,api)
 return dict(api=api,reverse=reverse,unchanged=unchanged,accepted=late.accepted_evidence_ids,vector='revision' if single else 'watermark',seen=seen,prev=prev,current=current,old_payloads=[x['payload'] for x in old],old_members=[x['payload']['member_ids'] for x in old],before=before,after=after,late_notes=late.notes,late_changed=late.changed,retry_notes=retry.notes,retry=state(b))
def legacy():
 a,b=init()
 b.ingest_pairing_receipts(a.advance_watermark(5000).new_receipts)
 r=b.ingest_pairing_receipts(change(a).new_receipts)
 out=dict(changed=r.changed,accepted=r.accepted_evidence_ids,rejected=[x['reason'] for x in r.receipt_results if x['status']=='rejected'],after=state(b))
 sync(b)
 out['sync']=state(b)
 out['change_after_sync']=b.replan_pairing_receipts(a.snapshot().finalized_receipts).changed
 out['final']=state(b)
 return out
print(json.dumps(dict(legacy=legacy(),normal=[normal(m,r) for m in ('replan','replace') for r in (False,True)],delayed=[delayed(m,s,k,r) for m in ('replan','replace') for s in (True,False) for k in (False,True) for r in (False,True)]),indent=2))
