(function(global){
function infer(input,model=global.Temporal){
 if(!model||input.length!==31||input.some(x=>x.length!==model.m.length||x.some(v=>!Number.isFinite(v))))return null
 let y=input.map(row=>row.map((v,i)=>Math.max(-6,Math.min(6,(v-model.m[i])/model.s[i]))))
 model.weights.forEach(([W,B],i)=>{
 const d=2**i,L=W[0][0].length
 const a=y
 y=a.slice((L-1)*d).map((_,t)=>W.map((kernel,j)=>{
 let n=B[j]
 for(let c=0;c<kernel.length;c++)for(let k=0;k<L;k++)n+=kernel[c][k]*a[t+k*d][c]
 return L===1?n:Math.max(0,n)
 }))
 })
 return y[0]
}
const mean=x=>x.reduce((s,v)=>s+v,0)/x.length
class Stream{
 constructor(){this.reset()}
 reset(){this.x=[];this.research=[];this.last=null;this.out=null;this.lastFlex=null;this.segments=null}
 update(s,wall=Date.now()){
 const kinds=['emg','imu','flex']
 if(!s||s.source!=='device'||s.config.emgFs!==500||s.config.imuFs!==100||s.config.flexFs!==50||s.config.flexUnit!=='adc'||kinds.some(k=>!Number.isFinite(s.last[k]?.arrival_wall)||wall-s.last[k].arrival_wall>650)){this.reset();return null}
 const t=Math.floor(Math.min(...kinds.map(k=>s.last[k].t_ms))/100)*100
 if(this.sid!==s.id||this.last>t||t-this.last>600){this.reset();this.sid=s.id}
 if(t===this.last)return this.out
 for(let h=this.last==null?t:this.last+100;h<=t;h+=100){
 const blocks=kinds.map(k=>s.range(k,h-100,h).filter(x=>x.t_ms<h))
 if(blocks.some((r,i)=>r.length!==[50,10,5][i]||!s.clean(r,kinds[i],h-100,h)||r.some(x=>x.warm||x.clipped))){this.reset();return null}
 const [e,g,f]=blocks,r=Math.sqrt(mean(e.map(x=>x.value*x.value))),v=['gx','gy','gz'].map(k=>mean(g.map(a=>a[k]))),w=Math.hypot(...v),a=mean(f.map(x=>x.value))
 // Keep the five-exercise model independent of the original curl stream.
 const segments=blocks.map(b=>b[0].segment)
 if(this.segments&&segments.some((s,i)=>s!==this.segments[i]))this.reset()
 this.segments=segments
 let probe=null
 if(global.ResearchTCN&&s.config.mechanicalKind==='strain'){
   const mav=mean(e.map(x=>Math.abs(x.value)))
   const zcr=mean(e.slice(1).map((x,i)=>Number(e[i].value*x.value<0)))
   const speedRms=Math.sqrt(mean(g.map(x=>x.gx**2+x.gy**2+x.gz**2)))
   const acc=['ax','ay','az'].map(k=>mean(g.map(x=>x[k])))
   const delta=(a-(this.lastFlex??a))/10000
   this.research.push([Math.log1p(r),Math.log1p(mav),zcr,...v,w,speedRms,...acc,a,delta])
   if(this.research.length>31)this.research.shift()
   probe=infer(this.research,global.ResearchTCN)
 }else this.research=[]
 this.x.push([Math.log1p(r),...v,w,(a-(this.lastFlex??a))/10000]);this.lastFlex=a
 if(this.x.length>31)this.x.shift()
 const z=infer(this.x)
 this.out={ms:h,rms:Math.round(r),speed:+(w*180/Math.PI).toFixed(1),flex:Math.round(a),phase:z?z.indexOf(Math.max(...z)):null}
 this.out.researchPhase=probe?probe.indexOf(Math.max(...probe)):null
 this.last=h
 }
 return this.out
 }
}
global.PhaseNet={infer,Stream}
})(globalThis)
