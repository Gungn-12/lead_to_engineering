// A17 7A · pure fixed-array threshold classification for A08 causal probabilities.
// Mirrors smartmuscle.detection.segmentation.hysteresis_segments exactly:
//   enter: p >= enter for confirm_frames consecutive bins
//   exit : p <  exit  for confirm_frames consecutive bins (p == exit keeps active)
// The streaming DetectorState / availability / Candidate events are 7B and are
// intentionally NOT implemented here.

import { FeatureInputError } from "./errors.mjs";

function boolRuns(flags) {
  const runs = [];
  let start = -1;
  for (let i = 0; i < flags.length; i += 1) {
    if (flags[i] && start < 0) start = i;
    else if (!flags[i] && start >= 0) {
      runs.push([start, i]);
      start = -1;
    }
  }
  if (start >= 0) runs.push([start, flags.length]);
  return runs;
}

export function hysteresisSegments(probabilities, options) {
  const enter = Number(options.enter);
  const exit = Number(options.exit);
  const confirmFrames = Number(options.confirmFrames ?? options.confirm_frames);
  if (!Number.isInteger(confirmFrames) || confirmFrames < 1) {
    throw new FeatureInputError("invalid_confirm_frames", "confirm_frames must be an integer >= 1");
  }
  if (!(0 <= exit && exit <= enter && enter <= 1)) {
    throw new FeatureInputError("invalid_thresholds", "require 0 <= exit <= enter <= 1");
  }
  const p = Float64Array.from(probabilities, Number);
  for (const v of p) {
    if (!Number.isFinite(v)) throw new FeatureInputError("invalid_probabilities", "probabilities contain NaN/Inf");
  }
  const n = p.length;
  if (n === 0) return [];
  const hi = new Uint8Array(n);
  const lo = new Uint8Array(n);
  for (let i = 0; i < n; i += 1) {
    hi[i] = p[i] >= enter ? 1 : 0;
    lo[i] = p[i] < exit ? 1 : 0;
  }
  const entries = boolRuns(hi)
    .filter(([s, e]) => e - s >= confirmFrames)
    .map(([s]) => s);
  const exits = boolRuns(lo)
    .filter(([s, e]) => e - s >= confirmFrames)
    .map(([s]) => s);
  const out = [];
  let j = 0;
  let lastConsidered = -1;
  for (const start of entries) {
    if (start <= lastConsidered) continue;
    const enterConfirm = start + confirmFrames - 1;
    if (enterConfirm >= n) continue;
    while (j < exits.length && exits[j] < start + confirmFrames) j += 1;
    let end;
    let exitConfirm = null;
    let complete = false;
    if (j < exits.length) {
      end = exits[j];
      exitConfirm = end + confirmFrames - 1;
      complete = true;
    } else {
      end = n;
    }
    if (end <= start) continue;
    let mx = -Infinity;
    for (let i = start; i < end; i += 1) if (p[i] > mx) mx = p[i];
    out.push({
      startIndex: start,
      endIndex: end,
      enterConfirmIndex: enterConfirm,
      exitConfirmIndex: exitConfirm,
      complete,
      maxProbability: mx,
    });
    lastConsidered = end - 1;
  }
  return out;
}

/**
 * Fixed-array active mask used for 7A class parity on the A08 fixed vector.
 * The first ``warmupBins`` probabilities are set to 0 before the hysteresis scan,
 * matching causal_candidates_from_probabilities.
 */
export function causalActiveMask(probabilities, thresholds, warmupBins = 50) {
  const p = Float64Array.from(probabilities, Number);
  for (let i = 0; i < Math.min(warmupBins, p.length); i += 1) p[i] = 0;
  const segments = hysteresisSegments(p, {
    enter: thresholds.enter,
    exit: thresholds.exit,
    confirmFrames: thresholds.confirm_frames,
  });
  const active = new Array(p.length).fill(false);
  for (const seg of segments) {
    for (let i = seg.startIndex; i < seg.endIndex; i += 1) active[i] = true;
  }
  return { active, segments };
}
