// A17 round-2 · narrow JS port of A09 RepetitionLedger (main/vision leaf + revision).
// Scope: one-candidate-per-event, no split / bilateral / T4 replan / pairing receipt.
// Unsupported A09 surfaces throw A17Error("A17_A09_NOT_PORTED", ...).
// This is an independent edge-side re-implementation, not a production qualification.

import crypto from "node:crypto";
import { A17Error } from "./errors.mjs";

const SIDES = ["left", "right", "midline", "unknown", "not_applicable"];
const COUNT_CLASSES = ["completed_roundtrip", "attempts", "non_target", "pending", "refused"];

function isFiniteNumber(v) {
  return typeof v === "number" && Number.isFinite(v);
}
function deepCopy(v) {
  return JSON.parse(JSON.stringify(v));
}
function sha1(s) {
  return crypto.createHash("sha1").update(s, "utf8").digest("hex");
}
function stableStringify(v) {
  if (v === null || v === undefined) return "null";
  if (typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(stableStringify).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + stableStringify(v[k])).join(",") + "}";
}
function safeToken(text) {
  let cleaned = String(text).replace(/[^A-Za-z0-9_.:-]/g, "_").replace(/^[_.:-]+/, "");
  if (!cleaned) cleaned = "x";
  if (cleaned.length > 100) cleaned = cleaned.slice(0, 70) + "-" + sha1(cleaned).slice(0, 20);
  return cleaned;
}

function emptySideCounts() {
  const r = {};
  for (const c of COUNT_CLASSES) r[c] = 0;
  return r;
}

function emptyCounts() {
  const bySide = {};
  for (const s of SIDES) bySide[s] = emptySideCounts();
  return {
    completed_roundtrip: 0,
    event_units: 0,
    attempts: 0,
    non_target: 0,
    pending: 0,
    refused: 0,
    bilateral_groups: 0,
    by_side: bySide,
    alternating_relations: 0,
  };
}

function candidateId(c) {
  return c && (c.id ?? c.candidate_id);
}

/** Is this candidate a countable completed roundtrip under the narrow port? */
function classifyCandidate(c) {
  if (c.valid === false || c.countable === false && c.status === "retracted") return { status: "refused", count_class: "refused", countable: false };
  if (c.status === "pending" || c.status === "provisional") return { status: "provisional", count_class: "pending", countable: false };
  if (c.outcome_hint === "non_target" || c.kind === "non_target") return { status: "confirmed", count_class: "non_target", countable: false };
  if (c.outcome_hint === "attempt" || c.complete === false) return { status: "confirmed", count_class: "attempt", countable: false };
  return { status: "confirmed", count_class: "completed_roundtrip", countable: true };
}

function candidateToEvent(c, ledger, origin) {
  const cid = candidateId(c);
  const start = Number(c.start_ms);
  const end = Number(c.end_ms);
  if (!isFiniteNumber(start) || !isFiniteNumber(end) || !(end > start)) {
    throw new A17Error("CANDIDATE_INPUT_ERROR", `candidate ${JSON.stringify(cid)} has invalid [start_ms,end_ms)`);
  }
  const revRaw = c.revision === undefined || c.revision === null ? 1 : c.revision;
  if (!Number.isInteger(revRaw) || revRaw < 1) throw new A17Error("CANDIDATE_INPUT_ERROR", "revision must be integer >= 1");
  const side = SIDES.includes(c.side) ? c.side : "unknown";
  const cls = classifyCandidate(c);
  const sourceIds = Array.isArray(c.source_ids) ? [...c.source_ids] : (c.source_path ? [String(c.source_path)] : []);
  const ev = {
    id: "rep-" + safeToken(cid),
    revision: revRaw,
    session_id: c.session_id ?? ledger.sessionId,
    set_id: c.set_id ?? ledger.setId,
    ordinal: 0,
    start_ms: start,
    end_ms: end,
    side,
    status: cls.status,
    countable: cls.countable,
    count_class: cls.count_class,
    reason: null,
    source_ids: sourceIds,
    candidate_ids: [cid],
    evidence_ids: Array.isArray(c.evidence_ids) ? [...c.evidence_ids] : [],
    provenance: [{
      candidate_id: cid, origin, source_path: c.source_path ?? null,
      source_ids: sourceIds, kind: c.kind ?? null, side,
      start_ms: start, end_ms: end,
      event_time_ms: c.event_time_ms ?? null, available_at_ms: c.available_at_ms ?? null,
      score: c.score ?? null, revision: revRaw,
    }],
    start_uncertainty_ms: c.start_uncertainty_ms ?? null,
    end_uncertainty_ms: c.end_uncertainty_ms ?? null,
    supersedes: [],
    replaced_by: [],
    split_from: null,
    rest_intervals: [],
    split_branch: null,
    split_decision: null,
    flags: [],
    handoff: null,
    available_at_ms: isFiniteNumber(c.available_at_ms) ? Number(c.available_at_ms) : end,
    revision_time_ms: isFiniteNumber(c.revision_time_ms) ? Number(c.revision_time_ms) : (isFiniteNumber(c.available_at_ms) ? Number(c.available_at_ms) : end),
    event_time_ms: end,
  };
  return ev;
}

