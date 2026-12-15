"""Read PRDs and write the code they name.

Python files are built and updated with the AST. Other files are written as text.
An existing function or class is left in place when a PRD names it again.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from coding_agent.tools.paths import workspace_path
from coding_agent.tools.write import WriteTool

_FILE_HEADING = re.compile(r"^## File:\s+(\S+)\s*$")
_FUNCTION_HEADING = re.compile(r"^###\s+(.+?)\s*$")
_PYTHON_FENCE = re.compile(r"```python\s*\n(.*?)```", re.DOTALL)
_ANY_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_FENCE = re.compile(r"```.*?```", re.DOTALL)


class CodegenError(Exception):
    """A PRD could not be turned into code."""


@dataclass(frozen=True)
class FunctionSpec:
    signature: str
    doc: str
    source: str | None


@dataclass(frozen=True)
class FileSpec:
    path: str
    docstring: str
    functions: tuple[FunctionSpec, ...]
    module_source: str | None
    text: str | None
    origin: str


@dataclass
class WrittenFile:
    path: str
    action: str
    conflicts: tuple[str, ...] = ()


@dataclass
class LoopResult:
    files: tuple[WrittenFile, ...] = ()
    skipped: tuple[str, ...] = ()
    prds: tuple[str, ...] = ()


@dataclass
class _Draft:
    path: str
    origin: str
    lines: list[str] = field(default_factory=list)


def discover_prds(root: Path) -> tuple[Path, ...]:
    found: list[Path] = []
    for folder in (root / "prds", root / "docs" / "prds"):
        if folder.is_dir():
            found.extend(path for path in sorted(folder.rglob("*.md")) if path.is_file())
    return tuple(found)


def run_loop(root: Path, prds: tuple[Path, ...] | None = None) -> LoopResult:
    workspace = root.resolve()
    documents = discover_prds(workspace) if prds is None else prds
    if not documents:
        return LoopResult()
    grouped: dict[str, list[FileSpec]] = {}
    skipped: list[str] = []
    for document in documents:
        text = document.read_text(encoding="utf-8")
        specs = parse_prd(text, _display(workspace, document))
        if not specs:
            skipped.append(_display(workspace, document))
            continue
        for spec in specs:
            grouped.setdefault(spec.path, []).append(spec)
    writer = WriteTool(workspace)
    written: list[WrittenFile] = []
    for relative, specs in grouped.items():
        written.append(_write_target(workspace, writer, relative, specs))
    return LoopResult(
        files=tuple(written),
        skipped=tuple(skipped),
        prds=tuple(_display(workspace, path) for path in documents),
    )


def parse_prd(text: str, origin: str) -> tuple[FileSpec, ...]:
    drafts: list[_Draft] = []
    current: _Draft | None = None
    for line in text.splitlines():
        heading = _FILE_HEADING.match(line)
        if heading:
            if current is not None:
                drafts.append(current)
            current = _Draft(path=_check_path(heading.group(1)), origin=origin)
            continue
        if current is not None:
            current.lines.append(line)
    if current is not None:
        drafts.append(current)
    return tuple(_finish_file(draft) for draft in drafts)


def build_module(spec: FileSpec) -> tuple[ast.Module, tuple[str, ...]]:
    conflicts: list[str] = []
    if spec.module_source is not None:
        module = _parsed_module(spec.module_source, spec.path)
    else:
        body: list[ast.stmt] = []
        if spec.docstring:
            body.append(ast.Expr(value=ast.Constant(value=spec.docstring)))
        module = ast.Module(body=body, type_ignores=[])
    if spec.functions:
        extra = ast.Module(
            body=[_function_node(function, spec.path) for function in spec.functions],
            type_ignores=[],
        )
        module, more = _merge_trees(module, extra)
        conflicts.extend(more)
    elif spec.docstring and not _has_docstring(module.body):
        module.body.insert(0, ast.Expr(value=ast.Constant(value=spec.docstring)))
    ast.fix_missing_locations(module)
    return module, tuple(conflicts)


def merge_python(existing: str | None, incoming: ast.Module) -> tuple[str, tuple[str, ...]]:
    if existing is None or existing.strip() == "":
        module = incoming
        conflicts: tuple[str, ...] = ()
    else:
        module, conflicts = _merge_trees(ast.parse(existing), incoming)
    ast.fix_missing_locations(module)
    return ast.unparse(module) + "\n", conflicts


def _write_target(root: Path, writer: WriteTool, relative: str, specs: list[FileSpec]) -> WrittenFile:
    destination = workspace_path(root, relative)
    if relative.endswith(".py"):
        existing = destination.read_text(encoding="utf-8") if destination.is_file() else None
        source = existing
        conflicts: list[str] = []
        for spec in specs:
            incoming, more = build_module(spec)
            conflicts.extend(more)
            source, more = merge_python(source, incoming)
            conflicts.extend(more)
        action = "updated" if existing is not None else "created"
        content = source or ""
    else:
        content, conflicts, action = _text_contents(destination, specs)
    result = writer.run({"path": relative, "content": content})
    if not result.ok:
        raise CodegenError(result.output.strip())
    return WrittenFile(path=relative, action=action, conflicts=tuple(conflicts))


def _text_contents(destination: Path, specs: list[FileSpec]) -> tuple[str, list[str], str]:
    pieces = [spec.text or "" for spec in specs]
    first = pieces[0]
    conflicts = [
        f"kept existing text for {specs[0].path} from {specs[0].origin}; ignored {spec.origin}"
        for spec, piece in zip(specs, pieces)
        if piece != first
    ]
    if destination.is_file():
        existing = destination.read_text(encoding="utf-8")
        if existing != first:
            conflicts.insert(0, f"kept the PRD text for {specs[0].path} over the file on disk")
        return first, conflicts, "updated"
    return first, conflicts, "created"


def _finish_file(draft: _Draft) -> FileSpec:
    intro: list[str] = []
    functions: list[FunctionSpec] = []
    heading: str | None = None
    body: list[str] = []
    for line in draft.lines:
        match = _FUNCTION_HEADING.match(line)
        if match:
            if heading is None:
                intro = body
            else:
                functions.append(_finish_function(heading, body))
            heading = match.group(1).strip()
            body = []
            continue
        body.append(line)
    if heading is None:
        intro = body
    else:
        functions.append(_finish_function(heading, body))
    intro_text = "\n".join(intro).strip()
    fence = _python_fence(intro_text)
    prose = _strip_fences(intro_text).strip()
    python = draft.path.endswith(".py")
    return FileSpec(
        path=draft.path,
        docstring=prose if python else "",
        functions=tuple(functions) if python else (),
        module_source=fence if python else None,
        text=None if python else _non_python_text(intro_text),
        origin=draft.origin,
    )


def _finish_function(signature: str, lines: list[str]) -> FunctionSpec:
    text = "\n".join(lines).strip()
    return FunctionSpec(signature=signature, doc=_strip_fences(text).strip(), source=_python_fence(text))


def _non_python_text(intro: str) -> str:
    fence = _any_fence(intro)
    if fence is not None:
        return fence if fence.endswith("\n") else fence + "\n"
    stripped = _strip_fences(intro).strip()
    return stripped + ("\n" if stripped else "")


def _function_node(spec: FunctionSpec, path: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    if spec.source is not None:
        module = _parsed_module(spec.source, path)
        definitions = [
            node
            for node in module.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        if len(module.body) != 1 or len(definitions) != 1:
            raise CodegenError(f"{path} function {spec.signature} must be one python function")
        function = definitions[0]
        _ensure_docstring(function, spec.doc)
        return function
    signature = spec.signature.strip()
    if "(" not in signature:
        signature = f"{signature}()"
    try:
        parsed = ast.parse(f"def {signature}:\n    pass\n")
    except SyntaxError as exc:
        raise CodegenError(f"invalid signature for {spec.signature} in {path}: {exc.msg}") from exc
    function = parsed.body[0]
    if not isinstance(function, ast.FunctionDef):
        raise CodegenError(f"invalid signature for {spec.signature} in {path}")
    doc = spec.doc or function.name
    function.body = [
        ast.Expr(value=ast.Constant(value=doc)),
        ast.Raise(exc=ast.Name(id="NotImplementedError", ctx=ast.Load()), cause=None),
    ]
    return function


def _parsed_module(source: str, path: str) -> ast.Module:
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        raise CodegenError(f"invalid python in {path}: {exc.msg}") from exc


def _ensure_docstring(function: ast.FunctionDef | ast.AsyncFunctionDef, doc: str) -> None:
    if doc == "" or _has_docstring(function.body):
        return
    function.body.insert(0, ast.Expr(value=ast.Constant(value=doc)))


def _merge_trees(existing: ast.Module, incoming: ast.Module) -> tuple[ast.Module, tuple[str, ...]]:
    body = list(existing.body)
    conflicts: list[str] = []
    defined = {
        node.name: node
        for node in body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    imports = {ast.dump(node) for node in body if isinstance(node, (ast.Import, ast.ImportFrom))}
    for node in incoming.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            if _has_docstring(body):
                continue
            body.insert(0, node)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            key = ast.dump(node)
            if key in imports:
                continue
            imports.add(key)
            _insert_import(body, node)
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            previous = defined.get(node.name)
            if previous is None:
                body.append(node)
                defined[node.name] = node
                continue
            if ast.dump(previous) != ast.dump(node):
                kind = "class" if isinstance(node, ast.ClassDef) else "function"
                conflicts.append(f"kept existing {kind} {node.name}")
            continue
        rendered = ast.dump(node)
        if any(ast.dump(item) == rendered for item in body):
            continue
        body.append(node)
    return ast.Module(body=body, type_ignores=[]), tuple(conflicts)


def _insert_import(body: list[ast.stmt], node: ast.stmt) -> None:
    index = 1 if _has_docstring(body) else 0
    while index < len(body) and isinstance(body[index], (ast.Import, ast.ImportFrom)):
        index += 1
    body.insert(index, node)


def _has_docstring(body: list[ast.stmt]) -> bool:
    if not body or not isinstance(body[0], ast.Expr):
        return False
    value = body[0].value
    return isinstance(value, ast.Constant) and isinstance(value.value, str)


def _python_fence(text: str) -> str | None:
    return _fence_body(_PYTHON_FENCE, text)


def _any_fence(text: str) -> str | None:
    return _fence_body(_ANY_FENCE, text)


def _fence_body(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    if match is None:
        return None
    return match.group(1).strip("\n")


def _strip_fences(text: str) -> str:
    return _FENCE.sub("", text).strip()


def _check_path(path: str) -> str:
    parts = Path(path).parts
    if path.startswith(("/", "\\")) or ".." in parts or path == "":
        raise CodegenError(f"refusing path {path}")
    return path


def _display(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()
