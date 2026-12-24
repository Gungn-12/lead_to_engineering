"""No consumer implementation. Capture whether A00 forwards the test input."""
from pathlib import Path
import sys,json
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from raw import fixture,cp
from smartmuscle.pipeline.pairing_order_16 import build_pairing_order,submit_pairing_snapshot
class Spy:
    def __init__(self,s):self.session_id=s.session_id;self.set_id=s.set_id;self.calls=[]
    def replan_pairing_receipts(self,v):self.calls.append(len(v['receipts']))
    def ingest_pairing_receipts(self,v,replace_existing=False):
        assert replace_existing
        self.calls.append(len(v['receipts']))
a,_,_=fixture()
a.advance_watermark(6710)
s=a.snapshot()
test=SimpleNamespace(**{key:cp(getattr(s,key)) for key in ('session_id','set_id','finalized_pairing','generation','watermark_ms','finalized_set','pending_event_ids','finalized_receipts')})
test.snapshot_seq=2
for r in test.finalized_receipts:r['payload']['pairing_order']=build_pairing_order(test)
rows=[]
for api in ('replan','replace'):
    for case in ('full','missing_block','wrong_seq','lost_one','lost_all','bool_generation'):
        t=cp(test)
        q=t.finalized_receipts[0]['payload']
        if case=='missing_block':del q['pairing_order']
        elif case=='wrong_seq':q['pairing_order']['snapshot_seq']=10
        elif case=='lost_one':t.finalized_receipts=t.finalized_receipts[-1:]
        elif case=='lost_all':t.finalized_receipts=()
        elif case=='bool_generation':q['pairing_order']['generation']=False
        spy=Spy(t)
        res=submit_pairing_snapshot(spy,t,api=api)
        rows.append(dict(case=case,api=api,source=len(t.finalized_pairing.receipts),projected=len(t.finalized_receipts),status=res.status,reason=res.reason,forwarded_sizes=spy.calls))
print(json.dumps(rows,ensure_ascii=False,indent=2))