export class RepetitionLedger {
  constructor(arg = "sess-a09", setId = "set-a09") {
    if (arg && typeof arg === "object") {
      this.sessionId = arg.session_id ?? arg.sessionId ?? "sess-a09";
      this.setId = arg.set_id ?? arg.setId ?? "set-a09";
    } else {
      this.sessionId = arg ?? "sess-a09";
      this.setId = setId ?? "set-a09";
    }
    this.reset();
  }

  reset() {
    this._active = new Map(); // candidate id -> current event
    this._history = []; // all accepted revisions
    this._revisions = new Map(); // candidate id -> Map revision->signature
    this._maxRev = new Map();
    this._notices = [];
    this._noticeSeq = 0;
    /** @type {null|any} */
    this._last = null;
  }

  startSession(sessionId, setId = null) {
    this.sessionId = sessionId;
    if (setId !== null) this.setId = setId;
    this.reset();
    return this.activeReps();
  }

  startSet(setId) {
    this.setId = setId;
    this._active = new Map();
    this._history = [];
    this._revisions = new Map();
    this._maxRev = new Map();
    this._notices = [];
    this._noticeSeq = 0;
    return this.activeReps();
  }

  _notice(reason, event) {
    const n = {
      notice_id: `a09-notice-${this.setId}-${String(this._noticeSeq).padStart(4, "0")}`,
      session_id: this.sessionId,
      set_id: this.setId,
      set_revision: this._noticeSeq,
      reason,
      earliest_affected_ms: event ? event.start_ms : null,
      affected_ids: event ? [event.id] : [],
      replaces: [],
      creates: event ? [{ rep_id: event.id, start_ms: event.start_ms, end_ms: event.end_ms, source_ids: [...event.source_ids], session_id: this.sessionId }] : [],
      revision_time_ms: event ? event.revision_time_ms : null,
    };
    this._noticeSeq += 1;
    this._notices.push(n);
    return n;
  }

  _counts() {
    const counts = emptyCounts();
    const active = [...this._active.values()].sort((a, b) => (a.start_ms - b.start_ms) || a.id.localeCompare(b.id));
    for (const e of active) {
      if (e.countable) {
        counts.completed_roundtrip += 1;
        counts.event_units += 1;
        if (counts.by_side[e.side] && COUNT_CLASSES.includes(e.count_class)) counts.by_side[e.side][e.count_class] += 1;
      } else if (e.count_class === "pending") {
        counts.pending += 1;
        counts.by_side[e.side].pending += 1;
      } else if (e.count_class === "attempt") {
        counts.attempts += 1;
        counts.by_side[e.side].attempts += 1;
      } else if (e.count_class === "non_target") {
        counts.non_target += 1;
        counts.by_side[e.side].non_target += 1;
      } else if (e.count_class === "refused") {
        counts.refused += 1;
        counts.by_side[e.side].refused += 1;
      }
    }
    return counts;
  }

  _view() {
    const events = [...this._active.values()].sort((a, b) => (a.start_ms - b.start_ms) || a.id.localeCompare(b.id));
    events.forEach((e, i) => { e.ordinal = i + 1; });
    return {
      session_id: this.sessionId,
      set_id: this.setId,
      events: deepCopy(events),
      bilateral_groups: [],
      replacement_records: [],
      recompute_notices: deepCopy(this._notices),
      handoffs: [],
      counts: this._counts(),
      pending_event_ids: events.filter((e) => e.count_class === "pending").map((e) => e.id),
      applied_watermark_ms: null,
      refused_events: [],
      alternating_relations: [],
      receipt_results: [],
      superseded_bilateral_groups: [],
      superseded_pairing_receipt_ids: [],
    };
  }

