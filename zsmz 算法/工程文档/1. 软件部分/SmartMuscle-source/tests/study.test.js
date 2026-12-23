const test = require('node:test');
const assert = require('node:assert/strict');
const Study = require('../assets/studio/study.js');

// Synthetic software fixtures only. These are not participants or experiments.
function fixture(subject, offset = 0) {
  const rows = Array.from({ length: 61 }, (_, i) => ({ t_ms: offset + i * 100, segment: 0,
    rate: Math.sin(i), angle: i, ax: 0, ay: 0, az: 9.8, mm: i / 10 }));
  const windows = [0, 2000, 4000].map((t, i) => ({ t0: offset + t, t1: offset + t + 1900,
    rms: i + 1, mav: i + 2, zc: i + 3, ssc: i + 4, mdf: 90 - i, mnf: 100 - i }));
  return { schema: 'smartmuscle.session.v1', id: 'synthetic-' + subject, source: 'device',
    protocol: { subject, monitorMode: 'observation' }, config: { imuFs: 10, flexFs: 10 },
    raw: { emg: rows, imu: rows, flex: rows }, windows,
    events: windows.flatMap((w, i) => [
      { kind: 'manual', t0: w.t0, t1: w.t1, target: i % 2 ? 'quality_drop' : 'standard' },
      { kind: 'rpe', t0: w.t1, t1: w.t1, rpe: 8 + i }]) };
}

test('study compares seven combinations with elapsed-only on identical subject-held-out rows', () => {
  const data = ['TEST_A','TEST_B','TEST_C'].map(s => fixture(s));
  const result = Study.run(data);
  for (const key of ['classification', 'rpe']) {
    assert.equal(result[key].models.length, 8);
    assert.equal(result[key].models.at(-1).name, '仅时长');
    for (const model of result[key].models) {
      assert.equal(model.n, 9);
      for (const fold of model.folds) {
        assert.equal(fold.trainSubjects.length, 2);
        assert.ok(!fold.trainSubjects.includes(fold.subject));
      }
    }
  }
  const shifted = Study.run(['TEST_A','TEST_B','TEST_C'].map(s => fixture(s, 123456)));
  assert.deepEqual(shifted.classification.models.at(-1), result.classification.models.at(-1));
  assert.deepEqual(shifted.rpe.models.at(-1), result.rpe.models.at(-1));
});

test('study excludes bench/public records and leaves missing human evidence pending', () => {
  const bench = { ...fixture('TEST_A'), source: 'bench' };
  const publicData = { ...fixture('TEST_B'), source: 'public' };
  const result = Study.run([bench, publicData]);
  assert.equal(result.sessions, 0);
  assert.equal(result.excluded.length, 2);
  assert.equal(result.classification.models.length, 0);
  assert.equal(result.rpe.models.length, 0);
});
