"""按人留一，接入已有离线分段预测。训练用计划段，测试只读预测段，不向分类器输入动作或场次。"""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
root=Path(__file__).resolve().parent
data=root.parent/'05_训练数据与评估/五动作成品数据与评估'
raw=data/'右大臂五动作训练记录/五动作_时序与标签'
events=pd.read_csv(data/'评估/事件匹配明细.csv')
sessions=pd.read_csv(raw/'sessions.csv')
def split(main,flex):
    out=[]
    for a,b in main:
        for (_,u),(v,_) in zip(flex,flex[1:]):
            if a+500<=u<v<=b-500:
                out.append((a,u))
                a=v
        out.append((a,b))
    return out
def extract(m,a,b):
    x=m[(a+9)//10:(b+9)//10]
    gyro=np.percentile(np.linalg.norm(x[:,3:6],axis=1)*180/np.pi,95)
    return {'B':np.r_[x.mean(0),x.std(0),gyro],
            'S':np.r_[x[:,:6].mean(0),x[:,:6].std(0),gyro],
            'P':np.concatenate([q[:,:6].mean(0) for q in np.array_split(x,4)])}
train=[]; test=[]
for s in sessions.itertuples():
    d=events[(events.subject==s.subject)&(events.exercise==s.exercise)]
    m=pd.read_csv(raw/s.imu_file).values[:,1:]
    def spans(mode,source='pred'):
        return sorted(map(tuple,d[d['mode']==mode][[source+'_on_ms',source+'_off_ms']].dropna().values.astype(int)))
    ref=spans('EMG+IMU+FLEX','ref'); tri=spans('EMG+IMU+FLEX'); flex=spans('FLEX')
    for a,b in ref:
        train.append((s.subject,s.exercise,extract(m,a,b)))
    for detector,out in [('三路',tri),('FLEX',flex),('三路加FLEX拆分',split(tri,flex))]:
        pairs=sorted((abs(a-c),i,j) for i,(a,b) in enumerate(ref) for j,(c,t) in enumerate(out) if abs(a-c)<=500)
        seen=set(); matched={}
        for _,i,j in pairs:
            if i not in seen and j not in matched:
                seen.add(i);matched[j]=abs(ref[i][1]-out[j][1])<=500
        for j,(a,b) in enumerate(out):
            test.append((s.subject,s.exercise,detector,a,b,matched.get(j,False),extract(m,a,b)))
assert len(train)==3173
df=pd.DataFrame([x[:-1] for x in test],columns=['subject','exercise','detector','start','stop','boundary_ok'])
ids=np.array([x[0] for x in train]);y=np.array([x[1] for x in train])
rows=[]
for code in ['B','BP','SP']:
    def matrix(seq):return np.array([np.concatenate([x[-1][c] for c in code]) for x in seq])
    X=matrix(train); Z=matrix(test)
    for person in sorted(set(ids)):
        tr=ids!=person;te=df.subject==person
        clf=RandomForestClassifier(n_estimators=100,max_features='sqrt',min_samples_leaf=2,random_state=20261130,n_jobs=4,class_weight='balanced_subsample')
        clf.fit(X[tr],y[tr]);df.loc[te,code]=clf.predict(Z[te])
    for det,g in df.groupby('detector'):
        ok=(g[code]==g.exercise)&g.boundary_ok
        tp=int(ok.sum())
        row=[det,code,len(g),int(g.boundary_ok.sum()),tp,int(g.boundary_ok.sum()-tp),round(2*tp/(len(g)+len(train)),6)]
        print(row,flush=True);rows.append(row)
pd.DataFrame(rows,columns='检测 分类 预测次数 双边界正确 双边界及类别正确 边界正确但类别错 联合F1'.split()).to_csv(root/'自动分段与分类对照.csv',encoding='utf-8-sig',index=False)
df.to_csv(root/'自动分段逐次预测.csv',encoding='utf-8-sig',index=False)
# 配对重抽编号，保持同人各场的相关性。固定已训练模型，非独立外部验证。
ids=sorted(df.subject.unique())
rng=np.random.default_rng(20261219)
ix=rng.integers(0,len(ids),size=(10000,len(ids)))
n=pd.Series(y).groupby(pd.Series([x[0] for x in train])).size().loc[ids].to_numpy()
def joint(det,code):
    g=df[df.detector==det]
    parts=(g.boundary_ok&(g[code]==g.exercise)).groupby(g.subject).agg(['sum','size']).loc[ids].to_numpy()
    return 2*parts[:,0][ix].sum(1)/(parts[:,1]+n)[ix].sum(1)
v=joint('三路加FLEX拆分','BP')
ci=[]
for d,c in [('三路','B'),('三路加FLEX拆分','B'),('FLEX','BP')]:
    diff=v-joint(d,c)
    ci.append([d,c,*np.quantile(diff,[.025,.975])])
print(ci)
pd.DataFrame(ci,columns=['与之比较的检测器','分类器','差值下限','差值上限']).to_csv(root/'联合F1差值区间.csv',encoding='utf-8-sig',index=False)
