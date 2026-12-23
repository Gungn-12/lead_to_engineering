import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const url=n=>pathToFileURL(process.cwd()+'/deployment/src/'+n+'.mjs');
const {decodeLine,ShadowSession,loadModel}=await import(url('index'));
const {crc16Ccitt}=await import(url('smb1'));
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
function check(shift,order) {
 const sh=new ShadowSession({model,calibration:null}),boxes=[],events=[],seq=[],warnings=[],steps=[];
 const sig=s=>Object.fromEntries(Object.entries(s).map(([k,v])=>[k,v?.coverage_right_ms]));
 for(const [i,j] of order.entries()){
   let b=Buffer.from(lines[j].trim().slice(5),'base64');
   for(const [index,pos] of [16,20,24].entries()) b.writeUInt32LE((b.readUInt32LE(pos)+shift[index])>>>0,pos);
   b.writeUInt16LE(crc16Ccitt(b,b.length-2),b.length-2);
   const line='SMB1:'+b.toString('base64');
   const d=decodeLine(line);
   if(d.warnings.length) warnings.push(d.warnings);
   seq.push([j,d.seq,d.t0_us]);
   const res=sh.processBlock(line,{arrivalMs:2500+(i+1)*100});
   steps.push({status:res.ingest_status,coverage:res.coverage_right_ms});
   boxes.push(...res.boxes.map(q=>[q.box_index,q.status,q.segment_id,q.available_at_ms]));
   events.push(...res.candidates)
 }
 const end=sh.finalizeSet();events.push(...end.candidates)
 return {shift,order,seq,warnings,steps,boxes,events:events.map(e=>[e.start_ms,e.end_ms,e.status]),watermark:end.watermark_ms,coverage:sig(sh.ingest.snapshot().coverage),gaps:sh.ingest.gaps.map(g=>[g.channel,g.start_ms,g.end_ms,g.start_sample_index,g.end_sample_index]),remaining:end.ingest_pending_remaining};
}
const results=[];
for(const order of [[0,2,3],[0,2,3,4,5],[0,2,3,4,5,6],[0,2,3,1]])for(const shift of [[0,0,0],[2**32-150,0,0],[2**32-150,2**32-30,2**32-15]]) {
try { results.push(check(shift,order)) }catch(e){results.push({shift,order,error:String(e)})}
}
console.log(JSON.stringify(results,null,2));
