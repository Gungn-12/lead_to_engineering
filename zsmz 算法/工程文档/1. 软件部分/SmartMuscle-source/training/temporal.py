from pathlib import Path
import numpy as np,pandas as pd,json,torch
from torch import nn
import torch.nn.functional as F
from sklearn.metrics import f1_score,confusion_matrix
torch.set_num_threads(3)
root=next(Path(__file__).resolve().parents[4].glob('05*/五*/右*'))
df=pd.read_csv(next(root.glob('五*分析*/逐次*csv'))).query("exercise=='curl'")
ids=sorted(df.subject.unique()); data=[]; labels=[]; traces=[]
t=np.arange(100,360001,100)
for u in ids:
 path=next(root.glob('五*时*/curl'))/u
 def read(k,n):return pd.read_csv(path/(k+'.csv')).values[:,1:].reshape(len(t),n,-1)
 e=np.sqrt((read('emg',50)**2).mean(1))[:,0];g=read('imu',10)[:,:,3:6].mean(1);f=read('flex',5).mean(1)[:,0]
 w=np.linalg.norm(g,axis=1);d=np.diff(f,prepend=f[0])
 data.append(np.c_[np.log1p(e),g,w,d/10000])
 y=np.zeros(len(t),int)
 for r in df[df.subject==u].itertuples():
  for z,(a,b) in enumerate([(r.start_ms,r.ecc_start_ms),(r.ecc_start_ms,r.pause_start_ms)]):y[(t>a)&(t<=b)]=z+1
 labels.append(y);traces.append(np.c_[e,w*180/np.pi,f])
X=torch.Tensor(np.array(data)).transpose(1,2).contiguous();Y=torch.LongTensor(np.array(labels))
class Net(nn.Module):
 def __init__(self):
  super().__init__()
  self.blocks=nn.ModuleList([nn.Conv1d(6 if i==0 else 16,16,3,dilation=2**i) for i in range(4)])
  self.head=nn.Conv1d(16,3,1)
 def forward(self,x):
  for i,b in enumerate(self.blocks):x=F.relu(b(F.pad(x,(2*2**i,0))))
  return self.head(x)
oof=np.zeros_like(Y.numpy())
for k in range(6):
 torch.manual_seed(32)
 test=np.arange(len(X))%5==k
 a=X[~test];m=a.mean((0,2),keepdim=True);s=a.std((0,2),keepdim=True)
 x=((X-m)/s).clamp(-6,6)
 net=Net();opt=torch.optim.AdamW(net.parameters(),lr=.007)
 for it in range(95):
  opt.zero_grad()
  loss=F.cross_entropy(net(x[~test]),Y[~test],weight=torch.Tensor([.22,1,1]))
  loss.backward();opt.step()
 if k<5:
  pred=net(x[test]).argmax(1).numpy();oof[test]=pred
  print(k,[ids[i] for i in np.where(test)[0]],f1_score(Y[test].flatten(),pred.flatten(),average='macro'),flush=True)
def val(t):return t.detach().numpy().round(7).tolist()
f1=f1_score(Y.flatten(),oof.flatten(),average='macro');cm=confusion_matrix(Y.flatten(),oof.flatten())
print(f1,cm,flush=True)
samples=[]
for r in df.itertuples():
 i=ids.index(r.subject);mask=(t>r.start_ms)&(t<=r.end_ms)
 samples.append([r.subject,r.set,r.rep,int(r.start_ms),int(r.ecc_start_ms),int(r.pause_start_ms),np.c_[t[mask]-r.start_ms,traces[i][mask].round(1),oof[i,mask]].tolist()])
res=dict(weights=[[val(l.weight),val(l.bias)] for l in [*net.blocks,net.head]],m=val(m.flatten()),s=val(s.flatten()),f1=f1,cm=cm.tolist(),samples=samples,test=[val(X[0,:,360:391].T),val(net(x[:1])[0,: ,390])])
Path('../assets/studio/temporal.js').write_text('globalThis.Temporal='+json.dumps(res,separators=(',',':')))
pd.DataFrame(dict(subject=np.repeat(ids,len(t)),ms=np.tile(t,len(ids)),plan=Y.numpy().flatten(),prediction=oof.flatten())).to_csv('tcn-eval.csv',index=False)
