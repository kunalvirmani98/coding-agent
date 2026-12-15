"""Tool identity: a name, a description, and a parameter schema.

These objects describe tools. They do not decide when to call them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass


class ToolError(Exception):
    """The tool could not complete the requested call."""


@dataclass(frozen=True)
class ToolParameter:
    name: str
    description: str
    type: str
    required: bool = True
    items_type: str | None = None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: tuple[ToolParameter, ...]

    def schema(self) -> dict[str, object]:
        properties: dict[str, object] = {}
        required: list[str] = []
        for parameter in self.parameters:
            entry: dict[str, object] = {
                "type": parameter.type,
                "description": parameter.description,
            }
            if parameter.items_type is not None:
                entry["items"] = {"type": parameter.items_type}
            properties[parameter.name] = entry
            if parameter.required:
                required.append(parameter.name)
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        }


@dataclass(frozen=True)
class ToolResult:
    name: str
    ok: bool
    output: str
    data: dict[str, object]


class Tool(ABC):
    spec: ToolSpec

    def __call__(self, **arguments: object) -> ToolResult:
        return self.run(arguments)

    def run(self, arguments: Mapping[str, object]) -> ToolResult:
        try:
            self._check_arguments(arguments)
            return self.execute(arguments)
        except ToolError as exc:
            return ToolResult(name=self.spec.name, ok=False, output=str(exc), data={})

    @abstractmethod
    def execute(self, arguments: Mapping[str, object]) -> ToolResult:
        """Run a validated call."""

    def _check_arguments(self, arguments: Mapping[str, object]) -> None:
        allowed = {parameter.name for parameter in self.spec.parameters}
        unknown = sorted(set(arguments) - allowed)
        if unknown:
            names = ", ".join(unknown)
            raise ToolError(f"unknown arguments: {names}")
        for parameter in self.spec.parameters:
            if parameter.required and parameter.name not in arguments:
                raise ToolError(f"{parameter.name} is required")


def require_string(arguments: Mapping[str, object], name: str, *, allow_empty: bool = False) -> str:
    value = arguments.get(name)
    if not isinstance(value, str):
        raise ToolError(f"{name} must be a string")
    if not allow_empty and value.strip() == "":
        raise ToolError(f"{name} must be a non-empty string")
    return value


def optional_int(arguments: Mapping[str, object], name: str) -> int | None:
    if name not in arguments or arguments[name] is None:
        return None
    value = arguments[name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError(f"{name} must be an integer")
    if value < 1:
        raise ToolError(f"{name} must be at least 1")
    return value
