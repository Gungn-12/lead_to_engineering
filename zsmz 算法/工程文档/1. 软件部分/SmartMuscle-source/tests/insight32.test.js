const test=require('node:test'),assert=require('node:assert/strict')
const {inspect}=require('../assets/studio/motion.js')
const rep={up:1,down:1,rom:90,trace:Array.from({length:20},(_,i)=>[i*100,Math.abs(i-10)*8,1,2,3])}
const three=x=>[x,x,x]
const run=x=>inspect([...three(rep),...three(x)],0)
test('constant trajectory aligns',()=>assert.deepEqual(run(rep).drift,[0,0]))
test('reverse order of descent on squat',()=>{
 const diff={...rep,trace:rep.trace.map(([ms,x])=>[ms,x+(ms<=1000?10:0)])}
 const [up,down]=inspect([...three(rep),diff],2).drift; assert.equal(up,0); assert.ok(down>0 && down<=10)
})
test('both phases slower triggers tempo check',()=>assert.equal(run({...rep,up:1.5,down:1.5}).pace,true))
test('bad electrode overrides alerts',()=>assert.equal(run({...rep,q:{score:.7},emg:true}).emg,'接触异常'))
test('missing stream cannot give fused warning',()=>assert.equal(run({...rep,trace:[],emg:true}).cue,null))
test('combined cue requires decline and repeated EMG alerts',()=>assert.match(run({...rep,emg:true,up:1.6}).cue,/均有变化/))
