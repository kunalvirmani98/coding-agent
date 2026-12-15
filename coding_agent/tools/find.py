"""Find symbols in the workspace knowledge graph.

Graphify builds the graph only when a lookup needs it. With OPENROUTER_API_KEY
set, extraction uses DeepSeek V4 Pro and community names use GLM 5.3. Without
that key, the build stays local and code-only.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from coding_agent.tools.base import Tool, ToolError, ToolParameter, ToolResult, ToolSpec, optional_int, require_string

OPENROUTER_URL = "https://openrouter.ai/api/v1"
EXTRACT_MODEL = "deepseek/deepseek-v4-pro"
LABEL_MODEL = "z-ai/glm-5.3"

DESCRIPTION = (
    "Find where code is defined and how it connects, using the Graphify knowledge graph "
    "in graphify-out/. A symbol such as FrontendAgent uses Graphify's def lookup. A question "
    "uses Graphify's query. Callers, callees, outline, path, and the other Graphify lookups "
    "are selected with kind. When OPENROUTER_API_KEY is set, the first build extracts with "
    "DeepSeek V4 Pro (deepseek/deepseek-v4-pro) and names communities with GLM 5.3 "
    "(z-ai/glm-5.3), both through OpenRouter. Without that key the build is local and "
    "code-only. A later find rebuilds only after the indexed files change, and a current "
    "graph is queried and not rebuilt."
)

_KINDS = (
    "def",
    "callers",
    "callees",
    "chain",
    "importers",
    "tests",
    "outline",
    "query",
    "explain",
    "path",
    "affected",
)
_NEEDS_TARGET = frozenset({"chain", "path"})
_ANSWER_CODES = frozenset({0, 3})
_SOURCE_SUFFIXES = frozenset({".py", ".sql"})
_SKIP_DIRS = frozenset({".git", "vendor", "graphify-out", "__pycache__", ".venv", ".mypy_cache"})
_STAMP_NAME = ".coding-agent-stamp"


@dataclass(frozen=True)
class GraphifyResult:
    code: int
    stdout: str
    stderr: str


Runner = Callable[[Sequence[str], Path], GraphifyResult]


class FindTool(Tool):
    spec = ToolSpec(
        name="find",
        description=DESCRIPTION,
        parameters=(
            ToolParameter(
                name="query",
                description=(
                    "Symbol to find, file to outline, or a question about how the code connects. "
                    "For chain and path, this is the start."
                ),
                type="string",
            ),
            ToolParameter(
                name="kind",
                description=(
                    "Graphify lookup: def, callers, callees, chain, importers, tests, outline, "
                    "query, explain, path, or affected. Omit to use def for a symbol and query for a question."
                ),
                type="string",
                required=False,
            ),
            ToolParameter(
                name="target",
                description="The other symbol for kind chain or path.",
                type="string",
                required=False,
            ),
            ToolParameter(
                name="depth",
                description="How many caller hops to follow when kind is callers. Defaults to 1.",
                type="integer",
                required=False,
            ),
        ),
    )

    def __init__(self, root: Path, runner: Runner | None = None) -> None:
        self.root = root.resolve()
        self.runner = runner or run_graphify

    def execute(self, arguments: Mapping[str, object]) -> ToolResult:
        query = require_string(arguments, "query")
        kind = _kind(arguments, query)
        target = _optional_string(arguments, "target")
        depth = optional_int(arguments, "depth")
        if kind in _NEEDS_TARGET and not target:
            raise ToolError(f"{kind} requires target")
        graph = self.root / "graphify-out" / "graph.json"
        built = ensure_graph(self.root, self.runner)
        result = self.runner(_lookup_args(kind, query, target, depth, graph), self.root)
        output = _output(result)
        if result.code not in _ANSWER_CODES:
            detail = output or f"Graphify {kind} exited {result.code}"
            raise ToolError(detail)
        prefix = "Built the knowledge graph.\n\n" if built else ""
        return ToolResult(
            name=self.spec.name,
            ok=True,
            output=prefix + output,
            data={"kind": kind, "built": bool(built), "exit_code": result.code},
        )


def ensure_graph(root: Path, runner: Runner) -> str:
    """Build or update the graph when the lookup needs it. Return the command, or ""."""

    semantic = openrouter_enabled()
    mode = "semantic" if semantic else "code-only"
    stamp = mode + "\n" + source_stamp(root)
    graph_dir = root / "graphify-out"
    graph = graph_dir / "graph.json"
    stamp_file = graph_dir / _STAMP_NAME
    stored = _read_stamp(stamp_file)
    if graph.is_file() and stored == stamp:
        return ""
    fresh = graph.is_file() and stored.startswith(mode + "\n")
    commands = graph_commands(root, semantic=semantic, fresh=fresh)
    for args in commands:
        result = runner(args, root)
        if result.code != 0:
            detail = _output(result) or f"Graphify {args[0]} exited {result.code}"
            raise ToolError(detail)
    if not graph.is_file():
        raise ToolError("Graphify did not write graphify-out/graph.json")
    graph_dir.mkdir(parents=True, exist_ok=True)
    stamp_file.write_text(stamp + "\n", encoding="utf-8")
    return commands[0][0]


def openrouter_enabled() -> bool:
    return os.environ.get("OPENROUTER_API_KEY", "").strip() != ""


def graph_commands(root: Path, *, semantic: bool, fresh: bool) -> list[list[str]]:
    target = str(root)
    if not semantic:
        command = "update" if fresh else "extract"
        args = [command, target, "--no-cluster"]
        if command == "extract":
            args.append("--code-only")
        return [args]
    if fresh:
        return [["update", target, "--no-cluster"]]
    return [
        [
            "extract",
            target,
            "--backend=openai",
            f"--model={EXTRACT_MODEL}",
            "--no-cluster",
        ],
        ["cluster-only", target, "--no-label"],
        ["label", target, "--backend=openai", f"--model={LABEL_MODEL}"],
    ]


def graphify_env() -> dict[str, str]:
    env = dict(os.environ)
    key = env.get("OPENROUTER_API_KEY", "").strip()
    if key:
        env["OPENAI_BASE_URL"] = OPENROUTER_URL
        env["OPENAI_API_KEY"] = key
    return env


def source_stamp(root: Path) -> str:
    digest = hashlib.sha256()
    for path in _source_files(root):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def run_graphify(args: Sequence[str], cwd: Path) -> GraphifyResult:
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "graphify", *args],
            cwd=cwd,
            env=graphify_env(),
            capture_output=True,
            text=True,
            timeout=600 if openrouter_enabled() else 180,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolError("Graphify timed out") from exc
    except OSError as exc:
        raise ToolError(f"could not run Graphify: {exc.strerror}") from exc
    return _interpret_launch(completed.returncode, completed.stdout or "", completed.stderr or "")


def _interpret_launch(code: int, stdout: str, stderr: str) -> GraphifyResult:
    if code == 1 and "No module named graphify" in stderr:
        raise ToolError("Graphify is not installed. From the repository root run: pip install vendor/graphify")
    return GraphifyResult(code=code, stdout=stdout, stderr=stderr)


def _lookup_args(kind: str, query: str, target: str, depth: int | None, graph: Path) -> list[str]:
    args = [kind, query]
    if kind in _NEEDS_TARGET:
        args.append(target)
    if kind == "callers" and depth is not None:
        args.extend(["--depth", str(depth)])
    args.extend(["--graph", str(graph)])
    return args


def _kind(arguments: Mapping[str, object], query: str) -> str:
    if "kind" not in arguments or arguments["kind"] is None:
        return "query" if any(character.isspace() for character in query) or "?" in query else "def"
    kind = arguments["kind"]
    if not isinstance(kind, str) or kind not in _KINDS:
        names = ", ".join(_KINDS)
        raise ToolError(f"kind must be one of: {names}")
    return kind


def _optional_string(arguments: Mapping[str, object], name: str) -> str:
    if name not in arguments or arguments[name] is None:
        return ""
    return require_string(arguments, name)


def _source_files(root: Path) -> list[Path]:
    found: list[Path] = []
    if not root.is_dir():
        return found
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in _SOURCE_SUFFIXES:
            continue
        if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        found.append(path)
    found.sort(key=lambda item: item.as_posix())
    return found


def _read_stamp(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").strip()


def _output(result: GraphifyResult) -> str:
    text = result.stdout
    if result.stderr.strip():
        text = text + (("\n" if text and not text.endswith("\n") else "") + result.stderr)
    if text and not text.endswith("\n"):
        text += "\n"
    return text
