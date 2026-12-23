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
const rows=[];
for (const offset of [0,1000]) for (const delta of [-5,-100,-200,-1000,0,1000]) for (const swap of [false,true]) for (const [mode,f] of Object.entries({absent:i=>null,regular:i=>(i+1)*100,variable:i=>6000+Math.floor(i/5)*844+[0,37,248,312,455][i%5]})){
 const t=run(delta,f,swap,offset);
 const events=t.steps.flatMap(x=>x.events);
 rows.push({mode,...t,interrupts:events.filter(e=>e.status==='interrupted').length,violates_contract:events.some(e=>e.available_at_ms<e.event_time_ms),invalid:events.some(e=>e.available_at_ms<Math.max(e.event_time_ms,e.onset_available_at_ms,e.end_ms))});
}
console.log(JSON.stringify(rows,null,2));
