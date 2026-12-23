"""From 第一轮算法实现, run with python3 -B. --saved reads this review's captured fixtures."""
import json,sys,subprocess
from pathlib import Path
r=Path(__file__).resolve().parent
def load(stem,cmd):
 if '--saved' in sys.argv:return json.loads((r/(stem+'.json')).read_text())
 return json.loads(subprocess.check_output(cmd,text=True))
x=load('boundaries',[sys.executable,'-B',r/'boundaries.py'])
rows=load('seq',['node',r/'seq.mjs'])
checks={}
checks['control.normal']=x['normal01']['n']==35 and x['normal02']['n']==29 and x['normal02']['first_path']=='imu9_bp'
for mode in ('offline','chunks'):
 a=x['rebound_'+mode]
 checks['A00.source.'+mode]=a['rejected'] or (a['business']==x['normal02']['business'] and a['sha']==x['normal02']['sha'] and a['n']==29)
 a=x['local_zero_'+mode]
 checks['A00.magnetic.'+mode]=not a['rejected'] and a['n']==29 and a['first_path']!='imu9_bp'
 a=x['shift_'+mode]
 checks['A00.origin.'+mode]=a['rejected'] or not a['n'] or a['first']['start_ms']>=40000
v1,dup,v2=x['revisions']
checks['control.duplicate']=dup['reason']=='duplicate_content' and dup['active_next_revision']==v1['active_next_revision']==1 and v1['ledger_rest_available']==7600
checks['control.direct']=v2['direct_available']==v2['next_available']==8600
checks['A11.revision']=v2['active_next_revision']==v2['next_revision']==2 and v2['ledger_rest_available']==v2['next_available'] and v2['rest_valid']
def group(q):
 a,b,c=q['shift']
 if a>10000:return 'wrap_common' if b else 'wrap_emg'
 if a and not b:return 'emg'
 if b and not a:return 'imu'
 return 'control'
matrix={}
for name in ('control','emg','imu','wrap_emg','wrap_common'):
 cases=[q for q in rows if group(q)==name]
 diffs=[{'cut':q['cut'],'delta':q['delta'],'shift':q['shift'],'ordered':q['ordered']['events'],'swapped':q['swapped']['events']} for q in cases if not q['equal_candidates']]
 matrix[name]=dict(total=len(cases),different=len(diffs),examples=diffs)
 checks['control.seq_aligned' if name=='control' else 'A17.'+name]=len(cases)==(12 if name=='control' else 6) and not diffs
checks['control.no_loss']=all(q['ordered']['events']==[[5000,q['cut']*100 if q['delta'] else (q['cut']+2)*100,'interrupted' if q['delta'] else 'flushed']] for q in rows)
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed,matrix=matrix),ensure_ascii=False,indent=2))
sys.exit(1 if failed else 0)
