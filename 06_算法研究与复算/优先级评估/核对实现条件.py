"""只读检查现有路径会不会滤掉所需信号，以及计划分段对旧门槛的敏感性。"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.signal import sosfreqz
p=Path(__file__).resolve().parents[2]
js=(p/'工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js').read_text()
sos=json.JSONDecoder().raw_decode(js.split('=',1)[1].strip())[0]['500']['band']
w,h=sosfreqz(sos,worN=[5.,10.,15.,20.,40.],fs=500)
for f,g in zip(w,h):
    print(f'{f:.0f} Hz 带通幅度响应 {20*np.log10(abs(g)):.2f} dB')
src=p/'05_训练数据与评估/五动作成品数据与评估/右大臂五动作训练记录'
reps=pd.read_csv(src/'五动作_分析结果/逐次动作指标.csv')
raw=src/'五动作_时序与标签'
data=[]
for s in pd.read_csv(raw/'sessions.csv').itertuples():
    gyro=pd.read_csv(raw/s.imu_file).gy_rad_s.to_numpy()
    for r in reps[(reps.subject==s.subject)&(reps.exercise==s.exercise)].itertuples():
        a,b,c=r.start_ms,r.ecc_start_ms,r.pause_start_ms
        y=gyro[(a+9)//10:(c+9)//10]
        excursion=np.ptp(np.cumsum(y)*.01*180/np.pi)
        data.append([s.exercise,1,int(excursion<20),int(c-a<800),int((b+1)//2-(a+1)//2<256),int((c+1)//2-(b+1)//2<256)])
tab=pd.DataFrame(data,columns='动作 计划数 默认Y轴积分幅度小于20度 运动段短于800ms 举起不足256点 下放不足256点'.split())
assert len(tab)==3173
print(tab.groupby('动作').sum().to_string())
print('仅按计划区间计算名义100 Hz陀螺仪Y轴相对角位移范围，未模拟状态机、不可视作实测漏检数。')
