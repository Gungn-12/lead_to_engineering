const test = require('node:test')
const assert = require('node:assert/strict')
const path = require('node:path')
const fs = require('node:fs')
require('../assets/studio/temporal.js')
require('../assets/studio/research-tcn.js')
require('../assets/studio/phase-net.js')
const fixture = require('../../../../06_算法研究与复算/SmartMuscle-Net/results/validation/parity.json')

test('31-bin WebView logits agree with PyTorch after warmup', () => {
  let maxError=0
  for(let i=30;i<fixture.x.length;i++){
    const got=PhaseNet.infer(fixture.x.slice(i-30,i+1),ResearchTCN)
    got.forEach((v,k)=>{maxError=Math.max(maxError,Math.abs(v-fixture.logits[i][k]))})
  }
  console.log('Maximum logit error',maxError)
  assert.ok(maxError<0.0001)
})

function device(){
  return {
    id:'A',source:'device',config:{emgFs:500,imuFs:100,flexFs:50,flexUnit:'adc',mechanicalKind:'strain'},
    last:{}, clean:()=>true, segment:0,
    tick(t){for(const k of ['emg','imu','flex'])this.last[k]={arrival_wall:t,t_ms:t}},
    range(k,a){
      const n={emg:50,imu:10,flex:5}[k]
      return Array.from({length:n},(_,i)=>({t_ms:a+i*100/n,segment:this.segment,
        value:k==='flex'?24000:3,ax:0,ay:1,az:9,gx:0,gy:0.1,gz:0}))
    }
  }
}

test('stream suppresses partial, stale, discontinuous, FMG and replay data',()=>{
  const s=device(), stream=new PhaseNet.Stream()
  for(let t=100;t<=3100;t+=100){
    s.tick(t)
    const d=stream.update(s,t)
    assert.equal(Number.isInteger(d.researchPhase),t===3100)
  }
  s.segment++
  s.tick(3200)
  assert.equal(stream.update(s,3200).researchPhase,null)
  assert.equal(stream.update(s,4000),null)
  s.config.mechanicalKind='fmg'
  for(let t=4100;t<=7300;t+=100){
    s.tick(t)
    assert.equal(stream.update(s,t).researchPhase,null)
  }
  s.source='replay'
  assert.equal(stream.update(s,7300),null)
})

const repo=process.env.SMARTMUSCLE_REPO || path.resolve(__dirname,'../../../..')
const raw=path.join(repo,'05_训练数据与评估/五动作成品数据与评估/右大臂五动作训练记录/五动作_时序与标签/curl/SIM01')
test('raw CSV replay matches Python features and phases', {skip:!fs.existsSync(raw)},()=>{
  const s=device(), stream=new PhaseNet.Stream(), data={}
  for(const [k,n] of Object.entries({emg:50,imu:10,flex:5})){
    data[k]=fs.readFileSync(path.join(raw,k+'.csv'),'utf8').split(/\r?\n/).slice(1+328*n,1+400*n)
      .map(line=>{
        const [t_ms,x,ay,az,gx,gy,gz]=line.split(',').map(Number)
        return {t_ms,value:x,ax:x,ay,az,gx,gy,gz,segment:0}
      })
  }
  s.range=(k,a,b)=>data[k].filter(v=>v.t_ms>=a&&v.t_ms<b)
  for(let i=0;i<72;i++){
    const t=(329+i)*100
    s.tick(t)
    const result=stream.update(s,t)
    const row=stream.research.at(-1)
    // The initial flex delta needs the previous bin, which a cold start lacks.
    if(i>0)row.forEach((v,k)=>assert.ok(Math.abs(v-fixture.x[i][k])<1e-5*Math.max(1,Math.abs(v))))
    if(i>=31){
      const z=fixture.logits[i]
      assert.equal(result.researchPhase,z.indexOf(Math.max(...z)))
    }
  }
})
