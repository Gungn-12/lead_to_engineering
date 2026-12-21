"""Compare a new object across positions without fitting to that object."""
import numpy as np,json,sys
from relative import here,current,load,table,dump
def blocks(tag,threshold):
    a=load(current,tag)
    t=a[:,0];x=a[:,1:5];d=a[:,5]
    assert len(set(a[:,6]))==1
    base=np.median(x[t<t[0]+3],axis=0)
    y=(x-base).sum(1)
    sm=np.median(np.lib.stride_tricks.sliding_window_view(np.pad(y,1,mode='edge'),3),axis=1)
    invalid=np.zeros(len(a),bool)
    invalid[1:-1]=np.any((abs(x[1:-1]-x[:-2])>10000)&(abs(x[1:-1]-x[2:])>10000)&(abs(x[:-2]-x[2:])<2000),axis=1)
    good=(~invalid)&(a[:,-1]==0)
    def med(lo,hi):
        mask=(t>=lo)&(t<hi)&good
        assert mask.sum()>=6,(lo,hi,int(mask.sum()))
        return np.median(x[mask],axis=0)
    pulses=[];start=None
    for i,v in enumerate(sm):
        if start is None and v>threshold:start=i
        if start is not None and v<threshold*.55:
            if t[i]-t[start]>1.2:pulses.append((start,i))
            start=None
    z=[]
    for j,(p,q) in enumerate(pulses):
        left=t[p];right=t[q]
        before=med(left-1.75,left-.35)
        plateau=(t>=left+.25*(right-left))&(t<left+.78*(right-left))&good
        delta=np.median(x[plateau],axis=0)-before
        print(j+1,round(left,2),round(right-left,2),np.rint(delta).astype(int),'sum',round(delta.sum()))
        if t[-1]<right+2:continue
        after=med(right+.60,right+2)
        z.append(dict(tag=tag,trial=j+1,host_on=left,host_off=right,n=int(plateau.sum()),
               frame_lo=int(a[plateau,7].min()),frame_hi=int(a[plateau,7].max()),
               isolated=int(invalid[p:q].sum()),gap_count=int((np.diff(d[p:q])>156).sum()),
               **{f'delta_S{k+1}':v for k,v in enumerate(delta)},
               **{f'return_S{k+1}':v for k,v in enumerate(after-before)}))
    return z
def report(tag,threshold):
    z=blocks(tag,threshold)
    assert len(z)==6
    w=np.array(json.loads((here/'相对标定.json').read_text())['M_per_ADC'])
    x=np.array([[r[f'delta_S{k}'] for k in range(1,5)] for r in z])
    back=np.array([[r[f'return_S{k}'] for k in range(1,5)]for r in z])
    names=['中心起点','左近','左远','右远','右近','中心终点']
    for r,n in zip(z,names):r['position']=n
    results={}
    for k,weights in [('uniform',np.ones(4)),('relative',w)]:
        y=x@weights
        assert np.all(y>0)
        ref=y[[0,-1]].mean()
        norm=y/ref
        metrics={'corner_mae_pct':float(100*np.mean(abs(norm[1:-1]-1))),
            'corner_max_pct':float(100*max(abs(norm[1:-1]-1))),
            'center_difference_pct':float(100*(norm[-1]-norm[0])),
            'full_range_pct':float(100*np.ptp(norm)),'mean_center_signal':float(ref)}
        results[k]=metrics
        for r,v,b in zip(z,norm,back@weights/ref):
            r[k+'_pct_of_center']=v*100;r[k+'_return_pct']=b*100
    table('现场复核_'+tag+'.csv',z);dump('现场统计_'+tag+'.json',results)
    print(results)
if __name__=='__main__':
    (report if '--save' in sys.argv else blocks)(sys.argv[1],float(sys.argv[2]))
