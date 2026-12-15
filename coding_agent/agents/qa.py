"""QA test generation agent."""

from __future__ import annotations

import re
from collections.abc import Sequence

from coding_agent.agents.base import Agent, prior_text
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task


class QaAgent(Agent):
    spec = AgentSpec(
        slot=7,
        id="qa",
        name="QA test generation",
        role="Generate test cases from the task and from earlier agent output.",
        inputs=("task description", "prior agent artifacts"),
        outputs=("test cases",),
    )
    patterns = (
        r"\btests?\b",
        r"\bqa\b",
        r"\basserts?\b",
    )

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        body = render_cases(task.description, prior)
        count = body.count("\nGiven ")
        noun = "case" if count == 1 else "cases"
        return self._result(
            f"Generated {count} test {noun}.",
            (Artifact(kind="tests", title="Test cases", body=body),),
        )


def render_cases(description: str, prior: Sequence[AgentResult]) -> str:
    goal = " ".join(description.split())
    context = prior_text(prior)
    cases = [
        _case(
            1,
            "Happy path",
            f"the starting state for: {goal}",
            "the main action in the task is completed with valid input",
            "the outcome named in the task holds",
        ),
        _case(
            2,
            "Invalid input",
            "a required value is missing or malformed",
            "the action is submitted",
            "the system rejects it and explains what to correct",
        ),
    ]
    if re.search(r"\bUNIQUE\b", context):
        cases.append(
            _case(
                len(cases) + 1,
                "Duplicate unique value",
                "a row already uses the unique value",
                "a second row is created with that value",
                "the write is rejected by the unique constraint",
            )
        )
    if re.search(r"^POST\s+/\S+", context, re.MULTILINE):
        cases.append(
            _case(
                len(cases) + 1,
                "Create handler",
                "the create handler receives a valid payload",
                "the handler runs",
                "the response status is 201 and the body includes the new id",
            )
        )
    if "Failed request" in context:
        cases.append(
            _case(
                len(cases) + 1,
                "Visible request failure",
                "the screen has valid input and the request fails",
                "the error response arrives",
                "the entered values remain and the failure is visible",
            )
        )
    return "\n\n".join(cases) + "\n"


def _case(number: int, title: str, given: str, when: str, then: str) -> str:
    return f"{number}. {title}\nGiven {given}\nWhen {when}\nThen {then}"
