"""From 第一轮算法实现: python3 -B reports/codex_review/batch7_12/verify.py. No writes."""
import json,subprocess,sys
from pathlib import Path
r=Path(__file__).resolve().parent
def run(name,cmd):
 if '--saved' in sys.argv: return json.loads((r/(name+'.json')).read_text())
 return json.loads(subprocess.check_output(cmd,text=True))
checks={}
for i in [9,10,11]:
    baseline=run(f'v{i:02d}',[sys.executable,'-B',r.parent/f'batch7_{i:02d}'/'verify.py'])
    checks[f'prior_{i:02d}']=not baseline['failed'] and all(baseline['checks'].values()) and len(baseline['checks'])=={9:15,10:17,11:17}[i]
a=run('revisions',[sys.executable,'-B',r/'revisions.py'])
checks['A11.replay_and_reuse']=a['total']==a['passed']==48 and all(x['unchanged'] and x['reuse_fresh'] for x in a['rows'])
checks['A11.explicit_revision']=a['explicit']==[[1,'stale_revision',False,1,'B',True],[2,'revision_conflict',False,1,'B',True],[5,'session_switch',True,5,'A',False]]
b=run('clock_bounds',['node',r/'clock_bounds.mjs'])
checks['A17.clock_bounds']=b['n']==240 and b['failed']==0 and b['interrupts']==192 and all(q['valid'] for q in b['rows'])
checks['A17.physical_order']=all(a['events'][0]['start']==b['events'][0]['start'] and a['events'][0]['end']==b['events'][0]['end'] for a,b in [(q,next(x for x in b['rows'] if x['swap'] and all(x[k]==q[k] for k in ['mode','cut','offset','delta']))) for q in b['rows'] if not q['swap'] and q['delta']])
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed),indent=2))
sys.exit(int(bool(failed)))
