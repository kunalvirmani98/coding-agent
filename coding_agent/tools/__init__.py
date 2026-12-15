"""Workspace and research tools for turning user input into a PRD.

The catalog lists each tool and its description. Nothing here chooses a tool
or runs an agent loop.
"""

from __future__ import annotations

from pathlib import Path

from coding_agent.tools.base import Tool
from coding_agent.tools.find import FindTool
from coding_agent.tools.read import ReadTool
from coding_agent.tools.web_search import WebSearchTool
from coding_agent.tools.write import WriteTool


def build_tools(root: Path | None = None) -> tuple[Tool, ...]:
    workspace = Path.cwd() if root is None else root
    return (
        ReadTool(workspace),
        WriteTool(workspace),
        FindTool(workspace),
        WebSearchTool(),
    )


def tool_schemas(root: Path | None = None) -> tuple[dict[str, object], ...]:
    return tuple(tool.spec.schema() for tool in build_tools(root))
