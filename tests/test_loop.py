"""Orchestrator prompt and the PRD code loop."""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coding_agent.loop import CodegenError, run_loop
from coding_agent.prompts import ORCHESTRATOR_PROMPT


class OrchestratorPromptTests(unittest.TestCase):
    def test_prompt_reconciles_prds_and_does_not_write_code(self) -> None:
        text = ORCHESTRATOR_PROMPT
        self.assertIn("Read every PRD", text)
        self.assertIn("reconcile", text.lower())
        self.assertIn("Do not write code.", text)
        self.assertIn("## File:", text)
        self.assertIn("prds/", text)
        self.assertIn("Contradiction", text)

    def test_command_prints_the_prompt(self) -> None:
        result = _run("orchestrator")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Do not write code.", result.stdout)


class LoopTests(unittest.TestCase):
    def test_builds_python_from_a_prd_with_the_ast(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root / "prds" / "signup.md",
                """# Signup

## File: app/signup.py

Users can sign up.

### create_user(email: str) -> int

Create a user and return the new id.
""",
            )
            result = run_loop(root)
            self.assertEqual(result.files[0].path, "app/signup.py")
            self.assertEqual(result.files[0].action, "created")
            source = (root / "app" / "signup.py").read_text(encoding="utf-8")
            tree = ast.parse(source)
            self.assertEqual(ast.get_docstring(tree), "Users can sign up.")
            function = next(node for node in tree.body if isinstance(node, ast.FunctionDef))
            self.assertEqual(function.name, "create_user")
            self.assertEqual(ast.get_docstring(function), "Create a user and return the new id.")
            self.assertIn("NotImplementedError", source)
            annotation = function.args.args[0].annotation
            self.assertIsInstance(annotation, ast.Name)
            self.assertEqual(annotation.id, "str")

    def test_merges_a_new_function_and_keeps_the_existing_one(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "app" / "billing.py"
            _write(target, "def kept():\n    return 1\n")
            _write(
                root / "docs" / "prds" / "billing.md",
                """# Billing

## File: app/billing.py

### added() -> int

```python
def added() -> int:
    return 2
```
""",
            )
            _write(
                root / "prds" / "again.md",
                """# Again

## File: app/billing.py

### kept() -> int

```python
def kept() -> int:
    return 9
```
""",
            )
            result = run_loop(root)
            conflicts = " ".join(conflict for item in result.files for conflict in item.conflicts)
            self.assertIn("kept existing function kept", conflicts)
            source = target.read_text(encoding="utf-8")
            tree = ast.parse(source)
            functions = {
                node.name: node
                for node in tree.body
                if isinstance(node, ast.FunctionDef)
            }
            self.assertEqual(set(functions), {"kept", "added"})
            self.assertEqual(ast.unparse(functions["kept"].body[-1]), "return 1")
            self.assertEqual(ast.unparse(functions["added"].body[-1]), "return 2")

    def test_module_fence_keeps_imports(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root / "prds" / "io.md",
                """# IO

## File: app/io.py

```python
import json

def load(raw: str) -> dict:
    return json.loads(raw)
```

### dump(value: dict) -> str

Write a value as JSON.
""",
            )
            run_loop(root)
            tree = ast.parse((root / "app" / "io.py").read_text(encoding="utf-8"))
            self.assertTrue(any(isinstance(node, ast.Import) for node in tree.body))
            names = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
            self.assertEqual(names, ["load", "dump"])

    def test_writes_non_python_as_text(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root / "prds" / "copy.md",
                """# Copy

## File: app/copy.txt

Hello from the PRD.
""",
            )
            result = run_loop(root)
            self.assertEqual(result.files[0].action, "created")
            self.assertEqual((root / "app" / "copy.txt").read_text(encoding="utf-8"), "Hello from the PRD.\n")

    def test_rejects_a_path_that_escapes_the_workspace(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root / "prds" / "bad.md", "## File: ../secret.py\n\n### run()\n\nNope.\n")
            with self.assertRaises(CodegenError):
                run_loop(root)

    def test_rejects_invalid_python(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root / "prds" / "bad.md",
                """# Bad

## File: app/bad.py

```python
def broken(
```
""",
            )
            with self.assertRaises(CodegenError):
                run_loop(root)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "coding_agent", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


if __name__ == "__main__":
    unittest.main()
