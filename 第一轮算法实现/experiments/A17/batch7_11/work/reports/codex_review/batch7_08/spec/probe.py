from dataclasses import replace
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import build_offline_assembly
import json
a,b=datasets.build_manifest().sessions[:2]
data=acquisition.load_session(b.session_source(),mode='csv')
result={}
def run(key,entry):
 try:
  res=build_offline_assembly().run_session(entry)
  e=res['events']['snapshot']
  x=res['input']
  result[key]={'business':x['session_id'],'alias':x['a02_loaded_session_id'],'n':len(e),'hash':x['input_sha256'],'first':e[0],'classification':res['classification']['paths'],'starts':{k:c['first_ms'] for k,c in x['clock']['channels'].items()}}
 except Exception as ex: result[key]=str(ex)
run('a',a);run('b',b)
with TemporaryDirectory(dir=Path(__file__).resolve().parent) as td:
 root=Path(td)
 (root/b.emg_file).parent.mkdir(parents=True)
 for name in ('emg','imu','flex'):
  (root/getattr(b,name+'_file')).symlink_to(getattr(a,name+'_path'))
 run('swap',replace(b,sessions_dir=root))
for key in ('zero','shift'):
 imu=data.streams['imu']
 if key=='zero':
  imu=replace(imu,values=tuple(tuple(row[:6])+(0.,0.,0.) if 35000<=t<40000 else row for t,row in zip(imu.t_session_ms,imu.values)))
 else:
  imu=replace(imu,t_session_ms=tuple(t+40000 for t in imu.t_session_ms))
 with patch.object(acquisition,'load_session',return_value=replace(data,streams={**data.streams,'imu':imu})):
  run(key,b)
print(json.dumps(result,indent=2))
