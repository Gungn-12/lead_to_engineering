"""Capture full classifications from original A00 runner, sampling sessions with divergent hashes."""
from pathlib import Path
import sys,json
sys.path.insert(0,'.')
import datasets
from smartmuscle.pipeline import offline_assembly as mod
r=Path(__file__).resolve().parent
def summary(p):return json.loads((p/'hundred_sessions_summary.json').read_text())['rows']
rows=summary(r/'a00')
other=summary(Path('experiments/A00/batch7_06'))
sample=[i for i,(u,v) in enumerate(zip(rows,other)) if u['classification_sha256']!=v['classification_sha256']][:3]
entries=datasets.build_manifest().sessions
a=mod.build_offline_assembly()
orig=mod._canonical_digest
def trace(obj):
 if isinstance(obj,list) and obj and isinstance(obj[0],dict) and 'predicted_class' in obj[0]: payload.append(obj)
 return orig(obj)
mod._canonical_digest=trace
out=[]
for i in sample:
 payload=[]
 res=a.run_session(entries[i])
 assert len(payload)==1 and orig(payload[0])==res['classification']['sha256']
 out.append(dict(i=i,h=orig(payload[0]),delivered=other[i]['classification_sha256'],review=rows[i]['classification_sha256'],payload=payload[0]))
print(json.dumps(out,ensure_ascii=False))
