'use strict';
const $=id=>document.getElementById(id);
let savedConfig={};try{savedConfig=JSON.parse(localStorage.getItem('sm05-config')||'{}')}catch{}
let session=new Muscle.Session(savedConfig),recording=false,transportName='未连接',streamTimer=null,reviewAt=null,lastRender=0;
let link={bytes:0,notifications:0,invalid:0,messages:0,pong:0,ping:0,failed:0,timeouts:0,rtt:[],lastArrival:null,maxGap:0,start:performance.now(),raw:[],pending:new Map(),rawBytes:0};
function toast(s){$('toast').textContent=s;$('toast').style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.display='none',4500)}
function page(id){window.scrollTo?.(0,0);if($('pageTitle'))$('pageTitle').textContent=({overview:'开始与检查',live:'实时采集与分析',device:'连接与标定',coach:'动作录像与监督',review:'片段回看与标注',analysis:'分析与异常复核',personal:'个人训练报告',history:'个人训练记录',datasets:'真人数据验证'})[id]||'智慧增肌';document.querySelectorAll('.page').forEach(x=>x.classList.toggle('hidden',x.id!==id));document.querySelectorAll('nav button').forEach(x=>x.classList.toggle('active',x.dataset.page===id));render();if(id==='personal' && session.cursor!==null)renderPersonalPreview()}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>page(b.dataset.page));
function saveFile(name,text,mime='application/json'){if(window.MobileHost){MobileHost.save(name,mime,text);return}const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type:mime}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)}
function format(v,n=1){return Number.isFinite(v)?v.toFixed(n):'—'}
function datasetLabel(source){return source==='bench'?'台架实采 · 非人体实验':source==='public'?(session.protocol.dataset||'公开真人记录')+' · 回放':source==='device'?'设备实采 · 待现场核验':'导入记录'}
const PROFILE_FIELDS=['profileNick','trainingGoal','experience','targetMuscle','referenceConfirmed','setupId','monitorMode','scenario'];
function setProtocolField(id,value){const node=$(id);if(node.tagName==='SELECT'&&!Array.from(node.options).some(o=>o.value===String(value)))node.add(new Option(String(value),String(value)));node.value=value}
function fillProtocol(){for(const k of PROFILE_FIELDS)setProtocolField(k,session.protocol[k]??'');for(let [id,key] of [['subject','subject'],['visit','visit'],['exercise','exercise'],['loadKg','load_kg'],['side','side']])setProtocolField(id,session.protocol[key]??'')}
function persistProtocol(){if(['public','bench'].includes(session.source))return;for(const k of PROFILE_FIELDS)session.protocol[k]=$(k).value.trim();session.protocol.subject=$('subject').value.trim();session.protocol.visit=$('visit').value.trim();session.protocol.exercise=$('exercise').value;session.protocol.load_kg=$('loadKg').value.trim()?Number($('loadKg').value):null;session.protocol.side=$('side').value}
function newSession(source='device',config=session.config){recording=false;session=new Muscle.Session(config,source);reviewAt=null;persistProtocol();$('sourceBadge').textContent=datasetLabel(source);render()}
function stopStream(){clearTimeout(streamTimer);streamTimer=null}
$('newSession').onclick=()=>{if(session.cursor!==null&&!confirm('新建前请保存当前记录。继续新建？'))return;stopStream();newSession()};
$('start').onclick=()=>{
 if(recording || streamTimer) return toast('请先结束当前记录或回放');
 if(transportName==='未连接') return page('device');
 const source=link.publicSource?'public':'device';
 if(session.source!==source){
   if(session.cursor!==null && !confirm('切换数据源将新建场次，请先保存当前记录。继续？'))return;
   newSession(source,savedConfig);
 }
 if(link.publicSource)session.protocol.dataset=link.publicSource;
 if(link.device && boardConfigIssue()) return toast(boardConfigIssue());
 persistProtocol();
 recording=true;
 $('globalStatus').textContent='记录中 · '+transportName;
 render();
};
$('pause').onclick=()=>finishCapture();
$('exportSession').onclick=()=>{persistProtocol();saveFile('SmartMuscle-'+(session.protocol.subject||'session')+'-'+Date.now()+'.json',JSON.stringify(session.snapshot()))};
$('saveToDisk').onclick=async()=>{if(typeof persistSession!=='function')return toast('保存模块未加载');persistProtocol();$('saveToDisk').disabled=true;try{const r=await persistSession('手动');toast(r.disk?'已写入电脑磁盘并通过校验：'+r.file:(r.error||'保存失败'))}finally{$('saveToDisk').disabled=false}};
$('reference').onclick=()=>{if(!session.stats.emg.accepted)return toast('先接入连续肌电');session.startReference();toast('请保持相同负荷，等待两个不重叠的有效 2 秒窗');render()};
$('addRpe').onclick=()=>{if(!$('rpe').value.trim())return toast('请输入本人评分');const n=Number($('rpe').value);if(!Number.isInteger(n)||n<6||n>20)return toast('Borg 评分须为 6–20 的整数');if(session.cursor===null)return toast('先采集或载入信号');session.event('rpe',session.cursor,session.cursor,'本人 RPE '+n,{rpe:n});render()};
for(const [key,val] of Object.entries(session.config)){if($(key))$(key).value=val===null?'':val}
function configFromForm(){const c={};for(let k of Object.keys(Muscle.DEFAULT)){if(!$(k))continue;const v=$(k).value;c[k]=typeof Muscle.DEFAULT[k]==='number'||k==='flexSlope'?v.trim()===''?null:Number(v):v}
 if(!(c.emgAdcBits>=8&&c.emgAdcBits<=24&&c.emgAdcRef>0&&c.emgAdcGain>0)||![500,1000,2000].includes(c.emgFs)||!(c.imuFs>0&&c.imuFs<=2000)||!(c.flexFs>0&&c.flexFs<=2000)||!(c.emgLimit>0)||!(c.enterDps>c.exitDps&&c.exitDps>0)||!(c.minRom>0))throw Error('请检查采样率、满量程、运动阈值与幅度下限');return c}
