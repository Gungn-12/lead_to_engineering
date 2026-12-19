"""从五动作原始时序做探索性按人留一特征消融。Python 3.9+，需要 numpy pandas scikit-learn。"""
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score
from itertools import combinations
root=Path(__file__).resolve().parent
data=root.parent/'05_训练数据与评估/五动作成品数据与评估'
source=data/'右大臂五动作训练记录'
raw=source/'五动作_时序与标签'
sessions=pd.read_csv(raw/'sessions.csv')
reps=pd.read_csv(source/'五动作_分析结果/逐次动作指标.csv')
def corr(x,y):
    a=x-x.mean(); b=y-y.mean()
    return (a@b)/max(np.linalg.norm(a)*np.linalg.norm(b),1e-10)
keys=[]; features=[]
for s in sessions.itertuples():
    m=pd.read_csv(raw/s.imu_file).values[:,1:]
    f=pd.read_csv(raw/s.flex_file).values[:,1]
    e=pd.read_csv(raw/s.emg_file).values[:,1]
    # 同步到20ms窗。肌电用窗内RMS，陀螺仪按窗内模长均值处理。
    em=np.sqrt(np.mean(e.reshape(-1,10)**2,axis=1))
    g=np.linalg.norm(m[:,3:6],axis=1).reshape(-1,2).mean(1)
    for r in reps[(reps.subject==s.subject)&(reps.exercise==s.exercise)].sort_values('start_ms').itertuples():
        a,b=r.start_ms,r.pause_start_ms
        x=m[(a+9)//10:(b+9)//10]
        base=np.r_[x.mean(0),x.std(0),r.gyro]
        six=np.r_[x[:,:6].mean(0),x[:,:6].std(0),r.gyro]
        bins=np.array_split(x,4)
        path=np.concatenate([p[:,:6].mean(0) for p in bins])
        # 每次先后四等分，无需使用向心/离心分界。
        lo,hi=(a+19)//20,b//20
        u,v,w=em[lo:hi],g[lo:hi],f[lo:hi]-np.median(f[:250])
        flex=np.percentile(w,[10,50,90,100])
        local=np.r_[r.RMS,r.MDF,flex]
        def relative(z): return np.array([k.mean() for k in np.array_split(z,4)])/(np.abs(z).mean()+1e-8)
        profile=np.r_[relative(u), relative(w)]
        cross=[]
        for q,h in [(u,v),(u,w),(v,w)]:
            cross.extend([corr(q,h),corr(np.diff(q),np.diff(h)),corr(q[:-5],h[5:]),corr(h[:-5],q[5:])])
        keys.append([s.subject,s.exercise,r.set,r.rep])
        features.append(dict(B=base,S=six,P=path,L=local,R=profile,X=cross))
df=pd.DataFrame(keys,columns=['subject','exercise','set','rep'])
assert len(df)==3173
y=df.exercise.to_numpy(); people=df.subject.to_numpy()
summary=[]
def evaluate(name,cols):
    X=np.asarray([np.concatenate([x[c] for c in cols]) for x in features])
    yp=np.empty_like(y)
    for person in sorted(set(people)):
        test=people==person
        est=RandomForestClassifier(n_estimators=100,max_features='sqrt',min_samples_leaf=2,
              random_state=20261130,n_jobs=4,class_weight='balanced_subsample')
        est.fit(X[~test],y[~test]); yp[test]=est.predict(X[test])
    df[cols]=yp
    errors=yp!=y
    by_person=pd.Series(errors).groupby(people).sum()
    a=np.sum((y=='bench')&(yp=='shoulder_press')); b=np.sum((y=='shoulder_press')&(yp=='bench'))
    row=[cols,name,X.shape[1],sum(errors),a,b,sum(errors)-a-b,round(1-errors.mean(),6),round(f1_score(y,yp,average='macro'),6),sum(by_person>0),max(by_person)]
    print(row,flush=True); summary.append(row)
for name,cols in [('原九轴统计','B'),('去磁场六轴统计','S'),('仅六轴四段均值','P'),('九轴统计加六轴四段均值','BP'),('六轴统计加六轴四段均值','SP'),('肌电与形变统计','L'),('肌电与形变加相对轮廓','LR'),('六轴统计加肌电与形变','SLR'),('再加三路相关特征','SLRX'),('六轴统计加三路相关特征','SX')]:
    evaluate(name,cols)
def save(tab,name):
    tab.to_csv(root/name,index=False,encoding='utf-8-sig')
save(pd.DataFrame(summary,columns='代码 方案 维数 总错误 卧推判推肩 推肩判卧推 其他错误 准确率 MacroF1 出错人数 单人最多错误'.split()),'信号特征增益对照.csv')
save(df,'特征消融逐次预测.csv')
res=[]
for label,d in df.groupby('subject'):
    res.append([label]+[sum(d[c]!=d.exercise) for c in df.columns[4:]])
save(pd.DataFrame(res,columns=['subject',*df.columns[4:]]),'各人分类错误数.csv')
orig=pd.read_csv(data/'评估/随机森林逐次预测.csv')
test=df.merge(orig[orig['mode']=='IMU'],on=['subject','exercise','set','rep'],validate='one_to_one')
print('原预测匹配数',sum(test.B==test.prediction),len(test))
idx=pd.read_csv(data/'场次索引.csv')
pairs=[(x[i],x[j]) for x in idx[['rpe_set1','rpe_set2','rpe_set3']].values for i,j in combinations(range(3),2)]
print('RPE 后组更高、相等、更低',sum(x<y for x,y in pairs),sum(x==y for x,y in pairs),sum(x>y for x,y in pairs))
