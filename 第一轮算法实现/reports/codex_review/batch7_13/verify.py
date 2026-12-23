"""From project root: python3 -B reports/codex_review/batch7_13/verify.py [--saved]. Offline checks only."""
from pathlib import Path
import sys,subprocess,json
r=Path(__file__).resolve().parent
def run(key,cmd):
 if '--saved' in sys.argv:return json.loads((r/(key+'.json')).read_text())
 return json.loads(subprocess.check_output(cmd,text=True))
checks={}
for n,count in [('09',15),('10',17),('11',17),('12',7)]:
 x=run('v'+n,[sys.executable,'-B',r.parent/('batch7_'+n)/'verify.py'])
 checks['prior_'+n]=len(x['checks'])==count and not x['failed'] and all(x['checks'].values())
 if n=='09':checks['A00.six']=x['synthetic_A00_rejected']=={k+'_'+m:True for k in ('half','nonfinite','right_nan') for m in ('offline','chunks')}
 if n=='10':checks['A00.imu']=x['advisories']['A00.channel_named'] is True
rows=run('edge',[sys.executable,'-B',r/'edge.py'])
checks['A00.channels']=(len(rows)==24 and {(i['channel'],i['case'],i['via']) for i in rows}=={(c,k,m) for c in ('imu','emg','flex') for k in ('absent','middle','last','invalid') for m in ('offline','chunks')} and all(i['detector_calls']==i['ledger_calls']==0 and i['channel']+':' in i['reason'] and 't_session_ms' in i['reason'] for i in rows))
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed),indent=2))
sys.exit(int(bool(failed)))
