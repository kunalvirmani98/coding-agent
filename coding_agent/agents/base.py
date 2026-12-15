"""Agent interface shared by every specialist module."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Sequence

from coding_agent.models import AgentResult, AgentSpec, Artifact, Task


class Agent(ABC):
    spec: AgentSpec
    patterns: tuple[str, ...] = ()

    def matched_term(self, text: str) -> str | None:
        for pattern in self.patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(0).rstrip(".,);")
        return None

    @abstractmethod
    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        """Produce this agent's artifacts for `task`, given earlier results."""

    def _result(self, summary: str, artifacts: Sequence[Artifact]) -> AgentResult:
        return AgentResult(
            slot=self.spec.slot,
            agent_id=self.spec.id,
            name=self.spec.name,
            summary=summary,
            artifacts=tuple(artifacts),
        )


def prior_text(prior: Sequence[AgentResult], agent_id: str | None = None) -> str:
    chunks: list[str] = []
    for result in prior:
        if agent_id is not None and result.agent_id != agent_id:
            continue
        chunks.extend(artifact.body for artifact in result.artifacts)
    return "\n".join(chunks)
