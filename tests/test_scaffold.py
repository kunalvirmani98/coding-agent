"""Routing, SQL output, and documentation reading."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coding_agent.agents import AGENT_SLOTS
from coding_agent.agents.data_modelling import render_schema
from coding_agent.agents.web_fetching import (
    DocsFetchError,
    WebFetchingAgent,
    fetch_documentation,
    parse_documentation,
)
from coding_agent.coordinator import Coordinator
from coding_agent.models import Task

DOCS_HTML = """
<html>
  <head><title>Widget API</title></head>
  <body>
    <h1>Widget API</h1>
    <h2>Create a widget</h2>
    <p>POST /v1/widgets</p>
  </body>
</html>
"""


def agent_ids(description: str, slots: tuple[int, ...] | None = None) -> list[str]:
    decisions = Coordinator().decide(Task(description, slots=slots))
    return [decision.agent_id for decision in decisions]


class RegistryTests(unittest.TestCase):
    def test_eight_slots_with_the_last_empty(self) -> None:
        ids = [agent.spec.id if agent is not None else None for agent in AGENT_SLOTS]
        self.assertEqual(
            ids,
            [
                "frontend",
                "backend",
                "data_modelling",
                "web_fetching",
                "product",
                "refactoring",
                "qa",
                None,
            ],
        )
        self.assertEqual([agent.spec.slot for agent in AGENT_SLOTS if agent], [1, 2, 3, 4, 5, 6, 7])

    def test_data_module_does_not_use_an_orm(self) -> None:
        source = (ROOT / "coding_agent" / "agents" / "data_modelling.py").read_text(encoding="utf-8").lower()
        for banned in ("sqlalchemy", "django", "prisma", "typeorm", "peewee", "orm"):
            self.assertNotIn(banned, source)


class RoutingTests(unittest.TestCase):
    def test_keyword_routes(self) -> None:
        cases = {
            "Add a signup form that stores users in Postgres": [
                "product",
                "data_modelling",
                "backend",
                "frontend",
                "qa",
            ],
            "Refactor the payment module": ["refactoring", "qa"],
            "Read the current API documentation at https://docs.example.com/api": [
                "web_fetching",
            ],
            "Generate tests for the checkout flow": ["qa"],
            "Design the product requirements for a habit tracker": ["product"],
            "Make it better": ["product"],
            "Implement a REST endpoint that writes the orders table": [
                "product",
                "data_modelling",
                "backend",
                "qa",
            ],
        }
        for description, expected in cases.items():
            with self.subTest(description=description):
                self.assertEqual(agent_ids(description), expected)

    def test_signup_reasons_name_the_signal(self) -> None:
        decisions = Coordinator().decide(Task("Add a signup form that stores users in Postgres"))
        frontend = next(item for item in decisions if item.agent_id == "frontend")
        self.assertTrue(any("form" in reason.lower() for reason in frontend.reasons))

    def test_explicit_slots_ignore_keywords_and_keep_pipeline_order(self) -> None:
        self.assertEqual(
            agent_ids("Refactor the payment module", slots=(7, 1)),
            ["frontend", "qa"],
        )

    def test_duplicate_slots_run_once(self) -> None:
        self.assertEqual(agent_ids("Anything", slots=(1, 1)), ["frontend"])

    def test_empty_slot_and_bad_slots_are_rejected(self) -> None:
        coordinator = Coordinator()
        with self.assertRaisesRegex(ValueError, "slot 8 is empty"):
            coordinator.run(Task("Add a form", slots=(8,)))
        with self.assertRaisesRegex(ValueError, "outside 1-8"):
            coordinator.run(Task("Add a form", slots=(9,)))
        with self.assertRaisesRegex(ValueError, "empty"):
            coordinator.run(Task("   "))
        with self.assertRaisesRegex(ValueError, "empty"):
            coordinator.run(Task("Add a form", slots=()))


class OutputTests(unittest.TestCase):
    def test_signup_schema_is_sql_and_handlers_follow_it(self) -> None:
        plan = Coordinator().run(Task("Add a signup form that stores users in Postgres"))
        by_id = {result.agent_id: result for result in plan.results}
        sql = by_id["data_modelling"].artifacts[0].body
        self.assertIn("CREATE TABLE users", sql)
        self.assertIn("email TEXT NOT NULL", sql)
        self.assertIn("password_hash TEXT NOT NULL", sql)
        self.assertIn("UNIQUE (email)", sql)
        for banned in ("sqlalchemy", "django", "prisma", "typeorm", "peewee"):
            self.assertNotIn(banned, sql.lower())
        self.assertIn("POST /users", by_id["backend"].artifacts[0].body)
        self.assertIn("Signup", by_id["frontend"].artifacts[0].body)
        cases = by_id["qa"].artifacts[0].body
        self.assertIn("201", cases)
        self.assertIn("unique", cases.lower())

    def test_named_tables_keep_custom_sql_names(self) -> None:
        sql = render_schema("Add an invoices table and an orders table")
        self.assertIn("CREATE TABLE invoices", sql)
        self.assertIn("CREATE TABLE orders", sql)
        self.assertNotIn("CREATE TABLE the", sql)
        self.assertNotIn("password_hash", sql)

    def test_parser_reads_html_and_markdown(self) -> None:
        parsed = parse_documentation("https://docs.example.com/api", DOCS_HTML)
        self.assertEqual(parsed.title, "Widget API")
        self.assertIn("Create a widget", parsed.headings)
        self.assertIn("POST /v1/widgets", parsed.endpoints)
        markdown = "# Billing API\n\n## Charge\n\nPOST /v1/charges\n"
        parsed_md = parse_documentation("inline", markdown)
        self.assertEqual(parsed_md.title, "Billing API")
        self.assertIn("POST /v1/charges", parsed_md.endpoints)

    def test_fetcher_rejects_non_http_urls(self) -> None:
        with self.assertRaises(DocsFetchError):
            fetch_documentation("file:///etc/passwd")
        with self.assertRaises(DocsFetchError):
            fetch_documentation("https://")

    def test_web_agent_reads_through_the_fetcher(self) -> None:
        seen: list[str] = []

        def fetcher(url: str) -> str:
            seen.append(url)
            return DOCS_HTML

        result = WebFetchingAgent(fetcher=fetcher).run(
            Task("Read the documentation at https://docs.example.com/api"),
            (),
        )
        self.assertEqual(seen, ["https://docs.example.com/api"])
        self.assertIn("POST /v1/widgets", result.artifacts[0].body)

    def test_web_agent_reports_a_failed_read(self) -> None:
        def fetcher(url: str) -> str:
            del url
            raise DocsFetchError("timed out")

        result = WebFetchingAgent(fetcher=fetcher).run(
            Task("Read the docs", docs_url="https://docs.example.com/api"),
            (),
        )
        self.assertIn("Could not read", result.summary)
        self.assertIn("timed out", result.artifacts[0].body)


class CommandTests(unittest.TestCase):
    def test_demo_command(self) -> None:
        result = _run("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("demo ok", result.stdout)
        self.assertIn("CREATE TABLE users", result.stdout)
        self.assertIn("Empty slot: 8", result.stdout)

    def test_list_command_shows_empty_slot(self) -> None:
        result = _run("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("8. empty", result.stdout)
        self.assertIn("Data modelling", result.stdout)

    def test_run_json_for_tests_only(self) -> None:
        result = _run("run", "Generate tests for the checkout flow", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual([item["id"] for item in payload["routes"]], ["qa"])
        self.assertEqual(payload["empty_slot"], 8)

    def test_run_rejects_slot_eight(self) -> None:
        result = _run("run", "Add a form", "--agents", "8")
        self.assertEqual(result.returncode, 2)
        self.assertIn("slot 8 is empty", result.stderr)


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
