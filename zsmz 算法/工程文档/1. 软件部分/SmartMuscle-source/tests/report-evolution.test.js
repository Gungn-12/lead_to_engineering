const test = require('node:test');
const assert = require('node:assert/strict');
const {html} = require('../assets/studio/report-evolution.js');

function dynamicSession() {
  const samples = Array.from({length:31}, (_,i) => ({t_ms:10000+i*1000, segment:0, mm:i%4}));
  const windows = [], reps = [], events = [];
  for (const [phase,rms] of [15,30,20].entries()) {
    const start = 10000+phase*10000;
    for (let i=0; i<4; i++) {
      const t0 = start+2000*i, t1 = t0+(phase===2 ? (i%2+1)*500 : 1000);
      windows.push({t0,t1,rms,mdf:60-phase*2});
      reps.push({t0,t1,duration_s:(t1-t0)/1000,flex:{lag_s:-.25}});
    }
    events.push({kind:'rpe',t0:start+8000,rpe:8+phase});
  }
  return {raw:{emg:samples,imu:samples,flex:samples}, protocol:{monitorMode:'dynamic'},
    config:{flexUnit:'mm',flexFs:1,emgFs:1,imuFs:1}, reps, windows, events};
}

test('combines within-third windows, complete movements, local calibrated motion, and actual RPE', () => {
  const s = dynamicSession();
  s.reps.push({t0:19500,t1:20500,duration_s:90,flex:{lag_s:7}});
  const out = html(s);
  assert.match(out,/肌电幅度 RMS 先升后降/);
  assert.match(out,/末段中值频率 MDF 较首段降低 4 Hz/);
  assert.match(out,/用时变异系数较首段增加 33.3 个百分点/);
  assert.match(out,/平均峰值时差 -0.25 秒/);
  assert.match(out,/8 分和 10 分/);
  assert.match(out,/末次 RPE/);
  assert.doesNotMatch(out,/峰值时差 7 秒|90 秒\/次|NaN|undefined/);
});

test('compares thirds of a single active bout rather than a rest-to-exercise contrast', () => {
  const s = dynamicSession();
  s.events.push({kind:'protocol_phase',phase:'静息准备',t0:10000,t1:20000},
    {kind:'protocol_phase',phase:'动态训练',t0:20000,t1:30000},
    {kind:'protocol_phase',phase:'组间休息',t0:30000,t1:40000});
  const out = html(s);
  assert.match(out,/「动态训练」（距开始 10–20 秒）/);
  assert.match(out,/前段 10–13.3 秒/);
  assert.doesNotMatch(out,/先升后降|较首段降低 4 Hz|8 分和 10 分/);
  s.events = [{kind:'protocol_phase',phase:'静息准备',t0:10000,t1:40000}];
  assert.match(html(s),/未标出动态训练/);
});

test('distinguishes gapped, uncalibrated and pressure records and keeps static tasks free of movement CV', () => {
  const s = dynamicSession();
  s.raw.flex = s.raw.flex.filter(x => x.t_ms !== 14000);
  assert.match(html(s),/本段缺少连续的毫米读数/);
  s.config.flexUnit = 'adc'; s.config.flexSlope = 0;
  s.protocol.monitorMode = 'isometric';
  let out = html(s);
  assert.match(out,/缺少毫米标定/);
  assert.match(out,/本任务按保持或状态事件观察/);
  assert.doesNotMatch(out,/平均峰值时差 -0.25|用时变异系数较首段/);
  s.config.mechanicalKind = 'fmg';
  assert.match(html(s),/本场为压力通道/);
  s.raw.flex = [];
  assert.match(html(s),/未接入柔性通道，本场无法测量局部形变恢复时间/);
  assert.doesNotMatch(html({...s,source:'bench'}),/肌电幅度 RMS 先升后降/);
});

test('does not mistake rounding noise for a measured peak', () => {
  const s = dynamicSession();
  s.windows.forEach((w,i) => { w.rms=40+(i<4 ? 0 : i<8 ? 0.03 : 0.02); });
  assert.match(html(s),/按表中精度，三段肌电幅度 RMS 持平/);
});

test('reports measured return to the resting band from a marked recovery period', () => {
  const s = dynamicSession();
  s.protocol.monitorMode = 'isometric';
  s.raw = {emg:[],imu:[],flex:Array.from({length:81}, (_,i) => ({
    t_ms:i*500, segment:0, mm:i < 10 || i >= 56 ? 0 : 2
  }))};
  s.config.flexFs = 2;
  s.events = [
    {kind:'protocol_phase',phase:'静息准备',t0:0,t1:5000},
    {kind:'protocol_phase',phase:'等长保持',t0:5000,t1:25000},
    {kind:'protocol_phase',phase:'恢复观察',t0:25000,t1:40000}
  ];
  assert.match(html(s),/在 3 秒后回到基线带并保持了至少 1 秒/);
});

test('scant samples and inactive motion retain evidence status without inferring a frequency trend',()=>{
  const s=dynamicSession();
  s.config.motionEnabled=false;
  for (const [i,w] of s.windows.entries()) if(i%4) w.mdf=null;
  const partial=html(s);
  assert.match(partial,/本场未启用动作分割/);
  assert.doesNotMatch(partial,/末段中值频率 MDF 较首段|用时变异系数较首段/);
  const scant=html({raw:{emg:[{t_ms:12000,value:2}]}});
  assert.match(scant,/两个不同的采样时刻/);
  assert.match(scant,/肌电 RMS 与 MDF、动作节律变异、局部形变与峰值时差及本人 RPE/);
  assert.match(scant,/未接入柔性通道/);
});