$('applyConfig').onclick=()=>{try{const c=configFromForm();if(session.cursor!==null&&!confirm('当前数据请先保存。应用配置会新建会话，继续？'))return;stopStream();localStorage.setItem('sm05-config',JSON.stringify(c));newSession('device',c);$('configStatus').textContent='已保存。柔性 '+(Number.isFinite(c.flexSlope)?'已标定':'尚未标定')}catch(e){toast(e.message)}};
$('calFit').onclick=()=>{try{const a=$('calPairs').value.trim().split(/\r?\n/).map(s=>s.split(',').map(x=>Number(x.trim())));if(a.length<3||a.some(p=>p.length!==2||p.some(v=>!Number.isFinite(v))))throw Error('至少输入三行：原始值,毫米');const mx=Muscle.average(a.map(p=>p[0])),my=Muscle.average(a.map(p=>p[1])),den=a.reduce((s,p)=>s+(p[0]-mx)**2,0);if(!den)throw Error('原始读数需要至少两个不同值');const slope=a.reduce((s,p)=>s+(p[0]-mx)*(p[1]-my),0)/den,intercept=my-slope*mx,rmse=Math.sqrt(Muscle.average(a.map(p=>(slope*p[0]+intercept-p[1])**2)));$('flexSlope').value=slope;$('flexIntercept').value=intercept;$('calResult').textContent='拟合误差 '+rmse.toFixed(3)+' mm。点击保存设置应用到新会话。'}catch(e){toast(e.message)}};
function draw(canvas,data,field,unit,end){
 const w=Math.max(280,canvas.clientWidth),h=155,d=window.devicePixelRatio||1;canvas.width=w*d;canvas.height=h*d;const c=canvas.getContext('2d');c.setTransform(d,0,0,d,0,0);c.clearRect(0,0,w,h);c.font='10px sans-serif';const values=data.map(field).filter(Number.isFinite),lo=values.length?Math.min(...values):0,hi=values.length?Math.max(...values):1,range=hi-lo||1,start=end-10000;
 c.fillStyle='#6e8075';c.fillText(hi.toFixed(1)+' '+unit,0,14);c.fillText(lo.toFixed(1),0,119);c.strokeStyle='#e9eeea';c.beginPath();c.moveTo(40,122);c.lineTo(w-5,122);c.stroke();c.strokeStyle=unit==='μV'?'#159676':unit==='°/s'?'#527eae':'#b88636';c.beginPath();let prev=null;
 for(let r of data){let val=field(r);if(!Number.isFinite(val)){prev=null;continue}const x=40+(r.t_ms-start)/10000*(w-48),y=119-(val-lo)/range*95;if(prev===null||prev.segment!==r.segment)c.moveTo(x,y);else c.lineTo(x,y);prev=r}c.stroke();for(let j=0;j<3;j++)c.fillText(((start+j*5000)/1000).toFixed(1)+' s',40+j*(w-60)/2,145);
}
function showPlots(end,review=false){const a=Math.max(0,end-10000);for(let k of ['emg','imu','flex']){let target=$(k+'Plot');if(review){target=document.createElement('canvas');$('reviewPlots').append(target)}const flmm=session.config.mechanicalKind!=='fmg'&&(Number.isFinite(session.config.flexSlope)||session.config.flexUnit==='mm');draw(target,session.range(k,a,end),k==='emg'?r=>r.value:k==='imu'?r=>r.rate:flmm?r=>r.mm:r=>r.value,k==='emg'?'μV':k==='imu'?'°/s':flmm?'mm':session.config.flexUnit,end)}}
function dl(el,pairs){el.replaceChildren();for(const [name,value] of pairs){const a=document.createElement('dt'),b=document.createElement('dd');a.textContent=name;b.textContent=value;el.append(a,b)}}
function render(){const end=session.cursor??10000;$('sourceBadge').textContent=session.cursor===null&&!recording?'尚未采集':datasetLabel(session.source);const replaying=['bench','public'].includes(session.source) && Boolean(streamTimer);
 $('start').disabled=recording || Boolean(streamTimer);
 $('start').textContent=transportName==='未连接'?'连接设备':(session.cursor!==null && session.source!=='device'?'新建实采场次':'开始采集');
 $('pause').disabled=!recording && !replaying;
 $('pause').textContent=replaying?'结束回放并生成报告':'结束并生成报告';
 document.body.classList.toggle('bench-view',session.source==='bench');
 $('channels').replaceChildren();for(let k of ['emg','imu','flex']){const s=session.stats[k],last=session.last[k],age=last?Math.max(end-last.t_ms,recording?Date.now()-last.arrival_wall:0):null,card=document.createElement('div');card.className='card';let title={emg:'肌电',imu:'惯性测量 IMU',flex:session.config.mechanicalKind==='fmg'?'FMG压力（公开）':'柔性形变'}[k],strong=document.createElement('strong');strong.textContent=title+' · '+(!s.accepted?'未接入':age>2000?'已停更':'有数据');let small=document.createElement('small');small.textContent=s.accepted.toLocaleString()+' 点 / '+s.missing+' 缺号 / '+s.gaps+' 时间缺口 / '+(s.accepted+s.missing?(s.missing/(s.accepted+s.missing)*100).toFixed(2):'0.00')+'% 缺号';card.append(strong,small);$('channels').append(card)}
 showPlots(end);const w=session.windows.at(-1),recent=session.currentWindow(recording),er=session.raw.emg,reason=!er.length?'等待肌电通道':!session.band?'采样率无滤波参数':er.at(-1)?.clipped?'最近样本达到满量程，请检查增益':!recent?'等待连续、采样率匹配的有效 2 秒肌电窗':'20–'+Math.min(450,.45*session.config.emgFs)+' Hz 因果滤波；ZC/SSC 门槛 1 μV';
 dl($('features'),[['EMG RMS',recent?format(w.rms)+' μV':'—'],['MAV',recent?format(w.mav)+' μV':'—'],['中值频率 MDF',recent?format(w.mdf)+' Hz':'—'],['平均频率 MNF',recent?format(w.mnf)+' Hz':'—'],['ZC / SSC',recent?w.zc+' / '+w.ssc:'—'],['最近有效窗',w?(w.t0/1000).toFixed(2)+'–'+(w.t1/1000).toFixed(2)+' s':'—']]);$('featureReason').textContent=reason;
 $('activationState').textContent=session.restPending?'静息参考采集中':session.restBaseline&&recent?'当前 RMS / 静息 RMS = '+format(w.rms/Math.max(1e-6,session.restBaseline.rms),2)+' 倍（相对电活动）':'尚未建立静息参考';
 $('referenceState').textContent=session.recordReference?'建立参考 '+session.reference.length+'/2 个窗':session.baseline?'参考 RMS '+format(session.baseline.rms)+' μV / MDF '+format(session.baseline.mdf)+' Hz':'尚未建立同负荷参考';
 const p=session.reps.at(-1);let current='未发现动态周期';if(session.config.motionEnabled===false)current='仅显示原始运动，不计肘部重复';else if(session.protocol.exercise.includes('等长'))current='等长任务 · 使用肌电和本人评分';else if(session.stats.imu.accepted)current={REST:'静止／间歇（可标注等长）',CONCENTRIC:'向心',HOLD:'顶端保持',ECCENTRIC:'离心'}[session.state];
 const latestImu=session.raw.imu.at(-1);dl($('motion'),[['加速度模长',latestImu?format(Math.hypot(latestImu.ax,latestImu.ay,latestImu.az),2)+' m/s²':'—'],['当前状态',current],['完整重复',session.reps.length],['最近向心 / 离心',p?format(p.concentric_s,2)+' / '+format(p.eccentric_s,2)+' s':'—'],['周期频率',p?format(1/p.duration_s,2)+' Hz':'—'],['周期变异 CV',p?.duration_cv!=null?format(p.duration_cv*100)+'%':'至少 3 次'],['向心 / 离心 CV',p?.concentric_cv!=null?format(p.concentric_cv*100)+' / '+format(p.eccentric_cv*100)+'%':'至少 3 次'],['前一间歇',p?.rest_s!=null?format(p.rest_s,2)+' s':'—'],['间歇 CV',p?.rest_cv!=null?format(p.rest_cv*100)+'%':'至少 3 段'],['柔性形变幅度',p?.flex?format(p.flex.amplitude_mm,2)+' mm':session.config.mechanicalKind==='fmg'?'FMG不输出围度':Number.isFinite(session.config.flexSlope)?'等待动作':'需要标定'],['形变上升 / 滞后',p?.flex?format(p.flex.rise_s,2)+' / '+format(p.flex.lag_s,2)+' s':'—']]);
 if(session.config.fatigueEnabled===false)$('featureReason').textContent+='；此公开手部任务无疲劳真值，已关闭疲劳提示';
 $('flexTitle').textContent=session.config.mechanicalKind==='fmg'?'FMG 压力原始读数':'柔性传感器';
 $('flexUnitLabel').textContent=session.config.mechanicalKind==='fmg'?'压力传感器电压 V':Number.isFinite(session.config.flexSlope)||session.config.flexUnit==='mm'?'标定局部形变 mm':'原始 '+session.config.flexUnit+' · 待标定';
 $('eventList').replaceChildren();session.events.slice(-60).reverse().forEach(e=>{const b=document.createElement('button');b.textContent=(e.t0/1000).toFixed(2)+' s · '+e.detail;b.onclick=()=>{reviewAt=e.t1;$('reviewSeek').max=Math.ceil(end);$('reviewSeek').value=reviewAt;page('review');renderReview()};$('eventList').append(b)});
 const keys=['序号','起止 s','向心 s','离心 s','幅度 °','RMS μV','MDF Hz','形变 mm','滞后 s'];const table=document.createElement('table'),tr=table.insertRow();for(let k of keys){const t=document.createElement('th');t.textContent=k;tr.append(t)}session.reps.slice(-100).forEach((r,i)=>{let row=table.insertRow();[session.reps.length-Math.min(100,session.reps.length)+i+1,format(r.t0/1000,2)+'–'+format(r.t1/1000,2),format(r.concentric_s,2),format(r.eccentric_s,2),format(r.rom_deg),format(r.emg?.rms),format(r.emg?.mdf),format(r.flex?.amplitude_mm,2),format(r.flex?.lag_s,2)].forEach(v=>row.insertCell().textContent=v)});$('repTable').replaceChildren(table);
 drawTrend($('rmsTrend'),'rms','μV');drawTrend($('mdfTrend'),'mdf','Hz');
 $('rpeTimeline').textContent=session.events.filter(e=>e.kind==='rpe').slice(-8).map(e=>(e.t0/1000).toFixed(1)+' s / RPE '+e.rpe).join('　');
 if(typeof renderWorkspace==='function')renderWorkspace();if(typeof renderLink==='function')renderLink();if(!$('review').classList.contains('hidden'))renderReview();
}
function reviewStart(){const times=Object.values(session.raw).map(rows=>rows[0]?.t_ms).filter(Number.isFinite);return times.length?Math.min(...times):0}
function renderReview(){const start=reviewStart(),end=Math.max(start,Math.min(session.cursor??start,reviewAt??session.cursor??start));reviewAt=end;$('reviewSeek').min=start;$('reviewSeek').max=session.cursor??start;$('reviewSeek').value=end;$('reviewTime').textContent=(end/1000).toFixed(2)+' s';$('reviewPlots').replaceChildren();showPlots(end,true);syncReviewVideo(end)}
$('reviewSeek').oninput=()=>{reviewAt=Number($('reviewSeek').value);renderReview()};let replayTimer=null;
$('replayPlay').onclick=()=>{if(session.cursor===null)return;clearInterval(replayTimer);reviewAt=reviewStart();renderReview();replayTimer=setInterval(()=>{reviewAt=Math.min(session.cursor,reviewAt+100);renderReview();if(reviewAt===session.cursor)clearInterval(replayTimer)},100)};
$('replayStop').onclick=()=>clearInterval(replayTimer);
$('addLabel').onclick=()=>{const a=Number($('labelStart').value)*1000,b=Number($('labelEnd').value)*1000;if(!$('labelStart').value||!$('labelEnd').value||!(b>a&&a>=0&&b<=session.cursor))return toast('标注起止应在已采集时段内，终点大于起点');session.event('manual',a,b,$('labelType').value,{label:$('labelType').value,target:$('targetLabel').value||null});render()};
function restore(v){const s=Muscle.restoreSession(v),anchor=s.events.find(e=>e.kind==='video_file');$('reviewVideoOffset').value=Number.isFinite(anchor?.device_ms)?anchor.device_ms/1000:0;return s;}
$('importFile').onchange=async e=>{const file=e.target.files[0];if(!file)return;try{if(recording)throw Error('先停止记录');if(file.size>100e6)throw Error('导入上限 100 MB');const text=await file.text();let v;try{v=JSON.parse(text)}catch{}if(v?.schema==='smartmuscle.session.v1')session=restore(v);else{const s=new Muscle.Session(session.config,'import');if(v?.schema==='smartmuscle.raw.v1'){const decoder=new TextDecoder();let buffer='';for(const p of v.packets){buffer+=decoder.decode(Uint8Array.from(atob(p.base64),c=>c.charCodeAt(0)),{stream:true});let pos;while((pos=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,pos).trim();buffer=buffer.slice(pos+1);if(line&&!line.startsWith('PONG')){try{const obj=window.SmartMuscleProtocol.decodeStoredLine(line);if(obj&&obj.type!=='source')Muscle.packet(obj,s)}catch(e){throw Error('原始日志含待适配报文：'+e.message)}}}}}else if(v)Muscle.packet(v,s);else{const lines=text.replace(/^\uFEFF/,'').trim().split(/\r?\n/);if(lines[0].trim().startsWith('{')||lines[0].trim().startsWith('[')){for(const line of lines)Muscle.packet(JSON.parse(line),s)}else{const header=lines.shift().split(',').map(x=>x.trim());if(!header.includes('seq')||!header.includes('t_ms'))throw Error('CSV须含seq、t_ms与已声明物理单位的通道列');for(const line of lines){const vals=line.split(',');if(vals.length!==header.length||vals.some(v=>!v.trim()||!Number.isFinite(Number(v))))throw Error('CSV行有缺失或非数值');Muscle.packet(Object.fromEntries(header.map((k,i)=>[k,Number(vals[i])])),s)}}}session=s}fillProtocol();reviewAt=session.cursor;render();toast('记录已读入，原始曲线可回看')}catch(e){toast('读取失败：'+e.message)}e.target.value=''};
const DATASETS={};
function installDatasets(manifest){Object.assign(DATASETS,manifest);$('datasetSelect').replaceChildren(...Object.entries(manifest).map(([id,d])=>new Option(d.name,id)))}
async function getDataset(key=$('datasetSelect').value){const d=DATASETS[key];if(!d)throw Error('数据集清单尚未加载');const response=await fetch(d.file);if(!response.ok)throw Error('读取数据文件失败');const obj=JSON.parse(await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).text());return obj}
function publicConfig(){return {...Muscle.DEFAULT,emgFs:1000,emgUnit:'mV',notch:'off',emgLimit:10000,flexSlope:null}}
function ingestPublic(data,realTime){stopStream();recording=false;newSession('public',{...publicConfig(),...(data.config||{})});session.protocol={dataset:data.source,subject:data.subject,visit:data.task,exercise:data.exercise||(data.task.startsWith('Dy')?'坐姿肘屈伸':'等长保持'),rpeScale:'Borg 6–20'};fillProtocol();let messages=data.messages,idx=0,ri=0;
 const consume=t=>{while(idx<messages.length&&messages[idx].t0_ms<=t)Muscle.packet(messages[idx++],session);while(ri<data.rpe.length&&data.rpe[ri][0]*1000<=t){const [sec,n]=data.rpe[ri++];session.event('rpe',sec*1000,sec*1000,'本人 RPE '+n,{rpe:n})}};
 if(!realTime){consume(Infinity);$('globalStatus').textContent='已载入 '+data.source; $('datasetStatus').textContent='已读取 '+session.stats.emg.accepted.toLocaleString()+' 个原始肌电点、'+session.stats.imu.accepted.toLocaleString()+' 个 IMU 点，计算 '+session.windows.length+' 个有效窗。';render();page('live');return}
 const capture=session,start=performance.now();
 page('live');
 $('globalStatus').textContent=data.source+' 原始报文按采样时间回放';
 function tick(){
  if(session!==capture)return;
  consume(performance.now()-start);
  if(idx>=messages.length)return finishCapture('公开记录回放完成');
  streamTimer=setTimeout(tick,50);
  render();
 }
 tick();
}
let datasetRequest=0;
for(let [id,stream] of [['loadDataset',false],['streamDataset',true]])$(id).onclick=async()=>{
 try{
  if(recording)throw Error('请先停止设备记录');
  if(session.cursor!==null&&!confirm('载入会替换当前内存记录，请先保存。继续？'))return;
  const request=++datasetRequest,original=session;
  $('datasetStatus').textContent='正在读原始采样…';
  const data=await getDataset();
  if(request===datasetRequest&&session===original&&!recording)ingestPublic(data,stream);
 }catch(e){$('datasetStatus').textContent=e.message}
};
$('stopDataset').onclick=()=>{
 datasetRequest++;
 if(session.source==='public'&&streamTimer)finishCapture('公开数据回放已停止');
};

