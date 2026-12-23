"""From 第一轮算法实现. Extra checks for batch7_04, prior suites remain separate."""
from pathlib import Path
import json,sys,subprocess
r=Path(__file__).resolve().parent
data=json.loads(subprocess.check_output(['node',r/'clock.mjs']))
extra=json.loads(subprocess.check_output([sys.executable,'-B',r/'extra.py']))
ok={}
for n in [0,1000,-5,-100,'reset']:
 rows=[v for v in data if v['delta']==(-100*v['cut'] if n=='reset' else n)]
 ok[('control' if n in (0,1000) else 'A17')+'.'+str(n)]=len(rows)==6 and all(v['ok'] for v in rows)
ok['control.interrupted']=any(v['delta']==1000 and v['cut']==51 and not v['omit'] and v['ordered'].get('events')==[[5000,5100,'interrupted']] for v in data)
ok['control.retracted']=extra['status_retracted']['status']=='pending'
ok['control.prompted']=extra['status_confirmed']['status']=='not_eligible_next_set_prompted'
for status in ['withdrawn','cancelled']:
 k='status_'+status
 ok['A16.'+k]=extra[k]['improved'] is not True and 'rep-21' not in (extra[k]['post'] or [])
for flip in [True,False]:
 ok['control.local.'+str(flip)]=extra['session_same_'+str(flip)]['improved'] is True and extra['session_none_'+str(flip)]['improved'] is not True
 ok['A16.other_session.'+str(flip)]=extra['session_other_'+str(flip)]['improved'] is not True
for api in ['replan','replace']:
 for suffix in ['conflict','conflict_reverse']:
  v=extra[api+'_'+suffix]
  ok['A09.'+api+'.'+suffix]=not v['changed'] and v['before']==v['after']
bad=[k for k,x in ok.items() if not x]
print(json.dumps(dict(checks=ok,failed=bad,clock_pairs=len(data),clock_equal=sum(v['ok'] for v in data)),indent=2))
sys.exit(int(bool(bad)))
