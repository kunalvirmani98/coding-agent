"""Write a workspace text file."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from coding_agent.tools.base import Tool, ToolError, ToolParameter, ToolResult, ToolSpec, require_string
from coding_agent.tools.paths import workspace_path

MAX_BYTES = 1_048_576

DESCRIPTION = (
    "Create or replace a UTF-8 text file in the workspace. Use it to save a "
    "product requirements document or another document produced from the user's "
    "request. content is the entire file and replaces whatever is already there. "
    "Parent directories are created. Paths stay inside the workspace."
)


class WriteTool(Tool):
    spec = ToolSpec(
        name="write",
        description=DESCRIPTION,
        parameters=(
            ToolParameter(
                name="path",
                description="File to write, relative to the workspace root or an absolute path inside it.",
                type="string",
            ),
            ToolParameter(
                name="content",
                description="Full UTF-8 contents that replace the file. For a PRD, pass the whole document.",
                type="string",
            ),
        ),
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def execute(self, arguments: Mapping[str, object]) -> ToolResult:
        path = workspace_path(self.root, require_string(arguments, "path"))
        content = require_string(arguments, "content", allow_empty=True)
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_BYTES:
            raise ToolError("content exceeds 1 MiB")
        if path.exists() and path.is_dir():
            raise ToolError("path is a directory")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ToolError(f"could not write file: {exc.strerror}") from exc
        _write_atomic(path, content)
        relative = _display_path(self.root, path)
        return ToolResult(
            name=self.spec.name,
            ok=True,
            output=f"Wrote {relative} ({len(encoded)} bytes).\n",
            data={"path": relative, "bytes": len(encoded)},
        )


def _write_atomic(path: Path, content: str) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, path)
    except OSError as exc:
        raise ToolError(f"could not write file: {exc.strerror}") from exc
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def _display_path(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()
