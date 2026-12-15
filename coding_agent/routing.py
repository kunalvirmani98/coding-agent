"""Keyword routing from a task description to specialist agents."""

from __future__ import annotations

from collections.abc import Sequence

from coding_agent.agents.base import Agent

# Later agents can read what earlier agents wrote.
PIPELINE: tuple[str, ...] = (
    "product",
    "web_fetching",
    "data_modelling",
    "backend",
    "frontend",
    "refactoring",
    "qa",
)

_DELIVERY = ("frontend", "backend", "data_modelling")


def decide(description: str, agents: Sequence[Agent]) -> list[tuple[Agent, tuple[str, ...]]]:
    """Pick agents and the reasons they were picked, in pipeline order.

    Frontend, backend, and data modelling also bring in the product architect
    and QA. Refactoring also brings in QA. A task that matches nobody goes to
    the product architect.
    """

    text = description.strip()
    if not text:
        raise ValueError("task description is empty")

    by_id = {agent.spec.id: agent for agent in agents}
    reasons: dict[str, list[str]] = {agent_id: [] for agent_id in by_id}

    def add(agent_id: str, reason: str) -> None:
        bucket = reasons.get(agent_id)
        if bucket is not None and reason not in bucket:
            bucket.append(reason)

    for agent in agents:
        term = agent.matched_term(text)
        if term:
            add(agent.spec.id, f"matched {term}")

    if any(reasons.get(agent_id) for agent_id in _DELIVERY):
        add("product", "delivery work includes a product pass")
        add("qa", "delivery work includes test generation")
    if reasons.get("refactoring"):
        add("qa", "refactoring includes test generation")
    if not any(reasons.values()):
        add("product", "no specialist matched")

    chosen: list[tuple[Agent, tuple[str, ...]]] = []
    for agent_id in PIPELINE:
        if reasons.get(agent_id):
            chosen.append((by_id[agent_id], tuple(reasons[agent_id])))
    return chosen
