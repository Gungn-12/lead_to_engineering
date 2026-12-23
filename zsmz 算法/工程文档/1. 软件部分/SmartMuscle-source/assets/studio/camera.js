(()=>{
const el=id=>document.getElementById(id),v=el('cVideo'),canvas=el('cOverlay');
let recorder,recordAnchor=null,recorderClosing=false;
let detector,stream,url,busy=false,last=-1,epoch=0,rep=0,phase=0,base=[],begin=0,min=180,max=0,lastSeen=-1,log=[],angleBuffer=[],captureContext=null,occluded=false,torsoAtMin=null;
function event(kind,detail,extra){const e=session.event('video_'+kind,session.cursor??0,session.cursor??0,detail,{video_s:Number.isFinite(v.currentTime)?v.currentTime:null,wall_ms:Date.now(),...(extra||{})});const r={wall_ms:Date.now(),video_s:Number.isFinite(v.currentTime)?v.currentTime:null,device_ms:session.cursor,task:el('cTask').value,kind,detail};log.push(r);const p=document.createElement('div');p.textContent=(r.video_s||0).toFixed(1)+' s · '+detail;el('cLog').prepend(p);return e}
function resetPose(){angleBuffer=[];occluded=false;torsoAtMin=null;phase=0;lastSeen=-1;base=[];rep=0;el('cPhase').textContent='等待参考动作';el('cFeedback').textContent=el('cTask').value==='俯卧撑'?'请保持侧面肩、肘、腕、髋和踝可见。':'前三次完整示范用于本组参照。'}
function stop(){if(recorder?.state==='recording'){recorderClosing=true;el('cRecord').disabled=true;recorder.stop();}epoch++;stream?.getTracks().forEach(t=>t.stop());stream=null;v.pause();v.srcObject=null;v.removeAttribute('src');v.load();if(url)URL.revokeObjectURL(url);url=null;last=-1;canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);resetPose();el('cState').textContent='已停止'}
async function model(){
 if(detector)return detector;
 const {FilesetResolver,PoseLandmarker}=await import('./vision_bundle.mjs');
 detector=await PoseLandmarker.createFromOptions(await FilesetResolver.forVisionTasks('wasm'),{baseOptions:{modelAssetPath:'pose.task'},runningMode:'VIDEO',numPoses:1});return detector;
}
async function start(file){
 if(recorder?.state==='recording'||recorderClosing)return toast('请先结束并保存当前录像，再切换画面');
 stop();const runEpoch=epoch;el('cState').textContent=file?'正在打开本地录像…':'正在打开摄像头…';
 try{
  if(file){url=URL.createObjectURL(file);v.src=url}else{const opened=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:1280},height:{ideal:720}},audio:false});if(runEpoch!==epoch){opened.getTracks().forEach(t=>t.stop());return}stream=opened;v.srcObject=opened;}
  await v.play();if(runEpoch!==epoch)return;el('cState').textContent='画面已打开，正在准备姿态分析…';
  try{await model();if(runEpoch===epoch)el('cState').textContent=file?'本地录像 · 姿态分析中':'摄像头 · 实时姿态参考';}
  catch(e){if(runEpoch===epoch){const reason=/WebGL|activeTexture|context/i.test(e.message)?'当前图形环境不支持姿态模型':e.message;el('cState').textContent='画面可用；'+reason+'。摄像头录像仍可单独使用。';session.event('video_pose_unavailable',session.cursor??0,session.cursor??0,reason);}}
 }catch(e){if(runEpoch===epoch){stop();el('cState').textContent='无法打开画面：'+e.message;session.event('video_error',session.cursor??0,session.cursor??0,e.message);}}
}

