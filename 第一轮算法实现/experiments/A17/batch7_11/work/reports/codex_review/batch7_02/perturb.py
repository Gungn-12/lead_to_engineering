"""Only run in the disposable mirror after regenerating the Python reference."""
import json,subprocess,os
from pathlib import Path
r=Path(__file__).resolve().parent
assert r/'check/第一轮算法实现'==Path.cwd()
f=Path('experiments/A17/round3/round3_inputs.v1.json')
old=f.read_bytes()
v=json.loads(old)
v['rev2']['revision']=3
try:
 f.write_text(json.dumps(v))
 p=subprocess.run(['node','deployment/cli/run_round3_chain.mjs'],env={**os.environ,'A17_EVIDENCE_DIR':str(r/'perturbed')},capture_output=True,text=True)
 print(p.returncode,p.stdout,p.stderr)
finally:f.write_bytes(old)