$('showEvidence').onclick=async()=>{try{const r=await fetch('evidence.json');const v=await r.json();const t=document.createElement('table');const head=t.insertRow();['留出受试者','输入','有效窗','MAE'].forEach(x=>head.insertCell().textContent=x);for(let r of v.loso)if(['fusion','protocol_time'].includes(r.model)){const tr=t.insertRow();[r.subject,r.model,r.n,Number(r.mae).toFixed(3)].forEach(x=>tr.insertCell().textContent=x)}$('evidence').className='tablewrap';$('evidence').replaceChildren(t)}catch(e){toast(e.message)}};
window.addEventListener('resize',render);window.addEventListener('beforeunload',e=>{if(recording){e.preventDefault();e.returnValue=''}});
setInterval(()=>{if(session.cursor!==null&&performance.now()-lastRender>250){lastRender=performance.now();render()}},250);
const datasetsReady=fetch('datasets.json').then(r=>r.json()).then(installDatasets).catch(e=>$('datasetStatus').textContent='请使用启动脚本运行网页：'+e.message);
render();

function drawTrend(canvas,key,unit){const data=session.windows,w=Math.max(280,canvas.clientWidth),h=155,d=window.devicePixelRatio||1;canvas.width=w*d;canvas.height=h*d;const ctx=canvas.getContext('2d');ctx.setTransform(d,0,0,d,0,0);ctx.font='10px sans-serif';const vals=data.map(r=>r[key]).filter(Number.isFinite);if(!vals.length){ctx.fillText('等待有效肌电窗口',12,30);return}const lo=Math.min(...vals),hi=Math.max(...vals),range=hi-lo||1;ctx.fillStyle='#6e8075';ctx.fillText(hi.toFixed(1)+' '+unit,0,14);ctx.fillText(lo.toFixed(1),0,116);ctx.strokeStyle=key==='rms'?'#168268':'#517eaa';ctx.beginPath();let prev=null;for(const r of data){const x=42+r.t1/Math.max(10000,session.cursor)*(w-50),y=120-(r[key]-lo)/range*90;if(!prev||r.t1-prev.t1>1000)ctx.moveTo(x,y);else ctx.lineTo(x,y);prev=r}ctx.stroke();ctx.fillText('0 s',42,145);ctx.fillText((session.cursor/1000).toFixed(1)+' s',w-60,145)}

