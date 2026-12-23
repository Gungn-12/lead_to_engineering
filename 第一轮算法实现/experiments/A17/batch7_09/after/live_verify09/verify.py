"""Run from 第一轮算法实现. Exit 1 means unmet assertions. --saved uses captured data."""
import json,sys,subprocess
from pathlib import Path
r=Path(__file__).resolve().parent
def read(name):
 if '--saved' in sys.argv:
  path=r/(name+('.jsonl' if name.startswith('standards/') else '.json'))
  s=path.read_text()
 else:
  cmd=['node',r/'standards/order.mjs'] if name=='order' else [sys.executable,'-B',r/(name+'.py')]
  s=subprocess.check_output(cmd,text=True)
 return [json.loads(line) for line in s.splitlines()] if name.startswith('standards/') else json.loads(s)
checks={}
for name in ['insert','replace']:
 a,b=read('standards/'+name)
 checks['control.'+name]=a['active_next_id']==a['next_id']=='rep-x' and a['rest_valid'] and a['reason'] is None
 target='rep-y' if name=='insert' else 'rep-x-s1'
 checks['A11.'+name]=b['rest_valid'] and b['active_next_id']==b['next_id']==b.get('direct_next_id',target)==target and b['ledger_rest_end']==b['direct_rest_end']==4500 and b['reason'] is None
s=read('session')
x=s['other']
checks['A11.session']=not x['accepted'] and x['reason']=='next_rep_session_mismatch' and x['state_unchanged'] and x['revision'] is None
for name in ('event_record','record_event'):
 a,b=s[name]
 checks['control.'+name]=a['accepted'] and a['revision']==1 and a['rest_valid']
 checks['A11.'+name]=not b['accepted'] and b['reason']=='duplicate_content' and b['revision']==1 and b['watermark']==a['watermark'] and b['rest_valid']
rows=read('order')
def same(q):
 a,b=q['ordered'],q['swapped']
 def view(x):return [x['events'],x['boxCount'],x['watermark'],[i[:3] for i in x['boxes']]]
 return view(a)==view(b)
def difficult(q):return q['missing'] and q['initial']!=0 and q['delta']!=0
checks['control.decode']=len(rows)==36 and all(not q[k]['warnings'] for q in rows for k in ['ordered','swapped'])
checks['control.order']=sum(not difficult(q) and same(q) for q in rows)==28
checks['control.signal']=all(q['ordered']['events']==[[5100+q['initial'],q['cut']*100+q['initial'],'interrupted']] for q in rows if difficult(q))
for cut in (52,53):
 checks['A17.cut'+str(cut)]=sum(q['cut']==cut and difficult(q) and same(q) for q in rows)==4
guard=read('guard')
checks['control.native']=all(not guard['normal_'+v]['rejected'] and guard['shift_'+v]['rejected'] and guard['later_'+v]['rejected'] for v in ('offline','chunks'))
advisory={k:guard[k]['rejected'] for k in guard if k.startswith(('half_','nonfinite_','right_nan_'))}
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed,synthetic_A00_rejected=advisory,matched=sum(map(same,rows)),candidate_matches=sum(q['equal_candidates'] for q in rows)),indent=2))
sys.exit(int(bool(failed)))
