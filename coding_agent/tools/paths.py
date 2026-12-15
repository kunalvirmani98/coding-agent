"""Resolve a tool path and keep it inside the workspace."""

from __future__ import annotations

from pathlib import Path

from coding_agent.tools.base import ToolError


def workspace_path(root: Path, raw: str) -> Path:
    if raw.strip() == "" or "\x00" in raw or "\n" in raw or "\r" in raw:
        raise ToolError("path is invalid")
    root_resolved = root.resolve()
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = root_resolved / candidate
    resolved = candidate.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ToolError("path is outside the workspace")
    if resolved == root_resolved:
        raise ToolError("path is the workspace root")
    return resolved
