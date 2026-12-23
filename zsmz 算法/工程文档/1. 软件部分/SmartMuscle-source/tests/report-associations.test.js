const test=require('node:test');
const assert=require('node:assert/strict');
const {summarize}=require('../assets/studio/report-associations.js');

function fixture() {
  const points=Array.from({length:15},(_,i)=>({t_ms:i*1000,segment:0,mm:i<=5?i:i<=8?(i-5)*10:(i-8)*20}));
  const events=[[5000,7],[8000,12],[14000,17]].map(([t0,rpe])=>({kind:'rpe',t0,rpe}));
  const windows=[[1000,3000,5,40],[3000,5000,15,20],[6000,8000,20,20],[12000,14000,30,10],
    [4000,6000,999,999],[8000,9000,999,999]].map(([t0,t1,rms,mdf])=>({t0,t1,rms,mdf}));
  const reps=[[4000,5000],[6000,8000],[11000,14000]].map(([t0,t1])=>({t0,t1,duration_s:(t1-t0)/1000}));
  return {source:'device',raw:{emg:points,imu:points,flex:points},config:{flexUnit:'mm',flexFs:1},events,windows,reps};
}
test('aggregates multiple complete windows into one pair per valid rating per modality',()=>{
  const s=fixture();
  s.events.push({kind:'rpe',t0:8000,rpe:18.5},{kind:'rpe',t0:7000,rpe:21},{kind:'rpe',t0:15000,rpe:8},{kind:'rpe',t0:-1,rpe:11});
  s.events.unshift({kind:'rpe',t0:8000,rpe:6});
  const {rows,headline}=summarize(s);
  assert.deepEqual(rows.map(r=>r[1]),[3,3,3,3]);
  assert.deepEqual(rows.slice(0,3).map(r=>r[2]),['1.00','-1.00','1.00']);
  assert(Number(rows[3][2])>0);
  assert.match(headline,/3 个有效评分时刻，4 项/);
});
test('shows missing coefficient for insufficient pairs, zero variance and inapplicable modalities',()=>{
  const s=fixture();
  s.windows.forEach(w=>w.rms=2);s.events.forEach(e=>e.rpe=10);
  s.protocol={monitorMode:'isometric'};s.config.mechanicalKind='fmg';
  const rows=summarize(s).rows;
  assert(rows.every(r=>r[2]==='—'));
  assert.match(rows[0][3],/评分相同/);
  assert.deepEqual(rows.slice(2).map(r=>r[1]),[0,0]);
  s.events.forEach((e,i)=>e.rpe=7+i);delete s.protocol;delete s.config.mechanicalKind;
  s.windows.find(w=>w.t0===6000).mdf=null;
  s.raw.flex=s.raw.flex.filter(p=>p.t_ms!==7000);
  const after=summarize(s).rows;
  assert.match(after[0][3],/指标值相同/);
  assert.deepEqual(after[1].slice(1,3),[2,'—']);
  assert.deepEqual(after[3].slice(1,3),[2,'—']);
  s.config.flexUnit='adc';
  assert.deepEqual(summarize(s).rows[3].slice(1,3),[0,'—']);
});
test('bench, missing time range, and no valid ratings retain evidence limits',()=>{
  assert.equal(summarize({...fixture(),source:'bench'}).rows.length,0);
  assert.equal(summarize({}).rows.length,0);
  const s=fixture();s.events=[{kind:'rpe',rpe:9,t0:NaN}];
  assert(summarize(s).rows.every(r=>r[1]===0 && r[2]==='—'));
});
