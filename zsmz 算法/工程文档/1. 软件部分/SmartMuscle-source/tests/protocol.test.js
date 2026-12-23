'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Protocol = require('../assets/studio/smartmuscle-protocol.js');
const Muscle = require('../assets/studio/engine.js');

function buildBlock(overrides = {}) {
  const emg = overrides.emg || Array.from({ length: 40 }, (_, i) => -200000 + i * 1000);
  const imu = overrides.imu || Array.from({ length: 8 }, (_, i) => [100 + i, -200 - i, 16384, 10, -20, 30, 40, -50, 60]);
  const flex = overrides.flex || [-420000, -419900, -419800, -419700];
  const imuAxes = imu.length ? imu[0].length : 6;
  const length = 48 + emg.length * 4 + imu.length * imuAxes * 2 + flex.length * 4 + 2;
  const bytes = new Uint8Array(length);
  const view = new DataView(bytes.buffer);
  view.setUint8(0, 1);
  view.setUint8(1, (emg.length ? 1 : 0) | (imu.length ? 2 : 0) | (flex.length ? 4 : 0) | (imu.length && imuAxes === 9 ? 8 : 0));
  view.setUint16(2, emg.length, true);
  view.setUint16(4, imu.length, true);
  view.setUint16(6, flex.length, true);
  view.setUint16(8, 500, true);
  view.setUint16(10, 100, true);
  view.setUint16(12, 50, true);
  view.setUint32(16, 120, true);
  view.setUint32(20, 24, true);
  view.setUint32(24, 12, true);
  const t0Us = 123456000;
  view.setUint32(28, t0Us >>> 0, true);
  view.setUint32(32, Math.floor(t0Us / 0x100000000), true);
  view.setUint32(36, 2, true);
  view.setUint32(40, 3, true);
  view.setUint32(44, 4, true);
  let offset = 48;
  for (const value of emg) { view.setInt32(offset, value, true); offset += 4; }
  for (const sample of imu) for (const value of sample) { view.setInt16(offset, value, true); offset += 2; }
  for (const value of flex) { view.setInt32(offset, value, true); offset += 4; }
  view.setUint16(offset, Protocol.crc16Ccitt(bytes, offset), true);
  return `${Protocol.PREFIX}${Buffer.from(bytes).toString('base64')}`;
}

test('SMB1 decodes three synchronized streams and diagnostics', () => {
  const decoded = Protocol.decodeLine(buildBlock());
  assert.equal(decoded.packets.length, 3);
  const [emg, imu, flex] = decoded.packets;
  assert.deepEqual([emg.stream, emg.seq, emg.t0_ms, emg.fs_hz, emg.samples.length], ['emg', 120, 123456, 500, 40]);
  assert.ok(Math.abs(emg.samples[0] - (-200000 * 400000 / 8388607)) < 1e-9);
  assert.deepEqual([imu.stream, imu.seq, imu.fs_hz, imu.samples.length], ['imu', 24, 100, 8]);
  assert.ok(Math.abs(imu.samples[0][2] - 9.80665) < 1e-9);
  assert.ok(Math.abs(imu.samples[0][3] - 10 * Math.PI / (131 * 180)) < 1e-12);
  assert.deepEqual(imu.samples[0].slice(6), [6, -7.5, 9]);
  assert.deepEqual([flex.stream, flex.seq, flex.fs_hz, flex.samples.length, flex.samples[0]], ['flex', 12, 50, 4, -420000]);
  assert.deepEqual(decoded.diagnostics, { protocol: 'SMB1', spiErrors: 2, imuErrors: 3, droppedBlocks: 4, emgSeq: 120, imuSeq: 24, flexSeq: 12, t0Us: 123456000, imuAxes: 9 });
});

test('SMB1 output enters the existing session analysis engine', () => {
  const decoded = Protocol.decodeLine(buildBlock());
  const session = new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50, emgUnit: 'uV', accUnit: 'm/s2', gyroUnit: 'rad/s' });
  Muscle.packet(decoded.packets, session);
  assert.deepEqual([session.stats.emg.accepted, session.stats.imu.accepted, session.stats.flex.accepted], [40, 8, 4]);
  assert.equal(session.stats.emg.gaps, 0);
  assert.equal(session.stats.imu.gaps, 0);
  assert.equal(session.stats.flex.gaps, 0);
  assert.deepEqual([session.raw.imu[0].mx, session.raw.imu[0].my, session.raw.imu[0].mz], [6, -7.5, 9]);
  assert.equal(session.cursor, 123534);
});

test('SMB1 accepts six-axis fallback when the magnetometer is unavailable', () => {
  const imu = Array.from({ length: 8 }, () => [0, 0, 16384, 0, 0, 0]);
  const decoded = Protocol.decodeLine(buildBlock({ imu }));
  assert.equal(decoded.diagnostics.imuAxes, 6);
  assert.equal(decoded.packets.find(packet => packet.stream === 'imu').samples[0].length, 6);
  const session = new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50 });
  Muscle.packet(decoded.packets, session);
  assert.equal(session.stats.imu.accepted, 8);
  assert.equal(session.stats.imu.magMissing, 8);
  require('../assets/studio/quality.js');
  assert.ok(globalThis.SmartQuality.readiness(session).issues.some(s => s.includes('九轴数据不完整')));
});