$('restReference').onclick=()=>{session.startRestReference();toast('请静止放松，等待两个不重叠有效窗')};

let reviewVideoUrl=null,videoDriven=false;
$('reviewVideoFile').onchange=e=>{const f=e.target.files[0];if(!f)return;if(reviewVideoUrl)URL.revokeObjectURL(reviewVideoUrl);reviewVideoUrl=URL.createObjectURL(f);$('reviewVideo').src=reviewVideoUrl};
function syncReviewVideo(t){const video=$('reviewVideo');if(!video||!reviewVideoUrl||videoDriven)return;const target=t/1000-Number($('reviewVideoOffset').value);if(target<0||target>video.duration){video.pause();$('reviewVideoState').textContent='当前采样时刻在录像范围外';return}if(Math.abs(video.currentTime-target)>.18)video.currentTime=target;$('reviewVideoState').textContent='设备 '+(t/1000).toFixed(2)+' s ↔ 视频 '+target.toFixed(2)+' s';}
$('reviewVideo').ontimeupdate=()=>{if($('reviewVideo').paused)return;const t=($('reviewVideo').currentTime+Number($('reviewVideoOffset').value))*1000;if(t>=(session.raw.emg[0]?.t_ms??0)&&t<=session.cursor){videoDriven=true;reviewAt=t;renderReview();videoDriven=false}};

