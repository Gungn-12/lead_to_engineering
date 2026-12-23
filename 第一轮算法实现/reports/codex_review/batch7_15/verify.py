"""From 第一轮算法实现. With --saved only read archived results. No file writes."""
from pathlib import Path
import sys,json,subprocess
r=Path(__file__).resolve().parent
def run(name,path):
 if '--saved' in sys.argv:return json.loads((r/name).read_text())
 return json.loads(subprocess.run([sys.executable,'-B',path],stdout=subprocess.PIPE,text=True,check=False).stdout)
v=run('v14.json',r.parent/'batch7_14/verify.py')
e=run('extra.json',r/'extra.py')
checks={'prior_15':len(v['checks'])==15 and all(v['checks'].values()) and not v['failed']}
for case in sorted(set(x['case'] for x in e['rows'])):
 rows=[x for x in e['rows'] if x['case']==case]
 checks['A09.'+case]=len(rows)==4 and all(x['ok'] for x in rows)
a=e['alerts']
checks['A15.chain']=len(a['rows'])==4 and all(x['observed']==x['expected'] and x['silent'] for x in a['rows'])
checks['A15.reset']=all(a[k] for k in ('pending','same_silent','real_withdrawal','repeat_silent'))
failed=[k for k,x in checks.items() if not x]
print(json.dumps(dict(checks=checks,failed=failed,watermark_observation_only=v['watermark_observation_only']),indent=2))
sys.exit(int(bool(failed)))
