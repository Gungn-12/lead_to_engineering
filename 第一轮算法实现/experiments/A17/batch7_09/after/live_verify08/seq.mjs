import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const url=n=>pathToFileURL(process.cwd()+'/deployment/src/'+n+'.mjs');
const {decodeLine,ShadowSession,loadModel}=await import(url('index'));
const {crc16Ccitt}=await import(url('smb1'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function check(shift,delta,cut,swap) {
 const sh=new ShadowSession({model,calibration:null}),boxes=[],events=[],seq=[];
 const order=Array.from({length:cut+2},(_,i)=>i);
 if(swap)[order[cut-1],order[cut]]=[cut,cut-1];
 for(const [i,j] of order.entries()){
   const b=Buffer.from(lines[j].trim().slice(5),'base64');
   for(const [index,pos] of [16,20,24].entries()) b.writeUInt32LE((b.readUInt32LE(pos)+shift[index])>>>0,pos);
   if(j>=cut)b.writeBigUInt64LE(b.readBigUInt64LE(28)+BigInt(delta*1000),28);
   b.writeUInt16LE(crc16Ccitt(b,b.length-2),b.length-2);
   const line='SMB1:'+b.toString('base64');
   const d=decodeLine(line);
   if(j>=cut-1)seq.push([j,d.seq,d.t0_us]);
   const res=sh.processBlock(line,{arrivalMs:1000+(i+1)*100});
   boxes.push(...res.boxes.map(q=>[q.box_index,q.status,q.segment_id,q.available_at_ms]));
   events.push(...res.candidates)
 }
 const end=sh.finalizeSet();events.push(...end.candidates)
 return {seq,boxCount:boxes.length,boxes:boxes.slice(-4),events:events.map(e=>[e.start_ms,e.end_ms,e.status]),watermark:end.watermark_ms};
}
const results=[];
for (let cut of [51,52])for(let shift of [[0,0,0],[50,0,0],[0,10,0],[50,10,5],[2**32-cut*50,0,0],...[Math.ceil(2**32/50)-cut].map(n=>[50*n,10*n,5*n])])for(let delta of [-5,1000,0]){
 const ordered=check(shift,delta,cut,false),swapped=check(shift,delta,cut,true);
 results.push({cut,shift,delta,ordered,swapped,equal_candidates:JSON.stringify(ordered.events)===JSON.stringify(swapped.events)})
}
console.log(JSON.stringify(results,null,2));