test('SMB1 rejects a damaged packet by CRC', () => {
  const line = buildBlock();
  const bytes = Buffer.from(line.slice(Protocol.PREFIX.length), 'base64');
  bytes[80] ^= 0x40;
  assert.throws(() => Protocol.decodeLine(Protocol.PREFIX + bytes.toString('base64')), /CRC/);
});

test('non-SMB1 lines are left for JSON or CSV parsers', () => {
  assert.equal(Protocol.decodeLine('{"seq":1}'), null);
});

test('stored raw lines replay SMB1 alongside known firmware diagnostics', () => {
  const session = new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50 });
  for (const line of ['[COLLECTOR] ready', 'APP|[SYS INFO] mem', buildBlock()]) {
    const packet = Protocol.decodeStoredLine(line);
    if (packet) Muscle.packet(packet, session);
  }
  assert.equal(session.stats.emg.accepted, 40);
  assert.equal(session.stats.imu.accepted, 8);
  assert.equal(session.stats.flex.accepted, 4);
  assert.deepEqual(Protocol.decodeStoredLine('{"seq":1}'), { seq: 1 });
  const bytes = Buffer.from(buildBlock().slice(5), 'base64');
  bytes[80] ^= 1;
  assert.throws(() => Protocol.decodeStoredLine('SMB1:' + bytes.toString('base64')), /CRC/);
  assert.throws(() => Protocol.decodeStoredLine('unknown corrupted record'));
});

test('actual file import handler accepts fragmented raw SMB1 export', async () => {
  const vm = require('node:vm');
  const fs = require('node:fs');
  const input = {};
  const messages = [];
  const context = vm.createContext({
    $: () => input, window: { SmartMuscleProtocol: Protocol }, Muscle,
    session: new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50 }),
    recording: false, TextDecoder, Uint8Array, atob,
    fillProtocol() {}, render() {}, toast: text => messages.push(text)
  });
  const handler = fs.readFileSync(require.resolve('../assets/studio/app.js'), 'utf8')
    .split(/\r?\n/).find(line => line.startsWith("$('importFile').onchange="));
  vm.runInContext(handler, context);
  const wire = '[COLLECTOR] ready\r\n' + buildBlock() + '\r\n';
  const raw = JSON.stringify({ schema: 'smartmuscle.raw.v1', packets:
    [wire.slice(0, 37), wire.slice(37, 113), wire.slice(113)]
      .map(chunk => ({ base64: Buffer.from(chunk).toString('base64') })) });
  await input.onchange({ target: { files: [{ size: raw.length, text: async () => raw }] } });
  assert.equal(context.session.stats.emg.accepted, 40);
  assert.equal(context.session.stats.imu.accepted, 8);
  assert.equal(context.session.stats.flex.accepted, 4);
  assert.equal(messages.at(-1), '记录已读入，原始曲线可回看');
});

test('live transport accepts SMB1 interleaved with firmware probes without false parse errors', () => {
  const vm = require('node:vm');
  const fs = require('node:fs');
  const source = fs.readFileSync(require.resolve('../assets/studio/transport.js'), 'utf8');
  const context = vm.createContext({ window: { SmartMuscleProtocol: Protocol }, Muscle,
    session: new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50 }),
    link: { invalid: 0, messages: 0, pending: new Map() }, recording: true, performance, transportName: 'USB 串口',
    $: () => ({ value: 'seq,t_ms,emg' }), diagnostic() {}, toast() {} });
  vm.runInContext(source.slice(source.indexOf('function boardConfigIssue('), source.indexOf('function bytes(')), context);
  for (const text of ['[DEBUG-mag] attempts=100 ready=100', 'xo update temp:4,diff:0,xo:0x3083c', buildBlock()]) context.line(text);
  assert.equal(context.link.invalid, 0);
  assert.equal(context.session.stats.emg.accepted, 40);
  assert.equal(context.session.protocol.boardCapture.blocks, 1);
  assert.equal(context.link.inputs.emg.rate, 500);
  context.line('SMB1:AAAA');
  assert.equal(context.link.invalid, 1); // Corrupt data must still be counted.
  assert.equal(context.session.protocol.boardCapture.errors, 1);
  context.session.config.emgUnit = 'mV';
  context.line(buildBlock());
  assert.equal(context.session.stats.emg.accepted, 40);
  assert.equal(context.session.protocol.boardCapture.errors, 2);
});

test('the bundled WS63 replay produces a twelve-second bench report from wire samples', () => {
  const fs = require('node:fs');
  require('../assets/studio/filters.js');
  const report = require('../assets/studio/report.js');
  const path = require.resolve('../assets/studio/data/ws63-bench-12s.txt');
  const lines = fs.readFileSync(path, 'utf8').trim().split(/\r?\n/);
  const session = new Muscle.Session({ motionEnabled: false, fatigueEnabled: false }, 'bench');
  for (const line of lines) Muscle.packet(Protocol.decodeLine(line).packets, session);
  assert.equal(lines.length, 150);
  assert.deepEqual(Object.values(session.stats).map(s => s.accepted), [6000, 1200, 600]);
  assert.ok(session.windows.length > 0);
  assert.ok(Math.abs(session.cursor - session.raw.emg[0].t_ms - 12000) < 100);
  assert.match(report.html(session.snapshot()), /台架链路验证报告/);
});
