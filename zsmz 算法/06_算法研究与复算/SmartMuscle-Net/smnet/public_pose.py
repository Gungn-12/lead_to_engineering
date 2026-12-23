"""Train on the published Exercise-Correction frame splits. No subject IDs provided."""
from pathlib import Path
import sys,json,hashlib
import pandas as pd
import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import classification_report,confusion_matrix

ROOT=Path(__file__).resolve().parents[1]
DATA=Path(sys.argv[1])
ids={'nose':0,'left_shoulder':11,'right_shoulder':12,'left_elbow':13,'right_elbow':14,
     'left_wrist':15,'right_wrist':16,'left_hip':23,'right_hip':24,'left_knee':25,
     'right_knee':26,'left_ankle':27,'right_ankle':28}
models={}
report={}
for kind,positive in [('bicep','L'),('squat','down')]:
    files=[DATA/f'{kind}_{part}.csv' for part in ['train','test']]
    train,test=[pd.read_csv(f) for f in files]
    assert train.columns.equals(test.columns)
    # Side-view curls occlude the far arm. Use only face and torso anchors.
    keep=[c for c in train.columns if c.endswith('_x') and
          (kind!='bicep' or ids[c[:-2]] in (0,11,12,23,24))]
    joints=[ids[c[:-2]] for c in keep]
    def features(df):
        p=df[[c[:-1]+axis for c in keep for axis in 'xy']].to_numpy().reshape(-1,len(keep),2)
        hip=p[:,[joints.index(23),joints.index(24)]].mean(1)
        scale=np.linalg.norm(p[:,1:3].mean(1)-hip,axis=1)
        return ((p-hip[:,None])/np.maximum(scale,.03)[:,None,None]).reshape(len(df),-1)
    a,b=features(train),features(test)
    scale=StandardScaler().fit(a)
    net=MLPClassifier(hidden_layer_sizes=(32,16),random_state=42,max_iter=160,early_stopping=True)
    net.fit(scale.transform(a),train.label==positive)
    y=test.label==positive
    proba=net.predict_proba(scale.transform(b))[:,1]
    pred=proba>=.5
    duplicates=np.isin(pd.util.hash_pandas_object(test,index=False),pd.util.hash_pandas_object(train,index=False)).sum()
    report[kind]=dict(train=len(train),test=len(test),exact_overlap=int(duplicates),positive=positive,
        hashes=[hashlib.sha256(f.read_bytes()).hexdigest() for f in files],
        scores=classification_report(y,pred,output_dict=True),matrix=confusion_matrix(y,pred).tolist())
    models[kind]=dict(joints=joints,mean=scale.mean_.tolist(),std=scale.scale_.tolist(),
        layers=[dict(w=w.T.tolist(),b=bias.tolist()) for w,bias in zip(net.coefs_,net.intercepts_)])
    print(kind,report[kind])
out=ROOT.parents[1]/'工程文档/1. 软件部分/SmartMuscle-source/assets/studio/pose-weights.js'
out.write_text('globalThis.PoseWeights='+json.dumps(models,separators=(',',':'))+';\n','utf8')
(ROOT/'results/public_pose.json').write_text(json.dumps(report,indent=2),'utf8')
