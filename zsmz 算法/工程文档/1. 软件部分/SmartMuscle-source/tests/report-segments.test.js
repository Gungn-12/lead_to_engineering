const test=require('node:test');
const assert=require('node:assert/strict');
const {summarize}=require('../assets/studio/report-segments.js');
const input=()=>({raw:{emg:[{t_ms:1000},{t_ms:13000}],imu:[{t_ms:1000},{t_ms:5000},{t_ms:9000},{t_ms:13000}]},
  windows:[{t0:1000,t1:3000,rms:10,mdf:60},{t0:3000,t1:5000,rms:14,mdf:80},{t0:4000,t1:6000,rms:999,mdf:999},{t0:11000,t1:13000,rms:40,mdf:null}],
  reps:[{t0:4000,t1:5000},{t0:10000,t1:13000}],
  events:[{kind:'rpe',t0:13000,rpe:18},{kind:'rpe',t0:5000,rpe:7},{kind:'rpe',t0:999,rpe:11},{kind:'rpe',t0:13001,rpe:10},{kind:'rpe',t0:7000,rpe:21}]});
test('thirds use session-relative seconds, fully contained windows, and unique point boundaries',()=>{
 const r=summarize(input());
 assert.deepEqual(r.rows.map(x=>[x.start_s,x.end_s,x.windows,x.rms,x.mdf,x.reps,x.rpe]),
   [[0,4,2,12,70,0,[]],[4,8,0,null,null,1,[7]],[8,12,1,40,null,1,[18]]]);
 assert.match(r.interpretation,/1 个窗跨越/);
 assert.match(r.interpretation,/后段.*40 μV/);
});
test('stated phases supersede thirds, preserve unmarked spans, and stay disjoint',()=>{
 const s=input();
 s.events.push({kind:'protocol_phase',phase:'训练',t0:3000,t1:8000},
   {kind:'protocol_phase',detail:'休息',t0:7000,t1:9000});
 const r=summarize(s);
 assert.match(r.basis,/实际阶段/);
 assert.deepEqual(r.rows.map(x=>[x.label,x.start_s,x.end_s]),
   [['未标记时段',0,2],['训练',2,6],['休息',6,8],['未标记时段',8,12]]);
 assert.deepEqual(r.rows[1].rpe,[7]);
});
test('static tasks and periods without IMU do not claim zero repetitions',()=>{
 const s=input();
 s.protocol={monitorMode:'isometric'};
 assert(summarize(s).rows.every(r=>r.reps===null));
 delete s.protocol;s.raw.imu=[{t_ms:12000}];
 assert.deepEqual(summarize(s).rows.map(r=>r.reps),[null,null,1]);
 assert.equal(summarize({}).rows.length,0);
 assert.equal(summarize({...s,source:'bench'}).rows.length,0);
 assert.equal(summarize({raw:{emg:[{t_ms:5}]}}).rows.length,0);
 const short=summarize({raw:{emg:[{t_ms:1000},{t_ms:1150}]}});
 assert(short.rows.every(r=>r.rms===null && r.mdf===null && r.windows===0));
});

test('separates per-feature sample counts and marks disabled movement segmentation as unavailable',()=>{
 const s=input();s.config={motionEnabled:false};
 const rows=summarize(s).rows;
 assert.deepEqual(rows.map(r=>r.mdfWindows),[2,0,0]);
 assert(rows.every(r=>r.reps===null));
});
