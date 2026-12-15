"""Frontend agent for UI and UX.

Every run loads a DESIGN.md from the getdesign.md submodule and applies it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from coding_agent.agents.base import Agent, prior_text
from coding_agent.getdesign import Involvement, color_tokens, display_path, guardrails, involvement_for
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task


class FrontendAgent(Agent):
    spec = AgentSpec(
        slot=1,
        id="frontend",
        name="Frontend",
        role="UI and UX, using a getdesign.md design system.",
        inputs=("task description", "product framing", "backend handler sketch", "getdesign.md DESIGN.md"),
        outputs=("screen and component outline", "UX states", "design system applied"),
    )
    patterns = (
        r"\bfrontend\b",
        r"\bui\b",
        r"\bux\b",
        r"\bpages?\b",
        r"\bscreens?\b",
        r"\bforms?\b",
        r"\bcomponents?\b",
        r"\bbuttons?\b",
        r"\blayouts?\b",
        r"\bcss\b",
    )

    def __init__(self, design_root: Path | None = None) -> None:
        self.design_root = design_root

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        involvement = involvement_for(task.description, self.design_root)
        screen = _screen_name(task.description)
        fields = _fields(task.description)
        handlers = _handlers(prior_text(prior, "backend"))
        field_lines = "\n".join(f"- {field}" for field in fields) or "- One primary input"
        submit = handlers[0] if handlers else "the backend handler for this screen"
        design = involvement.applied
        colors = color_tokens(design.text)
        body = (
            f"Screen\n{screen}\n\n"
            "Components\n"
            "- Page heading that names the task\n"
            f"{field_lines}\n"
            "- Submit control\n"
            "- Error summary placed next to the fields\n\n"
            "UX states\n"
            "- Empty: fields are blank and the submit control is available\n"
            "- Invalid: each problem is named on its field\n"
            "- Submitting: the submit control is disabled\n"
            "- Success: the outcome is confirmed on the screen\n"
            "- Failed request: the entered values stay put and the error is visible\n\n"
            "Accessibility\n"
            "- Every input has a visible label\n"
            "- Errors are announced to assistive technology\n"
            "- The flow is usable from the keyboard\n\n"
            f"Submit target\n{submit}\n\n"
            "Design\n"
            f"System: {design.name} ({design.slug})\n"
            f"Source: {display_path(design.path)}\n"
            f"Why: {involvement.reason}\n"
            f"Primary: {colors.get('primary', 'unspecified')}\n"
            f"Canvas: {colors.get('canvas', 'unspecified')}\n"
            f"Ink: {colors.get('ink', 'unspecified')}\n"
            f"{design.description}\n\n"
            f"Do's and Don'ts\n{guardrails(design.text)}\n"
        )
        return self._result(
            f"Outlined the {screen} screen with {design.slug} ({involvement.reason}).",
            (
                Artifact(kind="ui", title=f"{screen} UI", body=body),
                Artifact(kind="design", title="getdesign.md", body=_catalog(involvement)),
            ),
        )


def _screen_name(description: str) -> str:
    text = description.lower()
    if re.search(r"\bsign\s*ups?\b", text):
        return "Signup"
    if re.search(r"\b(log\s*ins?|sign\s*ins?)\b", text):
        return "Login"
    if re.search(r"\bcheckout\b", text):
        return "Checkout"
    if re.search(r"\bforms?\b", text):
        return "Form"
    return "Primary screen"


def _fields(description: str) -> list[str]:
    text = description.lower()
    fields: list[str] = []
    if re.search(r"\bemails?\b", text) or re.search(r"\bsign\s*ups?\b", text):
        fields.append("Email")
    if re.search(r"\b(passwords?|sign\s*ups?|log\s*ins?)\b", text):
        fields.append("Password")
    if re.search(r"\bnames?\b", text):
        fields.append("Name")
    return fields


def _handlers(backend_body: str) -> list[str]:
    return re.findall(r"^(?:GET|POST|PUT|PATCH|DELETE)\s+\S+", backend_body, re.MULTILINE)


def _catalog(involvement: Involvement) -> str:
    slugs = ", ".join(involvement.catalog.slugs())
    lines = [
        f"Source: {display_path(involvement.catalog.root)}",
        f"Applied: {involvement.applied.slug}",
        f"Available ({len(involvement.catalog.docs)}): {slugs}",
        "",
        "Systems:",
    ]
    for doc in involvement.catalog.docs:
        lines.append(f"- {doc.slug} — {display_path(doc.path)} — {doc.name}")
    return "\n".join(lines) + "\n"
