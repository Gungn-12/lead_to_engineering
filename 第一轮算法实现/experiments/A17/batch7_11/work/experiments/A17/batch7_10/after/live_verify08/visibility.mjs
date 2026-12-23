import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const url=n=>pathToFileURL(process.cwd()+'/deployment/src/'+n+'.mjs');
const {decodeLine,ShadowSession,loadModel}=await import(url('index'));
const {crc16Ccitt}=await import(url('smb1'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function check({initial=100,missing=true,cut=52,delta=0,swap=false}) {
 const sh=new ShadowSession({model,calibration:null}),steps=[];
 const order=Array.from({length:cut+3},(_,i)=>i);
 if(swap)[order[cut-1],order[cut]]=[cut,cut-1];
 for(const [i,j] of order.entries()){
   let b=Buffer.from(lines[j].trim().slice(5),'base64');
   if(missing && j===0) {b[1]&=~1;b.writeUInt16LE(0,2);b=Buffer.concat([b.subarray(0,48),b.subarray(248)]);}
   b.writeBigUInt64LE(b.readBigUInt64LE(28)+BigInt((j>0?initial:0)*1000+(j>=cut?delta*1000:0)),28);
   b.writeUInt16LE(crc16Ccitt(b,b.length-2),b.length-2);
   const line='SMB1:'+b.toString('base64');
   const d=decodeLine(line);
   if(d.warnings.length) throw Error('warnings');
   const arrivalMs=2500+(i+1)*100;
   const res=sh.processBlock(line,{arrivalMs});
   if(i>=cut-1)steps.push({i,j,arrivalMs,watermark:res.watermark_ms,avail:res.available_at_ms,boxes:res.boxes.map(q=>[q.box_index,q.status,q.segment_id,q.available_at_ms]),events:res.candidates})
 }
 return {initial,missing,cut,delta,swap,steps,flush:sh.finalizeSet().candidates};
}
const results=[];
for(const cut of [52,53])for(const initial of [0,100,1000])for(const missing of [false,true])for(const delta of [0,-5,1000])for(const swap of [false,true])results.push(check({cut,initial,missing,delta,swap}));
console.log(JSON.stringify(results,null,2));
