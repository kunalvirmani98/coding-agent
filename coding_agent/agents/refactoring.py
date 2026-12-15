"""Refactoring agent."""

from __future__ import annotations

import re
from collections.abc import Sequence

from coding_agent.agents.base import Agent
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task


class RefactoringAgent(Agent):
    spec = AgentSpec(
        slot=6,
        id="refactoring",
        name="Refactoring",
        role="Change structure while keeping behavior.",
        inputs=("task description",),
        outputs=("refactor plan",),
    )
    patterns = (
        r"\brefactor(?:ing)?\b",
        r"\bclean\s*up\b",
        r"\brename\b",
        r"\bextract\b",
        r"\btech debt\b",
        r"\bsimplify\b",
    )

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        del prior
        module = _module_name(task.description)
        body = (
            f"Target\n{module}\n\n"
            "Plan\n"
            "1. Record the current behavior with tests before changing structure.\n"
            "2. Name the boundary being extracted, renamed, or simplified.\n"
            "3. Change one boundary at a time.\n"
            "4. Re-run the tests after each change.\n"
            "5. Stop when the structure matches the task and the behavior is unchanged.\n\n"
            "Constraints\n"
            "- Behavior stays the same unless the task asks for a fix.\n"
            "- Public contracts change only when the task says so.\n"
        )
        return self._result(
            f"Planned a behavior-preserving refactor of {module}.",
            (Artifact(kind="refactor_plan", title="Refactor plan", body=body),),
        )


def _module_name(description: str) -> str:
    match = re.search(r"\b([A-Za-z][A-Za-z0-9_]*)\s+module\b", description)
    if match:
        return match.group(1)
    return "the code named in the task"
