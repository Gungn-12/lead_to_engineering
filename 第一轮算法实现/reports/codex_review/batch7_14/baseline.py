import sys,json,copy,hashlib
from pathlib import Path
sys.path.insert(0,'.')
from tests.integration.a18_acceptance import batch7_7c as c
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
config=read('configs/A16/coaching.v1.json')
exp=read(c.EXPECTED_PATH)
actual=c._probe_7c(Path.cwd(),exp)[0]
alter=copy.deepcopy(exp)
alter['7C-02']['decision_deep_equal_count']=0
def fail(t):return [k for k in actual if c._first_difference(actual[k],t[k],k) is not None]
th=exp['7C-01']['thresholds']
def dif(x):return [k for k,v in th.items() if x[k]!=v]
base=read('experiments/A00/batch7_integration/batch8_baseline_digest.v1.json')
def refs(o):
 if isinstance(o,dict):
  if isinstance(o.get('path'),str) and 'sha256' in o: yield o
  for v in o.values():yield from refs(v)
 if isinstance(o,list):
  for v in o:yield from refs(v)
rr=list(refs(base))
print(json.dumps(dict(base_fail=fail(exp),inject_fail=fail(alter),fields_7c01={k:[v,actual['7C-01'][k]] for k,v in exp['7C-01'].items() if actual['7C-01'][k]!=v},thresholds=th,delta=dif(config['values']),neg=dif({**config['values'],'feedback_cooldown_ms':8001}),n_refs=len(rr),diff=[x['path'] for x in rr if sha(x['path'])!=x['sha256']],evidence_sha=sha('experiments/A16/round2/round2_integration_evidence.json')),indent=2))
