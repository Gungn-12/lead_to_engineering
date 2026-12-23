import {fileURLToPath} from 'node:url';
import fs from 'node:fs';
import {execFileSync} from 'node:child_process';
const read = n => JSON.parse(process.argv.includes('--saved')?fs.readFileSync(new URL(n+'.json',import.meta.url),'utf8'):execFileSync(process.execPath,[fileURLToPath(new URL(n+'.mjs',import.meta.url))],{encoding:'utf8'}));
const w=read('wrap'),v=read('visibility');
const checks={};
const same=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
for (let i=0;i<w.length;i+=3) {
 const a=w[i],fill=a.order.at(-1)===1,mark=100*(Math.max(...a.order)+1);
 function ok(b){return !b.error&&b.warnings.length===0&&b.watermark===mark&&Object.values(b.coverage).every(x=>x===mark)&&Object.values(b.remaining).every(x=>x===0)&&b.gaps.length===(fill?0:3)&&b.gaps.every(g=>g[1]===100&&g[2]===200)&&same(a.gaps,b.gaps)&&same(a.boxes,b.boxes)&&same(a.events,b.events)}
 for(const [j,k] of ['control','emg','all'].entries())checks[k+'_'+a.order.join('_')]=ok(w[i+j]);
}
for(const swap of [false,true]){
 const rows=v.filter(x=>x.swap===swap&&x.delta!==0);
 const causal=rows.filter(q=>q.steps.some(s=>s.events.some(e=>e.status==='interrupted'&&e.available_at_ms>=s.arrivalMs)));
 checks['causal_'+(swap?'swapped':'ordered')]=causal.length===24;
}
checks.control_zero=v.filter(q=>!q.delta&&q.flush.length===1&&!q.steps.some(s=>s.events.length)).length===24;
const failed=Object.keys(checks).filter(k=>!checks[k]);console.log(JSON.stringify({checks,failed},null,2));process.exitCode=Number(Boolean(failed.length));
