// From 第一轮算法实现, read-only 7B replay. Packet and box numbers are zero based.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const {decodeLine,ShadowSession,loadModel}=await import(pathToFileURL(process.cwd()+'/deployment/src/index.mjs'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function one(cut,jumpMs,rev,omit){
  const sh=new ShadowSession({model,calibration:null}), boxes=[],events=[];
  const order=Array.from({length:cut+2},(_,i)=>i);
  if(rev) [order[cut-1],order[cut]]=[cut,cut-1];
  try{
    for(const [i,j] of order.entries()){
      const b=decodeLine(lines[j]);
      for(const c of Object.values(b.channels)) c.seq_start=(c.seq_start+85899295*c.fs_hz/10)>>>0;
      if(j===0&&omit)delete b.channels[omit];
      if(j>=cut){ b.t0_us+=1000*jumpMs;for(const c of Object.values(b.channels))c.t0_us+=1000*jumpMs; }
      const res=sh.processBlock(b,{arrivalMs:1000+(i+1)*100});
      boxes.push(...res.boxes.map(b=>[b.box_index,b.status,b.segment_id]));
      events.push(...res.candidates);
    }
    const end=sh.finalizeSet();events.push(...end.candidates);
    return {count:boxes.length,boxes:boxes.slice(-5),events:events.map(e=>[e.start_ms,e.end_ms,e.status]),watermark:end.watermark_ms,ingest:sh.ingest.currentCoverage('emg').coverage_right_ms,detector:sh.detector.snapshot().coverage.emg};
  }catch(e){return {error:String(e),boxes:boxes.slice(-5)}}
}
const out=[];
for(const cut of [7,51,52])for(const omit of [null,'emg','imu'])for(const delta of [1000,0,-5,-100,-cut*100]){
 const ordered=one(cut,delta,false,omit),reversed=one(cut,delta,true,omit);
 out.push({cut,omit,delta,ordered,reversed,ok:!ordered.error&&!reversed.error&&JSON.stringify(ordered)===JSON.stringify(reversed)});
}
console.log(JSON.stringify(out,null,2));
