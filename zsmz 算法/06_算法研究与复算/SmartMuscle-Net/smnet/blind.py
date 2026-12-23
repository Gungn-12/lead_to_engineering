"""Create a self-contained signal review page without planned times or model output."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .config import RAW_ROOT

def build(out):
    root=RAW_ROOT/"五动作_时序与标签"
    data={}
    for r in pd.read_csv(root/"sessions.csv").itertuples():
        emg=pd.read_csv(root/r.emg_file).emg_uV.to_numpy().reshape(-1,10)
        imu=pd.read_csv(root/r.imu_file).iloc[:,4:7].to_numpy().reshape(-1,2,3)
        flex=pd.read_csv(root/r.flex_file).flex_adc.to_numpy()
        signals=[np.sqrt((emg**2).mean(1)),np.linalg.norm(imu,axis=2).mean(1),flex]
        tracks=[]
        for y in signals:
            assert len(y)==18000 and np.isfinite(y).all()
            lo,hi=np.percentile(y,[.2,99.8])
            tracks.append(np.clip((y-lo)*255/max(1e-9,hi-lo),0,255).astype('uint8').tolist())
        data[r.subject+'/'+r.exercise]=tracks
    assert len(data)==100
    html=Path(__file__).with_name("blind.html").read_text("utf8")
    Path(out).write_text(html.replace("/*DATA*/",json.dumps(data,separators=(',',':'))),"utf8")

if __name__=="__main__":
    import sys
    build(sys.argv[1])
