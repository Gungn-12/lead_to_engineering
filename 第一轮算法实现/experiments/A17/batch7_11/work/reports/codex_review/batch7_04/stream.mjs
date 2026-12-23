// From 第一轮算法实现, read-only 7B replay. Packet and box numbers are zero based.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const {decodeLine,ShadowSession,loadModel}=await import(pathToFileURL(process.cwd()+'/deployment/src/index.mjs'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function run({omit=false,reverse=false,jump=true,flex=false}={}){
 const sh=new ShadowSession({model,calibration:null}),boxes=[],order=flex?[0,1,2]:[0,1,2,3,4,5,...(reverse?[7,6]:[6,7]),8];
 for (const [i,j] of order.entries()){
  const b=decodeLine(lines[j]);
  if(omit&&j===1) delete b.channels.emg;
  if(jump&&j>=7){b.t0_us+=1e6;for (const c of Object.values(b.channels)) c.t0_us+=1e6;}
  if(flex&&j===2)b.channels.flex.t0_us=0;
  const rec=sh.processBlock(b,{arrivalMs:(i+1)*100+1000});
  boxes.push(...rec.boxes.map(b=>[b.box_index,b.status,b.segment_id]));
 }
 const ingest=Object.fromEntries(['emg','imu','flex'].map(k=>[k,sh.ingest.currentCoverage(k)?.coverage_right_ms]));
 const detector=sh.detector.snapshot().coverage;
 const end=sh.finalizeSet();
 return {order,boxes,ingest,detector,watermark:end.watermark_ms,gaps:end.gap_count,has_gaps:end.has_gaps,pending:end.ingest_pending_remaining};
}
const out={};
for (const omit of [false,true])for(const reverse of [false,true])
 out[(omit?'emgGap':'control')+(reverse?'Reversed':'Ordered')]=run({omit,reverse});
out.flexReset=run({flex:true});
console.log(JSON.stringify(out,null,2));
