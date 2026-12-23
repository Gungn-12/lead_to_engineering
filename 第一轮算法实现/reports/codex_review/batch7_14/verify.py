"""Run from 第一轮算法实现. Exit 1 for open pairing regressions, 0 for pass. No baseline updates."""
import sys,json,subprocess
from pathlib import Path
r=Path(__file__).resolve().parent
p=json.loads((r/'pair.json').read_text() if '--saved' in sys.argv else subprocess.check_output([sys.executable,'-B',str(r/'pair.py')],text=True))
checks={}
checks['legacy.rejected']='member_revision_mismatch' in p['legacy']['rejected'] and p['legacy']['after']['groups']==[['rep-L1','rep-R1']]
checks['A09.normal']=len(p['normal'])==4 and all(x['early'] and x['replay_ok'] and x['stale_rejected'] and x['after']['units']==2 and x['after']['groups']==[['rep-L1','rep-R2']] for x in p['normal'])
checks['A15.revision_alert']=all(any('requires_replay' in n for n in x['revision_notes']) for x in p['normal'])
for name in ('duplicate_message','duplicate_event','same_watermark','stale_revision'):
 a=[v for x in p['normal'] for v in x['noops'] if v['case']==name]
 checks['A15.unchanged.'+name]=len(a)==4 and all(v['same'] and not v['new'] and not v['changed'] for v in a)
 checks['A15.no_repeat_alert.'+name]=len(a)==4 and all(not v['replay'] for v in a)
for seen in [True,False]:
 for api in ['replace','replan']:
  seq=[v for v in p['delayed'] if v['seen']==seen and v['vector']=='revision' and v['api']==api]
  checks['A09.'+api+('.known' if seen else '.unseen')+'_unpaired']=len(seq)==2 and all(x['before']['units']==1 and x['before']['groups']==[['rep-L1','rep-R1']] and x['unchanged'] and not x['accepted'] and not x['late_changed'] and any('reject' in n for n in x['late_notes']) for x in seq)
observations=[dict(api=v['api'],seen=v['seen'],units=[v['before']['units'],v['after']['units']]) for v in p['delayed'] if v['vector']=='watermark' and not v['reverse']]
failed=[k for k,v in checks.items() if not v]
print(json.dumps(dict(checks=checks,failed=failed,watermark_observation_only=observations),indent=2))
sys.exit(int(bool(failed)))
