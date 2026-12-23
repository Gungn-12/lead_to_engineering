import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const url=n=>pathToFileURL(process.cwd()+'/deployment/src/'+n+'.mjs');
const {decodeLine,ShadowSession,loadModel}=await import(url('index'));
const {crc16Ccitt}=await import(url('smb1'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function run(shift,tail) {
 const sh=new ShadowSession({model,calibration:null}),events=[];
 const order=[...Array(52).keys(),...tail];
 let arrivalMs=8500;
 for(const [i,j] of order.entries()){
   let b=Buffer.from(lines[j].trim().slice(5),'base64');
   for(const [index,pos] of [16,20,24].entries()) b.writeUInt32LE((b.readUInt32LE(pos)+shift[index])>>>0,pos);
   b.writeUInt16LE(crc16Ccitt(b,b.length-2),b.length-2);
   const line='SMB1:'+b.toString('base64');
   if(decodeLine(line).warnings.length)throw Error('decode');
   arrivalMs+=[37,211,64,143,389][i%5];
   const res=sh.processBlock(line,{arrivalMs});
   for(const e of res.candidates) events.push({at:i,arrivalMs,e});
 }
 const end=sh.finalizeSet();
 for(const e of end.candidates) events.push({at:'finalize',arrivalMs,e});
 const repeat=sh.finalizeSet();
 return {events,watermark:end.watermark_ms,coverage:Object.fromEntries(Object.entries(sh.ingest.snapshot().coverage).map(([c,v])=>[c,v.coverage_right_ms])),gaps:sh.ingest.gaps.map(g=>[g.channel,g.start_ms,g.end_ms,g.start_sample_index,g.end_sample_index]),pending:end.ingest_pending_remaining,repeat:[repeat.status,repeat.candidates.length]};
}
const rows=[];
for(const tail of [[53,54],[53,54,55,56],[53,54,55,56,57],[53,54,52],[54,53,53,55,56,52],[53,54,55,56,52]]) {
 const base=run([0,0,0],tail);
 for(const bits of [0,1,2,4,7]){
 const shift=[50,10,5].map((n,i)=>(bits&(1<<i))?2**32-54*n:0);
 const result=run(shift,tail);
 const expected=(Math.max(...tail)+1)*100;
 const gaps=tail.join()==='53,54,52'?[]:[['emg',50],['imu',10],['flex',5]].map(([c,n])=>[c,5200,5300,52*n,53*n]);
 const same=JSON.stringify(base)===JSON.stringify(result);
 const ok=same && result.watermark===expected && Object.values(result.coverage).every(x=>x===expected) && JSON.stringify(result.gaps)===JSON.stringify(gaps) && result.events.length===1 && result.events.every(x=>x.e.available_at_ms>=x.arrivalMs) && result.repeat.join()==='duplicate,0' && Object.values(result.pending).every(x=>x===0);
 rows.push({tail,shift,same,ok,...result});
 }}
console.log(JSON.stringify(rows,null,2));
