(function(root){
const plans=[
['坐姿弯举','肱二头肌','侧面对准肩、肘、腕。上臂贴近身体，屈肘举起，缓慢伸展。',145,105,false],
['俯卧撑','胸部 · 肱三头肌','侧面拍摄全身。肩髋踝保持一线，屈肘下沉，推回起始位。',148,115,true],
['徒手深蹲','股四头肌 · 臀肌','侧面拍摄髋、膝、踝。脚跟稳住，屈髋屈膝，舒适深度后站起。',155,125,true],
['坐姿推肩','三角肌 · 肱三头肌','正面拍摄，手腕保持在肘上方。从屈肘位向上推，再控制下放。',105,60,false],
['侧平举','三角肌','正面拍摄髋、肩、肘。双臂从体侧抬起至接近肩高，缓慢回落。',155,110,false]]
function joint(a,b,c){
const x=a[0]-b[0],y=a[1]-b[1],u=c[0]-b[0],v=c[1]-b[1]
if(Math.min(Math.hypot(x,y),Math.hypot(u,v))<8)return NaN
return Math.acos(Math.max(-1,Math.min(1,(x*u+y*v)/Math.hypot(x,y)/Math.hypot(u,v))))*180/Math.PI
}
class Segment{
 constructor(id){this.id=id;this.reset()}
 reset(){this.state=0;this.last=null;this.x=null;this.label='回到起始位'}
 step(deg,t){
 if(!Number.isFinite(deg)){this.reset();this.label='调整机位';return}
 if(this.last!=null&&(t-this.last>.55||t<=this.last))this.reset()
 this.last=t
 let [,,,top,low,reverse]=plans[this.id],raw=this.id>=3?180-deg:deg
 let x=this.x=this.x===null?raw:.65*raw+.35*this.x
 if(!this.state&&x>=top){this.state=1;this.start=t;this.peak=x;this.label='准备'}
 if(this.state===1){
 if(x>=top){this.start=t;this.peak=x}
 if(x<top-7){this.state=2;this.min=x;this.turn=t;this.label=reverse?'下放':'发力'}
 }
 if(this.state>=2){
 if(t-this.start>15){this.reset();return}
 if(x<this.min){this.min=x;this.turn=t}
 if(x>this.min+6){this.state=3;this.label=reverse?'发力':'下放'}
 if(x>=top){
 const a=this.turn-this.start,b=t-this.turn,rom=this.peak-this.min,ok=this.min<=low&&a>.23&&b>.23&&a+b>=.8
 this.reset()
 if(ok)return {up:reverse?b:a,down:reverse?a:b,rom,angle:deg,t}
 this.label='幅度或时长不足，未计次'
 }
 }
 }
}
function median(v){return v.slice().sort((a,b)=>a-b)[Math.floor(v.length/2)]}
function trend(rows){
 if(rows.length<6)return null
 const m=(r,k)=>median(r.map(x=>k==='speed'?x.rom/x.up:x.rom)),a=rows.slice(0,3),b=rows.slice(-3)
 const loss=k=>Math.max(0,1-m(b,k)/m(a,k)),speed=loss('speed'),rom=loss('rom')
 const emg=b.every(x=>x.emg===true)
 return {speed,rom,emg,index:Math.round(Math.min(100,100*(.65*speed+.35*rom)))}
}
// Band-limited DTW on separately aligned concentric and eccentric trajectories.
function distance(a,b){
 const n=a.length,m=b.length
 let prev=Array(m+1).fill(Infinity);prev[0]=0
 for(let i=1;i<=n;i++){
  const row=Array(m+1).fill(Infinity)
  for(let j=1;j<=m;j++){
   if(Math.abs(i/n-j/m)>.25)continue
   row[j]=Math.abs(a[i-1]-b[j-1])+Math.min(prev[j],prev[j-1],row[j-1])
  }
  prev=row
 }
 return prev[m]/Math.max(n,m)
}
function phases(r,id){
 const reverse=id===1||id===2,cut=1000*(reverse?r.down:r.up)
 const a=[],b=[]
 for(const [ms,v] of r.trace||[])if(Number.isFinite(v))(ms<=cut?a:b).push(v)
 return reverse?[b,a]:[a,b]
}
function inspect(rows,id){
 const r=rows.at(-1)
 if(!r)return null
 const recent=rows.slice(-3),base=rows.slice(0,3)
 const bad=x=>x.q?.score>=.5
 const alerts=recent.filter(x=>!bad(x)&&x.emg===true).length
 const coverage=[2,3,4].map(k=>{
  const trace=r.trace||[]
  return trace.length>=4&&trace.filter(x=>Number.isFinite(x[k])).length>=trace.length*.8
 })
 const emg=bad(r)?'接触异常':r.emg==null||!coverage[0]?'未评估':alerts>=2?'反复提示':r.emg?'单次提示':'未触发'
 const drift=phases(r,id).map((p,k)=>{
  if(rows.length<4||p.length<4)return null
  const values=base.map(x=>phases(x,id)[k]).filter(x=>x.length>=4).map(x=>distance(p,x)).filter(Number.isFinite)
  return values.length===3?Math.round(median(values)):null
 })
 const t=trend(rows)
 const slower=t&&median(recent.map(x=>x.down))>1.2*median(base.map(x=>x.down))
 const pace=t?.speed>.2&&slower&&t.rom<.1
 const repeated=alerts>=2&&coverage[0]&&r.emg!=null
 const cue=bad(r)?'检查电极，暂停肌电判断':repeated&&(t?.speed>.2||t?.rom>.2)?'肌电与动作表现均有变化，暂停本组并确认用力感':repeated?'肌电反复提示，先休息并确认用力感':t?.rom>.2?'幅度缩小，暂停检查负荷':pace?'两个阶段都变慢，请确认是否主动控速':t?.speed>.2?'发力速度下降，建议休息后再评估':r.down<.8?'下放偏快，尝试平稳控制':null
 return {drift,emg,coverage,cue,pace}
}
// Image-plane screening only. Require a continuous 350 ms observation.
class PoseCoach{
 reset(){this.key=null;this.last=null}
 step(id,p,side,w,h,t){
  const point=i=>{
   const v=p[i]
   return v?.visibility>=.65&&v.x>=0&&v.x<=1&&v.y>=0&&v.y<=1?[v.x*w,v.y*h]:null
  }
  const ids=[[11,13,23],[11,23,27],[11,23,25],[11,13,15,12,14,16],[11,23,13,12,24,14]][id]
  const keys=id<3?ids.map(k=>k+side):ids
  const pts=keys.map(point)
  if(!pts.every(Boolean)){this.reset();return {text:'请让肩、髋和相关关节完整入镜'}}
  const [a,b,c,d,e,f]=pts
  const value=id===0?joint(b,a,c):id<3?joint(a,b,c):Math.abs(joint(a,b,c)-joint(d,e,f))
  if(!Number.isFinite(value)){this.reset();return {text:'请调整相机距离'}}
  const bad=[value>38,value<152,value<45,value>25,value>25][id]
  const label=['上臂与躯干夹角','肩髋踝夹角','躯干与大腿夹角','双肘角度差','双肩外展角度差'][id]
  const text=label+' '+Math.round(value)+'°'
  const key=id+'-'+side
  if(!bad){this.reset();return {text}}
  if(this.key!==key||t-this.last>250||t<this.last)this.since=t
  this.key=key;this.last=t
  if(t-this.since<350)return {text}
  const hint=['上臂偏离躯干，尝试稳定肘部','髋部偏离肩踝连线，检查躯干稳定性','髋部折叠较深，确认腰背舒适，别勉强下蹲','双肘角度差较大，正对镜头并放慢推举','两侧抬起角度不同，检查机位和同步性'][id]
  return {text:text+' · '+hint,marks:id<3?[b]:[b,e]}
 }
}
function personalCue(x,logs){
 if(['pain','tired'].includes(x.recovery))return '本次不再安排下一组。'
 const prev=logs.filter(y=>y.who===x.who&&y.id===x.id&&y.kg===x.kg&&y.time<x.time&&
  y.n===x.n&&Number.isFinite(y.rpe)&&y.rpe>=6&&y.rpe<=20).sort((a,b)=>b.time-a.time).slice(0,5)
 if(!Number.isFinite(x.rpe))return '记录组末用力感，方便比较同负重、同次数的训练。'
 if(prev.length<2)return '同条件历史不足两组，先积累个人参考。'
 const sorted=prev.map(y=>y.rpe).sort((a,b)=>a-b)
 const base=(sorted[Math.floor((sorted.length-1)/2)]+sorted[Math.floor(sorted.length/2)])/2
 return '最近 '+prev.length+' 组同条件用力感中位数 '+base+'，本组 '+x.rpe+'。'+
  (x.rpe>=17?'先结束本轮并恢复。':x.rpe-base>=2?'比平时更吃力，延长休息，暂缓加重。':'结合动作稳定性和恢复感受决定是否继续。')
}
function combine(vision,sensor){
 const labels=['间歇','发力','下放']
 if(!labels[sensor])return vision>0?'视觉判断 · '+labels[vision]:'等待动作'
 if(vision<1)return '臂带估计 · '+labels[sensor]+'，等待视觉确认'
 return vision===sensor?'视觉与臂带一致 · '+labels[vision]:'阶段暂不一致 · 请检查机位和臂带'
}
const api={inspect,distance,plans,joint,Segment,trend,PoseCoach,personalCue,combine}
if(typeof module!=='undefined')module.exports=api;else root.MotionLab=api
})(globalThis)
