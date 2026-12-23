// A17 7C · explicit runtime mode controller (closed / shadow / takeover) + rollback.
//
// Production has NO qualified takeover path: the A09 repetition ledger and the
// A16 prompt outlet are not ported to JS end-to-end.  `qualifiedPaths` default
// is empty and cannot be overridden unless `testOnly:true` is passed (unit-test
// harness only).  Takeover also requires explicit===true and real outlet
// functions; without all of these it fails closed and leaves the mode unchanged.

export const A17_MODES = Object.freeze({ CLOSED: "closed", SHADOW: "shadow", TAKEOVER: "takeover" });

export class RuntimeModeError extends Error {
  constructor(code, message) {
    super(`[${code}] ${message}`);
    this.name = "RuntimeModeError";
    this.code = code;
  }
}

export class RuntimeModeController {
  constructor({ qualifiedPaths = [], outlets = null, testOnly = false } = {}) {
    if (qualifiedPaths.length > 0 && testOnly !== true) {
      throw new RuntimeModeError(
        "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN",
        "production qualification is empty; qualifiedPaths may only be supplied by a testOnly harness",
      );
    }
    this.qualifiedPaths = new Set(qualifiedPaths);
    this.outlets = outlets;
    this.testOnly = testOnly;
    this._mode = A17_MODES.CLOSED;
    this._previousMode = A17_MODES.CLOSED;
    this._shadowSession = null;
    this._transitionLog = [];
    this._outletCalls = { repetition: 0, feedback: 0 };
  }

  get mode() {
    return this._mode;
  }

  _log(event, detail = {}) {
    this._transitionLog.push({ from: this._previousMode, mode: this._mode, event, ...detail });
  }

  status() {
    return {
      mode: this._mode,
      previous_mode: this._previousMode,
      qualified_paths: [...this.qualifiedPaths],
      test_only: this.testOnly === true,
      shadow_session: this._shadowSession !== null,
      outlet_calls: { ...this._outletCalls },
      transitions: this._transitionLog.slice(-20),
    };
  }

  /** closed (or shadow) -> read-only shadow.  No outlets are used in shadow. */
  enableShadow({ shadowSession = null } = {}) {
    if (this._mode === A17_MODES.TAKEOVER) {
      throw new RuntimeModeError("A17_MODE_TRANSITION_INVALID", "rollback before leaving takeover");
    }
    this._previousMode = this._mode;
    this._shadowSession = shadowSession;
    this._mode = A17_MODES.SHADOW;
    this._log("enable_shadow");
    return this.status();
  }

  /**
   * Explicit takeover.  Requires:
   *   explicit === true,
   *   path in the (test-only) qualification registry,
   *   outlets.emitRepetition / outlets.emitFeedback / outlets.readOldSession functions.
   * Any failure throws and leaves mode unchanged (fail closed).
   */
  requestTakeover({ path = null, explicit = false, outlets = null } = {}) {
    if (explicit !== true) {
      throw new RuntimeModeError("A17_TAKEOVER_NOT_EXPLICIT", "takeover requires explicit===true; no implicit takeover");
    }
    if (!path || !this.qualifiedPaths.has(path)) {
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
    this._previousMode = this._mode;
    this._mode = A17_MODES.TAKEOVER;
    this._log("request_takeover", { path });
    return this.status();
  }

  /** Roll back: takeover -> previous mode (shadow or closed); shadow -> closed. */
  rollback(reason = "manual_rollback") {
    if (this._mode === A17_MODES.CLOSED) {
      throw new RuntimeModeError("A17_ROLLBACK_NOT_ACTIVE", "already closed");
    }
    const from = this._mode;
    this._mode = from === A17_MODES.TAKEOVER ? this._previousMode : A17_MODES.CLOSED;
    this._previousMode = A17_MODES.CLOSED;
    this._log("rollback", { reason, rolled_back_from: from });
    return { status: this.status(), rolled_back_from: from, mode: this._mode, reason };
  }

  /** During takeover only: publish a repetition through the A09-equivalent outlet. */
  emitRepetition(event) {
    if (this._mode !== A17_MODES.TAKEOVER) return { emitted: false, reason: "not_in_takeover" };
    this._outletCalls.repetition += 1;
    this.outlets.emitRepetition(event);
    return { emitted: true, outlet: "a09_equivalent" };
  }

  /** During takeover only: publish one permitted prompt through the A16-equivalent outlet. */
  emitFeedback(feedback) {
    if (this._mode !== A17_MODES.TAKEOVER) return { emitted: false, reason: "not_in_takeover" };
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
