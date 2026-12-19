"""从包内源 CSV 复算七种模态的跨受试者指标。Python 3.9+；依赖见报告。"""
from pathlib import Path
from itertools import combinations
import numpy as np
import pandas as pd
from scipy import ndimage
from scipy.stats import spearmanr
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, f1_score
from threadpoolctl import threadpool_limits

OUT = Path(__file__).resolve().parent
SOURCE = OUT.parent / '右大臂五动作训练记录'
RAW = SOURCE / '五动作_时序与标签'
ANALYSIS = SOURCE / '五动作_分析结果'
MODES = [m for n in (1, 2, 3) for m in combinations(('EMG', 'IMU', 'FLEX'), n)]
KEY = ['subject', 'exercise']
SEED = 20261130

def save(rows, filename):
    pd.DataFrame(rows).to_csv(OUT / filename, index=False, encoding='utf-8-sig', float_format='%.8g')

def segments(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return edges.reshape(-1, 2)

def prepare(session, reps):
    def signal(filename, step):
        frame = pd.read_csv(RAW / filename)
        assert np.array_equal(frame.t_ms, np.arange(0, 360000, step))
        x = frame.iloc[:, 1:].to_numpy()
        assert np.isfinite(x).all()
        return x
    e = signal(session.emg_file, 2).reshape(-1, 50)
    m = signal(session.imu_file, 10).reshape(-1, 10, 9)
    f = signal(session.flex_file, 20).reshape(-1, 5)
    rms = np.sqrt(np.mean(e**2, axis=1))
    mmean = m.mean(axis=1)
    gyro = np.linalg.norm(m[:, :, 3:6], axis=2).mean(axis=1)
    flex = (f.mean(axis=1)-np.median(f[:50])) / 100000
    # First 5 s of each session form the available resting calibration.
    basic = {'EMG': np.column_stack((np.log1p(rms), np.log((1+rms)/(1+np.median(rms[:50]))))),
             'IMU': np.column_stack((np.log1p(gyro*180/np.pi), mmean[:,3:6],
                                     mmean[:,:3]-np.median(mmean[:50,:3],axis=0))),
             'FLEX': np.column_stack((flex, np.r_[0,np.diff(flex)]))}
    windows = {}
    for name, v in basic.items():
        padded = np.pad(v, ((4,4),(0,0)), mode='edge')
        windows[name] = np.column_stack([padded[offset:offset+len(v)] for offset in (0,2,4,6,8)]).astype('float32')
    t = np.arange(50,360000,100)
    active = np.zeros(len(t), dtype=bool)
    rf_features = {name: [] for name in basic}
    for r in reps.itertuples():
        sel = (t >= r.start_ms) & (t < r.pause_start_ms)
        active |= sel
        # Supplied intervals are used for the separate presegmented recognition task.
        use_m = m.reshape(-1,9)[(r.start_ms+9)//10:(r.pause_start_ms+9)//10]
        use_f = f.ravel()[(r.start_ms+19)//20:(r.pause_start_ms+19)//20] - np.median(f[:50])
        rf_features['EMG'].append([r.RMS, r.MDF, r.con_RMS, r.ecc_RMS])
        rf_features['IMU'].append(np.r_[use_m.mean(axis=0), use_m.std(axis=0), r.gyro])
        rf_features['FLEX'].append(np.percentile(use_f,[10,50,90,100]))
    return windows, active, {k:np.asarray(v) for k,v in rf_features.items()}

def detect(frames):
    # Bridge isolated negative bins inside a positive run, then reject brief activations.
    active = frames.copy()
    for a,b in segments(~active):
        if a and b < len(active) and b-a <= 1:
            active[a:b] = True
    for a,b in segments(active):
        if b-a < 5:
            active[a:b] = False
    return active

def match_events(ref, pred):
    starts = ref.start_ms.to_numpy()
    assert np.all(np.diff(starts)>1000)
    pairs = []
    for j,(a,b) in enumerate(pred):
        for i in np.flatnonzero(abs(starts-a)<=500):
            pairs.append((abs(starts[i]-a), i, j))
    matches,used={},set()
    for _,i,j in sorted(pairs):
        if i not in matches and j not in used:
            matches[i]=j
            used.add(j)
    rows=[]
    for i,r in enumerate(ref.itertuples()):
        base=dict(set=r.set,rep=r.rep,ref_on_ms=r.start_ms,ref_off_ms=r.pause_start_ms,artifact=int(r.flag))
        if i in matches:
            a,b=pred[matches[i]]
            rows.append(dict(**base,status='TP',pred_on_ms=a,pred_off_ms=b,on_error_ms=a-r.start_ms,off_error_ms=b-r.pause_start_ms))
        else:
            rows.append(dict(**base,status='FN'))
    rows.extend(dict(status='FP',pred_on_ms=a,pred_off_ms=b) for j,(a,b) in enumerate(pred) if j not in used)
    return rows

def event_metrics(events,frames):
    counts=events.status.value_counts()
    tp,fp,fn=(int(counts.get(k,0)) for k in ('TP','FP','FN'))
    tn,bfp,bfn,btp=frames[['tn','fp','fn','tp']].sum()
    ae=events.loc[events.status=='TP',['on_error_ms','off_error_ms']]
    count_delta=frames.pred_count-frames.ref_count
    return dict(event_tp=tp,event_fp=fp,event_fn=fn,precision=tp/(tp+fp),recall=tp/(tp+fn),
                event_f1=2*tp/(2*tp+fp+fn),on_mae_ms=ae.on_error_ms.abs().mean(),off_mae_ms=ae.off_error_ms.abs().mean(),
                on_abs_p95_ms=ae.on_error_ms.abs().quantile(.95),off_abs_p95_ms=ae.off_error_ms.abs().quantile(.95),
                on_bias_ms=ae.on_error_ms.mean(),off_bias_ms=ae.off_error_ms.mean(),
                count_mae_per_session=count_delta.abs().mean(),frame_accuracy=(tn+btp)/(tn+bfp+bfn+btp),
                frame_recall=btp/(btp+bfn),frame_specificity=tn/(tn+bfp))

def run_models(sessions,reps,stage):
    ws,ys,rs,xs=[],[],[],[]
    for s in sessions.itertuples():
        r = reps[(reps.subject==s.subject)&(reps.exercise==s.exercise)].sort_values('start_ms').reset_index(drop=True)
        w,y,x = prepare(s,r)
        ws.append(w); ys.append(y); xs.append(x); rs.append(r)
    subjects=np.sort(sessions.subject.unique())
    rng=np.random.default_rng(SEED)
    sample=[np.sort(rng.choice(len(y),240,replace=False)) for y in ys]
    folds=[]
    for person in subjects:
        train=sessions[sessions.subject!=person]
        test=sessions[sessions.subject==person]
        assert len(train)==95 and len(test)==5
        folds.append(dict(held_out=person,train_subjects=' '.join(sorted(set(train.subject))),test_subjects=person,
                          train_sessions=len(train),test_sessions=len(test),train_reps=reps.subject.ne(person).sum(),test_reps=reps.subject.eq(person).sum()))
    save(folds,'LOSO划分.csv')
    grid=np.arange(50,360000,100)
    stage_grid=[]
    for s in sessions.itertuples():
        st=stage[(stage.subject==s.subject)&(stage.exercise==s.exercise)].sort_values('end_ms')
        stage_grid.append(st.stage.to_numpy()[np.searchsorted(st.end_ms,grid,side='right')])
    summary=[]; breakdown=[]; all_events=[]; all_frames=[]; all_preds=[]; all_cm=[]; all_neg=[]
    classes=sorted(sessions.exercise.unique())
    for mode in MODES:
        name='+'.join(mode)
        stream=[np.column_stack([w[k] for k in mode]) for w in ws]
        feat=[np.column_stack([x[k] for k in mode]) for x in xs]
        bank=np.concatenate([a[ix] for a,ix in zip(stream,sample)])
        target=np.concatenate([y[ix] for y,ix in zip(ys,sample)])
        people=np.repeat(sessions.subject.values,240)
        matrix=np.concatenate(feat)
        repdata=pd.concat(rs,ignore_index=True)
        erows=[]; frows=[]; predictions=[]
        for person in subjects:
            test=np.flatnonzero(sessions.subject.to_numpy()==person)
            # Uniformly sampled training bins only. Testing spans all 3,600 bins/session.
            detector=RandomForestClassifier(n_estimators=36,max_depth=11,min_samples_leaf=5,max_features='sqrt',random_state=SEED,n_jobs=4)
            detector.fit(bank[people!=person],target[people!=person])
            tr=repdata.subject!=person
            classifier=RandomForestClassifier(n_estimators=100,max_features='sqrt',min_samples_leaf=2,random_state=SEED,n_jobs=4,class_weight='balanced_subsample')
            classifier.fit(matrix[tr],repdata.exercise[tr])
            rp=repdata.loc[~tr,KEY+['set','rep','flag']].copy()
            rp['prediction']=classifier.predict(matrix[~tr])
            rp['mode']=name
            predictions.append(rp)
            for i in test:
                ex=sessions.iloc[i].exercise
                active=detect(detector.predict(stream[i]))
                predicted=segments(active)*100
                cmp=match_events(rs[i],predicted)
                erows.extend(dict(mode=name,subject=person,exercise=ex,**row) for row in cmp)
                tn,fp,fn,tp=confusion_matrix(ys[i],active,labels=[False,True]).ravel()
                frows.append(dict(mode=name,subject=person,exercise=ex,tn=tn,fp=fp,fn=fn,tp=tp,ref_count=len(rs[i]),pred_count=len(predicted)))
                for label in ('静息','组间休息','恢复','底部间歇'):
                    mask=(stage_grid[i]==label) if label!='底部间歇' else ((stage_grid[i]=='训练')&~ys[i])
                    all_neg.append(dict(mode=name,subject=person,exercise=ex,segment=label,bins=int(mask.sum()),false_active_bins=int((mask&active).sum())))
        ev=pd.DataFrame(erows); fr=pd.DataFrame(frows); rp=pd.concat(predictions,ignore_index=True)
        assert len(rp)==len(reps) and not rp.duplicated(KEY+['set','rep']).any()
        assert ev.status.isin(['TP','FN']).sum()==len(reps) and fr[['tp','tn','fp','fn']].to_numpy().sum()==360000
        def recognition(d):
            return dict(rf_accuracy=np.mean(d.exercise==d.prediction),rf_macro_f1=f1_score(d.exercise,d.prediction,average='macro',labels=classes))
        summary.append(dict(mode=name,**event_metrics(ev,fr),**recognition(rp)))
        for person in subjects:
            breakdown.append(dict(mode=name,test_subject=person,**event_metrics(ev[ev.subject==person],fr[fr.subject==person]),**recognition(rp[rp.subject==person])))
        cm=confusion_matrix(rp.exercise,rp.prediction,labels=classes)
        all_cm.extend(dict(mode=name,actual=a,predicted=b,count=cm[i,j]) for i,a in enumerate(classes) for j,b in enumerate(classes))
        all_preds.append(rp); all_events.append(ev); all_frames.append(fr)
        print(name,summary[-1]['event_f1'],summary[-1]['rf_accuracy'],flush=True)
    save(summary,'七组模态指标.csv'); save(breakdown,'逐折指标.csv'); save(pd.concat(all_events),'事件匹配明细.csv')
    save(pd.concat(all_frames),'逐场检测计数.csv'); save(pd.concat(all_preds),'随机森林逐次预测.csv'); save(all_cm,'五动作混淆矩阵.csv')
    neg=pd.DataFrame(all_neg).groupby(['mode','segment'],as_index=False)[['bins','false_active_bins']].sum()
    neg['false_positive_rate']=neg.false_active_bins/neg.bins
    save(neg,'非目标误检.csv')

def describe(sessions,reps,stage):
    art=pd.read_csv(RAW/'artifacts.csv'); phase=pd.read_csv(RAW/'phases.csv')
    groups=pd.read_csv(ANALYSIS/'逐组指标与前后变化.csv')
    rpe=pd.read_csv(RAW/'set_rpe.csv')
    assert len(groups)==300 and (groups.merge(rpe,on=KEY+['set'],validate='one_to_one').eval('rpe_borg_6_20_x==rpe_borg_6_20_y')).all()
    assert len(phase)==len(reps)*3 and len(art)==reps.flag.sum()
    refcheck=phase.pivot(index=KEY+['set','rep'],columns='phase',values='start_ms')
    check=reps.set_index(KEY+['set','rep']).loc[refcheck.index]
    assert np.array_equal(refcheck[['向心','离心','底部间歇']],check[['start_ms','ecc_start_ms','pause_start_ms']])
    total=sessions.duration_s.sum()
    durations=[]
    def row(group,label,d,n):
        durations.append(dict(scope=group,label=label,segments=n,duration_s=d,share_total_time=d/total))
    for label,g in stage.groupby('stage'):
        row('协议阶段',label,(g.end_ms-g.start_ms).sum()/1000,len(g))
    for label,g in phase.groupby('phase'):
        row('训练子阶段',label,(g.end_ms-g.start_ms).sum()/1000,len(g))
    inactive=stage[stage.stage!='训练']; pause=phase[phase.phase=='底部间歇']
    non_train=(inactive.end_ms-inactive.start_ms).sum()/1000
    pause_s=(pause.end_ms-pause.start_ms).sum()/1000
    row('非目标总计','整段非训练',non_train,len(inactive))
    row('非目标总计','检测负类含底部间歇',non_train+pause_s,len(inactive)+len(pause))
    row('重叠质量标签','肌电接触伪迹',(art.end_ms-art.start_ms).sum()/1000,len(art))
    save(durations,'非目标片段占比.csv')
    counts=[]
    for ex,g in reps.groupby('exercise'):
        c=g.groupby(['subject','set']).size()
        counts.append(dict(exercise=ex,exercise_zh=sessions.loc[sessions.exercise==ex,'exercise_zh'].iloc[0],subjects=g.subject.nunique(),sessions=len(c)//3,sets=len(c),reps=len(g),flagged=int(g.flag.sum()),min_reps_per_set=c.min(),max_reps_per_set=c.max()))
    save(counts,'协议动作与规模.csv')
    person=groups.groupby(KEY,as_index=False)[['delta_RMS','delta_MDF','delta_gyro','delta_period']].mean()
    rows=[]
    for ex,g in person.groupby('exercise'):
        scoped=groups[groups.exercise==ex]
        row=dict(exercise=ex,subjects=len(g),rms_up_people=(g.delta_RMS>0).sum(),mdf_down_people=(g.delta_MDF<0).sum())
        row.update({k:g[k].median() for k in ('delta_RMS','delta_MDF','delta_gyro','delta_period')})
        row.update({f'rpe_set{s}_median':scoped.loc[scoped.set==s,'rpe_borg_6_20'].median() for s in (1,2,3)})
        rows.append(row)
    save(rows,'疲劳趋势.csv')
    # Rank the three sets separately within each subject × exercise; ties get averaged.
    y='rpe_borg_6_20'
    features=['RMS','MDF','gyro','flex','period','delta_RMS','delta_MDF','delta_gyro','delta_period']
    rng=np.random.default_rng(SEED)
    ids=sorted(groups.subject.unique())
    draws=rng.integers(0,len(ids),size=(4000,len(ids)))
    corr=[]
    for key in features:
        ranked=groups.groupby(KEY)[[key,y]].rank()
        centered=ranked-ranked.groupby([groups[k] for k in KEY]).transform('mean')
        a,b=centered[key],centered[y]
        parts=pd.DataFrame(dict(xy=a*b,xx=a*a,yy=b*b)).groupby(groups.subject).sum().loc[ids].to_numpy()
        def rho(s): return s[...,0]/np.sqrt(s[...,1]*s[...,2])
        ci=np.quantile(rho(parts[draws].sum(axis=1)),[.025,.975])
        corr.append(dict(feature=key,sets=len(groups),subjects=len(ids),sessions=len(sessions),
                         pooled_spearman=spearmanr(groups[key],groups[y]).statistic,
                         within_session_rank_r=rho(parts.sum(axis=0)),cluster_ci_low=ci[0],cluster_ci_high=ci[1]))
    save(corr,'RPE与特征相关.csv')

def audit_boundaries():
    events=pd.read_csv(OUT/'事件匹配明细.csv')
    frames=pd.read_csv(OUT/'逐场检测计数.csv')
    predictions=pd.read_csv(OUT/'随机森林逐次预测.csv')
    rows=[]
    for mode,ev in events.groupby('mode',sort=False):
        for scope in ['全部']+sorted(ev.exercise.unique()):
            sub=ev if scope=='全部' else ev[ev.exercise==scope]
            fr=frames[frames['mode']==mode]
            pred=predictions[predictions['mode']==mode]
            if scope!='全部':
                fr=fr[fr.exercise==scope]
                pred=pred[pred.exercise==scope]
            m=event_metrics(sub,fr)
            tp=sub[sub.status=='TP']
            stable=(tp.off_error_ms.abs()<=500).sum()
            long=(tp.off_error_ms.abs()>1000)
            denominator=2*m['event_tp']+m['event_fp']+m['event_fn']
            rows.append(dict(mode=mode,exercise=scope,**m,strict_tp=stable,strict_f1=2*stable/denominator,
                             off_error_gt1s=int(long.sum()),off_max_abs_ms=tp.off_error_ms.abs().max(),
                             rf_correct=int((pred.exercise==pred.prediction).sum()),rf_total=len(pred)))
    save(rows,'按动作及双边界评估.csv')

if __name__=='__main__':
    sessions=pd.read_csv(RAW/'sessions.csv')
    reps=pd.read_csv(ANALYSIS/'逐次动作指标.csv')
    stage=pd.read_csv(RAW/'stages.csv')
    assert len(sessions)==100 and sessions.subject.nunique()==20 and len(reps)==3173
    describe(sessions,reps,stage)
    with threadpool_limits(limits=1):
        run_models(sessions,reps,stage)
    audit_boundaries()
