"""The find tool queries Graphify and builds the graph only when required."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coding_agent.tools.find import (
    EXTRACT_MODEL,
    LABEL_MODEL,
    OPENROUTER_URL,
    FindTool,
    GraphifyResult,
    _interpret_launch,
    graphify_env,
    source_stamp,
)
from coding_agent.tools.base import ToolError


class _Runner:
    def __init__(self, lookup_code: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.lookup_code = lookup_code

    def __call__(self, args: list[str], cwd: Path) -> GraphifyResult:
        self.calls.append(list(args))
        if args[0] in {"extract", "update"}:
            out = cwd / "graphify-out"
            out.mkdir(parents=True, exist_ok=True)
            (out / "graph.json").write_text("{}\n", encoding="utf-8")
            return GraphifyResult(0, "built\n", "")
        return GraphifyResult(self.lookup_code, f"{args[0]} {args[1]}\n", "")


class FindTests(unittest.TestCase):
    def test_symbol_builds_once_and_then_only_looks_up(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("def kept():\n    return 1\n", encoding="utf-8")
            runner = _Runner()
            tool = FindTool(root, runner)
            first = tool.run({"query": "kept"})
            self.assertTrue(first.ok)
            self.assertTrue(first.data["built"])
            self.assertIn("Built the knowledge graph.", first.output)
            self.assertIn("def kept", first.output)
            second = tool.run({"query": "kept"})
            self.assertFalse(second.data["built"])
            self.assertNotIn("Built the knowledge graph.", second.output)
            (root / "app.py").write_text("def kept():\n    return 2\n", encoding="utf-8")
            third = tool.run({"query": "kept"})
            self.assertTrue(third.data["built"])
            self.assertEqual(
                [call[0] for call in runner.calls],
                ["extract", "def", "def", "update", "def"],
            )
            self.assertIn("--code-only", runner.calls[0])
            self.assertNotIn("--code-only", runner.calls[3])

    def test_a_question_uses_query_and_chain_needs_a_target(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("def kept():\n    return 1\n", encoding="utf-8")
            runner = _Runner()
            tool = FindTool(root, runner)
            asked = tool.run({"query": "where is kept used"})
            self.assertEqual(asked.data["kind"], "query")
            linked = tool.run({"query": "kept", "kind": "chain", "target": "other"})
            self.assertEqual(linked.data["kind"], "chain")
            self.assertEqual(runner.calls[-1][:3], ["chain", "kept", "other"])
            missing = tool.run({"query": "kept", "kind": "path"})
            self.assertFalse(missing.ok)
            self.assertIn("path requires target", missing.output)

    def test_nothing_found_is_not_a_built_graph_failure(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            runner = _Runner(lookup_code=4)
            result = FindTool(root, runner).run({"query": "missing"})
            self.assertFalse(result.ok)
            self.assertIn("def missing", result.output)
            self.assertTrue((root / "graphify-out" / "graph.json").is_file())

    def test_stamp_ignores_vendor_and_the_graph_output(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            before = source_stamp(root)
            vendor = root / "vendor" / "pkg"
            vendor.mkdir(parents=True)
            (vendor / "other.py").write_text("y = 2\n", encoding="utf-8")
            graph = root / "graphify-out"
            graph.mkdir()
            (graph / "generated.py").write_text("z = 3\n", encoding="utf-8")
            self.assertEqual(source_stamp(root), before)

    def test_installed_graphify_finds_a_definition(self) -> None:
        try:
            import graphify  # noqa: F401
        except ImportError:
            self.skipTest("graphify is not installed")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("def kept():\n    return 1\n", encoding="utf-8")
            result = FindTool(root).run({"query": "kept"})
            self.assertTrue(result.ok, result.output)
            self.assertIn("kept", result.output.lower())
            self.assertTrue(result.data["built"])
            again = FindTool(root).run({"query": "kept"})
            self.assertFalse(again.data["built"])

    def test_openrouter_extracts_with_deepseek_and_labels_with_glm(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("def kept():\n    return 1\n", encoding="utf-8")
            runner = _Runner()
            previous = os.environ.get("OPENROUTER_API_KEY")
            os.environ["OPENROUTER_API_KEY"] = "test-key"
            try:
                result = FindTool(root, runner).run({"query": "kept"})
                env = graphify_env()
            finally:
                if previous is None:
                    os.environ.pop("OPENROUTER_API_KEY", None)
                else:
                    os.environ["OPENROUTER_API_KEY"] = previous
            self.assertTrue(result.ok, result.output)
            self.assertEqual([call[0] for call in runner.calls], ["extract", "cluster-only", "label", "def"])
            self.assertIn(f"--model={EXTRACT_MODEL}", runner.calls[0])
            self.assertNotIn("--code-only", runner.calls[0])
            self.assertIn("--no-label", runner.calls[1])
            self.assertIn(f"--model={LABEL_MODEL}", runner.calls[2])
            self.assertEqual(env["OPENAI_BASE_URL"], OPENROUTER_URL)
            self.assertEqual(env["OPENAI_API_KEY"], "test-key")

    def test_missing_install_is_reported(self) -> None:
        with self.assertRaises(ToolError) as caught:
            _interpret_launch(1, "", "No module named graphify\n")
        self.assertIn("pip install vendor/graphify", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
