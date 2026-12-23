from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score,precision_recall_fscore_support
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
import pandas as pd,numpy as np,json
prefix=Path('temporal.py').read_text().split('X=torch.Tensor')[0].replace(',torch','').replace('torch.set_num_threads(3)','').replace('from torch import nn','').replace('import torch.nn.functional as F','')
exec(prefix)
a=np.array(data)
y=np.array(labels)
r=[]
for spec in ['E','I','F','EI','EF','IF','EIF']:
 x=a[:,:,[k for k,v in enumerate('EIIIIF') if v in spec]]
 x=np.concatenate([np.concatenate([np.zeros_like(x[:,:k]),x[:,:x.shape[1]-k]],axis=1) for k in [0,1,2,4,8,16,30]],axis=2)
 p=np.zeros_like(y)
 for i in range(5):
  test=np.arange(len(x))%5==i
  mod=make_pipeline(StandardScaler(),LogisticRegression(max_iter=250,class_weight='balanced'))
  mod.fit(x[~test].reshape(-1,x.shape[-1]),y[~test].flatten())
  p[test]=mod.predict(x[test].reshape(-1,x.shape[-1])).reshape(-1,3600)
 r.append([spec,round(float(f1_score(y.flatten(),p.flatten(),average='macro')),4)])
 print(r[-1],flush=True)
q=pd.read_csv('tcn-eval.csv')
assert np.array_equal(y.flatten(),q.plan.to_numpy())
print(precision_recall_fscore_support(q.plan,q.prediction))
Path('../assets/studio/phase-results.js').write_text('globalThis.Ablation='+json.dumps(r))
