(function(root){
'use strict'
const mean=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null
const median=a=>{const v=a.filter(Number.isFinite).sort((a,b)=>a-b)
 return v.length?(v[Math.floor((v.length-1)/2)]+v[Math.floor(v.length/2)])/2:null}
function probability(p,m){
 if(!m||!m.joints.every(i=>p[i]?.visibility>=.65&&p[i].x>=0&&p[i].x<=1&&p[i].y>=0&&p[i].y<=1))return null
 const points=m.joints.map(i=>[p[i].x,p[i].y])
 const mid=(i,j)=>['x','y'].map(k=>(p[i][k]+p[j][k])/2)
 const hips=mid(23,24),shoulders=mid(11,12)
 const scale=Math.hypot(...hips.map((x,k)=>x-shoulders[k]))
 if(scale<.03)return null
 let x=points.flat().map((v,i)=>((v-hips[i%2])/scale-m.mean[i])/m.std[i])
 for(const layer of m.layers){
   x=layer.w.map((w,i)=>w.reduce((s,v,j)=>s+v*x[j],layer.b[i]))
   if(x.length>1)x=x.map(v=>Math.max(0,v))
 }
 return 1/(1+Math.exp(-x[0]))
}
class Vision{
 reset(){this.since=null;this.last=null;this.side=null}
 step(id,p,t){
  const m=id===0?root.PoseWeights?.bicep:id===2?root.PoseWeights?.squat:null
  const v=probability(p,m)
  if(v===null||Math.abs(v-.5)<.35){this.reset();return ''}
  if(this.last==null||t-this.last>300||this.side!==(v>.5))this.since=t
  this.last=t;this.side=v>.5
  if(t-this.since<350)return ''
  return id===2?(this.side?'深蹲 · 低位':'深蹲 · 高位'):this.side?'可能后仰，稳定躯干，避免摆动借力':''
 }
}
function plan(logs,who,id,now=Date.now()){
 const recent=logs.filter(x=>x.who===who&&x.id===id&&x.time<=now).sort((a,b)=>b.time-a.time)
 const base={sets:2,reps:8,kg:0,rest:120}
 if(!recent.length)return {...base,reason:'首次训练先熟悉轨迹，选择能轻松控制的负荷。发力与下放各约 2 秒。'}
 const x=recent[0],same=recent.filter(y=>y.kg===x.kg)
 const keys=[...new Set(same.map(y=>y.sessionKey))].slice(0,2)
 const last=same.filter(y=>y.sessionKey===keys[0])
 const ref={sets:Math.min(4,last.length),reps:Math.min(50,x.goal),kg:x.kg,rest:120}
 if(last.some(y=>y.recovery==='pain'))return {...ref,blocked:true,reason:'上次记录了不适。先确认症状已消失，必要时咨询专业人员，今天暂不安排加量。'}
 if(now-x.time>28*86400000)return {...base,reason:'距上次超过四周，先以轻负荷重新确认能力。'}
 if(last.some(y=>y.rpe>=15||y.index>=20||y.n<y.goal||y.recovery==='tired'||y.formAlerts>=2)){
  const lower=recent.find(y=>y.kg<x.kg&&y.kg>0&&y.n>=y.goal&&y.rpe>=6&&y.rpe<=13&&!['pain','tired'].includes(y.recovery))
  return {...ref,sets:Math.max(1,ref.sets-1),reps:Math.max(1,Math.min(x.n,x.goal)-1),
   kg:lower?.kg??x.kg,rest:150,reason:'上次较吃力、动作不稳或未达目标。先减量，休息延长至 150 秒，负荷以能稳定控制为限。'}
 }
 const stable=keys.length===2&&keys.every(k=>{const g=same.filter(y=>y.sessionKey===k)
  return g.length===(g[0].plannedSets??g.length)&&g.every(y=>y.goal===x.goal&&y.n>=y.goal&&y.index!=null&&y.index<15&&y.rpe>=6&&y.rpe<=13&&!y.formAlerts&&!['pain','tired'].includes(y.recovery))})
 if(stable&&x.goal<50)return {...ref,reps:x.goal+1,reason:'连续两次同负重训练稳定达标且用力感不高。恢复充分时可每组增加 1 次，重量不变。'}
 return {...ref,reason:'沿用上次负重和目标。先确认恢复情况，保持动作稳定后再考虑加量。'}
}
function summary(logs,who,id,days,now=Date.now()){
 const period=logs.filter(x=>x.who===who&&x.time<=now&&now-x.time<days*86400000)
 const selected=period.filter(x=>x.id===id).sort((a,b)=>b.time-a.time)
 const sets=[0,1,2,3,4].map(k=>period.filter(x=>x.id===k).length)
 const ref=selected[0],same=selected.filter(x=>x.kg===ref.kg)
 const reps=same.flatMap(x=>x.rows||[])
 const good=reps.filter(r=>Number.isFinite(r.q?.score)&&r.q.score<.5)
 const sessions=[...new Set(same.map(x=>x.sessionKey))].slice(0,8).reverse()
 return {sets,count:selected.length,kg:ref?.kg,total:selected.reduce((s,x)=>s+x.n,0),
  volume:selected.reduce((s,x)=>s+x.n*x.kg,0),effort:median(same.map(x=>x.rpe)),
  rom:median(reps.map(x=>x.rom)),down:median(reps.map(x=>x.down)),
  rms:median(good.map(x=>x.q.rms)),mdf:median(good.map(x=>x.mdf)),
  peak:median(reps.map(x=>x.q?.peak)),flex:median(good.map(x=>x.q.flex)),
  rest:median(same.map(x=>x.restActual)),speed:median(reps.filter(x=>x.up>0).map(x=>x.rom/x.up)),
  counts:sessions.map(k=>same.filter(x=>x.sessionKey===k).reduce((s,x)=>s+x.n,0))}
}
function feedback(rows){
 if(rows.length<5)return null
 const a=rows.slice(0,3),b=rows.slice(-2)
 const change=fn=>{const first=median(a.map(fn)),last=b.map(fn)
  return first>0&&last.every(Number.isFinite)?Math.round(mean(last)*100/first):null}
 const rom=change(r=>r.rom),speed=change(r=>r.rom/r.up)
 const mdf=change(r=>r.q?.score<.5?r.mdf:null)
 const small=rom!=null&&rom<85,slow=speed!=null&&speed<80
 return {rom,speed,mdf,cue:small&&slow?'幅度和速度同时下降，建议结束本组，休息后再评估。':small?'最近两次幅度缩小，请暂停检查负重。':slow?'发力速度下降，请确认余力，必要时休息。':null}
}
function compare(logs,who,id,kg,sessionKey,row){
 const same=logs.filter(x=>x.who===who&&x.id===id&&x.kg===kg&&x.sessionKey!==sessionKey&&!x.manual)
  .sort((a,b)=>b.time-a.time).slice(0,6)
 if(same.length<2)return ''
 const reps=same.flatMap(x=>x.rows||[])
 const metrics=[]
 for(const [key,fn] of [['幅度',r=>r.rom],['发力角速度',r=>r.rom/r.up],['肌电 RMS',r=>r.q?.score<.5?r.q.rms:null],['MDF',r=>r.q?.score<.5?r.mdf:null]]){
  const ref=reps.map(fn).filter(Number.isFinite),v=fn(row),base=median(ref)
  if(ref.length>=6&&base>0&&Number.isFinite(v))metrics.push(key+' '+Math.round(100*v/base)+'%')
 }
 return metrics.length?'相对个人同负重中位数 · '+metrics.join('　'):''
}
function gate(device,quality){
 if(!device)return {phase:null,text:''}
 if(quality?.score>=.5)return {phase:null,text:'肌电接触异常，请检查电极。'}
 if(!quality)return {phase:null,text:'等待有效信号'}
 if(quality.flex===0)return {phase:null,text:'形变信号无变化，请检查臂带。'}
 return {phase:device.researchPhase,text:''}
}
const api={plan,summary,probability,Vision,feedback,compare,gate}
if(typeof module!=='undefined')module.exports=api
root.Coaching=api
})(globalThis)
