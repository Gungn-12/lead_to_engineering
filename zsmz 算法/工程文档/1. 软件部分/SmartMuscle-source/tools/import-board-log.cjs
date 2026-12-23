'use strict';
// Convert a verify_serial_macos log into an explicitly non-human bench session.
// Uses the same causal filters and packet decoder as the browser.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
require('../assets/studio/filters.js');
const Protocol = require('../assets/studio/smartmuscle-protocol.js');
const Muscle = require('../assets/studio/engine.js');
const [input, output, firmwareHash] = process.argv.slice(2);
if (!input || !output) throw Error('Usage: node tools/import-board-log.cjs <verify.log> <new-session.json> [firmware-all-sha256]');
if (firmwareHash && !/^[a-f0-9]{64}$/.test(firmwareHash)) throw Error('Invalid firmware SHA-256');
const bytes = fs.readFileSync(input);
const session = new Muscle.Session({ emgFs: 500, imuFs: 100, flexFs: 50,
  emgUnit: 'uV', accUnit: 'm/s2', gyroUnit: 'rad/s' }, 'bench');
session.protocol = { ...session.protocol, subject: '', exercise: '台架采集验证（非人体实验）',
  monitorMode: 'observation', notes: '串口日志离线导入；佩戴状态未核实，未完成标定，无本人 RPE。' };
let blocks = 0, nonNineAxisBlocks = 0, previousTime = null;
for (const line of bytes.toString('utf8').split(/\r?\n/)) {
  const match = line.match(/^(?:\d+\.\d+\s+)?(SMB1:.*)$/);
  if (!match) continue;
  const block = Protocol.decodeLine(match[1]); // Abort on corrupted data.
  if (previousTime !== null && block.diagnostics.t0Us <= previousTime) {
    throw Error('Board clock restarted or moved backwards; split epochs before importing');
  }
  previousTime = block.diagnostics.t0Us;
  blocks++;
  if (block.diagnostics.imuAxes !== 9 || !block.packets.some(p => p.stream === 'imu')) nonNineAxisBlocks++;
  Muscle.packet(block.packets, session);
}
if (!blocks) throw Error('No valid SMB1 blocks');
session.benchEvidence = { log: path.basename(input),
  logSha256: crypto.createHash('sha256').update(bytes).digest('hex'),
  firmwareAllSha256: firmwareHash || null, blocks, nonNineAxisBlocks,
  humanExperiment: false, calibrated: false, causalFiltersApplied: true };
const body = JSON.stringify(session.snapshot());
fs.writeFileSync(output, body, { flag: 'wx' });
console.log(JSON.stringify({ output: path.resolve(output), blocks, nonNineAxisBlocks,
  bytes: Buffer.byteLength(body), sha256: crypto.createHash('sha256').update(body).digest('hex'),
  stats: session.stats }, null, 2));
