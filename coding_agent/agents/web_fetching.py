"""Web fetching agent.

Reads current API documentation from an http or https URL, or from a document
body supplied on the task.
"""

from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from coding_agent.agents.base import Agent
from coding_agent.models import AgentResult, AgentSpec, Artifact, Task

Fetcher = Callable[[str], str]

_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_HEADING = re.compile(r"<h([1-3])[^>]*>(.*?)</h\1>", re.IGNORECASE | re.DOTALL)
_MARKDOWN_HEADING = re.compile(r"^#{1,3}[ \t]+(.+)$", re.MULTILINE)
_TAG = re.compile(r"<[^>]+>")
_ENDPOINT = re.compile(
    r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/[A-Za-z0-9_./{}-]+)",
    re.IGNORECASE,
)
_URL = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
_MAX_ITEMS = 12
_MAX_EXCERPT = 500
_MAX_BYTES = 200_000


class DocsFetchError(Exception):
    """The documentation URL could not be read."""


@dataclass(frozen=True)
class ParsedDocs:
    source: str
    title: str
    headings: tuple[str, ...]
    endpoints: tuple[str, ...]
    excerpt: str


class WebFetchingAgent(Agent):
    spec = AgentSpec(
        slot=4,
        id="web_fetching",
        name="Web fetching",
        role="Read current API documentation.",
        inputs=("documentation URL or document body", "task description"),
        outputs=("documentation title, headings, and endpoints",),
    )
    patterns = (
        r"\bdocumentation\b",
        r"\bdocs\b",
        r"\bopenapi\b",
        r"\bswagger\b",
        r"https?://\S+",
    )

    def __init__(self, fetcher: Fetcher | None = None) -> None:
        self.fetcher = fetch_documentation if fetcher is None else fetcher

    def run(self, task: Task, prior: Sequence[AgentResult]) -> AgentResult:
        del prior
        source = _source(task)
        if task.docs_body is not None:
            parsed = parse_documentation(source or "inline", task.docs_body)
            return self._from_parsed(parsed)
        if source is None:
            return self._result(
                "No documentation URL was provided.",
                (
                    Artifact(
                        kind="docs",
                        title="Documentation",
                        body="Pass a URL in the task or with --docs-url.\n",
                    ),
                ),
            )
        try:
            body = self.fetcher(source)
        except DocsFetchError as exc:
            return self._result(
                f"Could not read documentation at {source}.",
                (Artifact(kind="docs", title="Documentation", body=f"Fetch failed: {exc}\n"),),
            )
        return self._from_parsed(parse_documentation(source, body))

    def _from_parsed(self, parsed: ParsedDocs) -> AgentResult:
        title = parsed.title or "documentation"
        lines = [
            f"Source: {parsed.source}",
            f"Title: {title}",
            _bullet_section("Headings", parsed.headings),
            _bullet_section("Endpoints", parsed.endpoints),
            "Excerpt:",
            parsed.excerpt or "(empty)",
        ]
        return self._result(
            f"Read {title} from {parsed.source}.",
            (Artifact(kind="docs", title="API documentation", body="\n".join(lines) + "\n"),),
        )


def fetch_documentation(url: str, timeout: float = 10.0) -> str:
    """GET a documentation URL and return the body as text."""

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DocsFetchError("documentation URL must be http or https")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "coding-agent-scaffold/0.1"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(_MAX_BYTES)
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise DocsFetchError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise DocsFetchError(str(getattr(exc, "reason", exc))) from exc
    return raw.decode(charset, errors="replace")


def parse_documentation(source: str, body: str) -> ParsedDocs:
    title_match = _TITLE.search(body)
    title = _plain(title_match.group(1)) if title_match else ""
    headings: list[str] = []
    for match in _HEADING.finditer(body):
        _append_unique(headings, _plain(match.group(2)))
    for match in _MARKDOWN_HEADING.finditer(body):
        _append_unique(headings, _plain(match.group(1)))
    if not title and headings:
        title = headings[0]
    text = _plain(body)
    endpoints: list[str] = []
    for match in _ENDPOINT.finditer(text):
        _append_unique(endpoints, f"{match.group(1).upper()} {match.group(2)}")
    excerpt = text[:_MAX_EXCERPT].strip()
    return ParsedDocs(
        source=source,
        title=title,
        headings=tuple(headings),
        endpoints=tuple(endpoints),
        excerpt=excerpt,
    )


def _source(task: Task) -> str | None:
    if task.docs_url:
        return task.docs_url
    match = _URL.search(task.description)
    if match:
        return match.group(0).rstrip(".,);")
    return None


def _plain(value: str) -> str:
    text = _TAG.sub(" ", value)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _bullet_section(label: str, items: Sequence[str]) -> str:
    shown = list(items[:_MAX_ITEMS])
    lines = [f"{label}:"]
    if not shown:
        lines.append("- none")
    else:
        lines.extend(f"- {item}" for item in shown)
    remaining = len(items) - len(shown)
    if remaining:
        lines.append(f"- {remaining} more omitted")
    return "\n".join(lines)
