// Repackage trained weights for the existing offline WebView inference engine.
const fs = require('node:fs')
const path = require('node:path')
const source = path.resolve(__dirname, '../../../../06_算法研究与复算/SmartMuscle-Net/results/validation/tiny.json')
const model = JSON.parse(fs.readFileSync(source, 'utf8'))
if (model.bin_ms !== 100 || model.features.length !== 13 ||
    model.layers.map(layer => layer.d).join() !== '1,2,4,8,1') throw Error('Incompatible phase model')
const weights = model.layers.map(layer => [layer.w, layer.b])
const result = {weights, m:model.mean, s:model.std}
fs.writeFileSync(path.resolve(__dirname, '../assets/studio/research-tcn.js'),
  'globalThis.ResearchTCN=' + JSON.stringify(result) + ';\n')