  _result(operation, changed, { newEvents = [], newNotices = [], accepted = [], duplicates = [], acceptedEvidence = [], duplicateEvidence = [], newGroupIds = [] } = {}) {
    const view = this._view();
    const base = {
      operation,
      changed,
      events: view.events,
      bilateral_groups: [],
      replacement_records: [],
      recompute_notices: deepCopy(this._notices),
      new_events: deepCopy(newEvents),
      new_replacements: [],
      new_notices: deepCopy(newNotices),
      counts: view.counts,
      accepted_candidate_ids: accepted,
      duplicate_candidate_ids: duplicates,
      accepted_evidence_ids: acceptedEvidence,
      duplicate_evidence_ids: duplicateEvidence,
      refused_event_ids: [],
      review_event_ids: [],
      receipt_results: [],
      watermark_ms: null,
      notes: [],
      new_group_ids: newGroupIds,
      handoffs: [],
      alternating_relations: [],
      new_alternating_ids: [],
      superseded_group_ids: [],
      to_dict() { return deepCopy({ ...base, to_dict: undefined }); },
    };
    this._last = base;
    return base;
  }

  _asList(x) {
    if (x === undefined || x === null) return [];
    return Array.isArray(x) ? x : [x];
  }

  ingestCandidates({ main = [], flex = [], vision = [], evidence = [] } = {}) {
    return this._ingest({ main: this._asList(main), flex: this._asList(flex), vision: this._asList(vision), evidence: this._asList(evidence) });
  }

  ingestVisualCandidates(candidates = [], evidence = []) {
    return this._ingest({ main: [], flex: [], vision: this._asList(candidates), evidence: this._asList(evidence) });
  }

  _ingest({ main, flex, vision, evidence }) {
    let changed = false;
    const newEvents = [], newNotices = [], accepted = [], duplicates = [];
    const acceptedEvidence = [], duplicateEvidence = [];
    const seenEvidence = this._seenEvidence || (this._seenEvidence = new Set());

    for (const e of evidence) {
      const eid = e.id ?? e.evidence_id;
      if (eid && seenEvidence.has(eid)) duplicateEvidence.push(eid);
      else if (eid) { seenEvidence.add(eid); acceptedEvidence.push(eid); }
    }

    const incoming = [...main.map((c) => ["main", c]), ...vision.map((c) => ["vision", c]), ...flex.map((c) => ["flex", c])];
    for (const [origin, c] of incoming) {
      const cid = candidateId(c);
      if (!cid) throw new A17Error("CANDIDATE_INPUT_ERROR", "candidate needs id/candidate_id");
      const rev = c.revision === undefined || c.revision === null ? 1 : c.revision;
      if (!Number.isInteger(rev) || rev < 1) throw new A17Error("CANDIDATE_INPUT_ERROR", "revision must be integer >= 1");
      const signature = stableStringify(c);
      let byRev = this._revisions.get(cid);
      if (!byRev) { byRev = new Map(); this._revisions.set(cid, byRev); }
      const maxRev = this._maxRev.get(cid) ?? 0;
      if (rev < maxRev) throw new A17Error("CANDIDATE_REVISION_ORDER", `candidate ${cid} revision ${rev} < accepted ${maxRev}`);
      if (byRev.has(rev)) {
        if (byRev.get(rev) === signature) { duplicates.push(cid); continue; }
        throw new A17Error("CANDIDATE_REVISION_CONFLICT", `candidate ${cid} revision ${rev} was replayed with a different payload`);
      }
      const event = candidateToEvent(c, this, origin);
      byRev.set(rev, signature);
      this._maxRev.set(cid, rev);
      this._active.set(cid, event);
      this._history.push(deepCopy(event));
      const notice = this._notice("ingest", event);
      newEvents.push(event); newNotices.push(notice); accepted.push(cid);
      changed = true;
    }
    return this._result("ingest", changed, { newEvents, newNotices, accepted, duplicates, acceptedEvidence, duplicateEvidence });
  }

  resolvePending() { return this._result("resolve_pending", false, {}); }
  counts() { return this._counts(); }
  activeReps() { return this._view(); }
  historyEvents(eventId = null) { return deepCopy(eventId === null ? this._history : this._history.filter((e) => e.id === eventId)); }
  recomputeNotices() { return deepCopy(this._notices); }
  replacementRecords() { return []; }
  handoff() { return []; }
  replacement_records() { return this.replacementRecords(); }
  recompute_notices() { return this.recomputeNotices(); }
  active_reps() { return this.activeReps(); }
  history_events(eventId = null) { return this.historyEvents(eventId); }
  counts_view() { return this.counts(); }

  // Unsupported A09 advanced surfaces: explicit narrow scope.
  ingestPairingReceipts() { throw new A17Error("A17_A09_NOT_PORTED", "A09 pairing receipts / T4 replan are not ported to JS"); }
  ingest_pairing_receipts() { return this.ingestPairingReceipts(); }
  replanPairingReceipts() { throw new A17Error("A17_A09_NOT_PORTED", "A09 replan_pairing_receipts is not ported to JS"); }
  replan_pairing_receipts() { return this.replanPairingReceipts(); }
}

export function createRepetitionLedger(options = {}) { return new RepetitionLedger(options); }
