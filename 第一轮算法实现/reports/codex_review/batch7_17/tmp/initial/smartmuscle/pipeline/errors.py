"""Typed errors raised by the A00 runtime control plane.

The public contract vocabulary will be frozen with A01.  These exceptions are
runtime-plumbing errors only; they do not validate research data records.
"""

from __future__ import annotations


class SmartMuscleError(Exception):
    """Base class for A00 pipeline errors."""


class ConfigError(SmartMuscleError):
    """The runtime configuration is unreadable or malformed."""


class ModuleRegistrationError(SmartMuscleError):
    """A module registration is incomplete, duplicated, or unverifiable."""


class RegistryCycleError(ModuleRegistrationError):
    """Required-capability dependencies contain a cycle."""

    def __init__(self, modules: tuple[str, ...]):
        self.modules = modules
        joined = ", ".join(modules)
        super().__init__(f"dependency cycle through modules: {joined}")


class TaskUnavailableError(SmartMuscleError):
    """A named task has no available route with the registered modules."""

    def __init__(self, task: str, missing_required: tuple[str, ...]):
        self.task = task
        self.missing_required = missing_required
        joined = ", ".join(missing_required) if missing_required else "<unspecified>"
        super().__init__(f"task {task!r} is unavailable; missing required: {joined}")


class InvalidEnvelopeError(SmartMuscleError):
    """An incoming runtime envelope violates the frozen runtime envelope contract.

    ``violations`` carries the A01 ``Violation`` objects when validation was
    delegated to ``smartmuscle.core.validate_runtime_envelope``.
    """

    def __init__(self, message: str, *, violations: tuple[object, ...] = ()) -> None:
        super().__init__(message)
        self.violations = tuple(violations)
        self.codes = tuple(
            code
            for violation in self.violations
            for code in (getattr(violation, "code", None),)
            if isinstance(code, str)
        )


class PipelineStateError(SmartMuscleError):
    """An operation requires runtime state that does not exist yet."""


class TimeScaleViolationError(SmartMuscleError):
    """A handler emitted output for a different time scale than its invocation."""

    def __init__(self, module: str, expected: str, observed: str):
        self.module = module
        self.expected = expected
        self.observed = observed
        super().__init__(
            f"module {module!r} emitted {observed!r} during {expected!r} invocation"
        )


class ModuleExecutionError(SmartMuscleError):
    """A module handler raised or returned an invalid output shape."""

    def __init__(self, module: str, scale: str, detail: str):
        self.module = module
        self.scale = scale
        self.detail = detail
        super().__init__(f"module {module!r} failed at {scale}: {detail}")


class RevisionError(SmartMuscleError):
    """A repetition-revision notice is invalid."""


class RevisionOrderError(RevisionError):
    """A revision skipped ahead of the set's next revision."""


class UnknownRepetitionError(RevisionError):
    """The requested repetition id is unknown to the runtime revision view."""
