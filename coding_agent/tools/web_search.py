"""Search the live web with Grok.

Grok's Responses API runs a server-side web_search tool: the model searches,
reads pages, and returns an answer with citations. This module calls that API.
It does not scrape a search engine itself.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from coding_agent.tools.base import Tool, ToolError, ToolParameter, ToolResult, ToolSpec, require_string

GROK_WEB_SEARCH_MODEL = "grok-4.7"
XAI_RESPONSES_URL = "https://api.x.ai/v1/responses"
API_KEY_ENV = "XAI_API_KEY"
DEFAULT_TIMEOUT_SECONDS = 90.0

DESCRIPTION = (
    "Search the live web for current facts a PRD needs, such as products, APIs, "
    "competitors, and constraints. Grok (grok-4.7) runs the search with its web "
    "search tool and the result includes source URLs. Ask a specific question. "
    "This does not write a file."
)

_INSTRUCTIONS = (
    "You are researching for a product requirements document. Search the web, "
    "then answer the question with the current facts. Be concise. Cite the "
    "sources you used. If the sources disagree or you cannot verify a claim, say so."
)

Transport = Callable[[dict[str, object], str], dict[str, object]]


@dataclass(frozen=True)
class Source:
    url: str
    title: str


class WebSearchTool(Tool):
    spec = ToolSpec(
        name="web_search",
        description=DESCRIPTION,
        parameters=(
            ToolParameter(
                name="query",
                description=(
                    "A specific question to research on the live web. Name the product, "
                    "audience, or fact the PRD needs."
                ),
                type="string",
            ),
            ToolParameter(
                name="allowed_domains",
                description=(
                    "Optional list of at most 5 bare domains to search, such as "
                    "example.com. Omit to search the open web."
                ),
                type="array",
                required=False,
                items_type="string",
            ),
        ),
    )

    def __init__(
        self,
        transport: Transport | None = None,
        api_key: str | None = None,
        model: str = GROK_WEB_SEARCH_MODEL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._transport = transport or self._post
        self._api_key = api_key
        self.model = model
        self.timeout = timeout

    def execute(self, arguments: Mapping[str, object]) -> ToolResult:
        query = require_string(arguments, "query").strip()
        if query == "":
            raise ToolError("query must be a non-empty string")
        domains = _domains(arguments.get("allowed_domains"))
        api_key = self._api_key if self._api_key is not None else os.environ.get(API_KEY_ENV, "")
        if api_key.strip() == "":
            raise ToolError(f"web search needs {API_KEY_ENV} in the environment")
        body = build_request(query, model=self.model, allowed_domains=domains)
        payload = self._transport(body, api_key)
        answer, sources = parse_search_payload(payload)
        if answer.strip() == "":
            raise ToolError("web search returned no text")
        return ToolResult(
            name=self.spec.name,
            ok=True,
            output=format_search(answer, sources),
            data={
                "model": self.model,
                "query": query,
                "answer": answer,
                "sources": [{"title": source.title, "url": source.url} for source in sources],
            },
        )

    def _post(self, body: dict[str, object], api_key: str) -> dict[str, object]:
        return post_responses(body, api_key, timeout=self.timeout)


def build_request(
    query: str,
    *,
    model: str = GROK_WEB_SEARCH_MODEL,
    allowed_domains: Sequence[str] | None = None,
) -> dict[str, object]:
    tool: dict[str, object] = {"type": "web_search"}
    if allowed_domains:
        tool["allowed_domains"] = list(allowed_domains)
    return {
        "model": model,
        "input": [
            {
                "role": "user",
                "content": f"{_INSTRUCTIONS}\n\nQuestion: {query}",
            }
        ],
        "tools": [tool],
        "tool_choice": "required",
    }


def parse_search_payload(payload: object) -> tuple[str, tuple[Source, ...]]:
    if not isinstance(payload, dict):
        raise ToolError("web search returned a response that was not an object")
    error = payload.get("error")
    if isinstance(error, dict):
        message = error.get("message") or "web search failed"
        raise ToolError(str(message))
    texts: list[str] = []
    sources: list[Source] = []
    seen: set[str] = set()
    output = payload.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "output_text":
                    continue
                text = block.get("text")
                if isinstance(text, str) and text:
                    texts.append(text)
                _add_annotations(sources, seen, block.get("annotations"))
    if not texts and isinstance(payload.get("output_text"), str):
        texts.append(payload["output_text"])
    _add_citation_urls(sources, seen, payload.get("citations"))
    return "\n".join(texts).strip(), tuple(sources)


def format_search(answer: str, sources: Sequence[Source]) -> str:
    lines = [answer.rstrip(), "", "Sources:"]
    if not sources:
        lines.append("- none")
    else:
        for source in sources:
            if source.title:
                lines.append(f"- {source.title} — {source.url}")
            else:
                lines.append(f"- {source.url}")
    return "\n".join(lines) + "\n"


def post_responses(body: dict[str, object], api_key: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, object]:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        XAI_RESPONSES_URL,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "coding-agent-tools/0.1",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read(2_000).decode("utf-8", errors="replace").strip()
        suffix = f": {detail}" if detail else ""
        raise ToolError(f"web search failed: HTTP {exc.code}{suffix}") from exc
    except urllib.error.URLError as exc:
        raise ToolError(f"web search failed: {exc.reason}") from exc
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ToolError("web search returned invalid JSON") from exc
    if not isinstance(parsed, dict):
        raise ToolError("web search returned a response that was not an object")
    return parsed


def _domains(value: object) -> tuple[str, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list) or not value:
        raise ToolError("allowed_domains must be a non-empty list of domains")
    if len(value) > 5:
        raise ToolError("allowed_domains accepts at most 5 domains")
    domains: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ToolError("allowed_domains entries must be bare domains")
        domain = item.strip().lower()
        if not _bare_domain(domain):
            raise ToolError("allowed_domains entries must be bare domains")
        if domain not in domains:
            domains.append(domain)
    return tuple(domains)


def _bare_domain(domain: str) -> bool:
    if not domain or domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return False
    labels = domain.split(".")
    if len(labels) < 2:
        return False
    return all(label and label.replace("-", "").isalnum() and not label.startswith("-") and not label.endswith("-") for label in labels)


def _add_annotations(sources: list[Source], seen: set[str], annotations: object) -> None:
    if not isinstance(annotations, list):
        return
    for annotation in annotations:
        if not isinstance(annotation, dict) or annotation.get("type") != "url_citation":
            continue
        url = annotation.get("url")
        title = annotation.get("title")
        if isinstance(url, str):
            _add_source(sources, seen, url, title if isinstance(title, str) else "")


def _add_citation_urls(sources: list[Source], seen: set[str], citations: object) -> None:
    if not isinstance(citations, list):
        return
    for citation in citations:
        if isinstance(citation, str):
            _add_source(sources, seen, citation, "")
        elif isinstance(citation, dict) and isinstance(citation.get("url"), str):
            title = citation.get("title")
            _add_source(sources, seen, citation["url"], title if isinstance(title, str) else "")


def _add_source(sources: list[Source], seen: set[str], url: str, title: str) -> None:
    cleaned = url.strip()
    if not cleaned or cleaned in seen:
        return
    seen.add(cleaned)
    sources.append(Source(url=cleaned, title=title.strip()))
