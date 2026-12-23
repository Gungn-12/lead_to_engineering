const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

test('loading and reporting a custom task preserves imported protocol metadata', () => {
  const source = fs.readFileSync(path.join(__dirname, '../assets/studio/app.js'), 'utf8');
  const fields = ['profileNick','trainingGoal','experience','targetMuscle','referenceConfirmed','setupId','monitorMode','scenario'];
  const nodes = Object.fromEntries([...fields,'subject','visit','exercise','loadKg','side'].map(k => [k,{ value: '' }]));
  // A native select discards values absent from its options.
  let selected = '';
  nodes.exercise = { tagName: 'SELECT', options: [{ value: '坐姿肘屈伸' }],
    add(o) { this.options.push(o); },
    get value() { return selected; },
    set value(v) { selected = this.options.some(o => o.value === v) ? v : ''; } };
  const session = { source: 'bench', protocol: { exercise: '十分钟台架验证（非人体实验）', subject: '', visit: 'A', side: '左', load_kg: null } };
  const context = { session, PROFILE_FIELDS: fields, $: id => nodes[id], Option: function(text, value) { return { text, value }; } };
  vm.createContext(context);
  for (const name of ['setProtocolField','fillProtocol','persistProtocol']) {
    const line = source.split(/\r?\n/).find(l => l.startsWith('function ' + name + '('));
    assert.ok(line, name);
    vm.runInContext(line, context);
  }
  vm.runInContext('fillProtocol(); persistProtocol();', context);
  assert.equal(session.protocol.exercise, '十分钟台架验证（非人体实验）');
  assert.equal(session.protocol.subject, '');
  assert.equal(session.protocol.load_kg, null);
});

test('reopening and exporting keeps the bench log and firmware provenance', () => {
  require('../assets/studio/filters.js');
  const Muscle = require('../assets/studio/engine.js');
  const s = new Muscle.Session({}, 'bench');
  const payload = s.snapshot();
  payload.benchEvidence = { log: 'real-board.log', logSha256: 'test-log-hash', firmwareAllSha256: 'test-firmware-hash', humanExperiment: false };
  const source = fs.readFileSync(path.join(__dirname, '../assets/studio/app.js'), 'utf8');
  const context = vm.createContext({ Muscle, $: () => ({}), payload });
  vm.runInContext(source.split(/\r?\n/).find(l => l.startsWith('function restore(')), context);
  const output = vm.runInContext('restore(payload).snapshot()', context);
  assert.deepEqual(output.benchEvidence, payload.benchEvidence);
  assert.equal(output.source, 'bench');
});
