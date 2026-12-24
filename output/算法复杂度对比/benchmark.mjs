// 在此仓库内用 node benchmark.mjs 执行。只读，标准输出为 JSON。
// 测量单一三路模型。预先生成输入，不计入采集、特征、状态机、相机或 UI 时间。
import fs from 'node:fs'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
import {loadModel} from '../../第一轮算法实现/deployment/src/model.mjs'
import {buildBaseFeatures,buildCausalWindowFeatures} from '../../第一轮算法实现/deployment/src/detection_features.mjs'
const root=fileURLToPath(new URL('../../',import.meta.url))
const z=root+'zsmz 算法/工程文档/1. 软件部分/SmartMuscle-source/assets/studio/'
for(const name of ['research-tcn','phase-net']) await import(new URL(name+'.js', 'file://'+z))
const path=root+'第一轮算法实现/models/bundles/a08_causal_streaming_emg_imu_flex'
const rf=loadModel(path), tcn=globalThis.ResearchTCN
const dir=root+'05_训练数据与评估/五动作成品数据与评估/右大臂五动作训练记录/五动作_时序与标签/'
const exercises=['curl','bench','fly','shoulder_press','lateral_raise']
function prepare(id){
  const raw={}, data={}, sizes={emg:50,imu:10,flex:5}
  for(const [name,n] of Object.entries(sizes)){
    const lines=fs.readFileSync(dir+id+'/SIM01/'+name+'.csv','utf8').trim().split(/\r?\n/).slice(1)
    assert.equal(lines.length,3600*n)
    raw[name]=[]
    data[name]=lines.map((line,i)=>{
      const [t_ms,...row]=line.split(',').map(Number)
      assert.equal(t_ms,i*100/n)
      raw[name].push(name==='imu'?row:row[0])
      const [x,ay,az,gx,gy,gz]=row
      return {t_ms,value:x,ax:x,ay,az,gx,gy,gz,segment:0}
    })
  }
  const X=buildCausalWindowFeatures(buildBaseFeatures(raw).base,'emg_imu_flex')
  const stream=new PhaseNet.Stream(), last={}, W=[]
  const session={id,source:'device',config:{emgFs:500,imuFs:100,flexFs:50,flexUnit:'adc',mechanicalKind:'strain'},
    last,clean:()=>true,range:(k,a,b)=>data[k].slice(a*sizes[k]/100,b*sizes[k]/100)}
  for(let i=0;i<X.length;i++){
    const time=(i+1)*100
    for(const name of Object.keys(sizes))last[name]={arrival_wall:time,t_ms:time}
    stream.update(session,time)
    W.push(stream.research.slice())
    assert.equal(W[i].length,Math.min(i+1,31))
  }
  return {X,W}
}
// 独立验证原型。每个卷积层仅保留下一步所需的输入历史，换场或断流需清空。
function newCache(){
  const layers=tcn.weights.map(([w,b],i)=>{
    const dil=2**i, width=w[0][0].length, history=1+(width-1)*dil
    return {w,b,dil,width,history,buf:Array.from({length:history},()=>new Float64Array(w[0].length)),out:new Float64Array(b.length)}
  })
  let step=0
  const input=new Float64Array(tcn.m.length)
  return function push(row){
    if(!row||row.length!==input.length||row.some(x=>!Number.isFinite(x))) throw Error('invalid input')
    for(let i=0;i<row.length;i++)input[i]=Math.max(-6,Math.min(6,(row[i]-tcn.m[i])/tcn.s[i]))
    let v=input
    for(const {w,b,dil,width,history,buf,out} of layers){
      const pos=step%history
      buf[pos].set(v)
      const first=buf[(pos+1)%history],middle=buf[(pos+1+dil)%history],latest=buf[pos]
      for(let j=0;j<w.length;j++){
        let s=b[j]
        for(let k=0;k<w[j].length;k++){
          const a=w[j][k]
          if(width===1)s+=a[0]*latest[k]
          else {s+=a[0]*first[k];s+=a[1]*middle[k];s+=a[2]*latest[k]}
        }
        out[j]=width===1?s:Math.max(0,s)
      }
      v=out
    }
    return ++step>=31?v:null
  }
}
let nodes=0,maxDepth=0,totalTests=0,maxTests=0,checked=0,maxErr=0,changed=0
for(const t of rf.forest.trees){
  nodes+=t.n_nodes
  function depth(k){return t.children_left[k]<0?0:1+Math.max(depth(t.children_left[k]),depth(t.children_right[k]))}
  maxDepth=Math.max(maxDepth,depth(0))
}
const sets=exercises.map(prepare)
const argmax=x=>x.indexOf(Math.max(...x))
for(const {X,W} of sets){
  const push=newCache()
  for(let i=0;i<W.length;i++){
    const fast=push(W[i].at(-1))
    if(i<30){assert.equal(fast,null);continue}
    const ref=PhaseNet.infer(W[i],tcn)
    maxErr=Math.max(maxErr,...ref.map((v,k)=>Math.abs(v-fast[k])))
    changed+=Number(argmax(fast)!==argmax(ref));checked++
    if(i<50)continue
    let tests=0
    for(const t of rf.forest.trees){
      let k=0
      while(t.children_left[k]>=0){
        tests++
        k=X[i][t.feature[k]]<=t.threshold[k]?t.children_left[k]:t.children_right[k]
      }
    }
    totalTests+=tests;maxTests=Math.max(maxTests,tests)
  }
}
assert.ok(maxErr<1e-9 && changed===0)
let params=0,fullMAC=0,cachedMAC=0,len=31
for(const [i,[w,b]] of tcn.weights.entries()){
  const n=w.length*w[0].length*w[0][0].length
  len-=(w[0][0].length-1)*2**i
  params+=n+b.length;cachedMAC+=n;fullMAC+=n*len
}
const n=sets.length*(3600-50), rounds=7, times={A08:[],TCN:[],cached:[]}
let sum=0
for(let r=-2;r<rounds;r++){
  const names=Object.keys(times)
  for(let j=0;j<3;j++){
    const name=names[(j+r+3)%3]
    let elapsed=0
    for(const {X,W} of sets){
      const push=newCache()
      for(let i=0;i<50;i++)push(W[i].at(-1))
      const t=performance.now()
      if(name==='A08')for(let i=50;i<X.length;i++)sum+=rf.positiveProbability([X[i]])[0]
      if(name==='TCN')for(let i=50;i<X.length;i++)sum+=PhaseNet.infer(W[i],tcn)[0]
      if(name==='cached')for(let i=50;i<X.length;i++)sum+=push(W[i].at(-1))[0]
      elapsed+=performance.now()-t
    }
    if(r>=0)times[name].push(1000*elapsed/n)
  }
}
assert.ok(Number.isFinite(sum))
const us=Object.fromEntries(Object.entries(times).map(([k,v])=>[k,v.slice().sort((a,b)=>a-b)[Math.floor(rounds/2)]]))
console.log(JSON.stringify({node:process.version,arch:process.arch,platform:process.platform,exercises,subject:'SIM01',n,rounds,
 A08:{nodes,trees:rf.forest.n_trees,maxDepth,meanTests:totalTests/n,maxTests,bytes:fs.statSync(path+'/forest.json').size},
 TCN:{params,fullMAC,cachedMAC,bytes:fs.statSync(z+'research-tcn.js').size},
 parity:{checked,maxErr,changed},medianBatchMeanUs:us,roundMeanUs:times},null,2))
