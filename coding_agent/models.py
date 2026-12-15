"""Shared task and result types."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentSpec:
    slot: int
    id: str
    name: str
    role: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]


@dataclass(frozen=True)
class Artifact:
    kind: str
    title: str
    body: str


@dataclass(frozen=True)
class AgentResult:
    slot: int
    agent_id: str
    name: str
    summary: str
    artifacts: tuple[Artifact, ...]


@dataclass(frozen=True)
class Task:
    """A coding task for the coordinator.

    `slots` overrides keyword routing when it is set.
    `docs_body` lets the web agent read documentation without the network.
    """

    description: str
    docs_url: str | None = None
    docs_body: str | None = None
    slots: tuple[int, ...] | None = None


@dataclass(frozen=True)
class RouteDecision:
    slot: int
    agent_id: str
    name: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Plan:
    task: str
    decisions: tuple[RouteDecision, ...]
    results: tuple[AgentResult, ...]
    empty_slot: int = 8
