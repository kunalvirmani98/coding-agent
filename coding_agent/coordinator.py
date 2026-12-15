"""Route a coding task through the specialist agents."""

from __future__ import annotations

from collections.abc import Sequence

from coding_agent.agents import AGENT_SLOTS
from coding_agent.agents.base import Agent
from coding_agent.models import Plan, RouteDecision, Task
from coding_agent.routing import PIPELINE, decide


class Coordinator:
    """Choose agents for a task and run them in pipeline order."""

    def __init__(self, slots: Sequence[Agent | None] | None = None) -> None:
        chosen = tuple(AGENT_SLOTS if slots is None else slots)
        if len(chosen) != 8:
            raise ValueError("the agent registry has 8 slots")
        if chosen[7] is not None:
            raise ValueError("slot 8 is empty")
        self.slots = chosen

    def decide(self, task: Task) -> tuple[RouteDecision, ...]:
        self._require_description(task)
        if task.slots is not None:
            return self._explicit(task)
        agents = [agent for agent in self.slots if agent is not None]
        return tuple(
            RouteDecision(
                slot=agent.spec.slot,
                agent_id=agent.spec.id,
                name=agent.spec.name,
                reasons=reasons,
            )
            for agent, reasons in decide(task.description, agents)
        )

    def run(self, task: Task) -> Plan:
        decisions = self.decide(task)
        by_id = {agent.spec.id: agent for agent in self.slots if agent is not None}
        results = []
        for decision in decisions:
            results.append(by_id[decision.agent_id].run(task, tuple(results)))
        return Plan(task=task.description, decisions=decisions, results=tuple(results))

    def _explicit(self, task: Task) -> tuple[RouteDecision, ...]:
        assert task.slots is not None
        if len(task.slots) == 0:
            raise ValueError("agent list is empty")
        seen: set[str] = set()
        for slot in task.slots:
            agent = self._agent_at(slot)
            seen.add(agent.spec.id)
        by_id = {agent.spec.id: agent for agent in self.slots if agent is not None}
        return tuple(
            RouteDecision(
                slot=by_id[agent_id].spec.slot,
                agent_id=agent_id,
                name=by_id[agent_id].spec.name,
                reasons=("selected by slot list",),
            )
            for agent_id in PIPELINE
            if agent_id in seen
        )

    def _agent_at(self, slot: int) -> Agent:
        if isinstance(slot, bool) or not isinstance(slot, int):
            raise ValueError(f"slot {slot!r} is invalid")
        if slot < 1 or slot > 8:
            raise ValueError(f"slot {slot} is outside 1-8")
        agent = self.slots[slot - 1]
        if agent is None:
            raise ValueError("slot 8 is empty")
        return agent

    @staticmethod
    def _require_description(task: Task) -> None:
        if not task.description.strip():
            raise ValueError("task description is empty")
