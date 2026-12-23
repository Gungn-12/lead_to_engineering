'use strict';
(function(root){
const extrema=a=>{let lo=Infinity,hi=-Infinity;for(const x of a){lo=Math.min(lo,x);hi=Math.max(hi,x);}return {lo,hi};};
const mean=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null,valid=a=>a.filter(Number.isFinite),median=a=>{const v=valid(a).sort((a,b)=>a-b);return v.length?(v[Math.floor((v.length-1)/2)]+v[Math.ceil((v.length-1)/2)])/2:null;};
function mode(s){const m=s.protocol?.monitorMode;if(['dynamic','isometric','grip','observation'].includes(m))return m;const e=s.protocol?.exercise||'';return /等长|保持/.test(e)?'isometric':/握力/.test(e)?'grip':'dynamic';}
function range(s,k,a,b){const x=s.raw?.[k]||[];let lo=0,hi=x.length;while(lo<hi){const m=(lo+hi)>>1;if(x[m].t_ms<a)lo=m+1;else hi=m;}let end=lo;while(end<x.length&&x[end].t_ms<=b)end++;return x.slice(lo,end);}
function clean(a,fs,start,end){const dt=1000/fs;return a.length>1&&a[0].t_ms-start<=dt*1.5&&end-a.at(-1).t_ms<=dt*1.5&&a[0].segment===a.at(-1).segment;}
function calibratedFlex(c={}) {
 if(c.mechanicalKind==='fmg')return false;
 if(c.flexSlope==null)return c.flexUnit==='mm';
 return Number.isFinite(c.flexSlope) && c.flexSlope!==0 && Number.isFinite(c.flexIntercept??0);
}
function segmentFeatures(s,start,end){
 const c=s.config||{},im=range(s,'imu',start,end),fl=range(s,'flex',start,end),imu=clean(im,c.imuFs,start,end)?{rate_abs:mean(im.map(r=>Math.abs(r.rate))),acc_mean:mean(im.map(r=>Math.hypot(r.ax,r.ay,r.az))),rom:extrema(im.map(r=>r.angle)).hi-extrema(im.map(r=>r.angle)).lo}:null;
 let flex=null;if(c.mechanicalKind!=='fmg'&&clean(fl,c.flexFs,start,end)&&fl.every(r=>Number.isFinite(r.mm))){const {lo:min,hi:max}=extrema(fl.map(r=>r.mm));flex={amplitude_mm:max-min,mean_mm:mean(fl.map(r=>r.mm))};}
 return {imu,flex};
}
function phases(s){const e=(s.events||[]).filter(e=>e.kind==='protocol_phase').sort((a,b)=>a.t0-b.t0),end=Math.max(0,...['emg','imu','flex'].map(k=>s.raw?.[k]?.at(-1)?.t_ms||0));return e.map((x,i)=>({...x,t1:Math.max(x.t1||x.t0,e[i+1]?.t0??end)}));}
// Only windows fully inside a marked phase contribute to phase-level statistics.
function phaseMeasurements(s) {
 const ranges=phases(s),windows=s.windows||[];
 let i=0;
 return ranges.map(phase=>{
  while(i<windows.length&&windows[i].t0<phase.t0)i++;
  const first=i;
  while(i<windows.length&&windows[i].t1<=phase.t1)i++;
  const contained=windows.slice(first,i);
  return {...phase,count:contained.length,rms:median(contained.map(w=>w.rms)),mdf:median(contained.map(w=>w.mdf))};
 });
}
function recovery(s){
 const c=s.config||{};if(c.mechanicalKind==='fmg')return {rows:[],reason:'机械通道为FMG压力，不输出形变恢复。'};
 const ph=phases(s),rest=ph.find(e=>/静息准备/.test(e.phase||e.detail)),recover=ph.filter(e=>/恢复观察/.test(e.phase||e.detail));
 if(!rest||!recover.length)return {rows:[],reason:'需先标记静息准备与恢复观察阶段，才计算返回基线带时间。'};
 const base=range(s,'flex',rest.t0,rest.t1-1e-6);if(!clean(base,c.flexFs,rest.t0,rest.t1)||base.some(r=>!Number.isFinite(r.mm)))return {rows:[],reason:'静息阶段缺少连续、已标定的局部形变数据。'};
 const baseline=median(base.map(r=>r.mm)),rows=[];
 for(const p of recover){const a=range(s,'flex',p.t0,p.t1),before=range(s,'flex',Math.max(rest.t1,p.t0-5000),p.t0);if(!clean(a,c.flexFs,p.t0,p.t1)||a.some(r=>!Number.isFinite(r.mm))||before.length<2||before.some(r=>!Number.isFinite(r.mm))||before[0].segment!==a.at(-1).segment){rows.push({start:p.t0,end:p.t1,return_s:null,reason:'该恢复段或其前段存在缺失、未标定或采样中断'});continue;}
 const excursion=extrema(before.map(r=>Math.abs(r.mm-baseline))).hi,noise=Math.sqrt(mean(base.map(r=>(r.mm-baseline)**2))),band=Math.max(.1*excursion,3*noise);if(!(excursion>3*noise&&band>0)){rows.push({start:p.t0,end:p.t1,return_s:null,reason:'前段形变不足以区别于静息波动'});continue;}
 let since=null,returned=null;for(const r of a){if(Math.abs(r.mm-baseline)<=band){since??=r.t_ms;if(r.t_ms-since>=1000){returned=(since-p.t0)/1000;break;}}else since=null;}
 rows.push({start:p.t0,end:p.t1,baseline_mm:baseline,band_mm:band,return_s:returned,decision_hold_s:1,reason:returned===null?'观察期内未持续1秒返回基线带':'已持续1秒处于基线带'});
 }
 return {rows,reason:'以静息中位数为基线；带宽=max(前5秒形变幅度10%,静息波动3倍)，持续1秒。该指标描述传感器读数，不能单独解释为生理恢复。'};
}
function summary(s){
 const raw=s.raw||{},streams=['emg','imu','flex'].filter(k=>raw[k]?.length),starts=streams.map(k=>raw[k][0].t_ms),ends=streams.map(k=>raw[k].at(-1).t_ms),start=starts.length?Math.min(...starts):0,end=ends.length?Math.max(...ends):0,overlap=starts.length?Math.max(0,Math.min(...ends)-Math.max(...starts))/1000:0;
 const windows=s.windows||[],events=s.events||[],ph=phases(s),active=events.filter(e=>e.kind==='activation');
 return {mode:mode(s),streams,start,end,duration_s:(end-start)/1000,overlap_s:overlap,phases:ph,activity_intervals:active,activity_s:root.SmartInsights?root.SmartInsights.union(active.map(e=>[e.t0,e.t1]))/1000:null,fatigue_intervals:events.filter(e=>e.kind==='fatigue_trend'),last_rpe:events.filter(e=>e.kind==='rpe').at(-1)?.rpe??null,recovery:recovery(s),features:segmentFeatures(s,start,end),windows:windows.length};
}
root.SmartMonitor={calibratedFlex,mode,range,clean,segmentFeatures,phases,phaseMeasurements,recovery,summary};if(typeof module!=='undefined')module.exports=root.SmartMonitor;
})(typeof globalThis!=='undefined'?globalThis:window);
