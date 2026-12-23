const test=require('node:test'),assert=require('node:assert/strict')
const {PoseCoach,personalCue}=require('../assets/studio/motion.js')
test('phase agreement and recovery guard',()=>{
 const {combine}=require('../assets/studio/motion.js')
 assert.match(combine(1,1),/一致/)
 assert.match(combine(2,1),/暂不一致/)
 assert.match(combine(1,null),/视觉判断/)
 assert.match(combine(-1,2),/等待视觉/)
 assert.match(personalCue({recovery:'pain'},[]),/不再安排/)
})
for(let id=0;id<5;id++)test('pose visibility and persistence '+id,()=>{
 const p=[]
 for(const [i,x,y] of [[11,.3,.2],[13,.5,.2],[15,.5,.4],[23,.3,.6],[25,.4,.3],[27,.6,.6],
 [12,.7,.2],[14,.7,.4],[16,.7,.6],[24,.7,.6]])p[i]={x,y,visibility:1}
 const coach=new PoseCoach(),step=t=>coach.step(id,p,0,500,500,t)
 assert.ok(!step(0).marks);step(200);assert.ok(step(400).marks)
 p[11].visibility=.1;assert.ok(!step(420).marks)
 p[11].visibility=1;assert.ok(!step(450).marks)
})
test('personal reference excludes other people, loads and future entries',()=>{
 const x={who:'a',id:0,n:10,kg:3,time:100,rpe:16}
 const prev={...x,time:80,rpe:12}
 const cue=personalCue(x,[prev,{...prev,rpe:14},{...prev,who:'b'},{...prev,kg:5},x])
 assert.match(cue,/中位数 13/);assert.match(cue,/暂缓加重/)
})
