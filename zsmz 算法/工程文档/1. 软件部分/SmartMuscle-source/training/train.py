import sys,base64,json
import numpy as np,pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import average_precision_score
from pathlib import Path
root=next(Path(sys.argv[1]).glob('05*/五*/右*'))
df=pd.read_csv(next(root.glob('五*分析*/逐次*csv')))
sets=pd.read_csv(next(root.glob('五*分析*/逐组*csv')))
X=[];demo=[]
for (ex,u),a in df.groupby(['exercise','subject'],sort=False):
 path=next(root.glob('五*时*/'+ex+'/'+u))
 e,m,f=[pd.read_csv(path/(k+'.csv')).values[:,1:] for k in ['emg','imu','flex']]
 for i,r in a.iterrows():
  l,h=r.start_ms,r.pause_start_ms
  def take(ar,s):return ar[(l+s-1)//s:(h+s-1)//s]
  x=take(e,2).ravel();x=x-x.mean()
  acc=np.linalg.norm(np.diff(take(m,10)[:,:3],axis=0),axis=1)
  y=take(f,20).ravel()
  # Low frequency component via 50 ms moving average
  sm=np.convolve(x,np.ones(25)/25,'valid')
  rms=np.sqrt(np.mean(x*x))
  X.append([i,rms,np.max(abs(x)),np.max(abs(sm))/rms,np.std(sm)/rms,np.std(np.diff(x))/rms,acc.max(),acc.mean(),np.ptp(y),np.abs(np.diff(y)).max()])
  if ex=='curl':
   demo.append([u,int(r['set']),int(r.rep),round((r.ecc_start_ms-l)/1000,2),round((h-r.ecc_start_ms)/1000,2),round(r.MDF,1),round(r.RMS,1),bool(r.flag),int(i)])
X=np.array(sorted(X))[:,1:];y=df.flag.to_numpy();ids=df.subject.to_numpy()
table=[];pred=pd.DataFrame({'subject':ids,'flag':y})
for label in ['E','I','F','EI','EF','IF','EIF']:
 c=[j for j,t in enumerate('EEEEEIIFF') if t in label]
 model=ExtraTreesClassifier(n_estimators=48,min_samples_leaf=2,max_depth=10,random_state=42,class_weight='balanced')
 p=np.zeros(len(y))
 for u in sorted(set(ids)):
  test=ids==u
  model.fit(X[~test][:,c],y[~test]);p[test]=model.predict_proba(X[test][:,c])[:,1]
 pred[label]=p
 table.append([label,round(float(average_precision_score(y,p)),4),int(sum((p>=.5)&y)),int(sum((p>=.5)&~y))])
 print(table[-1],flush=True)
pred.to_csv('predictions.csv',index=False)
model.fit(X,y)
def tree(t,i=0):
 if t.children_left[i]<0:
  v=t.value[i,0];return round(float(v[1]/sum(v)),6)
 return [int(t.feature[i]),float(t.threshold[i]),tree(t,t.children_left[i]),tree(t,t.children_right[i])]
data=dict(forest=[tree(t.tree_) for t in model.estimators_],table=table,clips=[r[:-1]+[round(float(p[r[-1]]),3)] for r in demo],rpe={u+'-'+str(s):int(v) for u,s,v in sets[sets.exercise=='curl'][['subject','set','rpe_borg_6_20']].values},pics=['data:image/jpeg;base64,'+base64.b64encode(x.read_bytes()).decode() for x in sorted(Path('media').glob('*.jpg'))],test=[X[0].tolist(),float(model.predict_proba(X[:1])[0,1])])
Path('../assets/studio/trained.js').write_text('globalThis.Trained='+json.dumps(data,separators=(',',':')))
