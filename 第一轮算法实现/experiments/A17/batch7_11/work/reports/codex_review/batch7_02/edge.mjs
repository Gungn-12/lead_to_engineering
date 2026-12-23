// Run from 第一轮算法实现. Fixture only, no external writes or audio.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const src=pathToFileURL(process.cwd()+'/deployment/src/').href;
const {decodeLine,IngestState,ShadowSession,loadModel}=await import(src+'index.mjs');
const {RuntimeModeController:Mode}=await import(src+'runtime_mode.mjs');
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
const out={};
let calls=0;
const c=new Mode({testOnly:true,qualifiedPaths:['test'],outlets:{emitFeedback(){calls++},emitRepetition(){calls++},readOldSession(){}}});
c.enableShadow();
for(let i=0;i<2;i++)try{c.requestTakeover({explicit:true,path:'test'})}catch(e){out.second=e.code}
c.rollback();c.emitRepetition({});c.emitFeedback({});out.rolledBack={mode:c.mode,calls};
for(const k of ['normal','negativeStart','switchNegative','switchSame','gapAtEnd','missingPolarity','missingAtStart']){
 const calibration={use_flex:true,flex_polarity:-1};
 try{
 const sh=new ShadowSession({model,calibration:k==='negativeStart'?calibration:k==='missingAtStart'?{use_flex:true}:null});
 sh.processBlock(lines[0],{arrivalMs:100});
 if(k==='switchNegative')sh.switchPath({calibration});
 if(k==='switchSame')sh.switchPath({calibration:null});
 if(k==='missingPolarity')sh.switchPath({calibration:{use_flex:true}});
 const recs=(k==='gapAtEnd'?[lines[2]]:lines.slice(1)).map((l,i)=>sh.processBlock(l,{arrivalMs:k==='gapAtEnd'?300:(i+2)*100}));
 const snapshot=sh.ingest.snapshot(),end=sh.finalizeSet();
 out[k]={mode:sh.mode,polarity:sh.detector.flexPolarity,stats:sh.stats,pending:snapshot.n_pending,ingest_ms:snapshot.watermark_emg_imu,detector_ms:end.watermark_ms,complete:end.complete,coverage_complete:end.coverage_complete,final_pending:end.pending,first_diag:JSON.stringify(recs[0]).match(/out_of_order_buffered:[^"]+/)?.[0]};
 }catch(e){out[k]={code:e.code,message:e.message}}
}
for(const [k,order] of Object.entries({ordered:[0,1,2],reordered:[0,2,1],offsetGap:[0,2]})){
 const s=new IngestState({session_id:'audit'});
 for(const [i,j] of order.entries()){
 const b=decodeLine(lines[j]);
 if(j===2||k==='offsetGap'){b.t0_us+=1000000;for(const ch of Object.values(b.channels))ch.t0_us+=1000000}
 s.pushBlock(b,{arrival_ms:k==='offsetGap'?1100+100*j:100*(i+1)});
 }
 if(k==='offsetGap')s.expirePending(1300);
 out[k]={closure:s.boxClosure(200,300,['emg','imu','flex']),gaps:s.gaps.map(g=>[g.channel,g.start_ms,g.end_ms]),snapshot:s.snapshot()};
}
console.log(JSON.stringify(out,null,2));
