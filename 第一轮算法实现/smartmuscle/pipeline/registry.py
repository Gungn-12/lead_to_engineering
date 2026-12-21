"""Explicit module registry for the A00 runtime.

There is deliberately no discovery: the first-batch default registry is
empty, and every binding must be supplied to ``build_pipeline``.  Registration
checks the descriptor, callable adapter, source file and dependency graph.
"""

from __future__ import annotations

import heapq
import math
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, RouteSpec, TaskSpec
from .errors import ModuleRegistrationError, RegistryCycleError
from .models import ModuleBinding, ModuleSpec


def _check_unique_nonempty_strings(
    values: tuple[str, ...], label: str
) -> None:
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value.strip():
            raise ModuleRegistrationError(f"{label}[{index}] must be a non-empty string")
    if len(set(values)) != len(values):
        raise ModuleRegistrationError(f"{label} contains duplicates")


def _resolve_module_file(source_path: str, evidence: str) -> Path:
    if not isinstance(source_path, str) or not source_path.strip():
        raise ModuleRegistrationError(
            "source_path must name the real implementation/adapter file"
        )
    candidate = Path(source_path)
    resolved = (
        candidate.resolve()
        if candidate.is_absolute()
        else (PROJECT_ROOT / candidate).resolve()
    )
    root = PROJECT_ROOT.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ModuleRegistrationError(
            f"source_path must be inside the project root: {source_path!r}"
        ) from exc
    if not resolved.is_file():
        raise ModuleRegistrationError(f"module source file does not exist: {source_path!r}")
    relative_parts = resolved.relative_to(root).parts
    if evidence == "real" and "tests" in relative_parts:
        raise ModuleRegistrationError(
            f"test file {source_path!r} must be registered as evidence='substitute'"
        )
    return resolved


def validate_module_spec(spec: ModuleSpec, *, reset: object = None) -> None:
    """Validate one descriptor without mutating it."""

    if not isinstance(spec, ModuleSpec):
        raise ModuleRegistrationError("module binding must carry a ModuleSpec")
    if not isinstance(spec.name, str) or not spec.name.strip():
        raise ModuleRegistrationError("module name must be a non-empty string")
    if not isinstance(spec.version, str) or not spec.version.strip():
        raise ModuleRegistrationError(f"module {spec.name!r}: version must be non-empty")
    if not isinstance(spec.state_owner, str) or not spec.state_owner.strip():
        raise ModuleRegistrationError(
            f"module {spec.name!r}: state_owner must name the state owner"
        )
    if not spec.provides:
        raise ModuleRegistrationError(
            f"module {spec.name!r}: at least one provided capability is required"
        )
    if not spec.time_scales:
        raise ModuleRegistrationError(
            f"module {spec.name!r}: at least one time scale is required"
        )
    if len(set(spec.time_scales)) != len(spec.time_scales):
        raise ModuleRegistrationError(f"module {spec.name!r}: duplicate time_scales")
    if len(set(spec.reset_scopes)) != len(spec.reset_scopes):
        raise ModuleRegistrationError(f"module {spec.name!r}: duplicate reset_scopes")

    _check_unique_nonempty_strings(spec.provides, f"{spec.name}.provides")
    for field_name in ("requires", "optional_requires", "reads", "emits", "depends_on_sources"):
        _check_unique_nonempty_strings(
            getattr(spec, field_name), f"{spec.name}.{field_name}"
        )
    overlap = sorted(set(spec.requires) & set(spec.optional_requires))
    if overlap:
        raise ModuleRegistrationError(
            f"module {spec.name!r}: capabilities cannot be both required and optional: "
            f"{', '.join(overlap)}"
        )

    if spec.timeout_ms is not None:
        timeout = spec.timeout_ms
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(float(timeout))
            or timeout <= 0
        ):
            raise ModuleRegistrationError(
                f"module {spec.name!r}: timeout_ms must be positive or explicitly None"
            )
    if spec.reset_scopes and not callable(reset):
        raise ModuleRegistrationError(
            f"module {spec.name!r}: reset callable is required for reset_scopes"
        )
    _resolve_module_file(spec.source_path, spec.evidence.value)


