"""Independent check of A00 advisory gates and null IMU timestamp diagnostic."""
import sys,json,subprocess
sys.path[:0]=['.']
from unittest.mock import patch
from dataclasses import replace
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import OfflineAssembly,OfflineInputError,build_offline_assembly
rows=json.loads(subprocess.check_output([sys.executable,'-B','reports/codex_review/batch7_09/guard.py']))
summary={k:rows[k]['rejected'] for k in rows if k.startswith(('half_','nonfinite_','right_nan_'))}
assert len(summary)==6 and all(summary.values())
print(json.dumps(summary))
s=datasets.build_manifest().sessions[1]
d=acquisition.load_session(s.session_source(),mode='csv')
for key in ['none','bad_item']:
 streams=dict(d.streams)
 x=streams['imu']
 streams['imu']=replace(x,t_session_ms=None if key=='none' else (None,)+x.t_session_ms[1:])
 with patch.object(acquisition,'load_session',return_value=replace(d,streams=streams)),patch.object(OfflineAssembly,'_run_detection',side_effect=AssertionError):
  for mode in ['offline','chunks']:
   try:build_offline_assembly().run_session(s,via=mode)
   except OfflineInputError as e:print(json.dumps(dict(key=key,mode=mode,rejected=True,reason=str(e),channel_named='imu' in str(e))))
