// A17 7B · conditional route selection (A08 route_paths port, A04 FLEX gate).
// Never fills FLEX zeros: a closed FLEX gate removes every FLEX mode with a reason.

export const MODE_COMPONENTS = {
  emg: ["emg"],
  imu: ["imu"],
  flex: ["flex"],
  emg_imu: ["emg", "imu"],
  emg_flex: ["emg", "flex"],
  imu_flex: ["imu", "flex"],
  emg_imu_flex: ["emg", "imu", "flex"],
};
export const REQUIRED_MODES = ["imu", "emg_imu", "emg_imu_flex", "flex", "emg_flex"];
export const PRIMARY_ORDER = ["emg_imu_flex", "emg_imu", "imu", "emg", "imu_flex", "emg_flex", "flex"];

function gateDecision(raw, reason) {
  // A17.4: only an actual boolean may open a calibration gate.  Boolean("false")
  // is true in JS and must never enable FLEX: non-boolean input is conservatively
  // downgraded to a closed gate with an explicit reason.
  if (typeof raw !== "boolean") return { use_flex: false, reason: "flex_gate_non_boolean" };
  return { use_flex: raw, reason: reason ?? null };
}

export function flexGate(calibration) {
  if (calibration === null || calibration === undefined) {
    return { use_flex: false, reason: "calibration_missing" };
  }
  if (typeof calibration === "object") {
    const g = calibration.flex_gate;
    if (g && typeof g === "object") {
      return gateDecision(g.use_flex, g.reason);
    }
    if ("use_flex" in calibration) {
      return gateDecision(calibration.use_flex, calibration.reason);
    }
  }
  return { use_flex: false, reason: "calibration_unreadable" };
}

export function routePaths(calibration = null, options = {}) {
  const available = options.availableModalities ?? ["emg", "imu", "flex"];
  const requested = options.requestedModes ?? REQUIRED_MODES;
  const avail = new Set(available);
  const gate = flexGate(calibration);
  const disabled = {};
  const allowed = [];
  for (const mode of requested) {
    const comps = MODE_COMPONENTS[mode];
    if (!comps) {
      disabled[String(mode)] = "unknown_mode";
      continue;
    }
    const miss = comps.filter((c) => !avail.has(c));
    if (miss.length) {
      disabled[mode] = "missing_modality:" + miss.join("+");
      continue;
    }
    if (comps.includes("flex") && !gate.use_flex) {
      disabled[mode] = `flex_gate_closed:${gate.reason || "flex_uncalibrated"}`;
      continue;
    }
    allowed.push(mode);
  }
  const primary = PRIMARY_ORDER.find((m) => allowed.includes(m)) ?? null;
  const independentFlex = allowed.includes("flex") ? "flex" : null;
  const flexFallback = ["emg_flex", "flex"].filter((m) => allowed.includes(m));
  return {
    allowed_modes: allowed,
    disabled_reasons: disabled,
    flex_gate: gate,
    primary,
    independent_flex: independentFlex,
    flex_fallback_modes: flexFallback,
    available_modalities: Array.from(avail).sort(),
  };
}

export function noFlexFallback(allowedModes) {
  const aset = new Set(allowedModes);
  return ["emg_imu", "imu", "emg"].filter((m) => aset.has(m));
}
