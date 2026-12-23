(function(root){
function predict(x,forest){
 if(x.length!==9||!x.every(Number.isFinite))return null
 let v=0
 for(let n of forest){
 while(Array.isArray(n))n=Math.fround(x[n[0]])<=n[1]?n[2]:n[3]
 v+=n
 }
 return v/forest.length
}
const avg=a=>a.reduce((x,y)=>x+y,0)/a.length
const sd=a=>{const m=avg(a);return Math.sqrt(avg(a.map(x=>(x-m)**2)))}
const diff=a=>a.slice(1).map((v,i)=>v-a[i])
function read(s,duration,now=Date.now()){
 if(!s||s.source!=='device'||s.config.emgFs!==500||s.config.flexFs!==50||s.config.imuFs!==100||s.config.flexUnit!=='adc'||duration>15)return null
 const channels=['emg','imu','flex']
 if(channels.some(k=>!Number.isFinite(s.last[k]?.arrival_wall)||now-s.last[k].arrival_wall>700))return null
 const end=Math.min(...channels.map(k=>s.last[k].t_ms)),start=end-duration*1000
 if(s.cursor-end>250)return null
 const blocks=channels.map(k=>s.range(k,start,end))
 if(blocks.some((r,i)=>!s.clean(r,channels[i],start,end)||r.some(v=>v.clipped||v.warm)))return null
 const [e,m,f]=blocks,raw=e.map(v=>v.value),mu=avg(raw),x=raw.map(v=>v-mu),rms=sd(x)
 if(x.length<100||rms<1e-6)return null
 let sm=[],sum=0
 for(let i=0;i<x.length;i++){sum+=x[i]-(i>=25?x[i-25]:0);if(i>=24)sm.push(sum/25)}
 const acc=m.slice(1).map((v,i)=>Math.hypot(v.ax-m[i].ax,v.ay-m[i].ay,v.az-m[i].az)),y=f.map(v=>v.value)
 const score=predict([rms,Math.max(...x.map(Math.abs)),Math.max(...sm.map(Math.abs))/rms,sd(sm)/rms,sd(diff(x))/rms,Math.max(...acc),avg(acc),Math.max(...y)-Math.min(...y),Math.max(...diff(y).map(Math.abs))],root.Trained.forest)
 if(score===null)return null
 return {score,rms,peak:Math.max(...m.map(v=>Math.hypot(v.gx,v.gy,v.gz))),flex:Math.max(...y)-Math.min(...y),end}
}
const api={predict,read}
if(typeof module!=='undefined')module.exports=api;else root.SMQuality=api
})(globalThis)
