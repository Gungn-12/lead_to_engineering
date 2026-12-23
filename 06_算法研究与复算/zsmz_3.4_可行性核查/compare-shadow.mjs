import fs from 'node:fs'
import {ShadowSession} from '../../第一轮算法实现/deployment/src/shadow_session.mjs'
import {loadModel} from '../../第一轮算法实现/deployment/src/model.mjs'
import {fileURLToPath} from 'node:url'
const root = fileURLToPath(new URL('../../', import.meta.url))
const models = Object.fromEntries(['emg_imu','emg_imu_flex'].map(k=>[k,loadModel(root+'第一轮算法实现/models/bundles/a08_causal_streaming_'+k)]))
console.log('log,mode,packets,decode_errors,emitted_records,pre_stream_empty,warmup,scored_bins,error')
for(const suffix of ['20261119_100942','20261120_021251','20261120_023548','20261120_023937','20261120_025034','20261120_025124']){
  const name='verify_'+suffix+'.log'
  const lines=fs.readFileSync(root+'工程文档/0. 电路板调通部分/'+name,'utf8').split(/\r?\n/)
  for(const calibration of [null,{use_flex:true,flex_polarity:1}]){
    // The forced gate is a timing diagnostic only. No physical calibration is inferred.
    const s = new ShadowSession({models,sessionId:'bench',calibration})
    let bins=0,scored=0,empty=0,warmup=0,error=''
    try{
      for(const line of lines){
        const m=line.match(/^(\d+\.\d+)\s+(SMB1:.*)$/)
        if(!m)continue
        const step=s.processBlock(m[2],{arrivalMs:1000*Number(m[1])})
        if(!bins)empty=step.boxes.filter(b=>b.status==='unavailable').length
        warmup+=step.boxes.filter(b=>b.status==='warmup').length
        bins+=step.boxes.length
        scored+=step.boxes.filter(b=>Number.isFinite(b.probability)).length
      }
    }catch(e){error=e.code||e.message}
    console.log([name,s.mode,s.stats.blocksDecoded,s.stats.decodeErrors,bins,empty,warmup,scored,error].join(','))
  }
}
