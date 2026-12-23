import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const {ShadowSession,loadModel}=await import(pathToFileURL(process.cwd()+'/deployment/src/index.mjs').href);
const root='../05_训练数据与评估/五动作成品数据与评估/成品输出';
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu');
const runs=[];
for (const task of fs.readdirSync(root).sort()) {
 if(!fs.statSync(root+'/'+task).isDirectory())continue;
 for (const code of fs.readdirSync(root+'/'+task).sort()){
  const f=root+'/'+task+'/'+code+'/device_reencoded.log';
  if(!fs.existsSync(f))continue;
  const session=new ShadowSession({model});
  const lines=fs.readFileSync(f,'utf8').trim().split(/\r?\n/);
  for(let i=0;i<lines.length;i++)session.processBlock(lines[i],{arrivalMs:(i+1)*80});
  const end=session.finalizeSet();
  const {acceptedSteps,decodeErrors,boxes,candidates,ledgerWrites,countWrites,promptWrites,audioCalls}=session.stats;
  runs.push({task,code,packets:lines.length,acceptedSteps,decodeErrors,boxes,candidates,writes:ledgerWrites+countWrites+promptWrites+audioCalls,coverage:end.coverage_complete,watermark:end.watermark_ms});
 }
}
const summary={sessions:runs.length,complete:runs.filter(r=>r.coverage&&r.watermark===360000&&r.boxes===3600).length};
for (const k of ['packets','acceptedSteps','decodeErrors','boxes','candidates','writes'])summary[k]=runs.reduce((n,r)=>n+r[k],0);
console.log(JSON.stringify({summary,runs},null,2));
