'use strict';
(function(root){
const DEFAULT={emgFs:500,imuFs:100,flexFs:50,emgUnit:'uV',mechanicalKind:'strain',motionEnabled:true,fatigueEnabled:true,emgAdcBits:24,emgAdcRef:2.4,emgAdcGain:6,emgAdcZero:0,accUnit:'m/s2',gyroUnit:'rad/s',flexUnit:'adc',notch:'50',flexSlope:null,flexIntercept:0,axis:'gy',direction:1,enterDps:10,exitDps:5,minRom:20,emgLimit:400000};
const average=a=>a.length?a.reduce((s,v)=>s+v,0)/a.length:null;
const sd=a=>a.length?Math.sqrt(average(a.map(v=>(v-average(a))**2))):null;
const median=a=>{if(!a.length)return null;let x=a.slice().sort((a,b)=>a-b),i=Math.floor(x.length/2);return x.length%2?x[i]:(x[i-1]+x[i])/2};
function powerSpectrum(samples,fs){
 const n=Math.min(512,2**Math.floor(Math.log2(samples.length)));if(n<64)return null;
 const p=new Float64Array(n/2+1),hann=Array.from({length:n},(_,i)=>(1-Math.cos(2*Math.PI*i/n))/2),energy=hann.reduce((s,h)=>s+h*h,0);let count=0;
 for(let off=0;off+n<=samples.length;off+=n/2){const a=new Float64Array(n),b=new Float64Array(n);let mean=0;for(let i=0;i<n;i++)mean+=samples[off+i]/n;
  for(let i=0,j=0;i<n;i++){a[j]=(samples[off+i]-mean)*hann[i];let bit=n>>1;while(bit&&(j&bit)){j^=bit;bit>>=1}j^=bit}
  for(let len=2;len<=n;len*=2)for(let j=0;j<len/2;j++){let theta=-2*Math.PI*j/len,c=Math.cos(theta),s=Math.sin(theta);for(let i=j;i<n;i+=len){let k=i+len/2,re=c*a[k]-s*b[k],im=c*b[k]+s*a[k];a[k]=a[i]-re;b[k]=b[i]-im;a[i]+=re;b[i]+=im}}
  for(let k=1;k<n/2;k++)p[k]+=2*(a[k]**2+b[k]**2)/(fs*energy);count++;
 }
 const lo=Math.ceil(20*n/fs),hi=Math.floor(Math.min(450,.45*fs)*n/fs);let total=0,weighted=0;for(let k=lo;k<=hi;k++){total+=p[k];weighted+=p[k]*k*fs/n}if(!(total>0))return null;
 let mdf=null,cum=0;for(let k=lo;k<=hi;k++){cum+=p[k];if(cum>=total/2){mdf=k*fs/n;break}}
 return {mdf,mnf:weighted/total,df:fs/n,power:Array.from(p.slice(lo,hi+1),v=>v/count),freq:Array.from({length:hi-lo+1},(_,j)=>(j+lo)*fs/n)};
}
class Filter{
 constructor(sos){this.sos=sos;this.z=sos.map(()=>[0,0])}
 next(x){for(let i=0;i<this.sos.length;i++){const [b0,b1,b2,a0,a1,a2]=this.sos[i],z=this.z[i],y=b0/a0*x+z[0];z[0]=b1/a0*x-a1/a0*y+z[1];z[1]=b2/a0*x-a2/a0*y;x=y}return x}
}
function features(records,fs){
 if(records.length<.25*fs)return null;
 const x=records.map(r=>r.filtered),rms=Math.sqrt(average(x.map(v=>v*v))),mav=average(x.map(Math.abs)),threshold=1;
 let zc=0,ssc=0;for(let i=1;i<x.length;i++){if(x[i]*x[i-1]<0&&Math.abs(x[i]-x[i-1])>threshold)zc++;if(i<x.length-1&&(x[i]-x[i-1])*(x[i]-x[i+1])>0&&Math.abs(x[i]-x[i-1])>threshold&&Math.abs(x[i]-x[i+1])>threshold)ssc++}
 const spectrum=powerSpectrum(x,fs);return {rms,mav,zc,ssc,mdf:spectrum?.mdf??null,mnf:spectrum?.mnf??null,spectrum};
}
class Session{
 constructor(config={},source='device',filters=root.SignalFilters){this.config={...DEFAULT,...config};this.source=source;this.deviceProfile={};this.analysisVersion='0.12';this.id=Date.now()+'-'+Math.random().toString(16).slice(2);this.created=new Date().toISOString();this.raw={emg:[],imu:[],flex:[]};this.events=[];this.reps=[];this.windows=[];this.stats={};this.last={};this.cursor=null;this.segmentId={emg:0,imu:0,flex:0};this.lastWindow=null;this.baseline=null;this.restBaseline=null;this.restPending=false;this.envelope=[];this.activation={};this.fatigueCandidates=[];this.fatigueClear=0;this.fatigueEvent=null;this.reference=[];this.recordReference=false;this.state='REST';this.pending=null;this.lastRepEnd=null;this.protocol={subject:'',visit:'A',exercise:'坐姿肘屈伸',rpeScale:'Borg 6–20'};this.filters=filters;this.restartFilter();for(let k of ['emg','imu','flex'])this.stats[k]={accepted:0,missing:0,duplicates:0,outOfOrder:0,invalid:0,gaps:0};}
 restartFilter(){const f=this.filters?.[this.config.emgFs];this.band=f?new Filter(f.band):null;const n=this.config.notch;this.notch=f&&n!=='off'?new Filter(n==='60'?f.notch60:f.notch50):null;this.warmup=0;this.cleanEmgSamples=0}
 event(kind,t0,t1,detail,extra={}){const e={kind,t0,t1,detail,...extra};this.events.push(e);return e}
 startRestReference(){this.restRequestedAt=this.cursor??0;this.resetActivation(this.cursor??0,'new_reference');this.restBaseline=null;this.restPending=true;this.restWindows=[]}
 startReference(){this.referenceRequestedAt=this.cursor??0;this.fatigueCandidates=[];this.fatigueEvent=null;this.fatigueClear=0;this.reference=[];this.baseline=null;this.recordReference=true}
 add(kind,s){
  const stat=this.stats[kind];if(!stat)return false;
  const expected=1000/this.config[kind+'Fs'];
  if(!Number.isFinite(s.t_ms)||s.t_ms<0||!Number.isSafeInteger(s.seq)||s.seq<0){stat.invalid++;return false}
  let value;
  if(kind==='emg'){if(!Number.isFinite(s.value)){stat.invalid++;return false}value=this.config.emgUnit==='V'?s.value*1e6:this.config.emgUnit==='mV'?s.value*1000:this.config.emgUnit==='adc'?(s.value-this.config.emgAdcZero)*this.config.emgAdcRef/(2**this.config.emgAdcBits-1)/this.config.emgAdcGain*1e6:s.value}
  if(kind==='imu'){
   if(!['ax','ay','az','gx','gy','gz'].every(k=>Number.isFinite(s[k]))){stat.invalid++;return false}
   value={};for(let k of ['ax','ay','az'])value[k]=s[k]*(this.config.accUnit==='g'?9.80665:1);for(let k of ['gx','gy','gz'])value[k]=s[k]*(this.config.gyroUnit==='deg/s'?Math.PI/180:1);if(['mx','my','mz'].every(k=>Number.isFinite(s[k])))for(let k of ['mx','my','mz'])value[k]=s[k];
  }
  if(kind==='flex'){if(!Number.isFinite(s.value)){stat.invalid++;return false}value=s.value}
  const prev=this.last[kind];if(prev){if(s.seq===prev.seq){stat.duplicates++;return false}if(s.seq<prev.seq||s.t_ms<=prev.t_ms){stat.outOfOrder++;return false}}
  const gap=prev&&(s.seq!==prev.seq+1||Math.abs((s.t_ms-prev.t_ms)-expected)>expected*.3);
  if(gap){stat.missing+=Math.max(0,s.seq-prev.seq-1);stat.gaps++;this.segmentId[kind]++;this.event('gap',prev.t_ms,s.t_ms,kind+' 采样中断');if(kind==='emg'){this.restartFilter();this.resetActivation(prev.t_ms,'gap');this.fatigueCandidates=[];this.fatigueClear=0;this.fatigueEvent=null;}if(kind==='imu'){this.state='REST';this.pending=null;this.cycle=null;this.angle=null}}
  this.last[kind]={seq:s.seq,t_ms:s.t_ms,arrival_wall:Date.now()};let r={seq:s.seq,t_ms:s.t_ms,segment:this.segmentId[kind]};
  if(kind==='emg'){
   r.value=value;r.clipped=Math.abs(value)>=this.config.emgLimit;r.filtered=this.band?this.band.next(this.notch?this.notch.next(value):value):value;this.warmup++;r.warm=this.warmup<this.config.emgFs*.25;
   this.cleanEmgSamples=this.band&&!r.warm&&!r.clipped?this.cleanEmgSamples+1:0;
   stat.clipped=(stat.clipped||0)+Number(r.clipped);
  }
  if(kind==='imu'){
   Object.assign(r,value);const dt=prev&&!gap?(s.t_ms-prev.t_ms)/1000:0,rate=value[this.config.axis]*180/Math.PI*this.config.direction;
   stat.magMissing=(stat.magMissing||0)+(['mx','my','mz'].every(k=>Number.isFinite(value[k]))?0:1);
   // Relative angular excursion of one segment, not an absolute joint angle.
   this.angle=(this.angle??0)+rate*dt;r.rate=rate;r.angle=Number.isFinite(s.angle_deg)?s.angle_deg:this.angle;r.angleMeasured=Number.isFinite(s.angle_deg);
  }
  if(kind==='flex'){r.value=value;r.mm=Number.isFinite(this.config.flexSlope)&&this.config.mechanicalKind!=='fmg'?value*this.config.flexSlope+this.config.flexIntercept:(this.config.flexUnit==='mm'&&this.config.mechanicalKind!=='fmg'?value:null)}
  this.raw[kind].push(r);stat.accepted++;this.cursor=Math.max(this.cursor??0,s.t_ms);
  if(kind==='emg'){this.updateActivation(r);this.maybeWindow(r.t_ms);}if(kind==='imu'&&this.config.motionEnabled!==false&&!['isometric','grip','observation'].includes(this.protocol.monitorMode)&&!this.protocol.exercise.includes('等长'))this.updateMotion(r);return true;
 }
 currentWindow(recording=false,now=Date.now()){
  const w=this.windows.at(-1);
  if(!w||this.cleanEmgSamples<2*this.config.emgFs||this.cursor-w.t1>=3000)return null;
  if(recording&&now-this.last.emg.arrival_wall>=2500)return null;
  return w;
 }
 maybeWindow(t){
  const fs=this.config.emgFs,n=fs*2;
  if(this.cleanEmgSamples<n){
   this.fatigueCandidates=[];this.fatigueEvent=null;this.fatigueClear=0;
   if(this.cleanEmgSamples===0){
    if(this.restPending)this.restWindows=[];
    if(this.recordReference)this.reference=[];
   }
   return;
  }
  if(this.lastWindow!==null&&t-this.lastWindow<500)return;
  const r=this.raw.emg.slice(-n);
  this.lastWindow=t;const f=features(r,fs);if(!f)return;const w={t0:r[0].t_ms,t1:t,...f};delete w.spectrum;this.latestSpectrum=f.spectrum;this.windows.push(w);
  if(this.restPending&&w.rms>0&&w.t0>=(this.restRequestedAt??0)){if(!this.restWindows.length||t-this.restWindows.at(-1).t1>=2000)this.restWindows.push(w);if(this.restWindows.length>=2){this.restBaseline={rms:average(this.restWindows.map(x=>x.rms)),sd:sd(this.restWindows.map(x=>x.rms))};this.restPending=false;this.event('rest_reference',this.restWindows[0].t0,t,'静息肌电参考已建立')}}
  if(this.recordReference&&w.mdf>0&&w.rms>0&&w.t0>=(this.referenceRequestedAt??0)){if(!this.reference.length||t-this.reference.at(-1).t1>=2000)this.reference.push(w);if(this.reference.length>=2){this.baseline={rms:average(this.reference.map(x=>x.rms)),mdf:average(this.reference.map(x=>x.mdf))};this.recordReference=false;this.event('reference',this.reference[0].t0,t,'肌电参考已建立')}}
  const candidate=this.config.fatigueEnabled!==false&&this.baseline&&w.mdf&&w.rms>1.1*this.baseline.rms&&w.mdf<.9*this.baseline.mdf;
  if(candidate){this.fatigueClear=0;this.fatigueCandidates.push(w);if(this.fatigueCandidates.length>3)this.fatigueCandidates.shift();if(this.fatigueCandidates.length===3){if(this.fatigueEvent&&t-this.fatigueEvent.t1<=1500)this.fatigueEvent.t1=t;else this.fatigueEvent=this.event('fatigue_trend',this.fatigueCandidates[0].t0,t,'连续3个有效窗 RMS 升高且 MDF 下降，需结合动作阶段与本人RPE复核',{decision_ms:t,method:'rms_mdf_persistence_v2'});}}
  else{this.fatigueCandidates=[];this.fatigueClear++;if(this.fatigueClear>=2)this.fatigueEvent=null;}
 }
 resetActivation(t,reason){const a=this.activation;if(a.event){a.event.t1=t;a.event.end_reason=reason;}this.activation={};}
 updateActivation(r){
  // Causal 100 ms RMS. Thresholds depend only on an explicitly recorded resting baseline.
  let a=this.activation;if(r.warm||r.clipped||!Number.isFinite(r.filtered)){this.resetActivation(r.t_ms,'invalid');return;}
  const n=Math.max(1,Math.round(this.config.emgFs*.1));if(!a.buf)a.buf=new Float64Array(n);
  a.index??=0;a.count??=0;a.sum??=0;const q=r.filtered*r.filtered;
  a.sum+=q-a.buf[a.index];a.buf[a.index]=q;a.index=(a.index+1)%n;a.count=Math.min(n,a.count+1);
  if(a.count<n||a.lastTick!=null&&r.t_ms-a.lastTick<50)return;a.lastTick=r.t_ms;
  const rms=Math.sqrt(Math.max(0,a.sum/n)),ref=this.restBaseline?.rms;
  if(Number.isFinite(ref)&&ref>0){const on=Math.max(ref*3,ref+2),off=Math.max(ref*2,ref+1);a.on=on;a.off=off;
   if(!a.event){if(rms>=on){a.since??=r.t_ms;if(r.t_ms-a.since>=200){a.event=this.event('activation',a.since,r.t_ms,'相对静息肌电活动区间',{decision_ms:r.t_ms,method:'causal_rms100_hysteresis_v1',on_uv:on,off_uv:off});a.since=null;}}else a.since=null;}
   else{a.event.t1=r.t_ms;if(rms<off){a.below??=r.t_ms;if(r.t_ms-a.below>=200){a.event.t1=a.below;a.event.end_reason='below_threshold';a.event=null;a.below=null;}}else a.below=null;}
  }else{a.since=null;}
  this.envelope.push({t_ms:r.t_ms,rms,active:!!a.event,segment:r.segment});
 }
 updateMotion(r){
  const v=r.rate,c=this.config,t=r.t_ms;if(this.cycle){this.cycle.min=Math.min(this.cycle.min,r.angle);this.cycle.max=Math.max(this.cycle.max,r.angle)}
  const desire=v>c.enterDps?'CONCENTRIC':v< -c.enterDps?'ECCENTRIC':Math.abs(v)<c.exitDps?'STILL':null;
  if(!desire){this.pending=null;return}if(this.pending?.name!==desire){this.pending={name:desire,t};return}if(t-this.pending.t<100)return;
  const at=this.pending.t;this.pending=null;
  if(this.state==='REST'&&desire==='CONCENTRIC'){this.cycle={t0:at,min:r.angle,max:r.angle,rest:this.lastRepEnd===null?null:at-this.lastRepEnd};this.state='CONCENTRIC'}
  else if(this.state==='CONCENTRIC'&&desire==='STILL'){this.cycle.concEnd=at;this.state='HOLD'}
  else if(['CONCENTRIC','HOLD'].includes(this.state)&&desire==='ECCENTRIC'){this.cycle.concEnd??=at;this.cycle.eccStart=at;this.state='ECCENTRIC'}
  else if(this.state==='HOLD'&&desire==='CONCENTRIC'){this.cycle.concEnd=null;this.state='CONCENTRIC'}
  else if(this.state==='ECCENTRIC'&&['STILL','CONCENTRIC'].includes(desire)){
   this.finishRep(at);this.state='REST';if(desire==='CONCENTRIC'){this.cycle={t0:at,min:r.angle,max:r.angle,rest:0};this.state='CONCENTRIC'}
  }
  if(this.cycle&&t-this.cycle.t0>15000){this.event('non_target',this.cycle.t0,t,'长时保持或非目标运动，未计为完整重复');this.state='REST';this.cycle=null}
 }
 finishRep(t){const c=this.cycle;this.cycle=null;if(!c)return;const rom=c.max-c.min,dur=t-c.t0;
  if(dur<800||dur>15000||rom<this.config.minRom){this.event('incomplete',c.t0,t,'幅度或时长不足，未计为完整重复');return}
  const rep={t0:c.t0,t1:t,concentric_s:((c.concEnd??c.eccStart)-c.t0)/1000,hold_s:(c.eccStart-(c.concEnd??c.eccStart))/1000,eccentric_s:(t-c.eccStart)/1000,rest_s:c.rest===null?null:c.rest/1000,rom_deg:rom,duration_s:dur/1000};
  const er=this.range('emg',c.t0,t),im=this.range('imu',c.t0,t),fl=this.range('flex',c.t0,t);
  rep.emg=this.band&&this.clean(er,'emg',c.t0,t)&&!er.some(x=>x.warm||x.clipped)?features(er,this.config.emgFs):null;if(rep.emg)delete rep.emg.spectrum;
  // 0.15 扩展特征：只在清洁片段上算，缺特征库时保持 undefined（报告显示待采集）
  if(rep.emg&&root.SmartFeatureBank)rep.emg_features=root.SmartFeatureBank.bank(er.map(x=>x.filtered),this.config.emgFs);
  rep.peak_dps=im.length?Math.max(...im.map(x=>Math.abs(x.rate))):null;
  rep.flex=this.flexFeatures(fl,er,c.t0,t);const last=this.reps.slice(-4).map(r=>r.duration_s).concat(rep.duration_s);rep.duration_cv=last.length>=3?sd(last)/average(last):null;
  for(const key of ['concentric_s','eccentric_s','rest_s']){const values=this.reps.slice(-4).map(r=>r[key]).concat(rep[key]).filter(x=>Number.isFinite(x)&&x>=0);rep[key.replace('_s','_cv')]=values.length>=3&&average(values)>0?sd(values)/average(values):null;}
  const refs=this.reps.slice(0,3);rep.issue=refs.length===3&&(rep.rom_deg<.8*median(refs.map(x=>x.rom_deg))||rep.duration_s>1.4*median(refs.map(x=>x.duration_s)));
  this.reps.push(rep);this.lastRepEnd=t;this.event(rep.issue?'quality':'rep',c.t0,t,'第 '+this.reps.length+' 次 · 向心 '+rep.concentric_s.toFixed(2)+' s · 离心 '+rep.eccentric_s.toFixed(2)+' s'+(rep.issue?' · 幅度或用时偏离前三次参考':''));
 }
 range(k,a,b){const data=this.raw[k];let lo=0,hi=data.length;while(lo<hi){let m=(lo+hi)>>1;if(data[m].t_ms<a)lo=m+1;else hi=m}const result=[];for(let i=lo;i<data.length&&data[i].t_ms<=b;i++)result.push(data[i]);return result}
 clean(r,kind,a,b){const dt=1000/this.config[kind+'Fs'];return r.length>1&&r[0].t_ms-a<=dt*1.5&&b-r.at(-1).t_ms<=dt*1.5&&r[0].segment===r.at(-1).segment}
 flexFeatures(fl,em,a,b){if(!this.clean(fl,'flex',a,b)||fl.some(r=>!Number.isFinite(r.mm)))return null;const vals=fl.map(r=>r.mm),min=Math.min(...vals),max=Math.max(...vals),amp=max-min;
  if(!(amp>0))return {amplitude_mm:0,rise_s:null,lag_s:null};const p=vals.indexOf(max),before=fl.slice(0,p+1);const ten=before.find(r=>r.mm>=min+.1*amp),ninety=before.find(r=>r.mm>=min+.9*amp);
  let peakTime=null;if(this.clean(em,'emg',a,b)&&!em.some(x=>x.warm||x.clipped)){const bins=[];for(let k=0;k<em.length;k+=Math.round(this.config.emgFs*.1)){const part=em.slice(k,k+Math.round(this.config.emgFs*.1));bins.push([average(part.map(r=>r.t_ms)),Math.sqrt(average(part.map(r=>r.filtered*r.filtered)))])}if(bins.length)peakTime=bins.reduce((a,b)=>a[1]>b[1]?a:b)[0]}
  return {amplitude_mm:amp,rise_s:ten&&ninety?(ninety.t_ms-ten.t_ms)/1000:null,lag_s:peakTime===null?null:(fl[p].t_ms-peakTime)/1000};
 }
 snapshot(){return {benchEvidence:this.benchEvidence,device_profile:this.deviceProfile,analysis_version:this.analysisVersion,activation_envelope:this.envelope,schema:'smartmuscle.session.v1',id:this.id,created:this.created,source:this.source,config:this.config,protocol:this.protocol,raw:this.raw,stats:this.stats,events:this.events,reps:this.reps,windows:this.windows,baseline:this.baseline,restBaseline:this.restBaseline}}
}
function packet(message,session){
 if(Array.isArray(message)){for(let m of message)packet(m,session);return}
 if(!message||typeof message!=='object')throw Error('报文应为 JSON 对象或数组');
 if(message.type==='samples'){
  const kinds={emg:['emg'],imu:['imu'],flex:['flex']};if(!kinds[message.stream]||!Array.isArray(message.samples)||message.samples.length>10000)throw Error('samples 的 stream 或样本数量无效');
  const fs=Number(message.fs_hz),configured=session.config[message.stream+'Fs'];if(fs!==configured)throw Error('报文采样率 '+fs+' 与设置 '+configured+' 不一致');
  const dt=1000/fs;if(!Number.isFinite(message.t0_ms)||!Number.isSafeInteger(message.seq))throw Error('samples 缺少 t0_ms/seq');
  message.samples.forEach((value,i)=>{const r={seq:message.seq+i,t_ms:message.t0_ms+i*dt};if(message.stream==='imu'){
   if(!Array.isArray(value)||value.length<6)throw Error('IMU 每点须为 ax,ay,az,gx,gy,gz');['ax','ay','az','gx','gy','gz'].forEach((k,j)=>r[k]=value[j]);if(value.length>=9){['mx','my','mz'].forEach((k,j)=>r[k]=value[j+6]);if(value.length>9)r.angle_deg=value[9]}else if(value.length>6)r.angle_deg=value[6];
  }else r.value=value;session.add(message.stream,r)});return;
 }
 const t=Number.isFinite(message.t_ms)?message.t_ms:Number.isFinite(message.t_us)?message.t_us/1000:null;if(t===null||!Number.isSafeInteger(message.seq))throw Error('缺少 seq 与 t_ms/t_us');
 let used=false;
 if(Number.isFinite(message.emg_uv)||Number.isFinite(message.emg_mv)||Number.isFinite(message.emg_raw)){
  let value=message.emg_raw;const uv=Number.isFinite(message.emg_uv)?message.emg_uv:Number.isFinite(message.emg_mv)?message.emg_mv*1000:null;if(uv!==null){value=session.config.emgUnit==='V'?uv/1e6:session.config.emgUnit==='mV'?uv/1000:session.config.emgUnit==='adc'?uv*session.config.emgAdcGain*(2**session.config.emgAdcBits-1)/session.config.emgAdcRef/1e6+session.config.emgAdcZero:uv;}
  session.add('emg',{seq:message.emg_seq??message.seq,t_ms:t,value});used=true;
 }
 if(['ax','ay','az','gx','gy','gz'].every(k=>Number.isFinite(message[k]))){session.add('imu',{...message,seq:message.imu_seq??message.seq,t_ms:t});used=true}
 if(Number.isFinite(message.flex_raw)||Number.isFinite(message.strain_raw)||Number.isFinite(message.adc_raw)){session.add('flex',{seq:message.flex_seq??message.seq,t_ms:t,value:message.flex_raw??message.strain_raw??message.adc_raw});used=true}
 if(!used)throw Error('未识别到肌电、六轴 IMU 或柔性 ADC 字段');
}
// Accepted rows are stored in device-time order and physical units. Recreate the
// filters and motion state in time order, using the configuration in the file.
function restoreSession(v){
 if(v?.schema!=='smartmuscle.session.v1'||!v.raw||!v.config)throw Error('不是完整会话格式');
 const s=new Session(v.config,v.source);
 s.protocol={...s.protocol,...v.protocol};
 const kinds=['emg','imu','flex'];
 for(const k of kinds)if(!Array.isArray(v.raw[k]))throw Error('缺少通道数组');
 if(kinds.reduce((n,k)=>n+v.raw[k].length,0)>2000000)throw Error('记录超过 200 万点');
 const c=s.config,index={emg:0,imu:0,flex:0};
 while(true){
  let k=null;
  for(const kind of kinds){
   if(index[kind]<v.raw[kind].length&&(k===null||v.raw[kind][index[kind]].t_ms<v.raw[k][index[k]].t_ms))k=kind;
  }
  if(k===null)break;
  const r=v.raw[k][index[k]++],row={seq:r.seq,t_ms:r.t_ms,value:r.value};
  if(k==='emg'){
   if(c.emgUnit==='V')row.value/=1e6;
   if(c.emgUnit==='mV')row.value/=1e3;
   if(c.emgUnit==='adc')row.value=row.value*c.emgAdcGain*(2**c.emgAdcBits-1)/c.emgAdcRef/1e6+c.emgAdcZero;
  }else if(k==='imu'){
   for(const axis of ['ax','ay','az'])row[axis]=r[axis]/(c.accUnit==='g'?9.80665:1);
   for(const axis of ['gx','gy','gz'])row[axis]=r[axis]/(c.gyroUnit==='deg/s'?Math.PI/180:1);
   for(const axis of ['mx','my','mz'])row[axis]=r[axis];
   if(r.angleMeasured)row.angle_deg=r.angle;
  }
  if(!s.add(k,row))throw Error('通道 '+k+' 含无效或乱序样本，请检查完整记录');
 }
 // Rejected packets have no accepted raw row. Keep their original counts.
 for(const k of kinds)for(const field of ['invalid','duplicates','outOfOrder']){
  const count=v.stats?.[k]?.[field];
  if(Number.isSafeInteger(count)&&count>=0)s.stats[k][field]=count;
 }
 s.id=v.id??s.id;
 s.created=v.created??s.created;
 s.benchEvidence=v.benchEvidence;
 s.deviceProfile=v.device_profile||{};
 s.analysisVersion=v.analysis_version||'legacy';
 s.events=Array.isArray(v.events)?v.events:s.events;
 s.baseline=v.baseline??null;
 s.restBaseline=v.restBaseline??null;
 if(Array.isArray(v.activation_envelope))s.envelope=v.activation_envelope;
 if(Array.isArray(v.reps))s.reps=v.reps;
 if(Array.isArray(v.windows))s.windows=v.windows;
 return s;
}
root.Muscle={Session,restoreSession,Filter,powerSpectrum,features,packet,DEFAULT,average,median};if(typeof module!=='undefined')module.exports=root.Muscle;
})(typeof globalThis!=='undefined'?globalThis:window);
