const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {gunzipSync} = require('node:zlib');
const path = require('node:path');
require('../assets/studio/filters.js');
const Muscle = require('../assets/studio/engine.js');
const {summarize} = require('../assets/studio/training-review.js');

function sample(source = 'device') {
  return {source, raw:{emg:[{t_ms:1000},{t_ms:25000}]}, events:[],
    windows:Array.from({length:45}, (_, i) => ({t0:1000 + 500*i,t1:2998 + 500*i,rms:i<14 ? 10 : 20}))};
}

test('bench and empty records suppress personal effort regardless of attached labels', () => {
  const bench = sample('bench');
  bench.events.push({kind:'rpe',t0:4000,rpe:17});
  for (const s of [bench,{}]) {
    for (const card of Object.values(summarize(s))) assert.equal(card.available,false);
  }
});

test('training phase excludes rest windows and respects the time the reference was established', () => {
  const s=sample();
  s.events=[{kind:'protocol_phase',t0:1000,t1:11000,phase:'静息准备'},
    {kind:'protocol_phase',t0:11000,t1:25000,phase:'动态训练'},
    {kind:'reference',t0:11000,t1:15000}];
  s.baseline={rms:10};
  const review=summarize(s);
  assert.equal(review.activation.value,'同负荷示范的 2 倍');
  assert.match(review.activation.evidence,/17 个有效窗/);
  assert.equal(review.effort.available,false);
  assert.match(review.change.value,/前后相近/);
  s.events=[{kind:'protocol_phase',t0:1000,t1:25000,phase:'组间休息'}];
  assert.equal(summarize(s).activation.available,false);
});

test('ratings are from the recorded interval and only prior windows support alignment', () => {
  const s=sample();
  s.events=[{kind:'rpe',t0:0,rpe:6},{kind:'rpe',t0:2000,rpe:13},
    {kind:'rpe',t0:7000,rpe:17},{kind:'rpe',t0:8800,rpe:21},{kind:'rpe',t0:25001,rpe:20}];
  const r=summarize(s);
  assert.match(r.effort.value,/17 \/ 20/);
  assert.match(r.effort.interpretation,/第 6 秒/);
  assert.match(r.effort.interpretation,/高了 4 分/);
  assert.match(r.effort.evidence,/共 2 次自评/);
  assert.match(r.effort.evidence,/7 个对应肌电窗/);
  assert.match(r.change.value,/升高 100%/);
  s.windows=s.windows.slice(0,3);
  assert.equal(summarize(s).change.available,false);
});

test('SWIFTIES public example reproduces the recorded person’s effort, activity and change', () => {
  const d=JSON.parse(gunzipSync(readFileSync(path.join(__dirname,'../assets/studio/data/Sub3_DyEl25.json.gz'))));
  const s=new Muscle.Session({emgFs:1000,emgUnit:'mV',notch:'off',emgLimit:10000},'public');
  s.protocol={dataset:d.source,subject:d.subject,exercise:'坐姿肘屈伸',visit:d.task};
  for (const m of d.messages) Muscle.packet(m,s);
  for (const [seconds,rpe] of d.rpe) s.event('rpe',seconds*1000,seconds*1000,'',{rpe});
  const r=summarize(s.snapshot());
  assert.match(r.effort.value,/20 \/ 20/);
  assert.match(r.effort.interpretation,/示例训练者在第 75 秒/);
  assert.match(r.effort.evidence,/共 7 次自评/);
  assert.match(r.activation.evidence,/150 个有效窗/);
  assert.equal(r.change.available,true);
});
