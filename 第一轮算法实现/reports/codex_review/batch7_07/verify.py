"""Run from 第一轮算法实现. Read-only probes. Exit 1 for unmet checks, 2 for probe errors."""
import json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
def run(args):return json.loads(subprocess.check_output(args, text=True))
edge=run([sys.executable,'-B',root/'edge.py'])
rows=run(['node',root/'start.mjs'])
def refusal(v):return v.get('error') in {'OfflineInputError','OfflineAssemblyError','PhaseInputError'}
def a11_ok(v,refused):
 if refusal(v):return True
 if 'error' in v:return False
 if refused:return not any(row['before_rep_id']==v['nxt']['id'] for row in v['rest'])
 return bool(v['rest']) and all(row['valid'] and row['available_at_ms']>=v['nxt']['available_at_ms'] for row in v['rest'])
def c(k):return edge['A00_'+k]
a,b=c('normal'),c('gap')
pairs=[(r['cut'],r['omit'],r['delta']) for r in rows if r['ordered'].get('events')!=r['reversed'].get('events')]
errors=[k for k,x in edge.items() if 'error' in x and not refusal(x)]
errors.extend([str((x['cut'],x['omit'],x['delta'])) for x in rows if 'error' in x['ordered'] or 'error' in x['reversed']])
checks={
'control.normal':a.get('n')==29 and any(e['countable'] for e in a['crossing']),
'control.undeclared':refusal(c('undeclared')),
'control.clock':len(rows)==45 and all(x['ok'] for x in rows if not x['omit'] or x['delta']==0),
'control.interrupted':any(x['cut']==52 and x['omit']=='emg' and x['delta']==-5 and [5100,5200,'interrupted'] in x['ordered'].get('events',[]) for x in rows),
'A17.candidate_equivalence':not pairs,
'A17.clock_equivalence':all(x['ok'] for x in rows),
'A11.retracted':a11_ok(edge['A11_refused_True'],True),
'A11.visible':a11_ok(edge['A11_refused_False'],False),
'A00.gap':refusal(b) or ('crossing' in b and not any(e['countable'] for e in b['crossing'])),
'A00.grid':refusal(c('grid')),
'A00.session':refusal(c('swap')) or c('swap').get('n')==0,
'A00.mag':refusal(c('zero_mag')) or ('classes' in c('zero_mag') and not c('zero_mag')['classes'].get('imu9_bp')),
'A00.config':refusal(c('custom_config'))}
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed,errors=errors,clock_equal=sum(x['ok'] for x in rows),clock_total=len(rows),candidate_differences=pairs),ensure_ascii=False,indent=2))
sys.exit(2 if errors else int(bool(failed)))
