'use strict';

// Windows use host seconds from the start of verify_serial_macos.py.
// Supply three stable intervals per cycle, excluding the transitions.
const fs = require('node:fs');
const [file, mode, ...intervals] = process.argv.slice(2);
if (!['control', 'observed'].includes(mode) || !intervals.length || intervals.length % 3) {
  throw Error('Usage: node compare-flex-windows.cjs samples.json control|observed start:end start:end start:end [...]');
}

const capture = JSON.parse(fs.readFileSync(file, 'utf8'));
if (!capture.samples?.length || capture.decodeErrors || capture.missing || capture.backward) {
  throw Error('A continuous decoded CH4 capture is required for window comparison');
}

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

let previousEnd = -Infinity;
function summarize(interval) {
  if (!/^\d+(?:\.\d+)?:\d+(?:\.\d+)?$/.test(interval)) throw Error('Invalid interval: ' + interval);
  const [start, end] = interval.split(':').map(Number);
  if (start < previousEnd || end <= start || start < capture.samples[0].host_block_s ||
      end > capture.samples.at(-1).host_block_s) throw Error('Interval overlaps or exceeds capture: ' + interval);
  previousEnd = end;
  const samples = capture.samples.filter(s => s.host_block_s >= start && s.host_block_s < end);
  if (!samples.length) throw Error('No samples in interval: ' + interval);
  const raw = samples.map(s => s.raw);
  const center = median(raw);
  return { start, end, count: raw.length, median: center,
    medianAbsoluteDeviation: median(raw.map(v => Math.abs(v - center))) };
}

const cycles = [];
for (let i = 0; i < intervals.length; i += 3) {
  const windows = intervals.slice(i, i + 3).map(summarize);
  const [before, during, after] = windows.map(w => w.median);
  cycles.push({ windows, duringMinusBefore: during - before, afterMinusBefore: after - before });
}
console.log(JSON.stringify({ mode, input: file, unit: 'ADC counts', cycles }, null, 2));
