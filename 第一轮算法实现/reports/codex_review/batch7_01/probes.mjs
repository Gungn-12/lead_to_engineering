// Run from E. In-memory smoke checks with local fixtures; no app, real audio, or device calls.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const src=pathToFileURL(process.cwd()+'/deployment/src/').href;
const {RuntimeModeController: Mode}=await import(src+'runtime_mode.mjs');
const {decodeLine,IngestState,ShadowSession,loadModel}=await import(src+'index.mjs');
const {routePaths}=await import(src+'routing_7b.mjs');
const results={};
for (const kind of ['default','nonEmptySet','mutatedSet','repeatTestOnly']) {
  let feedback=0,rep=0;
  const outlets={emitRepetition(){rep++},emitFeedback(){feedback++},readOldSession(){}};
  const opts={outlets};
  if (kind==='nonEmptySet')opts.qualifiedPaths=new Set(['probe']);
  if (kind==='repeatTestOnly')Object.assign(opts,{testOnly:true,qualifiedPaths:['probe']});
  try{
   const c=new Mode(opts);
   if(kind==='mutatedSet') c.qualifiedPaths.add('probe');
   c.enableShadow();
   const request=()=>c.requestTakeover({explicit:true,path:'probe'});
   request();
   if(kind==='repeatTestOnly'){request(); c.rollback()}
   c.emitFeedback({}); c.emitRepetition({});
   results[kind]={test_only:c.status().test_only,mode:c.mode,feedback,rep};
  }catch(e){results[kind]={code:e.code,feedback,rep}}
}
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const blocks=lines.map(x=>decodeLine(x));
const s=new IngestState({session_id:'audit'});
s.pushBlock(blocks[0],{arrival_ms:100});s.pushBlock(blocks[2],{arrival_ms:300});s.expirePending(300);
results.gap={absent:s.boxClosure(100,200,['emg']),recovered:s.boxClosure(200,300,['emg'])};
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
for(const [key,calibration,flexPolarity] of [['uncalibrated',null,undefined],['negative',{use_flex:true},-1]]){
 const session=new ShadowSession({model,calibration,flexPolarity});
 for(const [i,line] of lines.entries())session.processBlock(line,{arrivalMs:100*(i+1)});
 results[key]={route:routePaths(calibration).primary,actual:session.mode,polarity:session.detector.flexPolarity,boxes:session.stats.boxes,candidates:session.stats.candidates};
}
const jump=new IngestState({session_id:'audit'});
jump.pushBlock(blocks[0],{arrival_ms:100});
const later=structuredClone(blocks[1]); later.t0_us+=1000000;
for (const ch of Object.values(later.channels)) ch.t0_us+=1000000;
const moved=jump.pushBlock(later,{arrival_ms:1200});
results.clockJump=moved.accepted.map(x=>({channel:x.channel,first:x.t_session_ms[0],last:x.t_session_ms.at(-1),right:x.coverage_right_ms}));
const raw=fs.readFileSync('../05_训练数据与评估/五动作成品数据与评估/成品输出/curl/SIM01/device_reencoded.log','utf8').trim().split(/\r?\n/);
const sample=new ShadowSession({model:loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu')});
const totals=[];
for(let i=0;i<raw.length;i++){
  sample.processBlock(raw[i],{arrivalMs:(i+1)*80});
  if(i<5)totals.push(sample.stats.boxes);
}
const last=sample.finalizeSet();
results.dataReplay={n:raw.length,first5Boxes:totals,stats:sample.stats,complete:last.coverage_complete,watermark:last.watermark_ms};
console.log(JSON.stringify(results,null,2));
