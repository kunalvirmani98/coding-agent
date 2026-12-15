"""Data modelling agent.

Writes SQL schemas. This module has no database driver and does not emit
application models.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from coding_agent.agents.base import Agent
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task

_TABLE_BEFORE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\s+tables?\b", re.IGNORECASE)
_TABLE_AFTER = re.compile(r"\btables?\s+([A-Za-z][A-Za-z0-9_]*)\b", re.IGNORECASE)

_STOP = {
    "a",
    "an",
    "the",
    "this",
    "that",
    "these",
    "those",
    "new",
    "existing",
    "current",
    "following",
    "same",
    "sql",
    "database",
    "table",
    "schema",
    "postgres",
    "postgresql",
    "sqlite",
    "mysql",
}

_SINGULAR = {
    "user": "users",
    "account": "accounts",
    "order": "orders",
    "session": "sessions",
    "todo": "todos",
    "habit": "habits",
    "product": "products",
    "payment": "payments",
}

_PHRASES = (
    (re.compile(r"\bsign\s*ups?\b", re.IGNORECASE), "users"),
    (re.compile(r"\blog\s*ins?\b", re.IGNORECASE), "sessions"),
    (re.compile(r"\bsign\s*ins?\b", re.IGNORECASE), "sessions"),
    (re.compile(r"\busers?\b", re.IGNORECASE), "users"),
    (re.compile(r"\baccounts?\b", re.IGNORECASE), "accounts"),
    (re.compile(r"\borders?\b", re.IGNORECASE), "orders"),
    (re.compile(r"\bsessions?\b", re.IGNORECASE), "sessions"),
    (re.compile(r"\btodos?\b", re.IGNORECASE), "todos"),
    (re.compile(r"\bhabits?\b", re.IGNORECASE), "habits"),
    (re.compile(r"\bproducts?\b", re.IGNORECASE), "products"),
    (re.compile(r"\bpayments?\b", re.IGNORECASE), "payments"),
)


class DataModellingAgent(Agent):
    spec = AgentSpec(
        slot=3,
        id="data_modelling",
        name="Data modelling",
        role="Schemas and SQL.",
        inputs=("task description",),
        outputs=("SQL schema",),
    )
    patterns = (
        r"\bschemas?\b",
        r"\bsql\b",
        r"\bsqlite\b",
        r"\bmysql\b",
        r"\btables?\b",
        r"\bdatabases?\b",
        r"\bpostgres(?:ql)?\b",
        r"\bcolumns?\b",
        r"\bmigrations?\b",
        r"\bpersist(?:s|ed|ing)?\b",
        r"\bstores?\b",
    )

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        del prior
        body = render_schema(task.description)
        tables = ", ".join(table_names(task.description))
        return self._result(
            f"Wrote a SQL schema sketch for {tables}.",
            (Artifact(kind="sql", title="SQL schema", body=body),),
        )


def table_names(description: str) -> list[str]:
    found: list[str] = []

    def add(name: str) -> None:
        cleaned = name.lower()
        cleaned = _SINGULAR.get(cleaned, cleaned)
        if cleaned in _STOP or not re.fullmatch(r"[a-z][a-z0-9_]*", cleaned):
            return
        if cleaned not in found:
            found.append(cleaned)

    for pattern in (_TABLE_BEFORE, _TABLE_AFTER):
        for match in pattern.finditer(description):
            add(match.group(1))
    for pattern, table in _PHRASES:
        if pattern.search(description):
            add(table)
    return found or ["entity"]


def render_schema(description: str) -> str:
    goal = " ".join(description.split())
    blocks = [_create_table(description, table) for table in table_names(description)]
    return f"-- SQL schema sketch for: {goal}\n\n" + "\n\n".join(blocks) + "\n"


def _create_table(description: str, table: str) -> str:
    columns = _columns(description, table)
    parts = [f"{name} {sql_type}" for name, sql_type in columns]
    if any(name == "email" for name, _ in columns):
        parts.append(f"CONSTRAINT {table}_email_unique UNIQUE (email)")
    inner = ",\n".join(f"  {part}" for part in parts)
    return f"CREATE TABLE {table} (\n{inner}\n);"


def _columns(description: str, table: str) -> list[tuple[str, str]]:
    text = description.lower()
    columns = [("id", "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY")]
    if table == "users" or re.search(r"\bemails?\b", text):
        columns.append(("email", "TEXT NOT NULL"))
    mentions_secret = re.search(r"\bpasswords?\b", text) is not None
    mentions_auth = re.search(r"\b(sign\s*ups?|log\s*ins?|sign\s*ins?)\b", text) is not None
    if mentions_secret or (mentions_auth and table in {"users", "sessions"}):
        columns.append(("password_hash", "TEXT NOT NULL"))
    if re.search(r"\bnames?\b", text) or "display name" in text:
        columns.append(("display_name", "TEXT"))
    if re.search(r"\btitles?\b", text):
        columns.append(("title", "TEXT NOT NULL"))
    if re.search(r"\bstatus(?:es)?\b", text):
        columns.append(("status", "TEXT NOT NULL"))
    if re.search(r"\bamounts?\b", text):
        columns.append(("amount_cents", "BIGINT NOT NULL"))
    columns.append(("created_at", "TIMESTAMPTZ NOT NULL DEFAULT now()"))
    return columns
