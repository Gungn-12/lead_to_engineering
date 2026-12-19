"""给定一次动作的外侧边界，定位由举起转下放的时刻。仅在评分时使用计划分界。"""
from pathlib import Path
import pandas as pd
import numpy as np
root=Path(__file__).resolve().parent
base=root.parent/'05_训练数据与评估/五动作成品数据与评估/右大臂五动作训练记录'
raw=base/'五动作_时序与标签'
reps=pd.read_csv(base/'五动作_分析结果/逐次动作指标.csv')
def turn(m,f,a,b):
    t=np.arange((a+9)//10,(b+9)//10)*10
    g=m[t//10,3:6]
    flex=np.interp(t,np.arange(a//20,b//20+1)*20,f[a//20:b//20+1])
    phase=(t-a)/(b-a)
    mid=(phase>=.2)&(phase<=.8)
    def smooth(x):return np.convolve(x,np.ones(7)/7,'same')
    def norm(x):return (x-x.min())/max(np.ptp(x),1e-9)
    # 在中间60%的候选范围寻找谷底，避免起止静息谷。FLEX 反映形变高位区。
    amp=norm(smooth(flex)[mid])
    speed=norm(smooth(np.linalg.norm(g,axis=1))[mid])
    # 用动作早期与晚期平均角速度差定义该次主转轴正方向
    axis=g[(phase>=.1)&(phase<.3)].mean(0)-g[(phase>=.7)&(phase<.9)].mean(0)
    projected=smooth((g*axis).sum(1))
    def pick(cost):return t[mid][np.argmin(cost)]
    signed=norm(abs(projected[mid]))
    return [(a+b)/2,pick(1-amp),pick(speed),pick(speed+1-amp),pick(signed),pick(signed+1-amp)]
out=[]
for s in pd.read_csv(raw/'sessions.csv').itertuples():
    m=pd.read_csv(raw/s.imu_file).values[:,1:]
    f=pd.read_csv(raw/s.flex_file).values[:,1]
    for r in reps[(reps.subject==s.subject)&(reps.exercise==s.exercise)].itertuples():
        pred=turn(m,f,r.start_ms,r.pause_start_ms)
        out.append([s.subject,s.exercise,r.set,r.rep,r.ecc_start_ms,*pred])
names=['时间中点','FLEX峰值','角速度模长谷底','模长谷底加FLEX','主轴投影过零附近','主轴投影加FLEX']
d=pd.DataFrame(out,columns=['人','动作','组','次','计划分界',*names])
assert len(d)==3173
d.to_csv(root/'逐次分界预测毫秒.csv',encoding='utf-8-sig',index=False)
result=[]
for label,h in [('全部',d),*d.groupby('动作')]:
    for col in names:
        err=abs(h[col]-h['计划分界'])
        result.append([label,col,len(h),err.mean(),err.median(),err.quantile(.95),sum(err>100)])
tab=pd.DataFrame(result,columns='动作 方法 次数 MAE毫秒 中位数毫秒 P95毫秒 超100毫秒次数'.split())
print(tab.to_string(index=False))
tab.to_csv(root/'举起下放分界对照.csv',encoding='utf-8-sig',float_format='%.4f',index=False)
