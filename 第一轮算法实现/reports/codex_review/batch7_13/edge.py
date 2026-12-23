"""Read-only SIM02 diagnostics. Run from project root."""
import sys,json
from unittest.mock import patch
from dataclasses import replace
sys.path[:0]=['.']
import datasets
from smartmuscle import acquisition
from smartmuscle.pipeline.offline_assembly import OfflineAssembly,OfflineInputError,build_offline_assembly
entry=datasets.build_manifest().sessions[1]
data=acquisition.load_session(entry.session_source(),mode='csv')
rows=[]
for name in ['imu','emg','flex']:
    item=data.streams[name]
    for case,idx,value in [('absent',0,None),('middle',len(item.t_session_ms)//2,None),('last',-1,None),('invalid',1,'invalid')]:
        series=list(item.t_session_ms)
        series[idx]=value
        modified=replace(item,t_session_ms=None if case=='absent' else tuple(series))
        subject=replace(data,streams={**data.streams,name:modified})
        for via in ['offline','chunks']:
            with patch.object(acquisition,'load_session',return_value=subject),patch.object(OfflineAssembly,'_run_detection',side_effect=AssertionError) as det,patch('smartmuscle.repetitions.RepetitionLedger',side_effect=AssertionError) as ledger:
                try:build_offline_assembly().run_session(entry,via=via)
                except OfflineInputError as e:reason=str(e)
                else:raise AssertionError((name,case,via))
                det.assert_not_called()
                ledger.assert_not_called()
                assert name+':' in reason and 't_session_ms' in reason, reason
                rows.append(dict(channel=name,case=case,via=via,reason=reason,detector_calls=det.call_count,ledger_calls=ledger.call_count))
print(json.dumps(rows,indent=2))
