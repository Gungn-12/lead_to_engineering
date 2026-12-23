// A17 7A · stable error types (codes are part of the handoff contract).

export class A17Error extends Error {
  constructor(code, message, details = {}) {
    super(`[${code}] ${message}`);
    this.name = "A17Error";
    this.code = code;
    this.details = details;
  }
}

export class BundleValidationError extends A17Error {
  constructor(code, message, details = {}) {
    super(code, message, details);
    this.name = "BundleValidationError";
  }
}

export class ModelCompatibilityError extends A17Error {
  constructor(issues, message = "model/feature compatibility check failed") {
    super("model_compatibility_mismatch", message, { issues });
    this.name = "ModelCompatibilityError";
    this.issues = issues;
  }
}

export class FeatureInputError extends A17Error {
  constructor(code, message, details = {}) {
    super(code, message, details);
    this.name = "FeatureInputError";
  }
}

export class A17NotImplementedError extends A17Error {
  constructor(code, message, details = {}) {
    super(code, message, details);
    this.name = "A17NotImplementedError";
  }
}

export class IngestContractError extends A17Error {
  constructor(code, message, details = {}) {
    super(code, message, details);
    this.name = "IngestContractError";
  }
}
