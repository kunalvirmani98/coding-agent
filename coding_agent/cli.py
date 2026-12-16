"""Command line entry for the coding scaffold."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from coding_agent import __version__
from coding_agent.agents import AGENT_SLOTS
from coding_agent.agents.web_fetching import DocsFetchError, WebFetchingAgent
from coding_agent.coordinator import Coordinator
from coding_agent.loop import CodegenError, run_loop
from coding_agent.tools.find import FindTool
from coding_agent.models import Plan, Task
from coding_agent.prompts import ORCHESTRATOR_PROMPT

_SAMPLE_DOCS = """
<html>
  <head><title>Widget API</title></head>
  <body>
    <h1>Widget API</h1>
    <h2>Create a widget</h2>
    <p>POST /v1/widgets</p>
    <h2>List widgets</h2>
    <p>GET /v1/widgets</p>
  </body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "list":
        sys.stdout.write(render_slots())
        return 0
    if args.command == "demo":
        return demo()
    if args.command == "orchestrator":
        sys.stdout.write(ORCHESTRATOR_PROMPT)
        return 0
    if args.command == "loop":
        return _loop()
    if args.command == "find":
        return _find(args.query, args.kind, args.target, args.depth)
    try:
        slots = None if args.agents is None else _parse_slots(args.agents)
        plan = Coordinator().run(
            Task(args.task, docs_url=args.docs_url, slots=slots)
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        json.dump(plan_to_dict(plan), sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render_plan(plan))
    return 0


def demo() -> int:
    """Run offline sample tasks and check the routing contract."""

    failures: list[str] = []
    coordinator = Coordinator()

    signup = coordinator.run(Task("Add a signup form that stores users in Postgres"))
    sys.stdout.write(render_plan(signup))
    _expect(
        failures,
        signup,
        ["product", "data_modelling", "backend", "frontend", "qa"],
    )
    signup_text = "\n".join(artifact.body for result in signup.results for artifact in result.artifacts)
    if "CREATE TABLE users" not in signup_text:
        failures.append("data agent did not emit a users table")

    refactor = coordinator.run(Task("Refactor the payment module"))
    _expect(failures, refactor, ["refactoring", "qa"])
    sys.stdout.write(
        "\nRoute: "
        + ", ".join(decision.agent_id for decision in refactor.decisions)
        + "\n\n"
    )

    docs_coordinator = Coordinator(slots=_docs_slots())
    docs = docs_coordinator.run(
        Task("Read the current API documentation at https://docs.example.com/api")
    )
    sys.stdout.write(render_plan(docs))
    _expect(failures, docs, ["web_fetching"])
    docs_text = "\n".join(artifact.body for result in docs.results for artifact in result.artifacts)
    if "POST /v1/widgets" not in docs_text:
        failures.append("web agent did not read the sample documentation")

    if AGENT_SLOTS[7] is not None or len(AGENT_SLOTS) != 8:
        failures.append("slot 8 must stay empty")

    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    sys.stdout.write("demo ok\n")
    return 0


def render_plan(plan: Plan) -> str:
    lines = [
        f"Task: {plan.task}",
        "Agents: " + ", ".join(f"{decision.slot} {decision.agent_id}" for decision in plan.decisions),
        "Reasons:",
    ]
    for decision in plan.decisions:
        lines.append(f"  - {decision.agent_id}: {'; '.join(decision.reasons)}")
    lines.append(f"Empty slot: {plan.empty_slot}")
    lines.append("")
    for result in plan.results:
        lines.append(f"## {result.slot}. {result.name}")
        lines.append(result.summary)
        for artifact in result.artifacts:
            lines.append(f"### {artifact.title}")
            lines.append(artifact.body.rstrip())
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_slots() -> str:
    lines = [f"coding-agent {__version__}", "Slots (8 is reserved and empty):"]
    for index, agent in enumerate(AGENT_SLOTS, start=1):
        if agent is None:
            lines.append(f"{index}. empty")
            continue
        spec = agent.spec
        lines.append(f"{index}. {spec.name}")
        lines.append(f"   role: {spec.role}")
        lines.append(f"   inputs: {', '.join(spec.inputs)}")
        lines.append(f"   outputs: {', '.join(spec.outputs)}")
    return "\n".join(lines) + "\n"


def plan_to_dict(plan: Plan) -> dict[str, object]:
    return {
        "task": plan.task,
        "empty_slot": plan.empty_slot,
        "routes": [
            {
                "slot": decision.slot,
                "id": decision.agent_id,
                "name": decision.name,
                "reasons": list(decision.reasons),
                "summary": result.summary,
                "artifacts": [
                    {"kind": artifact.kind, "title": artifact.title, "body": artifact.body}
                    for artifact in result.artifacts
                ],
            }
            for decision, result in zip(plan.decisions, plan.results, strict=True)
        ],
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coding_agent",
        description="Route a coding task across specialist agents.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="Show the eight slots, including the empty one")
    sub.add_parser("demo", help="Run offline sample tasks")
    sub.add_parser("orchestrator", help="Print the PRD reconciliation prompt")
    sub.add_parser("loop", help="Write code from PRDs in prds/ and docs/prds/")
    find = sub.add_parser("find", help="Look up the workspace in the Graphify knowledge graph")
    find.add_argument("query", help="Symbol, file, or question")
    find.add_argument("--kind", help="Graphify lookup such as def, callers, query, or path")
    find.add_argument("--target", help="Second symbol for chain or path")
    find.add_argument("--depth", type=int, help="Caller hops when kind is callers")
    run = sub.add_parser("run", help="Route one task and print each agent's output")
    run.add_argument("task", help="Coding task in plain language")
    run.add_argument(
        "--agents",
        help="Comma-separated slot numbers to run instead of keyword routing",
    )
    run.add_argument("--docs-url", help="Documentation URL for the web fetching agent")
    run.add_argument("--json", action="store_true", help="Print the plan as JSON")
    return parser


def _find(query: str, kind: str | None, target: str | None, depth: int | None) -> int:
    arguments: dict[str, object] = {"query": query}
    if kind is not None:
        arguments["kind"] = kind
    if target is not None:
        arguments["target"] = target
    if depth is not None:
        arguments["depth"] = depth
    result = FindTool(Path.cwd()).run(arguments)
    if not result.ok:
        sys.stderr.write(result.output if result.output.endswith("\n") else result.output + "\n")
        return 1
    sys.stdout.write(result.output)
    return 0


def _loop() -> int:
    try:
        result = run_loop(Path.cwd())
    except CodegenError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not result.prds:
        sys.stdout.write("No PRDs in prds/ or docs/prds/.\n")
        return 0
    for written in result.files:
        conflicts = f" ({'; '.join(written.conflicts)})" if written.conflicts else ""
        sys.stdout.write(f"{written.action} {written.path}{conflicts}\n")
    for skipped in result.skipped:
        sys.stdout.write(f"skipped {skipped}\n")
    return 0


def _parse_slots(raw: str) -> tuple[int, ...]:
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if not parts:
        raise ValueError("agent list is empty")
    slots: list[int] = []
    for part in parts:
        if not part.isdigit():
            raise ValueError(f"invalid slot: {part}")
        slots.append(int(part))
    return tuple(slots)


def _docs_slots() -> tuple[object, ...]:
    slots: list[object] = []
    for agent in AGENT_SLOTS:
        if agent is not None and agent.spec.id == "web_fetching":
            slots.append(WebFetchingAgent(fetcher=_sample_fetcher))
        else:
            slots.append(agent)
    return tuple(slots)


def _sample_fetcher(url: str) -> str:
    if url != "https://docs.example.com/api":
        raise DocsFetchError(url)
    return _SAMPLE_DOCS


def _expect(failures: list[str], plan: Plan, expected: list[str]) -> None:
    got = [decision.agent_id for decision in plan.decisions]
    if got != expected:
        failures.append(f"{plan.task!r}: expected {expected}, got {got}")
