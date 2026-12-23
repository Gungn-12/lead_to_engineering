'use strict';
(function(root){
const mean=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null;
const finite=a=>a.filter(Number.isFinite);
const pct=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a)>1e-9?(b-a)/Math.abs(a)*100:null;
function union(intervals){const a=intervals.filter(x=>x[1]>x[0]).sort((a,b)=>a[0]-b[0]);let sum=0,end=-Infinity;for(const [l,r] of a){sum+=Math.max(0,r-Math.max(l,end));end=Math.max(end,r);}return sum;}
function quality(s){
 const streams=[];for(const k of ['emg','imu','flex']){const a=s.raw?.[k]||[],st=s.stats?.[k]||{},fs=s.config?.[k+'Fs'];let clipped=0,warm=0,same=0,run=0,longest=0;for(let i=0;i<a.length;i++){clipped+=!!a[i].clipped;warm+=!!a[i].warm;if(i&&a[i].value===a[i-1].value&&a[i].segment===a[i-1].segment)run++;else run=0;longest=Math.max(run,longest);same+=run>0;}
 const span=a.length>1?(a.at(-1).t_ms-a[0].t_ms)/1000:0;streams.push({stream:k,n:a.length,span_s:span,configured_hz:fs,observed_hz:span>0?(a.length-1)/span:null,missing:st.missing||0,gaps:st.gaps||0,invalid:st.invalid||0,out_of_order:st.outOfOrder||0,duplicates:st.duplicates||0,clipped,warm,flat_s:fs?longest/fs:0,loss_pct:(st.missing||0)+a.length?100*(st.missing||0)/((st.missing||0)+a.length):null});}
 const e=s.raw?.emg||[],win=s.windows||[],span=e.length?(e.at(-1).t_ms-e[0].t_ms):0,covered=union(win.map(w=>[w.t0,w.t1]));
 return {streams,valid_windows:win.length,covered_s:covered/1000,covered_pct:span>0?Math.min(100,covered/span*100):null};
}
const pairFeatures=[
  ['dur','单次周期','秒',r=>r.duration_s],
  ['concentric','向心用时','秒',r=>r.concentric_s],
  ['eccentric','离心用时','秒',r=>r.eccentric_s],
  ['rom','相对角度行程','°',r=>r.rom_deg],
  ['rms','肌电 RMS','μV',r=>r.emg?.rms],
  ['mdf','中值频率 MDF','Hz',r=>r.emg?.mdf]
];
function repetitionFeatures(reps){
  return Object.fromEntries(pairFeatures.map(([key,,,read])=>{
    const values=reps.map(read).filter(v=>Number.isFinite(v) && (key==='rms'?v>=0:v>0));
    return [key,{mean:mean(values),n:values.length}];
  }));
}
function snapshot(s){
 const p=s.protocol||{},c=s.config||{},r=s.reps||[],w=s.windows||[],events=s.events||[],rpe=events.filter(e=>e.kind==='rpe'&&Number.isFinite(e.rpe)),em=r.filter(r=>r.emg).map(r=>r.emg);const q=quality(s);
 return {schema:'smartmuscle.history.v1',id:s.id,created:s.created,saved_wall:Date.now(),source:s.source,device_profile:s.device_profile||{},analysis_version:s.analysis_version||'legacy',protocol:{...p},config:{...c},baseline:s.baseline,restBaseline:s.restBaseline,counts:Object.fromEntries(q.streams.map(x=>[x.stream,x.n])),quality:q,rep_features:repetitionFeatures(r),metrics:{emg_basis:em.length?'repetition':'window',reps:r.length,mean_duration_s:mean(finite(r.map(x=>x.duration_s))),rom_deg:mean(finite(r.map(x=>x.rom_deg))),rms:mean(finite((em.length?em:w).map(x=>x.rms))),mdf:mean(finite((em.length?em:w).map(x=>x.mdf))),flex_mm:mean(finite(r.map(x=>x.flex?.amplitude_mm))),rpe:rpe.at(-1)?.rpe??null,fatigue_intervals:events.filter(e=>e.kind==='fatigue_trend').length,activation_s:union(events.filter(e=>e.kind==='activation').map(e=>[e.t0,e.t1]))/1000}};
}
function comparable(a,b){
 const why=[],pa=a.protocol||{},pb=b.protocol||{},ca=a.config||{},cb=b.config||{};
 if(a.id===b.id)why.push('同一场记录');if(!pa.subject||pa.subject!==pb.subject)why.push('受试者不同或缺失');
 if(a.source!==b.source)why.push('数据来源类型不同');if((pa.dataset||'')!==(pb.dataset||''))why.push('数据集来源不同');
 if(!sideOf(a) || sideOf(a)!==sideOf(b))why.push('佩戴侧不同或未明确');
 for(const [key,name] of [['exercise','任务'],['targetMuscle','目标肌肉'],['setupId','佩戴/电极配置编号']])if(!pa[key]||pa[key]!==pb[key])why.push(name+'不同或未填写');
 if(!Number.isFinite(pa.load_kg)||!Number.isFinite(pb.load_kg)||pa.load_kg!==pb.load_kg)why.push('实际负荷不同或未填写');
 for(const k of ['emgFs','imuFs','flexFs','emgUnit','notch','emgAdcBits','emgAdcRef','emgAdcGain','emgAdcZero','accUnit','gyroUnit','axis','direction','flexUnit','flexSlope','flexIntercept','mechanicalKind','enterDps','exitDps','minRom','emgLimit','motionEnabled','fatigueEnabled'])if(ca[k]!==cb[k]){why.push('采样/单位/标定或算法配置不同');break;}
 if(a.analysis_version!==b.analysis_version)why.push('分析版本不同');
 const da=a.device_profile||{},db=b.device_profile||{};if(!da.deviceId||da.deviceId!==db.deviceId)why.push('设备编号不同或未绑定');for(const k of ['firmwareVersion','calibrationId','devicePlacement'])if((da[k]||db[k])&&da[k]!==db[k]){why.push('固件、标定编号或佩戴位置不同');break;}for(const k of ['monitorMode','scenario'])if((pa[k]||pb[k])&&pa[k]!==pb[k]){why.push('监测模式或场景不同');break;}
 for(const k of ['emg','imu','flex'])if(Boolean(a.counts?.[k])!==Boolean(b.counts?.[k])){why.push('可用通道不同');break;}
 if(a.quality?.streams?.some(x=>x.gaps||x.clipped||x.invalid)||b.quality?.streams?.some(x=>x.gaps||x.clipped||x.invalid))why.push('存在中断、削顶或无效采样');
 return {ok:!why.length,reasons:why};
}
function compare(a,b){
 const gate=comparable(a,b);
 if(!gate.ok)return {...gate,rows:[]};
 // Older indices stored the fallback window mean in the same field as a per-repetition mean.
 const basis=r=>r.metrics?.emg_basis || (r.metrics?.reps===0?'window':null);
 const sameEmg=basis(a) && basis(a)===basis(b);
 const rows=['reps','mean_duration_s','rom_deg','rms','mdf','flex_mm','rpe'].map(key=>{
   const available=(key!=='rms' && key!=='mdf') || sameEmg;
   const before=available?a.metrics?.[key]:null,after=available?b.metrics?.[key]:null;
   return {key,before,after,change_pct:key==='rpe'?null:pct(before,after)};
 });
 return {...gate,rows};
}
function rpeAssociation(s){
 // One point per reported rating, with disjoint preceding windows. No overlapping-window sample inflation.
 const rows=[],events=(s.events||[]).filter(e=>e.kind==='rpe'&&Number.isFinite(e.rpe)).sort((a,b)=>a.t0-b.t0);let previous=-Infinity;
 for(const e of events){const start=Math.max(e.t0-5000,previous);const w=(s.windows||[]).filter(w=>w.t0>=start&&w.t1<=e.t0);if(w.length)rows.push({t_ms:e.t0,rpe:e.rpe,rms:mean(finite(w.map(x=>x.rms))),mdf:mean(finite(w.map(x=>x.mdf)))});previous=e.t0;}
 const corr=key=>{const a=rows.filter(x=>Number.isFinite(x[key]));if(a.length<3)return null;const mx=mean(a.map(x=>x[key])),my=mean(a.map(x=>x.rpe));let xx=0,yy=0,xy=0;for(const r of a){xx+=(r[key]-mx)**2;yy+=(r.rpe-my)**2;xy+=(r[key]-mx)*(r.rpe-my);}return xx>0&&yy>0?xy/Math.sqrt(xx*yy):null;};
 return {n:rows.length,rows,rms_r:corr('rms'),mdf_r:corr('mdf')};
}
const sideOf=s=>({left:'左',right:'右','左':'左','右':'右'})[s.protocol?.side];
function storedRepFeatures(s){
 if(Array.isArray(s.reps))return repetitionFeatures(s.reps);
 if(s.rep_features)return s.rep_features;
 // These two legacy means always came from repetitions. Older RMS/MDF means could come from windows.
 return {dur:{mean:s.metrics?.mean_duration_s,n:null},rom:{mean:s.metrics?.rom_deg,n:null}};
}
function bilateral(a,b){
 if(!a||!b)return {ok:false,reasons:['需要两场记录']};
 const why=[],pa=a.protocol||{},pb=b.protocol||{},sa=sideOf(a),sb=sideOf(b);
 if(!pa.subject||pa.subject!==pb.subject)why.push('需要同一名受试者的记录');
 if(!sa || !sb || sa===sb)why.push('需要分别明确标记左侧和右侧');
 if(!pa.visit || pa.visit!==pb.visit)why.push('需要相同的场次代号');
 if(!pa.exercise || pa.exercise!==pb.exercise)why.push('任务不同或未填写');
 if(!Number.isFinite(pa.load_kg) || pa.load_kg!==pb.load_kg)why.push('实际负荷不同或未填写');
 if((pa.targetMuscle||'')!==(pb.targetMuscle||''))why.push('目标肌肉不同');
 if((pa.monitorMode||'')!==(pb.monitorMode||''))why.push('监测模式不同');
 if(!a.source || a.source!==b.source || (pa.dataset||'')!==(pb.dataset||'') || a.benchEvidence || b.benchEvidence || a.source==='bench')why.push('需要同一数据来源的人体记录');
 if(a.id && a.id===b.id)why.push('需要两条独立记录');
 const count=s=>Array.isArray(s.reps)?s.reps.length:s.metrics?.reps||0;
 if(Math.min(count(a),count(b))<3)why.push('每侧至少需要 3 次完整重复');
 if(why.length)return {ok:false,reasons:why};
 const [left,right]=sa==='左'?[a,b]:[b,a];
 const leftFeatures=storedRepFeatures(left),rightFeatures=storedRepFeatures(right);
 const rows=pairFeatures.map(([key,name,unit])=>{
   const l=leftFeatures[key],r=rightFeatures[key],x=l?.mean,y=r?.mean;
   const supported=Number.isFinite(x) && Number.isFinite(y) && x>=0 && y>=0 && (x+y)>0 &&
     (l.n===null || l.n>=3) && (r.n===null || r.n>=3);
   return {key,name,unit,left_value:x??null,right_value:y??null,left_n:l?.n??null,right_n:r?.n??null,index:supported?200*Math.min(x,y)/(x+y):null};
 });
 const period=rows[0],ok=rows.some(row=>row.index!==null);
 return {ok,reasons:ok?[]:['缺少两侧均可比较的逐次测量'],left:'左',right:'右',left_reps:count(left),right_reps:count(right),rows,
   verdict:period.index===null?'本场缺少可比的单次周期': '两侧平均单次周期的对称指数为 '+period.index.toFixed(1)+'%。',
   note:'对称指数为两侧较小均值的两倍除以两侧均值之和，100% 表示均值相等。左右侧为独立记录；判断同步相位差还需要双侧共同时钟。'};
}
root.SmartInsights={quality,snapshot,compare,comparable,rpeAssociation,union,bilateral};if(typeof module!=='undefined')module.exports=root.SmartInsights;
})(typeof globalThis!=='undefined'?globalThis:window);
