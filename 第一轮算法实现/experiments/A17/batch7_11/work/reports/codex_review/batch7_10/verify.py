"""Independent batch7_10 boundary checks. Run from 第一轮算法实现 with python3 -B. No writes."""
import json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
def load(group,name,js=False):
    path=root/group/name
    if '--saved' in sys.argv:
        raw=path.with_suffix('.json' if js else '.jsonl').read_text()
    else:
        cmd=['node',path.with_suffix('.mjs')] if js else [sys.executable,'-B',path.with_suffix('.py')]
        raw=subprocess.check_output(cmd,text=True)
    return json.loads(raw) if js else [json.loads(line) for line in raw.splitlines()]
checks={}
advisories={}
guard,*diag=load('spec','guard_check')
checks['A00.six']=len(guard)==6 and all(guard.values())
checks['A00.reject_missing']=len(diag)==4 and all(x['rejected'] for x in diag)
advisories['A00.channel_named']=len(diag)==4 and all(x['channel_named'] for x in diag)
parents=load('spec','parent')
for start in [4500,4200]:
    a,b,c=[z for z in parents if z['original_start']==start]
    checks['control.split'+str(start)]=a['accepted'] and a['rest_before']=='rep-x' and b['accepted'] and b['valid'] and b['rest_before']=='rep-x-s1' and b['revision']==2 and b['watermark']==8100 and b['rest_end']==4500
    checks['control.same_start' if start==4500 else 'A11.parent_replay']=not c['accepted'] and all(c[k]==b[k] for k in ['active_next','rest_before','rest_end','valid','revision','watermark'])
a,b,c=load('spec','switch')
checks['control.switch']=a['accepted'] and b['accepted'] and b['session_out']=='B' and b['active']==[['rep-r','B']] and b['epoch']==1 and b['watermark']==8000
checks['A11.session_replay']=not c['accepted'] and not c['changed'] and all(c[k]==b[k] for k in ['session_out','active','epoch','watermark'])
rows=load('standards','wrap',True)
def wrapok(x):
    if x.get('error') or x['warnings']:return False
    last=(max(x['order'])+1)*100
    gaps=[] if 1 in x['order'] else [[ch,100,200,n,n*2] for ch,n in [('emg',50),('imu',10),('flex',5)]]
    return x['watermark']==last and x['coverage']==dict.fromkeys(['emg','imu','flex'],last) and sorted(x['gaps'])==sorted(gaps) and not any(x['remaining'].values())
control=[z for z in rows if 1 in z['order'] or not any(z['shift'])]
checks['control.gap']=len(control)==6 and all(map(wrapok,control))
for n,label in [(3,'finalize'),(5,'full_window'),(6,'continuation')]:
    cases=[x for x in rows if len(x['order'])==n and any(x['shift'])]
    checks['A17.wrap_'+label]=len(cases)==2 and all(map(wrapok,cases))
vis=load('standards','visibility',True)
def interrupts(x):
    return [(s['arrivalMs'],e['available_at_ms']) for s in x['steps'] for e in s['events'] if e['status']=='interrupted']
checks['control.no_jump']=len(vis)==72 and all(not interrupts(x) for x in vis if x['delta']==0)
early={}
for swap in [False,True]:
    cases=[x for x in vis if x['delta']!=0 and x['swap']==swap]
    pairs=[p for x in cases for p in interrupts(x)]
    label='swapped' if swap else 'ordered'
    checks['control.signal_'+label]=len(cases)==24 and all(len(interrupts(x))==1 for x in cases)
    early[label]=sum(v is None or v<t for t,v in pairs)
    checks['A17.visible_'+label]=len(pairs)==24 and early[label]==0
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed,advisories=advisories,early_interrupted=early,gap_passed=sum(map(wrapok,rows)),gap_total=len(rows)),indent=2))
sys.exit(int(bool(failed)))
