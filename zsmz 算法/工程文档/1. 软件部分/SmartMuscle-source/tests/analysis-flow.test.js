const test = require('node:test');
const assert = require('node:assert/strict');
require('../assets/studio/filters.js');
const Muscle = require('../assets/studio/engine.js');
const Quality = require('../assets/studio/quality.js');
const Monitor = require('../assets/studio/monitor.js');
const Report = require('../assets/studio/report.js');

function samples(s, start, count) {
  for (let i = start; i < start + count; i++) {
    s.add('emg', {seq:i, t_ms:2*i, value:10 * Math.sin(2 * Math.PI * 80 * i / 500)});
  }
}

test('live window clears on clipping, packet loss and wall-clock timeout, and recovers', () => {
  const s = new Muscle.Session();
  samples(s, 0, 1500);
  assert.ok(s.currentWindow());
  assert.equal(s.currentWindow(true, s.last.emg.arrival_wall + 2500), null);
  s.add('emg', {seq:1500,t_ms:3000,value:s.config.emgLimit});
  assert.equal(s.currentWindow(), null);
  samples(s, 1501, 999);
  assert.equal(s.currentWindow(), null);
  samples(s, 2500, 1);
  assert.ok(s.currentWindow());
  samples(s, 2504, 1);
  assert.equal(s.currentWindow(), null);
  assert.equal(s.stats.emg.clipped, 1);
  const missingFilter = new Muscle.Session({}, 'device', {});
  samples(missingFilter, 0, 1500);
  assert.equal(missingFilter.windows.length, 0);
});

test('coverage merges actual windows and does not fill holes between them', () => {
  const snap = new Muscle.Session().snapshot();
  snap.raw.emg = [{t_ms:0},{t_ms:10000,clipped:true}];
  snap.windows = [{t0:0,t1:2000},{t0:500,t1:2500},{t0:8000,t1:10000}];
  const r = Quality.score(snap).readiness;
  assert.equal(r.coverage, 45);
  assert.equal(r.emg.clipped, 1);
  assert.ok(r.issues.includes('有效窗覆盖不足 60%'));
});

test('phase medians use only complete windows and match standalone report', () => {
  const s = new Muscle.Session();
  samples(s, 0, 4500);
  s.event('protocol_phase', 0, 4000, '静息准备');
  s.event('protocol_phase', 4000, 8998, '动态训练');
  const snap = s.snapshot();
  snap.windows = [
    {t0:0,t1:1998,rms:10,mdf:60},
    {t0:1000,t1:2998,rms:14,mdf:80},
    {t0:3500,t1:5498,rms:999,mdf:999},
    {t0:4000,t1:5998,rms:30,mdf:40}
  ];
  const [rest, train] = Monitor.phaseMeasurements(snap);
  assert.deepEqual([rest.count,rest.rms,rest.mdf],[2,12,70]);
  assert.deepEqual([train.count,train.rms,train.mdf],[1,30,40]);
  const html = Report.html(snap);
  assert.match(html,/RMS 中位数 μV/);
  assert.match(html,/<td>2<\/td><td>12\.0<\/td><td>70\.0<\/td>/);
});

test('reopened report retains rejected samples and original recorded analysis', () => {
  const s = new Muscle.Session();
  samples(s, 0, 1500);
  for (const row of [{seq:0,t_ms:0,value:1},{seq:1499,t_ms:2998,value:1},{seq:1500,t_ms:3000,value:NaN}]) s.add('emg', row);
  const snap = JSON.parse(JSON.stringify(s.snapshot()));
  const restored = Muscle.restoreSession(snap).snapshot();
  assert.deepEqual(restored.stats, snap.stats);
  assert.deepEqual(restored.windows, snap.windows);
  assert.equal(Report.html(restored), Report.html(snap));
});
