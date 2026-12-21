"""Fixed-mass, unknown-scale calibration for the measured platform. All outputs dimensionless."""
from pathlib import Path
import csv, json, hashlib
import numpy as np
from preview import root, load

here=Path(__file__).resolve().parent
history='20261220_132440'
current='20261220_141741'
prior=root/'06_测量性能评估'/history
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def dump(name,data):
    (here/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
def table(name,rows):
    with (here/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
def summary(v):
    v=np.array(v)
    return dict(n=len(v),mean=float(v.mean()),median=float(np.median(v)),mae_pct=100*float(np.mean(abs(v-1))),
        max_abs_pct=100*float(np.max(abs(v-1))),min=float(v.min()),max=float(v.max()),sd=float(v.std()))
def fit(x):
    med=np.median(x.reshape(4,-1,4),axis=1)
    assert np.linalg.matrix_rank(med)==4
    w=np.linalg.solve(med,np.ones(4))
    assert np.all(w>0)
    return w
def uniform(x):
    return np.ones(4)/np.median(x.sum(1))
def check(x,method):
    predicted=np.zeros(len(x));weights=[]
    for fold in range(5):
        withheld=np.arange(len(x))%5==fold
        w=method(x[~withheld]);predicted[withheld]=x[withheld]@w
        weights.append(w)
    return predicted,np.array(weights)
def calculate():
    c=read(prior/'corners.csv');m=read(prior/'steps.csv')
    assert len(c)==20 and len(m)==10
    assert [r['position'] for r in c]==[k for k in ['左近','左远','右远','右近'] for _ in range(5)]
    x,y=[np.array([[float(r[f'{prefix}delta_S{i}']) for i in range(1,5)] for r in rows])for rows,prefix in [(c,'late_'),(m,'')]]
    assert np.argmax(np.median(x.reshape(4,5,4),axis=1),axis=1).tolist()==[1,2,0,3]
    w=fit(x);u=uniform(x)
    cv,foldw=check(x,fit);orig,_=check(x,uniform)
    z=load(current,'zero')
    window=z[(z[:,0]>=10)&(z[:,0]<70)&(z[:,-1]==0)]
    assert window[-1,0]-window[0,0]>59 and len(set(window[:,6]))==1
    valid=np.ones(len(window),dtype=bool)
    v=window[:,1:5]
    valid[1:-1]=~np.any((abs(v[1:-1]-v[:-2])>10000)&(abs(v[1:-1]-v[2:])>10000)&(abs(v[:-2]-v[2:])<2000),axis=1)
    q=window[valid];start=q[q[:,0]<20,1:5];end=q[q[:,0]>=60,1:5]
    zeros=np.median(end,axis=0)
    baseline=dict(session=current,host_window_s=[10,70],raw_n=len(v),qc_n=len(q),reference_s=[60,70],
        median_last10_codes=zeros.tolist(),drift_codes=(zeros-np.median(start,axis=0)).tolist(),
        last10_mad_codes=np.median(abs(end-zeros),axis=0).tolist(),
        drift_relative_pct=float((zeros-np.median(start,axis=0))@w*100))
    details=[]
    for group,rows,mat,pred,control in [('corner_cv',c,x,cv,orig),('center_holdout',m,y,y@w,y@u)]:
        for j,(r,line,p,b) in enumerate(zip(rows,mat,pred,control)):
            details.append(dict(test=group,trial=j+1,position=r.get('position','中心'),host_on=r['host_on'],host_off=r['host_off'],
              **{f'delta_S{i+1}':a for i,a in enumerate(line)},uniform=b,relative=p,deviation_percent=(p-1)*100))
    table('逐次检验.csv',details)
    metrics=dict(corner_cv={'uniform':summary(orig),'relative':summary(cv)},center_holdout={'uniform':summary(y@u),'relative':summary(y@w)},
           fit_corner=summary(x@w),fold_weights=foldw.tolist(),corner_matrix_condition=float(np.linalg.cond(np.median(x.reshape(4,5,4),axis=1))))
    profile=dict(device='WSD-Scale',firmware='3.1.05_18',calibration='relative_static_total_only',source_session=history,
       unit='M',unit_definition='上轮同一件未知质量物品的整体载荷定义为 1 M。',channel_order=['S1','S2','S3','S4'],
       positions=['右远','左近','左远','右近'],orientation='指示灯边靠近观察者',M_per_ADC=w.tolist(),
       relative_gain_mean_one=(w/w.mean()).tolist(),requires_fresh_tare=True,zero_observation=baseline,reference_kg=None,
       kg_per_ADC=None,newton_per_ADC=None,per_foot_force_validated=False,metric_cop_available=False,
       automatic_use=False,source_hashes={n:hashlib.sha256((prior/n).read_bytes()).hexdigest() for n in ['corners.csv','steps.csv']})
    dump('相对标定.json',profile);dump('检验统计.json',metrics)
    print('M/code',w,'relative',w/w.mean(),'condition',metrics['corner_matrix_condition'])
    print('baseline',baseline)
    for name in ['corner_cv','center_holdout']:print(name,metrics[name])
if __name__=='__main__':calculate()
