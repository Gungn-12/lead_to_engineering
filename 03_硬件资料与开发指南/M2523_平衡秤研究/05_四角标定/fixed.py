"""Fixed baseline. First round fit, reverse-order second round for validation only."""
import json, numpy as np, sys
from relative import here,read,dump,table,current,load,summary
from field import blocks
def extract(tag):
    a=load(current,tag)
    assert len(set(a[:,6]))==1
    z=blocks(tag,2600)
    assert len(z)==6
    t=a[:,0]
    base=a[t<t[0]+8,1:5]
    assert len(base)>55 and t[0]+8 < z[0]['host_on']
    b=np.median(base,axis=0)
    vals=[]
    names=['中心起点','左近','左远','右远','右近','中心终点']
    if tag=='check2':names[1:5]=names[1:5][::-1]
    for r,n in zip(z,names):
        r['position']=n
        mask=(a[:,7]>=r['frame_lo'])&(a[:,7]<=r['frame_hi'])&(a[:,-1]==0)
        p=a[mask,1:5]
        assert len(p)>=10
        v=np.median(p,axis=0)-b
        vals.append(v)
        for j in range(4):r['fixed_S'+str(j+1)]=v[j]
    return z,b,np.array(vals)
def fit_round1():
    z,b,x=extract('check1')
    k=np.linalg.solve(x[1:5],np.ones(4))
    assert np.all(k>0)
    return dict(session=current,reference='本轮不明质量的同一件物品，1 U',training_tag='check1',validating_tag='check2',
                order=['S1','S2','S3','S4'],zero_codes=b.tolist(),relative_per_code=k.tolist(),
                mean_one_weights=(k/k.mean()).tolist(),cond=float(np.linalg.cond(x[1:5])),
                kg_per_code=None,N_per_code=None,enabled=False,scope='本轮静态总载荷实验；禁止用于逐脚分载、力标定、人体体重或压力中心')
def analyze(tag,fit):
    z,b,x=extract(tag)
    k=np.asarray(fit['relative_per_code'])
    training=extract('check1')[2][1:5]
    eq=np.ones(4)/np.mean(training.sum(1))
    metrics={'zero':b.tolist()}
    for name,w in [('uniform',eq),('candidate',k)]:
        y=x@w
        for r,v in zip(z,y):r[name+'_U']=v
        metrics[name]=dict(all6=summary(y),corners=summary(y[1:5]),centers=summary(y[[0,-1]]),
           center_diff_pct=float(200*(y[-1]-y[0])/(y[-1]+y[0])),span_pct_mean=float(100*np.ptp(y)/np.mean(y)))
    dump('固定零点统计_'+tag+'.json',metrics)
    table('固定零点明细_'+tag+'.csv',z)
    print(tag,b, 'uniform', x@eq,'candidate',x@k)
    return metrics
if __name__=='__main__':
    p=here/'现场候选系数.json'
    if not p.exists():dump(p.name,fit_round1())
    fit=json.loads(p.read_text())
    assert fit==fit_round1()
    analyze('check1',fit)
    if '--validate' in sys.argv:analyze('check2',fit)
