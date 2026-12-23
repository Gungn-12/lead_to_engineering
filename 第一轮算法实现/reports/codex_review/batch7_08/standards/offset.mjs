import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const {decodeLine,ShadowSession,loadModel}=await import(pathToFileURL(process.cwd()+'/deployment/src/index.mjs'));
const {crc16Ccitt}=await import(pathToFileURL(process.cwd()+'/deployment/src/smb1.mjs'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function test(offset,cut,delta,rev){
 const sh=new ShadowSession({model,calibration:null}), order=Array.from({length:cut+2},(_,i)=>i);
 if(rev) [order[cut-1],order[cut]]=[cut,cut-1];
 const events=[],boxes=[];
 for(const [i,j] of order.entries()){
  const raw=Buffer.from(lines[j].slice(5),'base64');
  raw.writeUInt32LE((raw.readUInt32LE(16)+offset)>>>0,16);
  if(j>=cut)raw.writeBigUInt64LE(raw.readBigUInt64LE(28)+BigInt(1000*delta),28);
  raw.writeUInt16LE(crc16Ccitt(raw,raw.length-2),raw.length-2);
  const x=decodeLine('SMB1:'+raw.toString('base64'));
  const y=sh.processBlock(x,{arrivalMs:1000+(i+1)*100});
  events.push(...y.candidates);boxes.push(...y.boxes.map(b=>[b.box_index,b.status,b.segment_id]));
 }
 const end=sh.finalizeSet();events.push(...end.candidates);
 return {events:events.map(e=>[e.start_ms,e.end_ms,e.status]),watermark:end.watermark_ms,boxes:boxes.slice(-4)};
}
for(const offset of [0,1,50,4294964746])for(const cut of [51])for(const delta of [0,-5,1000])console.log(JSON.stringify({offset,cut,delta,ordered:test(offset,cut,delta,false),reversed:test(offset,cut,delta,true)}));