class Registry:
    """Validated bindings plus deterministic dependency and capability views."""

    def __init__(self, bindings: Iterable[ModuleBinding] = ()) -> None:
        self._bindings = tuple(bindings)
        by_name: dict[str, ModuleBinding] = {}
        for binding in self._bindings:
            if not isinstance(binding, ModuleBinding):
                raise ModuleRegistrationError(
                    "modules must be ModuleBinding(spec=..., handler=..., reset=...)"
                )
            if not callable(binding.handler):
                raise ModuleRegistrationError(
                    f"module {binding.spec.name!r}: handler must be callable"
                )
            validate_module_spec(binding.spec, reset=binding.reset)
            if binding.spec.name in by_name:
                raise ModuleRegistrationError(
                    f"duplicate module name: {binding.spec.name!r}"
                )
            by_name[binding.spec.name] = binding
        self._by_name = by_name

        providers: dict[str, list[str]] = defaultdict(list)
        for name in sorted(by_name):
            for capability in by_name[name].spec.provides:
                providers[capability].append(name)
        self._providers = {
            capability: tuple(names) for capability, names in providers.items()
        }
        self._usable = self._compute_usable()
        self._order = self._topological_order()

    # ------------------------------------------------------------------ views
    @property
    def bindings(self) -> tuple[ModuleBinding, ...]:
        return self._bindings

    @property
    def ordered_bindings(self) -> tuple[ModuleBinding, ...]:
        """All bindings in deterministic dependency order."""

        return tuple(self._by_name[name] for name in self._order)

    @property
    def usable_names(self) -> tuple[str, ...]:
        return tuple(name for name in self._order if name in self._usable)

    @property
    def usable_bindings(self) -> tuple[ModuleBinding, ...]:
        return tuple(self._by_name[name] for name in self.usable_names)

    @property
    def capabilities(self) -> dict[str, tuple[str, ...]]:
        """All registered providers by capability (including currently unusable)."""

        return dict(self._providers)

    @property
    def usable_capabilities(self) -> tuple[str, ...]:
        caps: set[str] = set()
        for name in self._usable:
            caps.update(self._by_name[name].spec.provides)
        return tuple(sorted(caps))

    def binding(self, name: str) -> ModuleBinding:
        try:
            return self._by_name[name]
        except KeyError as exc:
            raise KeyError(f"unknown module: {name}") from exc

    def usable_providers(self, capability: str) -> tuple[str, ...]:
        return tuple(
            name
            for name in self._providers.get(capability, ())
            if name in self._usable
        )

    def missing_required_for_module(self, name: str) -> tuple[str, ...]:
        """Required capabilities without a usable provider, in descriptor order."""

        spec = self._by_name[name].spec
        return tuple(
            capability
            for capability in spec.requires
            if not self.usable_providers(capability)
        )

    # ----------------------------------------------------------- construction
    def _topological_order(self) -> tuple[str, ...]:
        edges: dict[str, set[str]] = {name: set() for name in self._by_name}
        for name in self._usable:
            binding = self._by_name[name]
            for capability in binding.spec.requires:
                provider = next(
                    (
                        candidate
                        for candidate in self._providers.get(capability, ())
                        if candidate in self._usable
                    ),
                    None,
                )
                if provider is not None:
                    edges[provider].add(name)
        indegree = {name: 0 for name in self._by_name}
        for targets in edges.values():
            for target in targets:
                indegree[target] += 1
        ready = [name for name, degree in indegree.items() if degree == 0]
        heapq.heapify(ready)
        order: list[str] = []
        while ready:
            name = heapq.heappop(ready)
            order.append(name)
            for target in sorted(edges[name]):
                indegree[target] -= 1
                if indegree[target] == 0:
                    heapq.heappush(ready, target)
        if len(order) != len(self._by_name):
            cycle = self._find_cycle(edges)
            raise RegistryCycleError(cycle)
        return tuple(order)

    @staticmethod
    def _find_cycle(edges: dict[str, set[str]]) -> tuple[str, ...]:
        color = {node: 0 for node in edges}
        stack: list[str] = []

        def visit(node: str) -> tuple[str, ...] | None:
            color[node] = 1
            stack.append(node)
            for target in sorted(edges[node]):
                if color.get(target, 0) == 0:
                    found = visit(target)
                    if found is not None:
                        return found
                elif color.get(target) == 1:
                    start = stack.index(target)
                    return tuple(stack[start:] + [target])
            stack.pop()
            color[node] = 2
            return None

        for node in sorted(edges):
            if color[node] == 0:
                found = visit(node)
                if found is not None:
                    return found
        return tuple(sorted(edges))

    def _compute_usable(self) -> set[str]:
        usable = set(self._by_name)
        changed = True
        while changed:
            changed = False
            for name in sorted(usable):
                spec = self._by_name[name].spec
                for capability in spec.requires:
                    if not any(
                        provider in usable
                        for provider in self._providers.get(capability, ())
                    ):
                        usable.remove(name)
                        changed = True
                        break
        return usable

    # -------------------------------------------------------------- task views
    def route_available(self, route: RouteSpec) -> bool:
        usable_caps = set(self.usable_capabilities)
        return all(capability in usable_caps for capability in route.requires)

    def select_task_bindings(self, task: TaskSpec) -> tuple[ModuleBinding, ...] | None:
        """Return the first available route and its dependency closure.

        First-batch placeholder: provider preference is lexicographic module
        name.  Later batches replace this with explicit evidence selection by
        task, site, side, time validity and measured quality.
        """

        route = next((r for r in task.routes if self.route_available(r)), None)
        if route is None:
            return None
        selected: set[str] = set()
        pending = list(route.requires)
        while pending:
            capability = pending.pop()
            providers = self.usable_providers(capability)
            if not providers:
                return None  # defensive: route_available should have caught it
            provider = providers[0]
            if provider in selected:
                continue
            selected.add(provider)
            pending.extend(self._by_name[provider].spec.requires)
        return tuple(
            self._by_name[name] for name in self._order if name in selected
        )


def describe_registry(registry: Registry) -> dict[str, Any]:
    """Small JSON-friendly registry view used by diagnostics and docs."""

    return {
        "bindings": [binding.spec.name for binding in registry.bindings],
        "order": [binding.spec.name for binding in registry.ordered_bindings],
        "usable": list(registry.usable_names),
        "capabilities": {
            capability: list(names)
            for capability, names in sorted(registry.capabilities.items())
        },
    }
