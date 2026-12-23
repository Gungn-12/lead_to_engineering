'use strict';
// Offline audit of an actual verify_serial_macos log. No synthetic samples.
const fs = require('node:fs');
require('../assets/studio/filters.js'); // Match the browser's causal filter setup.
const Protocol = require('../assets/studio/smartmuscle-protocol.js');
const Muscle = require('../assets/studio/engine.js');
if (!process.argv[2]) throw Error('Usage: node tests/audit-board-log.cjs <serial.log>');
const session = new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50,
  emgUnit: 'uV', accUnit: 'm/s2', gyroUnit: 'rad/s' });
const result = { blocks: 0, decodeErrors: 0, nonNineAxisBlocks: 0,
  sequenceGaps: 0, overlappingBlocks: 0, minBlockMs: null, maxBlockMs: null,
  expected: { emg: 0, imu: 0, flex: 0 } };
let previous;
for (const line of fs.readFileSync(process.argv[2], 'utf8').split(/\r?\n/)) {
  const match = line.match(/^(?:\d+\.\d+\s+)?(SMB1:.*)$/);
  if (!match) continue;
  let block;
  try { block = Protocol.decodeLine(match[1]); }
  catch { result.decodeErrors++; continue; }
  result.blocks++;
  if (block.diagnostics.imuAxes !== 9 || !block.packets.some(p => p.stream === 'imu')) result.nonNineAxisBlocks++;
  const emg = block.packets.find(p => p.stream === 'emg');
  if (previous && emg) {
    const dt = emg.t0_ms - previous.t0_ms;
    result.minBlockMs = Math.min(result.minBlockMs ?? dt, dt);
    result.maxBlockMs = Math.max(result.maxBlockMs ?? dt, dt);
    if (emg.seq !== previous.seq + previous.samples.length) result.sequenceGaps++;
    if (emg.t0_ms <= previous.t0_ms + (previous.samples.length - 1) * 1000 / previous.fs_hz) result.overlappingBlocks++;
  }
  previous = emg;
  for (const packet of block.packets) result.expected[packet.stream] += packet.samples.length;
  Muscle.packet(block.packets, session);
}
result.engine = session.stats;
result.pass = result.blocks > 0 && result.decodeErrors === 0 && result.nonNineAxisBlocks === 0 &&
  result.sequenceGaps === 0 && result.overlappingBlocks === 0 &&
  Object.keys(result.expected).every(k => session.stats[k].accepted === result.expected[k] && session.stats[k].gaps === 0);
console.log(JSON.stringify(result, null, 2));
process.exitCode = result.pass ? 0 : 1;
