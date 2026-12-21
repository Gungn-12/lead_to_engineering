// A17 7A · deterministic parity comparator (shared by the CLI and the first-divergence demo).
// Floating rule: abs(a-e) <= max(atol, rtol*max(abs(a),abs(e))).
// Discrete rule: JSON structural equality.  The FIRST divergence is the first
// element in the fixed comparison traversal order that is not equal.

export const DEFAULT_TOLERANCE = { rtol: 1e-9, atol: 1e-12 };

export function isClose(a, e, tol = DEFAULT_TOLERANCE) {
  if (Object.is(a, e)) return true;
  if (typeof a !== "number" || typeof e !== "number") return false;
  if (!Number.isFinite(a) || !Number.isFinite(e)) return false;
  const diff = Math.abs(a - e);
  return diff <= Math.max(tol.atol, tol.rtol * Math.max(Math.abs(a), Math.abs(e)));
}

export function numberArrayCheck(actual, expected, tol, id, prefix, meta = {}) {
  let first = null;
  let maxAbs = 0;
  let maxRel = 0;
  let compared = 0;
  if (!Array.isArray(actual) || !Array.isArray(expected) || actual.length !== expected.length) {
    first = {
      path: `${prefix}.length`,
      expected: expected?.length,
      actual: actual?.length,
      reason: "length_mismatch",
    };
    return {
      id,
      kind: "float_array",
      ...meta,
      ok: false,
      compared,
      max_abs_diff: null,
      max_rel_diff: null,
      first_divergence: first,
    };
  }
  for (let i = 0; i < expected.length; i += 1) {
    const a = actual[i];
    const e = expected[i];
    compared += 1;
    const diff = Math.abs(a - e);
    const rel = e !== 0 ? diff / Math.abs(e) : diff === 0 ? 0 : Infinity;
    maxAbs = Math.max(maxAbs, diff);
    if (Number.isFinite(rel)) maxRel = Math.max(maxRel, rel);
    if (!isClose(a, e, tol) && first === null) {
      first = {
        path: `${prefix}[${i}]`,
        expected: e,
        actual: a,
        abs_diff: diff,
        rel_diff: Number.isFinite(rel) ? rel : "inf",
      };
    }
  }
  return {
    id,
    kind: "float_array",
    ...meta,
    ok: first === null,
    compared,
    max_abs_diff: maxAbs,
    max_rel_diff: maxRel,
    first_divergence: first,
  };
}

export function discreteCheck(actual, expected, id, prefix, meta = {}) {
  const ok = JSON.stringify(actual) === JSON.stringify(expected);
  return {
    id,
    kind: "discrete",
    ...meta,
    ok,
    compared: 1,
    first_divergence: ok ? null : { path: prefix, expected, actual },
  };
}

/** First failing check in the stable check order (or null when all pass). */
export function firstDivergence(checks) {
  for (const check of checks) {
    if (!check.ok) return { check_id: check.id, ...(check.first_divergence || { path: check.id }) };
  }
  return null;
}
