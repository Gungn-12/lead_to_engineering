"""From 第一轮算法实现 run python3 -B reports/codex_review/batch7_11/verify.py.
No writes. --saved selects the review's saved results. Also rerun batch7_10/verify.py."""
from pathlib import Path
import json, subprocess, sys
root=Path(__file__).resolve().parent
def load(stem,js=False):
    if '--saved' in sys.argv:
        return json.loads((root/(stem+'.json')).read_text())
    cmd=['node',root/(stem+'.mjs')] if js else [sys.executable,'-B',root/(stem+'.py')]
    return json.loads(subprocess.check_output(cmd,text=True))
checks={}
for case in load('history'):
    name=case['mode']
    steps=case['steps']
    b,z=steps[-2:]
    checks['control.setup.'+name]=all(s['accepted'] for s in steps[:-1]) and b['active']==[['B','rep-r',1]] and b['epoch']==1 and b['watermark']==8500
    if name=='fresh':
        checks['control.fresh']=z['accepted'] and z['ledger']=='A' and z['epoch']==2 and z['active']==[['A','rep-r',2]]
    else:
        checks['A11.'+name]=not z['accepted'] and not z['changed'] and z['unchanged'] and all(z[k]==b[k] for k in ('ledger','active','epoch','watermark'))
gap=load('gap',True)
checks['control.gap_wrap']=len(gap)==30 and all(x['ok'] for x in gap)
rows=load('time',True)
checks['control.time_matrix']=len({(r['mode'],r['offset'],r['delta'],r['swap']) for r in rows})==len(rows)==72
checks['control.no_jump']=all(not r['interrupts'] for r in rows if r['delta']==0)
checks['control.interrupts']=all(r['interrupts']==1 for r in rows if r['delta']!=0)
counts={}
for mode in ['absent','regular','variable']:
    pairs=[(s,e) for x in rows if x['mode']==mode for s in x['steps'] for e in s['events'] if e['status']=='interrupted']
    counts[mode]=dict(n=len(pairs),before_event=sum(e['available_at_ms']<e['event_time_ms'] for _,e in pairs),before_onset=sum(e['available_at_ms']<e['onset_available_at_ms'] for _,e in pairs),before_end=sum(e['available_at_ms']<e['end_ms'] for _,e in pairs))
    checks['A17.'+mode]=len(pairs)==20 and all(e['available_at_ms']>=max(e['event_time_ms'],e['onset_available_at_ms'],e['end_ms'],s['arrivalMs'] or 0) for s,e in pairs)
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed,timing=counts),indent=2))
sys.exit(int(bool(failed)))