function angle(a,b,c){const x=a[0]-b[0],y=a[1]-b[1],u=c[0]-b[0],w=c[1]-b[1];return Math.acos(Math.min(1,Math.max(-1,(x*u+y*w)/(Math.hypot(x,y)*Math.hypot(u,w)))))*180/Math.PI}
// A live, recently sampled device session supplies the common acquisition clock.
function synchronizedSession(){
 if(!v.srcObject||!recording||session.source!=='device'||session.cursor===null)return null;
 const fresh=Object.values(session.last).some(sample=>Number.isFinite(sample?.arrival_wall)&&Date.now()-sample.arrival_wall<2500);
 return fresh?session:null;
}
function poseEvidence(){
 return {session_id:session.id,pose_rule:SmartFormReview.RULE_VERSION,pose_source:'live_capture',task:el('cTask').value,side:el('cSide').value};
}
function poseEvent(kind,detail,extra){
 if(captureContext)return event(kind,detail,{...poseEvidence(),...extra});
 log.push({wall_ms:Date.now(),video_s:v.currentTime,task:el('cTask').value,kind,detail,...extra});
}
function infer(){
 if(busy||!detector||v.paused||v.readyState<2||last===v.currentTime)return;
 busy=true;try{
 const t=v.currentTime;
 const context=synchronizedSession();
 if(context!==captureContext){resetPose();captureContext=context;}
 if(last>=0&&(t<last||t-last>.75)){phase=0;angleBuffer=[];}
 last=t;
 const result=detector.detectForVideo(v,performance.now());if(window.SmartPose3D)try{SmartPose3D.update(result)}catch(e){}
 const p=result.landmarks[0]||[],right=el('cSide').value==='right'?1:0;
 const ids=[11,13,15,23,27].map(i=>i+right),push=el('cTask').value==='俯卧撑';
 canvas.width=v.videoWidth;canvas.height=v.videoHeight;const ctx=canvas.getContext('2d');
 if(ids.slice(0,push?5:3).some(i=>!(p[i]?.visibility>=.65)||!Number.isFinite(p[i].x)||!Number.isFinite(p[i].y))){
   if(!occluded&&captureContext)poseEvent('occlusion','所需关键点不可见，暂停计次');
   occluded=true;phase=0;angleBuffer=[];el('cPhase').textContent='关键点遮挡，暂停判定';return;
 }
 occluded=false;
 const pts=ids.map(i=>[(p[i]?.x||0)*canvas.width,(p[i]?.y||0)*canvas.height]),rawAngle=angle(...pts.slice(0,3));if(!Number.isFinite(rawAngle))return;angleBuffer.push(rawAngle);if(angleBuffer.length>5)angleBuffer.shift();const a=angleBuffer.slice().sort((x,y)=>x-y)[Math.floor(angleBuffer.length/2)];
 for(const [i,j] of (push?[[0,1],[1,2],[0,3],[3,4]]:[[0,1],[1,2]])){ctx.beginPath();ctx.moveTo(...pts[i]);ctx.lineTo(...pts[j]);ctx.lineWidth=5;ctx.strokeStyle='#50efa5';ctx.stroke()}
 if(lastSeen>=0&&t-lastSeen>.75)phase=0;lastSeen=t;
 if(phase===0&&a>=145){phase=1;begin=t;min=a;max=a}
 if(phase===1&&a>=145){begin=t;max=a}
 if(phase===1&&a<130){phase=2;min=Infinity;torsoAtMin=null}
 if(phase===2){
   if(rawAngle<min){min=rawAngle;torsoAtMin=push?angle(pts[0],pts[3],pts[4]):null;}
   if(a>=145&&t-begin>=.8&&max-min>=45){
     const duration=t-begin,rom=max-min;
     const referenceRep=!push&&base.length<3;
     const referenceRom=!push&&base.length===3?base.slice().sort((x,y)=>x-y)[1]:null;
     const metrics={rom_deg:rom,elbow_min_deg:min,torso_at_min_deg:torsoAtMin,reference_rom_deg:referenceRom,reference_rep:referenceRep};
     const task=el('cTask').value,form=SmartFormReview.checkPose(task,metrics);
     if(referenceRep)base.push(rom);
     rep++;
     const feedback=referenceRep?'本组示范 '+base.length+'/3':!form?'本次角度测量不足':form.hits.length?form.hits.map(h=>h.label).join('、'):'本次符合动作参考';
     const detail='第 '+rep+' 次 · '+rom.toFixed(0)+'° · '+duration.toFixed(1)+' s · '+feedback;
     poseEvent('rep',detail,{rep,duration_s:duration,...metrics,form,feedback});
     el('cFeedback').textContent=feedback;
     el('cForm').textContent=(captureContext?'已关联本场':'画面预览')+' · '+(form?.hits.length?form.hits.map(h=>h.detail).join('。'):detail);
     for(const hit of form?.hits||[])poseEvent('form',hit.detail,{...hit,rep});
     phase=1;begin=t;max=a;
   }
 }
 el('cPhase').textContent='第 '+rep+' 次已完成 · 肘角 '+a.toFixed(0)+'° · '+(['等待伸展','伸展','屈肘阶段'][phase])+(push?' · 躯干角 '+angle(pts[0],pts[3],pts[4]).toFixed(0)+'°':'');
 }catch(e){detector=null;phase=0;el('cState').textContent='姿态分析暂停：'+e.message+'；画面与录像仍可使用';session.event('video_pose_unavailable',session.cursor??0,session.cursor??0,e.message);}finally{busy=false}
}
setInterval(infer,110);
el('cStart').onclick=()=>start(null);el('cStop').onclick=stop;el('cFile').onchange=e=>{if(e.target.files[0])start(e.target.files[0])};
el('cTask').onchange=el('cSide').onchange=el('cResetRef').onclick=resetPose;
setInterval(()=>{
 const w=session.windows.at(-1),fresh=w&&session.cursor-w.t1<2500;
 el('cFat').textContent=fresh?'RMS '+w.rms.toFixed(1)+' μV · MDF '+(w.mdf||0).toFixed(1)+' Hz'+(session.baseline?' · 同负荷参考已建立':' · 尚未建立参考'):'等待连续有效肌电，先在实时页开始记录';
},500);
el('cRef').onclick=()=>{session.startReference();toast('等待两个有效肌电参考窗')};
el('cScore').onclick=()=>{const text=el('cRpe').value.trim(),n=Number(text);if(!text||!Number.isInteger(n)||n<6||n>20)return toast('Borg评分须为6–20的整数');if(session.cursor===null)return toast('先采集或载入信号再记录评分');session.event('rpe',session.cursor,session.cursor,'本人 RPE '+n,{rpe:n,origin:'camera'});event('rpe','本人 RPE '+n);toast('评分已写入本场统一记录');render()};
el('cMark').onclick=()=>event('manual',el('cTag').value);
el('cExport').onclick=()=>{let s=JSON.stringify(log,null,2);if(window.MobileHost)MobileHost.save('training-events.json','application/json',s);else saveFile('training-events.json',s,'application/json')};
el('cRecord').onclick=()=>{
 if(!v.srcObject)return toast('先启动摄像头');
 if(recorderClosing)return toast('上一段录像正在保存');
 if(recorder?.state==='recording')return;
 try{const chunks=[];recordAnchor={device_ms:session.cursor,wall_ms:Date.now(),session_id:session.id};const recordedSession=session,anchor={...recordAnchor},rec=new MediaRecorder(v.srcObject);recorder=rec;
  rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  rec.onerror=e=>{recorderClosing=false;el('cRecord').disabled=false;el('cState').textContent='录像错误：'+(e.error?.message||'请保存当前完整记录');};
  rec.onstop=async()=>{
   recorderClosing=true;el('cRecord').disabled=true;
   try{const type=rec.mimeType,blob=new Blob(chunks,{type}),name='monitoring-video-'+anchor.wall_ms+(type.includes('mp4')?'.mp4':'.webm');
    recordedSession.event('video_file',anchor.device_ms??0,recordedSession.cursor??0,name,anchor);
    if(window.MobileHost){await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>{try{MobileHost.saveBase64(name,type,reader.result.split(',')[1]);resolve();}catch(e){reject(e);}};reader.onerror=()=>reject(Error('录像读取失败'));reader.readAsDataURL(blob);});}
    else{const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);}
    el('cState').textContent='录像已导出，请同时保存完整会话；视频与设备起点保留在记录中。';
   }catch(e){el('cState').textContent='录像导出失败：'+e.message;}finally{recorderClosing=false;el('cRecord').disabled=false;}
  };
  rec.start(1000);el('cState').textContent='正在录像 · 设备起点 '+(anchor.device_ms??'待接入')+' ms';
 }catch(e){toast('录像失败：'+e.message)}
};

el('cFinish').onclick=()=>{if(recorder?.state==='recording'){recorderClosing=true;el('cRecord').disabled=true;recorder.stop();}};
window.SmartCamera={isBusy:()=>recorder?.state==='recording'||recorderClosing,stop};
window.addEventListener('pagehide',stop);

})();
