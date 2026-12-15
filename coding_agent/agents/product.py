"""Product architect and product designer."""

from __future__ import annotations

from collections.abc import Sequence

from coding_agent.agents.base import Agent
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task


class ProductAgent(Agent):
    spec = AgentSpec(
        slot=5,
        id="product",
        name="Product architect and product designer",
        role="Frame the problem, the user outcome, and the acceptance bar.",
        inputs=("task description",),
        outputs=("problem framing", "user story", "acceptance criteria"),
    )
    patterns = (
        r"\bproduct\b",
        r"\bpersonas?\b",
        r"\buser stories\b",
        r"\brequirements?\b",
    )

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        del prior
        goal = " ".join(task.description.split())
        body = (
            f"Problem\n{goal}\n\n"
            "User story\n"
            "As a person using this product, I want the following outcome: "
            f"{goal}\n\n"
            "Acceptance\n"
            "- The outcome named in the task is reachable.\n"
            "- Invalid input is rejected with an explanation.\n"
            "- The happy path finishes without a manual data fix.\n\n"
            "Out of scope\n"
            "- Behavior the task does not mention.\n"
        )
        return self._result(
            "Framed the task as a user outcome and an acceptance bar.",
            (Artifact(kind="stories", title="Product framing", body=body),),
        )
