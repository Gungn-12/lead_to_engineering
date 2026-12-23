// A17 7C · explicit runtime mode controller (closed / shadow / takeover) + rollback.
//
// REPAIR-1 (S1/S2):
//   * the qualification set is a #private field; it can never be supplied or
//     mutated through a public property.  Non-test controllers reject ANY
//     non-empty qualification input (Array, Set, any iterable) and stay empty.
//   * a second requestTakeover while already in takeover is rejected with
//     A17_TAKEOVER_ALREADY_ACTIVE and does NOT overwrite previousMode, so one
//     rollback reliably returns to the last safe mode (shadow/closed) and
//     outlets are no longer called.
//
// Production has NO qualified takeover path: the A09 repetition ledger and the
// A16 prompt outlet are not ported to JS end-to-end.  `testOnly:true` is only
// for the unit-test harness; it is never a production qualification.

export const A17_MODES = Object.freeze({ CLOSED: "closed", SHADOW: "shadow", TAKEOVER: "takeover" });

export class RuntimeModeError extends Error {
  constructor(code, message) {
    super(`[${code}] ${message}`);
    this.name = "RuntimeModeError";
    this.code = code;
  }
}

export class RuntimeModeController {
  #qualifiedPaths;
  #mode = A17_MODES.CLOSED;
  #previousMode = A17_MODES.CLOSED;
  #takeoverPath = null;

  constructor({ qualifiedPaths = [], outlets = null, testOnly = false } = {}) {
    const testOnlyFlag = testOnly === true;
    // Normalise any iterable (Array/Set/...) BEFORE the gate: a non-empty Set
    // must not slip past a `.length` check.
    let paths = [];
    if (qualifiedPaths !== undefined && qualifiedPaths !== null) {
      if (typeof qualifiedPaths === "string") paths = [qualifiedPaths];
      else if (typeof qualifiedPaths[Symbol.iterator] === "function") paths = Array.from(qualifiedPaths);
      else if (typeof qualifiedPaths === "object") paths = Array.from(qualifiedPaths.qualified_paths || []);
      else paths = [qualifiedPaths];
    }
    if (!testOnlyFlag && paths.length > 0) {
      throw new RuntimeModeError(
        "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN",
        "production qualification is empty; a non-empty qualifiedPaths is rejected outside a testOnly:true harness",
      );
    }
    this.testOnly = testOnlyFlag;
    this.#qualifiedPaths = new Set(paths.map(String));
    this.outlets = outlets;
    this._shadowSession = null;
    this._transitionLog = [];
    this._outletCalls = { repetition: 0, feedback: 0 };
  }

  /** Public read-only view; cannot be used to add qualifications. */
  get qualifiedPaths() {
    return Object.freeze([...this.#qualifiedPaths]);
  }

  get mode() {
    return this.#mode;
  }

  _log(event, detail = {}) {
    this._transitionLog.push({ from: this.#previousMode, mode: this.#mode, event, ...detail });
  }

  status() {
    return {
      mode: this.#mode,
      previous_mode: this.#previousMode,
      qualified_paths: [...this.#qualifiedPaths],
      test_only: this.testOnly === true,
      shadow_session: this._shadowSession !== null,
      takeover_path: this.#takeoverPath,
      outlet_calls: { ...this._outletCalls },
      transitions: this._transitionLog.slice(-20),
    };
  }

  /** closed (or shadow) -> read-only shadow.  No outlets are used in shadow. */
  enableShadow({ shadowSession = null } = {}) {
    if (this.#mode === A17_MODES.TAKEOVER) {
      throw new RuntimeModeError("A17_MODE_TRANSITION_INVALID", "rollback before leaving takeover");
    }
    this.#previousMode = this.#mode;
    this._shadowSession = shadowSession;
    this.#mode = A17_MODES.SHADOW;
    this.#takeoverPath = null;
    this._log("enable_shadow");
    return this.status();
  }

  /**
   * Explicit takeover.  Requires:
   *   explicit === true,
   *   path in the (test-only) private qualification registry,
   *   outlets.emitRepetition / outlets.emitFeedback / outlets.readOldSession.
   * Repeated request while already in takeover is rejected and keeps the
   * original previousMode (so one rollback is sufficient and final).
   */
  requestTakeover({ path = null, explicit = false, outlets = null } = {}) {
    if (this.#mode === A17_MODES.TAKEOVER) {
      throw new RuntimeModeError(
        "A17_TAKEOVER_ALREADY_ACTIVE",
        "takeover is already active; repeated takeover is rejected and previousMode is preserved",
      );
    }
    if (explicit !== true) {
      throw new RuntimeModeError("A17_TAKEOVER_NOT_EXPLICIT", "takeover requires explicit===true; no implicit takeover");
    }
    if (!path || !this.#qualifiedPaths.has(path)) {
      throw new RuntimeModeError(
        "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH",
        `path ${JSON.stringify(path)} is not qualified (production qualifiedPaths is empty in 7C)`,
      );
    }
    const target = outlets || this.outlets;
    if (
      !target ||
      typeof target.emitRepetition !== "function" ||
      typeof target.emitFeedback !== "function" ||
      typeof target.readOldSession !== "function"
    ) {
      throw new RuntimeModeError(
        "A17_TAKEOVER_BLOCKED_OUTLET_MISSING",
        "takeover needs A09-equivalent emitRepetition + A16-equivalent emitFeedback + readOldSession",
      );
    }
    this.outlets = target;
    this.#previousMode = this.#mode;
    this.#mode = A17_MODES.TAKEOVER;
    this.#takeoverPath = path;
    this._log("request_takeover", { path });
    return this.status();
  }

  /** Roll back: takeover -> previous mode (shadow or closed); shadow -> closed. */
  rollback(reason = "manual_rollback") {
    if (this.#mode === A17_MODES.CLOSED) {
      throw new RuntimeModeError("A17_ROLLBACK_NOT_ACTIVE", "already closed");
    }
    const from = this.#mode;
    let target = from === A17_MODES.TAKEOVER ? this.#previousMode : A17_MODES.CLOSED;
    if (target === A17_MODES.TAKEOVER) target = A17_MODES.CLOSED; // never stay in takeover after rollback
    this.#mode = target;
    this.#previousMode = A17_MODES.CLOSED;
    this.#takeoverPath = null;
    this._log("rollback", { reason, rolled_back_from: from });
    return { status: this.status(), rolled_back_from: from, mode: this.#mode, reason };
  }

  /** During takeover only: publish a repetition through the A09-equivalent outlet. */
  emitRepetition(event) {
    if (this.#mode !== A17_MODES.TAKEOVER) return { emitted: false, reason: "not_in_takeover" };
    this._outletCalls.repetition += 1;
    this.outlets.emitRepetition(event);
    return { emitted: true, outlet: "a09_equivalent" };
  }

  /** During takeover only: publish one permitted prompt through the A16-equivalent outlet. */
  emitFeedback(feedback) {
    if (this.#mode !== A17_MODES.TAKEOVER) return { emitted: false, reason: "not_in_takeover" };
    this._outletCalls.feedback += 1;
    this.outlets.emitFeedback(feedback);
    return { emitted: true, outlet: "a16_equivalent" };
  }

  /** Old sessions stay readable in every mode; reads are delegated, never rewritten. */
  readOldSession(sessionId) {
    if (!this.outlets || typeof this.outlets.readOldSession !== "function") {
      throw new RuntimeModeError("A17_OLD_SESSION_READER_MISSING", "no read-only old-session reader installed");
    }
    return this.outlets.readOldSession(sessionId);
  }
}
