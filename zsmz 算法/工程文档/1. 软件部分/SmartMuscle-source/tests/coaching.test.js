const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs')
const c=require('../assets/studio/coaching.js')
require('../assets/studio/pose-weights.js')
const row={rom:100,up:1,down:2,q:{rms:20,score:.1,flex:100},mdf:80}
const x={time:100,who:'A',sessionKey:1,id:0,kg:4,n:8,goal:8,index:10,rpe:12,rows:Array(8).fill(row)}
const y={...x,time:200,sessionKey:2}
test('progression requires two completed stable sessions',()=>{
 assert.equal(c.plan([x,y],'A',0,300).reps,9)
 assert.equal(c.plan([x,{...y,plannedSets:2}],'A',0,300).reps,8)
 assert.ok(c.plan([x,{...y,recovery:'pain'}],'A',0,300).blocked)
 assert.equal(c.plan([x,{...y,rpe:16}],'A',0,300).rest,150)
})
test('profile and time filters exclude other users and future records',()=>{
 const out=c.summary([x,y,{...x,who:'B'},{...x,time:999}],'A',0,7,300)
 assert.equal(out.volume,64);assert.equal(out.rms,20);assert.equal(out.mdf,80)
 assert.equal(c.summary([x],'B',0,7,300).rms,null)
 assert.equal(c.compare([x,y],'B',0,4,3,row),'')
 assert.match(c.compare([x,y],'A',0,4,3,row),/100%/)
})
test('poor contact, missing quality or flat flex suppress the armband phase',()=>{
 for(const q of [null,{score:.7,flex:10},{score:.1,flex:0}])assert.equal(c.gate({researchPhase:2},q).phase,null)
 assert.equal(c.gate({researchPhase:2},row.q).phase,2)
 assert.equal(c.probability([],PoseWeights.bicep),null)
})
test('combined decline has priority and bad EMG cannot affect frequency',()=>{
 const bad={...row,rom:60,up:2,q:{score:.9}}
 const result=c.feedback([row,row,row,bad,bad])
 assert.match(result.cue,/结束/);assert.equal(result.mdf,null)
})
for(const kind of ['bicep','squat'])test('public split inference '+kind,{skip:!process.env.POSE_DATA},()=>{
 const m=PoseWeights[kind],lines=fs.readFileSync(process.env.POSE_DATA+'/'+kind+'_test.csv','utf8').trim().split(/\r?\n/).slice(1)
 let usable=0,correct=0
 for(const line of lines){
  const [label,...v]=line.split(','),p=[]
  const order=kind==='bicep'?[0,11,12,14,13,16,15,23,24]:[0,11,12,23,24,25,26,27,28]
  order.forEach((j,i)=>p[j]={x:+v[4*i],y:+v[4*i+1],visibility:+v[4*i+3]})
  const prob=c.probability(p,m)
  if(prob==null||Math.abs(prob-.5)<.35)continue
  usable++
  if((prob>.5)===(label===(kind==='bicep'?'L':'down')))correct++
 }
 console.log(kind,'accepted',usable,'total',lines.length,'correct',correct)
 assert.ok(usable>0&&correct/usable>.8)
})
