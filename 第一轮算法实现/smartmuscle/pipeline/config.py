"""Runtime configuration loading and validation (provisional ``runtime.v1``).

The configuration is an A00 run-composition concern.  It describes tasks as
alternative routes of required and optional capabilities; it does not contain
algorithm parameters, model weights, thresholds, or label data.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ConfigError
from .models import RUNTIME_SCHEMA_VERSION

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUNTIME_CONFIG = PROJECT_ROOT / "configs" / "runtime" / "bootstrap.json"


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"{label} must be a JSON object")
    return value


def _name(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty string")
    return value


def _string_tuple(value: Any, label: str) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise ConfigError(f"{label} must be a list of strings")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"{label}[{index}] must be a non-empty string")
        result.append(item)
    if len(set(result)) != len(result):
        raise ConfigError(f"{label} contains duplicates")
    return tuple(result)


@dataclass(frozen=True, slots=True)
class RouteSpec:
    """One alternative set of capabilities for satisfying a task."""

    route_id: str
    requires: tuple[str, ...]
    optional: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "route_id": self.route_id,
            "requires": list(self.requires),
            "optional": list(self.optional),
        }


@dataclass(frozen=True, slots=True)
class TaskSpec:
    """A runtime task and its ordered alternative routes."""

    name: str
    routes: tuple[RouteSpec, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "routes": [route.as_dict() for route in self.routes]}


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    """Validated runtime configuration."""

    schema_version: str = RUNTIME_SCHEMA_VERSION
    profile: str = "bootstrap"
    tasks: tuple[TaskSpec, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile": self.profile,
            "tasks": [task.as_dict() for task in self.tasks],
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "RuntimeConfig":
        data = _mapping(raw, "runtime config")
        allowed = {"schema_version", "profile", "tasks"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ConfigError(f"unknown runtime config field(s): {', '.join(unknown)}")

        schema_version = data.get("schema_version", RUNTIME_SCHEMA_VERSION)
        if schema_version != RUNTIME_SCHEMA_VERSION:
            raise ConfigError(
                f"unsupported runtime schema_version {schema_version!r}; "
                f"expected {RUNTIME_SCHEMA_VERSION!r}"
            )
        profile = _name(data.get("profile", "bootstrap"), "profile")
        raw_tasks = data.get("tasks", [])
        if not isinstance(raw_tasks, (list, tuple)):
            raise ConfigError("tasks must be a list")

        tasks: list[TaskSpec] = []
        task_names: set[str] = set()
        for task_index, raw_task in enumerate(raw_tasks):
            task_data = _mapping(raw_task, f"tasks[{task_index}]")
            task_unknown = set(task_data) - {"name", "routes"}
            if task_unknown:
                raise ConfigError(
                    f"tasks[{task_index}] has unknown field(s): "
                    f"{', '.join(sorted(task_unknown))}"
                )
            task_name = _name(task_data.get("name"), f"tasks[{task_index}].name")
            if task_name in task_names:
                raise ConfigError(f"duplicate task name: {task_name}")
            task_names.add(task_name)
            raw_routes = task_data.get("routes")
            if not isinstance(raw_routes, (list, tuple)) or not raw_routes:
                raise ConfigError(f"task {task_name!r} must contain at least one route")
            routes: list[RouteSpec] = []
            route_ids: set[str] = set()
            for route_index, raw_route in enumerate(raw_routes):
                route_data = _mapping(
                    raw_route, f"tasks[{task_index}].routes[{route_index}]"
                )
                route_unknown = set(route_data) - {"route_id", "requires", "optional"}
                if route_unknown:
                    raise ConfigError(
                        f"route in task {task_name!r} has unknown field(s): "
                        f"{', '.join(sorted(route_unknown))}"
                    )
                route_id = _name(
                    route_data.get("route_id"),
                    f"tasks[{task_index}].routes[{route_index}].route_id",
                )
                if route_id in route_ids:
                    raise ConfigError(
                        f"duplicate route_id {route_id!r} in task {task_name!r}"
                    )
                route_ids.add(route_id)
                requires = _string_tuple(
                    route_data.get("requires", []),
                    f"tasks[{task_index}].routes[{route_index}].requires",
                )
                if not requires:
                    raise ConfigError(
                        f"route {route_id!r} in task {task_name!r} has no required capability"
                    )
                optional = _string_tuple(
                    route_data.get("optional", []),
                    f"tasks[{task_index}].routes[{route_index}].optional",
                )
                overlap = sorted(set(requires) & set(optional))
                if overlap:
                    raise ConfigError(
                        f"route {route_id!r} lists capability as both required and optional: "
                        f"{', '.join(overlap)}"
                    )
                routes.append(RouteSpec(route_id, requires, optional))
            tasks.append(TaskSpec(task_name, tuple(routes)))
        return cls(
            schema_version=schema_version,
            profile=profile,
            tasks=tuple(tasks),
        )


def load_runtime_config(path: str | os.PathLike[str] | None = None) -> RuntimeConfig:
    """Read and validate a JSON runtime configuration.

    ``path=None`` reads ``configs/runtime/bootstrap.json`` in the project root.
    All failures to read or parse raise :class:`ConfigError`.
    """

    config_path = DEFAULT_RUNTIME_CONFIG if path is None else Path(path)
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot load runtime config {config_path}: {exc}") from exc
    return RuntimeConfig.from_mapping(raw)


def ensure_runtime_config(
    config: RuntimeConfig | Mapping[str, Any] | str | os.PathLike[str] | None,
) -> RuntimeConfig:
    """Normalize a config argument accepted by ``build_pipeline``."""

    if config is None:
        return load_runtime_config()
    if isinstance(config, RuntimeConfig):
        return config
    if isinstance(config, Mapping):
        return RuntimeConfig.from_mapping(config)
    if isinstance(config, (str, os.PathLike)):
        return load_runtime_config(config)
    raise ConfigError(
        "config must be None, RuntimeConfig, a mapping, or a filesystem path"
    )

