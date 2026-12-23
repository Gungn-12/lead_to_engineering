"""Startup diagnostics for a runtime configuration and module registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import RouteSpec, RuntimeConfig
from .registry import Registry

DIAGNOSTICS_SCHEMA = "a00.diagnostics.v1"


@dataclass(frozen=True, slots=True)
class RouteDiagnosis:
    route_id: str
    status: str
    missing_required: tuple[str, ...] = ()
    missing_optional: tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        return self.status == "available"

    def as_dict(self) -> dict[str, Any]:
        return {
            "route_id": self.route_id,
            "status": self.status,
            "missing_required": list(self.missing_required),
            "missing_optional": list(self.missing_optional),
        }


@dataclass(frozen=True, slots=True)
class TaskDiagnosis:
    name: str
    status: str
    routes: tuple[RouteDiagnosis, ...] = ()

    @property
    def available(self) -> bool:
        return self.status == "available"

    @property
    def available_routes(self) -> tuple[str, ...]:
        return tuple(route.route_id for route in self.routes if route.available)

    @property
    def missing_required(self) -> tuple[str, ...]:
        missing: set[str] = set()
        for route in self.routes:
            missing.update(route.missing_required)
        return tuple(sorted(missing))

    def as_dict(self) -> dict[str, Any]:
        return {
            "task": self.name,
            "status": self.status,
            "available_routes": list(self.available_routes),
            "routes": [route.as_dict() for route in self.routes],
        }


@dataclass(frozen=True, slots=True)
class ModuleIssue:
    module: str
    missing_required: tuple[str, ...]
    missing_optional: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "module": self.module,
            "missing_required": list(self.missing_required),
            "missing_optional": list(self.missing_optional),
        }


@dataclass(frozen=True, slots=True)
class DiagnosticsReport:
    """A reviewable, serializable startup diagnosis."""

    profile: str
    schema_version: str
    registered_modules: tuple[str, ...] = ()
    usable_modules: tuple[str, ...] = ()
    usable_capabilities: tuple[str, ...] = ()
    module_issues: tuple[ModuleIssue, ...] = ()
    tasks: tuple[TaskDiagnosis, ...] = ()

    @property
    def ok(self) -> bool:
        return all(task.available for task in self.tasks)

    @property
    def state(self) -> str:
        if not self.tasks:
            return "empty"
        return "ready" if self.ok else "blocked"

    @property
    def available_tasks(self) -> tuple[str, ...]:
        return tuple(task.name for task in self.tasks if task.available)

    @property
    def blocked_tasks(self) -> tuple[str, ...]:
        return tuple(task.name for task in self.tasks if not task.available)

    def task(self, name: str) -> TaskDiagnosis:
        for task in self.tasks:
            if task.name == name:
                return task
        raise KeyError(f"unknown task: {name}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": DIAGNOSTICS_SCHEMA,
            "state": self.state,
            "ok": self.ok,
            "profile": self.profile,
            "runtime_schema_version": self.schema_version,
            "registered_modules": list(self.registered_modules),
            "usable_modules": list(self.usable_modules),
            "usable_capabilities": list(self.usable_capabilities),
            "module_issues": [issue.as_dict() for issue in self.module_issues],
            "available_tasks": list(self.available_tasks),
            "blocked_tasks": list(self.blocked_tasks),
            "tasks": [task.as_dict() for task in self.tasks],
        }


def _diagnose_route(route: RouteSpec, usable_caps: set[str]) -> RouteDiagnosis:
    missing_required = tuple(
        sorted(cap for cap in route.requires if cap not in usable_caps)
    )
    missing_optional = tuple(
        sorted(cap for cap in route.optional if cap not in usable_caps)
    )
    return RouteDiagnosis(
        route_id=route.route_id,
        status="blocked" if missing_required else "available",
        missing_required=missing_required,
        missing_optional=missing_optional,
    )


def build_diagnostics(config: RuntimeConfig, registry: Registry) -> DiagnosticsReport:
    """Validate every configured route and every registered module dependency.

    Missing optional capabilities are warnings only.  A blocked task does not
    block an independent task.  An empty task list is a valid diagnostic state.
    """

    usable_caps = set(registry.usable_capabilities)
    task_reports: list[TaskDiagnosis] = []
    for task in config.tasks:
        route_reports = tuple(
            _diagnose_route(route, usable_caps) for route in task.routes
        )
        task_reports.append(
            TaskDiagnosis(
                name=task.name,
                status=(
                    "available"
                    if any(route.available for route in route_reports)
                    else "blocked"
                ),
                routes=route_reports,
            )
        )

    issues: list[ModuleIssue] = []
    for name in sorted(binding.spec.name for binding in registry.bindings):
        if name in registry.usable_names:
            continue
        spec = registry.binding(name).spec
        missing_required = registry.missing_required_for_module(name)
        missing_optional = tuple(
            cap for cap in spec.optional_requires if not registry.usable_providers(cap)
        )
        issues.append(
            ModuleIssue(
                module=name,
                missing_required=missing_required,
                missing_optional=missing_optional,
            )
        )

    return DiagnosticsReport(
        profile=config.profile,
        schema_version=config.schema_version,
        registered_modules=tuple(sorted(binding.spec.name for binding in registry.bindings)),
        usable_modules=registry.usable_names,
        usable_capabilities=registry.usable_capabilities,
        module_issues=tuple(issues),
        tasks=tuple(task_reports),
    )
