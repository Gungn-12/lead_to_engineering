import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const url=n=>pathToFileURL(process.cwd()+'/deployment/src/'+n+'.mjs');
const {decodeLine,ShadowSession,loadModel}=await import(url('index'));
const {crc16Ccitt}=await import(url('smb1'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function run(delta,arrival,swap,offset,cut=52){
 const sh=new ShadowSession({model,calibration:null}),steps=[];
 const order=Array.from({length:cut+3},(_,i)=>i);
 if(swap)[order[cut-1],order[cut]]=[cut,cut-1];
 for(const [i,j] of order.entries()){
   let b=Buffer.from(lines[j].trim().slice(5),'base64');
   b.writeBigUInt64LE(b.readBigUInt64LE(28)+BigInt(((j>0?offset:0)+(j>=cut?delta:0))*1000),28);
   b.writeUInt16LE(crc16Ccitt(b,b.length-2),b.length-2);
   const line='SMB1:'+b.toString('base64');
   const d=decodeLine(line);
   if(d.warnings.length) throw Error('decode warnings');
   const arrivalMs=arrival(i);
   const res=sh.processBlock(line,{arrivalMs});
   if(i>=cut-2)steps.push({i,j,arrivalMs,watermark:res.watermark_ms,available:res.available_at_ms,boxes:res.boxes.map(q=>[q.box_index,q.status,q.segment_id,q.available_at_ms]),events:res.candidates});
 }
 const flush=sh.finalizeSet().candidates;
 return {offset,delta,swap,steps,flush};
}
// Vary the interruption point, offset and rollback with ordered and delayed release.
// Record actual evidence timing and verify that the interrupted event survives.
const rows=[];
for (const cut of [52,53,54,55]) for (const offset of [0,1000]) for (const delta of [-1700,-710,-111,0,470])
for(const swap of [false,true]) for(const [mode,fn] of Object.entries({
 absent:i=>null,steady:i=>75*(i+1),uneven:i=>3500+Math.floor(i/4)*436+[0,17,143,363][i%4]
})){
 const t=run(delta,fn,swap,offset,cut);
 const events=t.steps.flatMap(s=>s.events.filter(e=>e.status==='interrupted').map(e=>({
  start:e.start_ms,end:e.end_ms,at:e.event_time_ms,onset:e.onset_available_at_ms,arrival:s.arrivalMs,available:e.available_at_ms,
  ok:e.event_time_ms===e.start_ms && e.start_ms<e.end_ms && Number.isFinite(e.available_at_ms) && e.available_at_ms>=Math.max(e.event_time_ms,e.end_ms,e.onset_available_at_ms,s.arrivalMs??0)
 })));
 rows.push({mode,cut,offset,delta,swap,events,valid:events.length===(delta===0?0:1) && events.every(e=>e.ok)});
}
const failed=rows.filter(v=>!v.valid);
console.log(JSON.stringify({n:rows.length,interrupts:rows.flatMap(x=>x.events).length,failed:failed.length,rows},null,2));
process.exitCode=Number(failed.length>0);
