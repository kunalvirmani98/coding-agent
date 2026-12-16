"""Tool descriptions and the read, write, and web_search calls."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coding_agent.tools import build_tools, tool_schemas
from coding_agent.tools.web_search import (
    GROK_WEB_SEARCH_MODEL,
    build_request,
    parse_search_payload,
)
from coding_agent.tools.web_search import WebSearchTool


def _schemas() -> dict[str, dict[str, object]]:
    return {schema["name"]: schema for schema in tool_schemas(Path("."))}  # type: ignore[misc]


class DescriptionTests(unittest.TestCase):
    def test_catalog_lists_read_write_and_web_search(self) -> None:
        names = [tool.spec.name for tool in build_tools(Path("."))]
        self.assertEqual(names, ["read", "write", "find", "web_search"])

    def test_descriptions_say_what_each_tool_is_for(self) -> None:
        schemas = _schemas()
        self.assertIn("PRD", schemas["read"]["description"])
        self.assertIn("product requirements document", schemas["write"]["description"])
        self.assertIn("Graphify", schemas["find"]["description"])
        self.assertIn("grok-4.7", schemas["web_search"]["description"])
        self.assertIn("source URLs", schemas["web_search"]["description"])
        read_required = schemas["read"]["parameters"]["required"]  # type: ignore[index]
        write_required = schemas["write"]["parameters"]["required"]  # type: ignore[index]
        search_required = schemas["web_search"]["parameters"]["required"]  # type: ignore[index]
        self.assertEqual(read_required, ["path"])
        self.assertEqual(write_required, ["path", "content"])
        self.assertEqual(search_required, ["query"])


class ReadWriteTests(unittest.TestCase):
    def test_write_then_read_round_trip(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            write, read = _file_tools(root)
            written = write.run({"path": "docs/prd.md", "content": "Line one\nLine two\n"})
            self.assertTrue(written.ok)
            self.assertEqual((root / "docs" / "prd.md").read_text(encoding="utf-8"), "Line one\nLine two\n")
            loaded = read.run({"path": "docs/prd.md", "offset": 2, "limit": 1})
            self.assertTrue(loaded.ok)
            self.assertIn("Line two", loaded.output)
            self.assertNotIn("Line one", loaded.output)
            self.assertEqual(loaded.data["start_line"], 2)

    def test_read_missing_file_and_paths_outside_the_workspace(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            write, read = _file_tools(root)
            missing = read.run({"path": "missing.md"})
            self.assertFalse(missing.ok)
            self.assertIn("does not exist", missing.output)
            outside = read.run({"path": "../secret.txt"})
            self.assertFalse(outside.ok)
            self.assertIn("outside the workspace", outside.output)
            escaped = write.run({"path": "docs/../../outside.md", "content": "nope"})
            self.assertFalse(escaped.ok)
            self.assertFalse((root.parent / "outside.md").exists())

    def test_write_replaces_a_file_and_rejects_a_directory(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            write, read = _file_tools(root)
            write.run({"path": "prd.md", "content": "old"})
            replaced = write.run({"path": "prd.md", "content": "new"})
            self.assertTrue(replaced.ok)
            self.assertEqual((root / "prd.md").read_text(encoding="utf-8"), "new")
            (root / "notes").mkdir()
            blocked = write.run({"path": "notes", "content": "text"})
            self.assertFalse(blocked.ok)
            self.assertIn("directory", blocked.output)

    def test_read_rejects_non_utf8(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "binary.bin").write_bytes(b"\xff\xfe")
            result = _file_tools(root)[1].run({"path": "binary.bin"})
            self.assertFalse(result.ok)
            self.assertIn("UTF-8", result.output)


class WebSearchTests(unittest.TestCase):
    def test_request_uses_grok_web_search(self) -> None:
        body = build_request("What changed in the billing API?", allowed_domains=("docs.example.com",))
        self.assertEqual(body["model"], GROK_WEB_SEARCH_MODEL)
        self.assertEqual(body["model"], "grok-4.7")
        self.assertEqual(body["tool_choice"], "required")
        self.assertEqual(body["tools"], [{"type": "web_search", "allowed_domains": ["docs.example.com"]}])
        content = body["input"][0]["content"]  # type: ignore[index]
        self.assertIn("What changed in the billing API?", content)
        self.assertNotIn("secret", json.dumps(body))

    def test_call_returns_the_answer_and_sources(self) -> None:
        seen: dict[str, object] = {}

        def transport(body: dict[str, object], api_key: str) -> dict[str, object]:
            seen["body"] = body
            seen["api_key"] = api_key
            return {
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Widgets launched in 2024.",
                                "annotations": [
                                    {
                                        "type": "url_citation",
                                        "url": "https://example.com/widgets",
                                        "title": "Widgets",
                                    },
                                    {
                                        "type": "url_citation",
                                        "url": "https://example.com/widgets",
                                        "title": "duplicate",
                                    },
                                ],
                            }
                        ],
                    }
                ],
                "citations": ["https://example.com/widgets", "https://example.com/notes"],
            }

        result = WebSearchTool(transport=transport, api_key="test-key").run(
            {"query": "When did widgets launch?", "allowed_domains": ["Example.com"]}
        )
        self.assertTrue(result.ok, result.output)
        self.assertEqual(seen["api_key"], "test-key")
        request = seen["body"]
        assert isinstance(request, dict)
        self.assertEqual(request["model"], "grok-4.7")
        self.assertIn("Widgets launched in 2024.", result.output)
        self.assertIn("https://example.com/widgets", result.output)
        self.assertIn("https://example.com/notes", result.output)
        self.assertEqual(
            result.data["sources"],
            [
                {"title": "Widgets", "url": "https://example.com/widgets"},
                {"title": "", "url": "https://example.com/notes"},
            ],
        )
        self.assertEqual(result.output.count("https://example.com/widgets"), 1)

    def test_missing_api_key_does_not_call_the_model(self) -> None:
        def transport(body: dict[str, object], api_key: str) -> dict[str, object]:
            del body, api_key
            raise AssertionError("transport should not be called")

        result = WebSearchTool(transport=transport, api_key="").run({"query": "Who uses widgets?"})
        self.assertFalse(result.ok)
        self.assertIn("XAI_API_KEY", result.output)

    def test_parser_reads_output_text_and_rejects_an_api_error(self) -> None:
        answer, sources = parse_search_payload({"output_text": "Noted.", "citations": ["https://example.com"]})
        self.assertEqual(answer, "Noted.")
        self.assertEqual(sources[0].url, "https://example.com")
        result = WebSearchTool(
            transport=lambda body, api_key: {"error": {"message": "quota exceeded"}},
            api_key="test-key",
        ).run({"query": "What is the price?"})
        self.assertFalse(result.ok)
        self.assertIn("quota exceeded", result.output)

    def test_rejects_too_many_domains(self) -> None:
        result = WebSearchTool(api_key="test-key").run(
            {"query": "pricing", "allowed_domains": ["a.com", "b.com", "c.com", "d.com", "e.com", "f.com"]}
        )
        self.assertFalse(result.ok)
        self.assertIn("at most 5", result.output)


def _file_tools(root: Path):
    tools = {tool.spec.name: tool for tool in build_tools(root)}
    return tools["write"], tools["read"]


if __name__ == "__main__":
    unittest.main()
