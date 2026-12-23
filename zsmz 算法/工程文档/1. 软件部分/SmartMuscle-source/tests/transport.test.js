'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const Protocol = require('../assets/studio/smartmuscle-protocol.js');
const Muscle = require('../assets/studio/engine.js');

function workspace(navigator = {}) {
  const nodes = new Map();
  const node = id => {
    if (['stCards', 'stLog', 'stLinkInfo'].includes(id)) return null;
    if (!nodes.has(id)) nodes.set(id, { value: '', textContent: '', classList: { contains: () => true } });
    return nodes.get(id);
  };
  node('baud').value = '115200';
  const context = vm.createContext({
    navigator, window: { SmartMuscleProtocol: Protocol }, performance, TextEncoder, TextDecoder,
    btoa, atob, Uint8Array, setInterval() {}, clearInterval() {}, $, Muscle,
    localStorage: { getItem() {} }, SmartStorage: { sizeText: String }, dl() {}, format: String,
    transportName: '未连接', recording: false, finishes: [], session: new Muscle.Session(), render() {},
    link: { bytes: 0, rawBytes: 0, raw: [], pending: new Map(), notifications: 0, messages: 0,
      invalid: 0, maxGap: 0, lastArrival: null, start: 0, rtt: [] }
  });
  function $(id) { return node(id); }
  vm.runInContext("function finishCapture(reason){ recording=false; finishes.push(reason) }", context);
  for (const file of ['transport', 'stability']) {
    vm.runInContext(fs.readFileSync(require.resolve('../assets/studio/' + file + '.js'), 'utf8'), context);
  }
  return { context, node, run: script => vm.runInContext(script, context) };
}

const boardLines = fs.readFileSync(require.resolve('../assets/studio/data/ws63-bench-12s.txt'), 'utf8').trim().split(/\r?\n/);

test('fragmented real-board stream feeds acquisition and link stability exactly once', () => {
  const { context, node, run } = workspace();
  context.transportName = 'USB 串口';
  context.recording = true;
  node('stStart').onclick();
  const data = Buffer.from('[COLLECTOR] ready\r\n' + boardLines.join('\r\n') + '\r\n');
  let arrivals = 0;
  for (let pos = 0; pos < data.length; pos += 137) {
    context.bytes(data.subarray(pos, pos + 137));
    arrivals++;
  }
  node('stStop').onclick();
  const result = run('Stability.status().ended');
  assert.equal(result.lines, 150);
  assert.equal(result.bad_lines, 0);
  assert.equal(result.arrivals, arrivals);
  assert.equal(result.seq.gaps, 0);
  assert.equal(result.seq.out_of_order, 0);
  assert.equal(result.level, 'good');
  assert.equal(context.session.stats.emg.accepted, 6000);

  node('stStart').onclick();
  context.recording = false;
  context.bytes(Buffer.from([boardLines[0], boardLines[2], 'SMB1:AAAA'].join('\n')+'\n'));
  context.transportLost('USB 串口已断开');
  const second = run('Stability.status().ended');
  assert.equal(second.lines, 3);
  assert.equal(second.bad_lines, 1);
  assert.equal(second.seq.gaps, 3);
  assert.equal(second.seq.out_of_order, 0);
  assert.equal(second.level, 'bad');
});

test('disconnecting a live USB reader releases the lock, finalizes once and closes once', async () => {
  let closeCount = 0, released = false, resolveRead, notifyStarted;
  const started = new Promise(resolve => { notifyStarted = resolve; });
  const reader = {
    async read() { notifyStarted(); return new Promise(resolve => { resolveRead = resolve; }); },
    async cancel() { resolveRead({ done: true }); },
    releaseLock() { released = true; }
  };
  const port = {
    async open({ baudRate }) { assert.equal(baudRate, 115200); },
    readable: { getReader: () => reader },
    async close() { assert.ok(released); closeCount++; }
  };
  const { context, node } = workspace({ serial: { requestPort: async () => port } });
  const capture = node('serialConnect').onclick();
  await started;
  assert.equal(context.transportName, 'USB 串口');
  context.recording = true;
  await node('disconnect').onclick();
  await capture;
  assert.equal(context.transportName, '未连接');
  assert.equal(context.finishes.length, 1);
  assert.equal(closeCount, 1);
  assert.equal(node('serialConnect').disabled, false);
});

test('disconnect while the serial chooser is open does not reopen the device', async () => {
  let choose, opened = false;
  const { node, context } = workspace({ serial: { requestPort: () => new Promise(resolve => { choose = resolve; }) } });
  const pending = node('serialConnect').onclick();
  await node('disconnect').onclick();
  choose({ async open() { opened = true; } });
  await pending;
  assert.equal(opened, false);
  assert.equal(context.transportName, '未连接');
});

test('a board clock rewind finalizes the previous capture without merging new samples', () => {
  const { context } = workspace();
  context.transportName = 'USB 串口';
  context.recording = true;
  context.line(boardLines[149]);
  context.line(boardLines[0]);
  assert.match(context.finishes[0], /板端时间已回退/);
  assert.equal(context.session.stats.emg.accepted, 40);
  assert.equal(context.session.protocol.boardClockRewound, true);
});
