"""Run from 第一轮算法实现. Exit 1 if any repair acceptance check fails."""
from pathlib import Path
import sys,json,subprocess
r=Path(__file__).resolve().parent
s=json.loads(subprocess.check_output(['node',r/'stream.mjs']))
b=json.loads(subprocess.check_output([sys.executable,'-B',r/'business.py']))
def eq(name):
 a,c=(s[name+suffix] for suffix in ('Ordered','Reversed'))
 return (a['boxes']==c['boxes'] and a['watermark']==c['watermark']==1900
         and [i for i,status,_ in c['boxes'] if status=='warmup'][-3:]==[6,17,18]
         and a['gaps']==c['gaps']==int(name=='emgGap'))
checks={'control.stream':eq('control'),'A17.required':eq('emgGap')}
for api in ['replan','replace']:
 c=b[api+'_control']['after']
 checks['control.'+api]=c['units']==2 and len(c['groups'])==2
 for suffix in ('conflict','conflict_reverse'):
  v=b[api+'_'+suffix]
  checks['A09.'+api+'.'+suffix]=not v['changed'] and v['before']==v['after']
for valid in (True,False):
 key=f'valid_{valid}_prompted_'
 checks['control.unprompted.'+str(valid)]=b[key+'False']['status']=='next_set_maintenance_observed'
 v=b[key+'True']
 checks['control.prompted' if valid else 'A16.prompted']=v['status'] in ('not_eligible_next_set_prompted','pending','not_comparable') and v['improved'] is not True
checks['control.mdc']=b['mdc_match']['improved'] is True and not b['mdc_mismatch']['mdc_valid']
checks['A16.mdc_type']=not b['mdc_broken']['mdc_valid'] and b['mdc_broken']['improved'] is not True
f=s['flexReset']
failed=[n for n,ok in checks.items() if not ok]
print(json.dumps(dict(checks=checks,failed=failed,diagnostic_flex_coverage_matches=f['ingest']['flex']==f['detector']['flex']),indent=2))
sys.exit(int(bool(failed)))
