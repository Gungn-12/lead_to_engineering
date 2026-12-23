const test=require('node:test'),a=require('node:assert/strict'),{Segment,trend,joint}=require('../assets/studio/motion.js')
for(let id=0;id<5;id++)test('完整周期、遮挡、半程 '+id,()=>{
 const seg=new Segment(id),start=[165,166,170,65,10][id],end=[57,85,90,165,88][id]
 let t=0
 function pass(from,to,n=22){let out=[];for(let i=0;i<=n;i++){t+=.05;let r=seg.step(from+(to-from)*i/n,t);if(r)out.push(r)}return out}
 pass(start,end);seg.step(NaN,t);a.equal(pass(end,start).length,0)
 pass(start,start+(end-start)*.25);a.equal(pass(start+(end-start)*.25,start).length,0)
 pass(start,end);let out=pass(end,start,40);a.equal(out.length,1)
 a.equal(out[0].up>out[0].down,[1,2].includes(id))
})
test('趋势至少6次，肌电独立判断',()=>{
 const x=Array(3).fill({rom:90,up:1})
 a.equal(trend(x),null);a.equal(trend([...x,...x]).index,0)
 const t=trend([...x,...Array(3).fill({rom:90,up:2,emg:true})]);a.equal(t.index,33);a.equal(t.emg,true)
})
test('角度',()=>a.equal(joint([0,10],[0,0],[10,0]),90))
