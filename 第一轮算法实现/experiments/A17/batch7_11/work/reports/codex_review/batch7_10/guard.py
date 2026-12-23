"""Synthetic A02 boundary probes. A08 is intercepted before doing inference."""
import sys,json
sys.path.insert(0,'.')
from dataclasses import replace
from unittest.mock import patch
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import OfflineAssembly,OfflineInputError,build_offline_assembly
from smartmuscle.acquisition.loader import _csv_grid_info
s=datasets.build_manifest().sessions[1]
d=acquisition.load_session(s.session_source(),mode='csv')
def half(x):
 n=len(x.values)
 fields={k:v[::2] for k,v in vars(x).items() if isinstance(v,(list,tuple)) and len(v)==n}
 for k in ('seq','sample_index'):fields[k]=getattr(x,k)[:n//2]
 return replace(x,sample_rate_hz=x.sample_rate_hz/2,**fields)
class Reached(Exception):pass
out={}
for key in ['normal','shift','half','nonfinite','right_nan','later']:
 streams=dict(d.streams)
 coverage=dict(d.coverage)
 if key=='half':
  streams={k:half(x) for k,x in streams.items()}
  coverage={k:replace(x,sample_count=len(streams[k].values)) for k,x in coverage.items()}
  for ch,x in streams.items():
   try:_csv_grid_info(x.t_session_ms,ch)
   except Exception as e:out['csv_'+ch]=str(e)
 if key=='shift':
  x=streams['imu']
  streams['imu']=replace(x,t_session_ms=tuple(t+40000 for t in x.t_session_ms))
 if key=='nonfinite':coverage['imu']=replace(coverage['imu'],available_at_ms=float('nan'))
 if key=='right_nan':coverage['imu']=replace(coverage['imu'],coverage_right_ms=float('nan'))
 if key=='later':coverage['imu']=replace(coverage['imu'],available_at_ms=360100)
 with patch.object(acquisition,'load_session',return_value=replace(d,streams=streams,coverage=coverage)),patch.object(OfflineAssembly,'_run_detection',side_effect=Reached):
  for mode in ['offline','chunks']:
   try:build_offline_assembly().run_session(s,via=mode)
   except OfflineInputError as e:out[key+'_'+mode]={'rejected':True,'reason':str(e)}
   except Reached:out[key+'_'+mode]={'rejected':False}
print(json.dumps(out,indent=2))
