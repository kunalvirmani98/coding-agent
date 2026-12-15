"""Backend agent for services and HTTP handlers."""

from __future__ import annotations

import re
from collections.abc import Sequence

from coding_agent.agents.base import Agent, prior_text
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task


class BackendAgent(Agent):
    spec = AgentSpec(
        slot=2,
        id="backend",
        name="Backend",
        role="Services and HTTP handlers.",
        inputs=("task description", "SQL schema", "API documentation notes"),
        outputs=("handler outline",),
    )
    patterns = (
        r"\bbackend\b",
        r"\bendpoints?\b",
        r"\bservers?\b",
        r"\bhandlers?\b",
        r"\bauth(?:entication)?\b",
        r"\bcontrollers?\b",
        r"\bservices?\b",
        r"\broutes?\b",
        r"\bstores?\b",
    )

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        resources = _resources(task.description, prior_text(prior, "data_modelling"))
        blocks = [_handlers(resource) for resource in resources]
        docs = prior_text(prior, "web_fetching").strip()
        if docs:
            blocks.append("Documentation notes the handlers should follow\n" + docs)
        body = "\n".join(blocks).rstrip() + "\n"
        names = ", ".join(resources)
        return self._result(
            f"Sketched HTTP handlers for {names}.",
            (Artifact(kind="handlers", title="HTTP handlers", body=body),),
        )


def _resources(description: str, schema: str) -> list[str]:
    names = re.findall(r"CREATE TABLE\s+([a-zA-Z_][a-zA-Z0-9_]*)", schema)
    ordered: list[str] = []
    for name in names:
        lowered = name.lower()
        if lowered not in ordered:
            ordered.append(lowered)
    if ordered:
        return ordered
    match = re.search(r"\b([a-z][a-z0-9_]*)\s+(?:endpoint|handler|service|route)\b", description, re.I)
    if match:
        return [match.group(1).lower()]
    return ["resources"]


def _handlers(resource: str) -> str:
    noun = _singular(resource)
    return (
        f"POST /{resource}\n"
        f"  Create one {noun}.\n"
        f"  Request: a JSON object with the fields for that {noun}.\n"
        "  Response: 201 with the new id, or 400 when input is invalid.\n"
        f"GET /{resource}/{{id}}\n"
        f"  Read one {noun}.\n"
        "  Response: 200 with the row, or 404 when it is missing.\n"
    )


def _singular(resource: str) -> str:
    if resource.endswith("ies") and len(resource) > 3:
        return resource[:-3] + "y"
    if resource.endswith("s") and not resource.endswith("ss") and len(resource) > 1:
        return resource[:-1]
    return resource
