'use strict'
// Offline diagnostic. Never writes to a device, log, or the imported source tree.
// Each input must first pass the application's own board audit.
const fs = require('node:fs')
const path = require('node:path')
const { execFileSync } = require('node:child_process')
const root = path.resolve(__dirname, '../..')
const app = path.join(root, 'zsmz 算法/工程文档/1. 软件部分/SmartMuscle-source')
const load = name => require(path.join(app, 'assets/studio', name + '.js'))
for (const name of ['filters','temporal','research-tcn','phase-net']) load(name)
const protocol = load('smartmuscle-protocol')
const engine = load('engine')
const streams = ['emg','imu','flex']
const sizes = [50,10,5]

function replay(file, uniform) {
  const session = new engine.Session({}, 'device')
  const model = new PhaseNet.Stream()
  const origins = {}
  let previous = null, windows = 0, badCount = 0, streak = 0, longest = 0, outputs = 0
  for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    const match = line.match(/^(?:\d+\.\d+\s+)?(SMB1:.*)$/)
    if (!match) continue
    const { packets } = protocol.decodeLine(match[1])
    if (uniform) {
      // Diagnostic control only. Preserve each first timestamp and the samples.
      for (const packet of packets) {
        const base = origins[packet.stream] ??= {t:packet.t0_ms, seq:packet.seq}
        packet.t0_ms = base.t + (packet.seq - base.seq) * 1000 / packet.fs_hz
      }
    }
    engine.packet(packets, session)
    const end = Math.floor(Math.min(...streams.map(k => session.last[k].t_ms)) / 100) * 100
    if (end === previous) continue
    if (previous !== null && end !== previous + 100) throw Error('Unexpected time gap')
    previous = end
    windows++
    const wrong = streams.some((k, i) =>
      session.range(k, end-100, end).filter(r => r.t_ms < end).length !== sizes[i])
    if (wrong) badCount++
    const result = model.update(session)
    streak = result ? streak + 1 : 0
    longest = Math.max(streak, longest)
    if (Number.isInteger(result?.researchPhase)) outputs++
  }
  return {windows, badCount, longest, outputs}
}

console.log('log,blocks,clock,windows,count_mismatch,longest_valid_run,phase_outputs')
for (const suffix of ['20261119_100942','20261120_021251','20261120_023548',
                      '20261120_023937','20261120_025034','20261120_025124']) {
  const name = 'verify_' + suffix + '.log'
  const file = path.join(root, '工程文档/0. 电路板调通部分', name)
  const audit = JSON.parse(execFileSync(process.execPath,
      [path.join(app,'tests/audit-board-log.cjs'), file], {encoding:'utf8'}))
  if (!audit.pass) throw Error('Board audit failed for ' + name)
  for (const uniform of [false,true]) {
    const r = replay(file,uniform)
    console.log([name,audit.blocks,uniform?'nominal':'board',r.windows,r.badCount,
        r.longest,r.outputs].join(','))
  }
}
