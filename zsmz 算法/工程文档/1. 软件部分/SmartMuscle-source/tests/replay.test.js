const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

test('replay starts at the first recorded board timestamp and clamps the seek range', () => {
  const lines = fs.readFileSync(path.join(__dirname, '../assets/studio/app.js'), 'utf8').split(/\r?\n/);
  const nodes = Object.fromEntries(['reviewSeek', 'reviewTime', 'reviewPlots', 'replayPlay'].map(id => [id, { replaceChildren() {} }]));
  let tick;
  const context = vm.createContext({
    session: { cursor: 118000, raw: { emg: [{ t_ms: 115000 }], imu: [{ t_ms: 115010 }], flex: [] } },
    reviewAt: null, replayTimer: null, $: id => nodes[id],
    showPlots() {}, syncReviewVideo() {}, clearInterval() {},
    setInterval(fn) { tick = fn; return 1; }
  });
  for (const name of ['reviewStart', 'renderReview']) {
    const line = lines.find(l => l.startsWith('function ' + name + '('));
    if (line) vm.runInContext(line, context);
  }
  vm.runInContext(lines.find(l => l.startsWith("$('replayPlay').onclick=")), context);
  nodes.replayPlay.onclick();
  tick();
  assert.equal(context.reviewAt, 115100);
  assert.equal(Number(nodes.reviewSeek.min), 115000);
  context.reviewAt = 0;
  vm.runInContext('renderReview()', context);
  assert.equal(Number(nodes.reviewSeek.value), 115000);
});