function currentReportHtml() {
  try {
    persistProtocol();
    const html=SmartReport.html(session.snapshot(), {
      study:typeof studyReport==='undefined' ? null : studyReport,
      pair:typeof lastComparison==='undefined' ? null : lastComparison
    });
    if(!globalThis.SmartReportDetail?.verifyDocument) throw Error('完整报告模板未载入');
    SmartReportDetail.verifyDocument(html,session.source==='bench'||Boolean(session.benchEvidence));
    const state=$('reportSaveState');
    if (state.dataset.reportIssue) {
      const savedStatus=state.textContent.split(state.dataset.reportIssue)[0].trim();
      state.textContent=savedStatus || '可下载本场 HTML 或打印为 PDF。';
      delete state.dataset.reportIssue;
    }
    return html;
  } catch (error) {
    const message='报告生成失败：'+(error?.message || '无法读取报告模板')+'。可下载完整记录 JSON。';
    const state=$('reportSaveState');
    state.dataset.reportIssue=message;
    state.textContent=message;
    $('reportPreview').removeAttribute('srcdoc');
    toast(message);
    return null;
  }
}
function renderPersonalPreview() {
  $('reportHeading').textContent=session.source==='bench'||session.benchEvidence ? '台架报告操作' : '导出与复核';
  if (globalThis.SmartReportAIUI) SmartReportAIUI.sync();
  const html=currentReportHtml();
  if (!html) return;
  const old=$('reportPreview'),frame=old.cloneNode(false);
  frame.srcdoc=html.replace('<head>','<head><base href="about:srcdoc">');
  old.replaceWith(frame);
}
function makePersonalReport(download=false) {
  if (session.cursor===null) return toast('请先采集或载入一场记录');
  if (!download) return page('personal');
  const html=currentReportHtml();
  if (html) saveFile('SmartMuscle-personal-'+(session.protocol.subject||'session')+'.html',html,'text/html');
}
function printPersonalReport() {
  if (session.cursor===null) return toast('请先采集或载入一场记录');
  const html=currentReportHtml();
  if (!html) return;
  const target=window.open('about:blank','_blank');
  if (!target) return toast('打印窗口被拦截，请允许本站弹窗或下载 HTML 后打印');
  target.opener=null;
  target.document.open();
  target.addEventListener('load',()=>{target.focus();target.print()},{once:true});
  target.document.write(html);
  target.document.close();
}
$('exportReport').onclick=()=>makePersonalReport(true);$('personalDownload').onclick=()=>makePersonalReport(true);$('previewReport').onclick=()=>makePersonalReport(false);$('printReport').onclick=printPersonalReport;
$('saveProfile').onclick=()=>{if(session.source==='public')return toast('公开记录是验证示例，请新建个人实采会话');persistProtocol();try{SmartPeople.save(localStorage,session.protocol.subject,session.protocol);$('profileState').textContent='已保存 '+session.protocol.subject+' 的个人档案（本场参考与标定独立保存）';if(typeof renderPeople==='function')renderPeople();}catch(e){toast(e.message)}};
$('subject').onchange=()=>{if(session.cursor!==null)return toast('已有采样后请新建场次再更换受试者');const p=SmartPeople.read(localStorage)[$('subject').value.trim()];if(p)for(const k of SmartPeople.FIELDS)$(k).value=p[k]||'';};

$('reviewVideo').onseeked=()=>{const video=$('reviewVideo');if(!reviewVideoUrl||videoDriven)return;const t=(video.currentTime+Number($('reviewVideoOffset').value))*1000;if(t>=0&&t<=session.cursor&&Math.abs(t-(reviewAt??0))>180){videoDriven=true;reviewAt=t;renderReview();videoDriven=false;}};
