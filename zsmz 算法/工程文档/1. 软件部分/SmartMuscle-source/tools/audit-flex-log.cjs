'use strict';
// Inspect CH4 transport and raw response. Variation alone is not a sensor pass.
const fs = require('node:fs');
const Protocol = require('../assets/studio/smartmuscle-protocol.js');
const file = process.argv[2];
if (!file) throw Error('Usage: node tools/audit-flex-log.cjs <verify.log> [output.json]');
const values = [], bins = new Map();
let blocks=0, decodeErrors=0, missing=0, backward=0, previous=null, first=null, last=null;
let min=Infinity,max=-Infinity,sum=0,squares=0,saturated=0;
for (const line of fs.readFileSync(file,'utf8').split(/\r?\n/)) {
  const m=line.match(/^(\d+\.\d+)\s+(SMB1:.*)$/);
  if (!m) continue;
  let block;
  try { block=Protocol.decodeLine(m[2]); } catch {decodeErrors++;continue;}
  blocks++;
  for (const p of block.packets.filter(p=>p.stream==='flex')) {
    if(previous!==null && p.seq!==previous) { if(p.seq>previous)missing+=p.seq-previous;else backward++; }
    previous=p.seq+p.samples.length;
    for(let i=0;i<p.samples.length;i++) {
      const t=p.t0_ms+i*1000/p.fs_hz,v=p.samples[i];
      if(first===null)first=t;last=t;
      min=Math.min(min,v);max=Math.max(max,v);sum+=v;squares+=v*v;
      if(Math.abs(v)>=8388607*.99)saturated++;
      values.push({host_block_s:Number(m[1]),board_ms:t,seq:p.seq+i,raw:v});
      const key=Math.floor(Number(m[1]));
      const b=bins.get(key)||{host_s:key,n:0,sum:0,min:v,max:v};
      b.n++;b.sum+=v;b.min=Math.min(b.min,v);b.max=Math.max(b.max,v);bins.set(key,b);
    }
  }
}
const n=values.length;
const result={input:file,blocks,decodeErrors,flexSamples:n,missing,backward,
  duration_s:n?(last-first)/1000:0,rate_hz:n>1?(n-1)*1000/(last-first):null,
  min:n?min:null,max:n?max:null,mean:n?sum/n:null,sd:n?Math.sqrt(Math.max(0,squares/n-(sum/n)**2)):null,
  saturatedSamples:saturated,unit:'ADC raw code',
  sensorResponseVerified:false,
  note:'Requires time-marked rest/stretch/release observations and verified wiring; nonzero or varying CH4 alone is insufficient.',
  seconds:[...bins.values()].map(({sum,...b})=>({...b,mean:sum/b.n}))};
console.log(JSON.stringify(result,null,2));
if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify({...result,samples:values},null,2),{flag:'wx'});
process.exitCode=n>0&&decodeErrors===0&&missing===0&&backward===0?0:1;
