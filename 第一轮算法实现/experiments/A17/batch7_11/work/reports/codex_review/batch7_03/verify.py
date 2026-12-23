"""Read-only smoke checks. Run from 第一轮算法实现 with python3 -B. Failures are intentional on the reviewed build."""
import json,sys,subprocess
from pathlib import Path
r=Path(__file__).resolve().parent
def run(*args):
 return json.loads(subprocess.check_output(args))
s=run('node',r/'stream.mjs')
b=run(sys.executable,'-B',r/'business.py')
def event(x):
 return [(c['start_ms'],c['end_ms'],c['status']) for c in s[x]['deliveredCandidates']]
def safe(x):
 return b[x]['improved'] is not True
def unchanged(case):
 return all(b[case+'_'+api]['before']==b[case+'_'+api]['after'] and not b[case+'_'+api]['changed'] for api in ['replace','replan'])
checks={
 'control.normal':s['normal']['stats']['boxes']==75 and len(event('normal'))==1,
 'control.real_revision':b['new_first_revision_True']['improved'] is False and b['new_last_revision_True']['improved'] is False,
 'control.flat_positive':all(b['positive_flat_'+i]['improved'] is True for i in ['True','False']),
 'control.cross_set':safe('next_set_yes') and safe('next_set_missing') and b['next_set_no']['improved'] is True,
 'control.mdc':b['mdc_load_8']['mdc_valid'] and b['mdc_load_8']['improved'] is True,
 'control.stale':unchanged('stale') and unchanged('bad_revision'),
 'control.withdraw_restore':all(b['empty_restore_'+i]['after']['units']==3 and b['empty_restore_'+i]['restored']['units']==2 for i in ['replan','replace']),
 'A17.1':event('ordered')==event('reordered') and all(not (start<6100 and end>5100) for start,end,_ in event('reordered')),
 'A17.2':all(s[k]['stats']['boxes']==75 and not s[k]['repeatedBoxes'] and s[k]['final']['watermark_ms']==7500 and event(k)==event('normal') for k in ['flex50','flex72']),
 'A17.3a':s['lost54']['stats']['candidates']==len(event('lost54')) and len(event('lost54'))>0,
 'A17.3b':s['activeEnd']['final']['complete']==s['activeEnd']['repeat']['complete'],
 'A17.4':s['falseString']['mode']==s['falseBoolean']['mode']=='emg_imu',
 'A09.1a':unchanged('missing_group_id'),
 'A09.1b':unchanged('one_member'),
 'A16.1':safe('copy_flat_True') and safe('copy_flat_False'),
 'A16.2':b['new_first_revision_False']['improved']==b['new_last_revision_False']['improved'] and b['new_first_revision_False']['delta']==b['new_last_revision_False']['delta'],
 'A16.3':not b['mdc_load_99']['mdc_valid'] and safe('mdc_load_99'),
 'A16.4':safe('next_set_text')
}
print(json.dumps(dict(checks=checks,failed=[k for k,v in checks.items() if not v]),indent=2))
sys.exit(int(not all(checks.values())))
