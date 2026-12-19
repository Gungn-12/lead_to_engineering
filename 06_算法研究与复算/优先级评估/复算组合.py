"""首轮选题比较。依赖原始信号、自动分段逐次预测.csv、pandas、numpy、scikit-learn。"""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score
out=Path(__file__).resolve().parent
root=out.parent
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
# turn 沿用项目复算举起下放分界.py 中的定义
d=pd.read_csv(root/'自动分段逐次预测.csv')
rows=[];quality=[]
for s in pd.read_csv(raw/'sessions.csv').itertuples():
    m=pd.read_csv(raw/s.imu_file).values[:,1:]
    f=pd.read_csv(raw/s.flex_file).values[:,1]
    e=pd.read_csv(raw/s.emg_file).values[:,1]
    def subset(tab):return tab[(tab.subject==s.subject)&(tab.exercise==s.exercise)]
    rt=subset(reps)
    for detector,g in subset(d).groupby('detector'):
        used=set()
        for r in g.itertuples():
            err=(rt.start_ms-r.start).abs()
            assert (err<=500).sum()==1 and err.idxmin() not in used
            used.add(err.idxmin())
            ref=rt.loc[err.idxmin()]
            assert r.boundary_ok==(abs(ref.pause_start_ms-r.stop)<=500)
            pred=turn(m,f,r.start,r.stop)
            rows.append([s.subject,s.exercise,detector,r.start,r.boundary_ok,r.B==s.exercise,r.BP==s.exercise,
                         *[abs(pred[i]-ref.ecc_start_ms) for i in (2,4,5)]])
    for r in rt.itertuples():
        a,b=r.start_ms,r.pause_start_ms
        x=e[(a+1)//2:(b+1)//2]
        x=x-x.mean()
        rms=np.sqrt(np.mean(x*x))
        win=np.lib.stride_tricks.sliding_window_view(x,100)[::10]
        energy=(abs(np.fft.rfft(win*np.hanning(100)))**2)
        low=energy[:,1:4].sum(1)/(energy[:,1:43].sum(1)+1e-9)
        i=low.argmax()
        t=(a+20*i+100)
        accel=m[(t-100)//10:(t+100)//10,:3]
        flex=f[(t-100)//20:(t+100)//20]
        q=np.sqrt((win**2).mean(1))
        quality.append([s.subject,s.exercise,r.set,r.rep,r.flag,np.abs(x).max(),rms,q.max()/rms,
                        low[i],np.median(low),low[i]-np.median(low),np.linalg.norm(np.diff(accel,axis=0),axis=1).max(),
                        np.abs(np.diff(flex)).max(),abs(flex[-1]-flex[0])])
def save(df,name):df.to_csv(out/name,index=False,encoding='utf-8-sig',float_format='%.7g')
z=pd.DataFrame(rows,columns='编号 动作 检测 起点 双边界 B BP 模长 主轴 联合'.split())
save(z,'分相与分类逐次.csv')
report=[]
for mode,h in z.groupby('检测'):
    for k,t in [('全部',h),('弯举',h[h.动作=='curl']),('其余四项',h[h.动作!='curl'])]:
        ok=t[t.双边界]
        report.append([mode,k,len(t),len(ok),ok.B.sum(),ok.BP.sum(),(ok.BP&~ok.B).sum(),(ok.B&~ok.BP).sum(),*ok[['模长','主轴','联合']].mean(),(ok.联合>100).sum(),(ok.BP&(ok.联合<=100)).sum()])
res=pd.DataFrame(report,columns='检测 动作 预测 双边界 B正确 BP正确 04纠正 04新增错误 模长MAE 主轴MAE 联合MAE 联合超100ms 三项及转折均正确'.split())
save(res,'组合对照.csv')
print(res.to_string(index=False))
q=pd.DataFrame(quality,columns='编号 动作 组 次 标记 峰值 RMS 峰均比 低频最高 低频中位 低频差 加速度变化 形变变化 形变跨度'.split())
assert len(q)==3173 and q.标记.sum()==57
y=q.标记.to_numpy()
result=[]
for name,n in [('幅值',7),('肌电',11),('肌电加惯性形变',14)]:
    X=q.iloc[:,5:n].to_numpy()
    pred=np.zeros(len(q))
    for person in q.编号.unique():
        test=(q.编号==person).values
        clf=RandomForestClassifier(n_estimators=80,random_state=20261219,min_samples_leaf=2,class_weight='balanced_subsample',n_jobs=4)
        clf.fit(X[~test],y[~test])
        pred[test]=clf.predict_proba(X[test])[:,1]
    q[name]=pred
    hit=pred>=.5
    result.append([name,average_precision_score(y,pred),sum(hit&y),sum(hit&~y),sum(~hit&y)])
tab=pd.DataFrame(result,columns='输入 平均精确率AP 检出 误报 漏检'.split())
print(tab.to_string(index=False))
save(tab,'伪迹对照.csv');save(q,'伪迹逐次.csv')
