// Run from 第一轮算法实现. In-memory tests, no writes to app or fixtures.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const src=pathToFileURL(process.cwd()+'/deployment/src/').href;
const {decodeLine,ShadowSession,loadModel}=await import(src+'index.mjs');
const lines=JSON.parse(fs.readFileSync('experiments/A17/7b/fixed_smb1_stream_7b.v1.json')).lines;
const model=loadModel(process.cwd()+'/models/bundles/a08_causal_streaming_emg_imu_flex');
const range=n=>Array.from({length:n},(_,i)=>i);
const out={};
function probe(name,ord,{jump=false,omit=-1,calibration=null,switchAt=-1}={}){
 let sh=new ShadowSession({model,calibration}),events=[],boxes=[],switchLog=[];
 for(let [i,j] of ord.entries()){
  const b=decodeLine(lines[j]);
  if(j===omit)delete b.channels.flex;
  if(jump&&j>=51){b.t0_us+=1e6;for(const ch of Object.values(b.channels))ch.t0_us+=1e6;}
  if(i===switchAt)switchLog.push(sh.switchPath({calibration:null}));
  let rec=sh.processBlock(b,{arrivalMs:(i+1)*100+(jump&&i>=50?1000:0)});
  events.push(...rec.candidates);boxes.push(...rec.boxes);
 }
 let end=sh.finalizeSet();events.push(...end.candidates);
 const again=sh.finalizeSet();
 out[name]={mode:sh.mode,stats:sh.stats,deliveredCandidates:events,deliveredBoxes:boxes.length,
  repeatedBoxes:boxes.map(b=>b.box_index).filter((k,i,a)=>a.indexOf(k)!==i),
  nearJump:boxes.filter(b=>[50,51,61,62].includes(b.box_index)),switchLog,
  final:{complete:end.complete,coverage_complete:end.coverage_complete,watermark_ms:end.watermark_ms,gaps:end.ingest_gaps,pending:end.ingest_pending_remaining,diagnostics:end.diagnostics},
  repeat:again};
}
probe('normal',range(75));
probe('ordered',[...range(50),50,51],{jump:true});
probe('reordered',[...range(50),51,50],{jump:true});
probe('flex50',range(75),{omit:50});
probe('flex72',range(75),{omit:72});
probe('lost54',[...range(54),55]);
probe('lost1',[0,2]);
probe('activeEnd',range(54));
probe('sameActive',range(75),{switchAt:54});
probe('falseBoolean',[0],{calibration:{use_flex:false,flex_polarity:1}});
probe('falseString',[0],{calibration:{use_flex:'false',flex_polarity:1}});
console.log(JSON.stringify(out,null,2));
