"""Read a workspace text file."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from coding_agent.tools.base import Tool, ToolError, ToolParameter, ToolResult, ToolSpec, optional_int, require_string
from coding_agent.tools.paths import workspace_path

MAX_BYTES = 1_048_576

DESCRIPTION = (
    "Read a UTF-8 text file in the workspace. Use it to load an existing PRD, "
    "notes, or source before drafting or revising a document. Use offset and "
    "limit to read part of a file. Files larger than 1 MiB are refused. Paths "
    "stay inside the workspace."
)


class ReadTool(Tool):
    spec = ToolSpec(
        name="read",
        description=DESCRIPTION,
        parameters=(
            ToolParameter(
                name="path",
                description="File to read, relative to the workspace root or an absolute path inside it.",
                type="string",
            ),
            ToolParameter(
                name="offset",
                description="First line to return, starting at 1. Omit to start at the beginning.",
                type="integer",
                required=False,
            ),
            ToolParameter(
                name="limit",
                description="Maximum number of lines to return. Omit to read the whole file.",
                type="integer",
                required=False,
            ),
        ),
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def execute(self, arguments: Mapping[str, object]) -> ToolResult:
        path = workspace_path(self.root, require_string(arguments, "path"))
        offset = optional_int(arguments, "offset") or 1
        limit = optional_int(arguments, "limit")
        text, start, end, line_count = _read_slice(path, offset, limit)
        relative = _display_path(self.root, path)
        if line_count == 0:
            output = f"{relative} is empty.\n"
        elif start > line_count:
            output = f"{relative} has {line_count} lines; offset {offset} is past the end.\n"
        else:
            output = f"{relative} lines {start}-{end}\n\n{text}"
        return ToolResult(
            name=self.spec.name,
            ok=True,
            output=output,
            data={
                "path": relative,
                "start_line": start,
                "end_line": end,
                "line_count": line_count,
            },
        )


def _read_slice(path: Path, offset: int, limit: int | None) -> tuple[str, int, int, int]:
    if not path.exists():
        raise ToolError("file does not exist")
    if path.is_dir():
        raise ToolError("path is a directory")
    if not path.is_file():
        raise ToolError("path is not a file")
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ToolError("file exceeds 1 MiB")
        raw = path.read_bytes()
    except ToolError:
        raise
    except OSError as exc:
        raise ToolError(f"could not read file: {exc.strerror}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ToolError("file is not UTF-8 text") from exc
    lines = text.splitlines(keepends=True)
    line_count = len(lines)
    if line_count == 0:
        return "", 0, 0, 0
    if offset > line_count:
        return "", offset, offset, line_count
    selected = lines[offset - 1 :]
    if limit is not None:
        selected = selected[:limit]
    chunk = "".join(selected)
    start = offset
    end = offset + len(selected) - 1 if selected else offset
    return chunk, start, end, line_count


def _display_path(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()
