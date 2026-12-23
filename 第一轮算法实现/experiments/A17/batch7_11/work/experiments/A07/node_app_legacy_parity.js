'use strict';
// Read-only JS parity fixture builder.  It requires the original App sources
// (no writes there) and writes only the requested output path under
// experiments/A07/fixed_vectors/.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const E = path.resolve(__dirname, '..', '..');
const studio = path.resolve(E, '..', '工程文档', '1. 软件部分', 'SmartMuscle-source', 'assets', 'studio');
const enginePath = path.join(studio, 'engine.js');
const filtersPath = path.join(studio, 'filters.js');

require(filtersPath);
const Muscle = require(enginePath);
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const outPath = process.argv[3];

const joined = input.joined_samples_uv;
const notch = new Muscle.Filter(globalThis.SignalFilters['500'].notch50);
const band = new Muscle.Filter(globalThis.SignalFilters['500'].band);
const filtered = joined.map((value) => band.next(notch.next(value)));
const spectrum = Muscle.powerSpectrum(filtered, input.fs_hz);

// Also exercise the two original chunks through the same filter state.  A
// continuous stream must equal the joined result; this records chunking parity
// rather than introducing a separate definition.
const notch2 = new Muscle.Filter(globalThis.SignalFilters['500'].notch50);
const band2 = new Muscle.Filter(globalThis.SignalFilters['500'].band);
let chunked = [];
for (const chunk of input.chunks) {
  for (const value of chunk.samples_uv) chunked.push(band2.next(notch2.next(value)));
}

const sha = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const result = {
  schema_version: 'a07.app_legacy_node_parity.v1',
  node_version: process.version,
  engine_js_path: enginePath,
  engine_js_sha256: sha(enginePath),
  filters_js_path: filtersPath,
  filters_js_sha256: sha(filtersPath),
  input_sha256: sha(process.argv[2]),
  fs_hz: input.fs_hz,
  filter: {
    notch: '50',
    chain_order: 'notch_then_band',
    initial_state: 'zeros',
    filtered_js: filtered,
    chunked_equals_joined: JSON.stringify(chunked) === JSON.stringify(filtered),
  },
  app_legacy: {
    mdf: spectrum === null ? null : spectrum.mdf,
    mnf: spectrum === null ? null : spectrum.mnf,
    df: spectrum === null ? null : spectrum.df,
    freq: spectrum === null ? null : spectrum.freq,
    power: spectrum === null ? null : spectrum.power,
    n_input: filtered.length,
    window_samples: Math.min(512, 2 ** Math.floor(Math.log2(filtered.length))),
    window_offsets: [0],
    n_windows: 1,
  },
};
fs.writeFileSync(outPath, JSON.stringify(result, null, 1) + '\n', 'utf8');
console.log('wrote', outPath);
