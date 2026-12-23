import sys,json
sys.path[:0]=['.']
from unittest.mock import patch
from dataclasses import replace
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import build_offline_assembly,validate_channel_alignment
s=datasets.build_manifest().sessions[1]
d=acquisition.load_session(s.session_source(),mode='csv')
def cut(x):
 n=len(x.values)
 fields={k:v[::2] for k,v in vars(x).items() if isinstance(v,(list,tuple)) and len(v)==n}
 for k in ('seq','sample_index'):fields[k]=getattr(x,k)[:n//2]
 return replace(x,sample_rate_hz=x.sample_rate_hz/2,**fields)
for channels in [(),('imu',),('emg','imu','flex'),('nan',)]:
 streams={k:cut(v) if k in channels else v for k,v in d.streams.items()}
 cov={k:replace(v,sample_count=len(streams[k].values),available_at_ms=(float('nan') if 'nan' in channels and k=='imu' else v.available_at_ms)) for k,v in d.coverage.items()}
 data=replace(d,streams=streams,coverage=cov)
 print('case',channels,'valid',validate_channel_alignment(data)['valid'])
 for mode in ['offline','chunks']:
  try:
   with patch.object(acquisition,'load_session',return_value=data):
    z=build_offline_assembly().run_session(s,via=mode)
    es=z['events']['snapshot']
    print(mode,len(es),es[:1],z['classification']['paths'])
  except Exception as e:
   print(mode,type(e).__name__,str(e)[:300])
