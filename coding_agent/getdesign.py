"""Load DESIGN.md files from the getdesign.md submodule.

The frontend agent reads this catalog on every run. The files stay in the
submodule; this module does not copy them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESIGN_ROOT = _REPO_ROOT / "vendor" / "getdesign" / "design-md"

_DEFAULTS = {
    "Operate": "linear.app",
    "Persuade": "stripe",
    "Read": "mintlify",
    "Experience": "apple",
}


class DesignError(Exception):
    """A getdesign.md DESIGN.md could not be loaded."""


@dataclass(frozen=True)
class DesignDoc:
    slug: str
    name: str
    description: str
    path: Path
    text: str


@dataclass(frozen=True)
class Catalog:
    root: Path
    docs: tuple[DesignDoc, ...]

    def get(self, slug: str) -> DesignDoc:
        for doc in self.docs:
            if doc.slug == slug:
                return doc
        raise DesignError(f"getdesign.md has no DESIGN.md for {slug}")

    def slugs(self) -> tuple[str, ...]:
        return tuple(doc.slug for doc in self.docs)


@dataclass(frozen=True)
class Involvement:
    """The design system a frontend run loaded."""

    catalog: Catalog
    applied: DesignDoc
    reason: str


def load_catalog(root: Path | None = None) -> Catalog:
    design_root = (DEFAULT_DESIGN_ROOT if root is None else root).resolve()
    if not design_root.is_dir():
        raise DesignError(
            "getdesign.md is missing. Run git submodule update --init vendor/getdesign."
        )
    docs: list[DesignDoc] = []
    for directory in sorted(path for path in design_root.iterdir() if path.is_dir()):
        design_file = directory / "DESIGN.md"
        if not design_file.is_file():
            continue
        docs.append(_read_doc(directory.name, design_file))
    if not docs:
        raise DesignError(f"no DESIGN.md files in {design_root}")
    return Catalog(root=design_root, docs=tuple(docs))


def involvement_for(description: str, root: Path | None = None) -> Involvement:
    catalog = load_catalog(root)
    applied, reason = select(description, catalog)
    return Involvement(catalog=catalog, applied=applied, reason=reason)


def select(description: str, catalog: Catalog) -> tuple[DesignDoc, str]:
    ranked: list[tuple[int, int, DesignDoc]] = []
    for doc in catalog.docs:
        rank = _rank(description, doc.slug)
        if rank is not None:
            ranked.append((rank, len(doc.slug), doc))
    if ranked:
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return ranked[0][2], "named in the task"
    mode = surface_mode(description)
    return catalog.get(_DEFAULTS[mode]), mode


def surface_mode(description: str) -> str:
    text = description.lower()
    if re.search(r"\b(docs?|documentation|articles?|guides?)\b", text):
        return "Read"
    if re.search(r"\b(landing|marketing|pricing|hero)\b", text):
        return "Persuade"
    if re.search(r"\b(portfolios?|galleries|gallery|showcases?)\b", text):
        return "Experience"
    return "Operate"


def color_tokens(text: str) -> dict[str, str]:
    front = _frontmatter_body(text)
    tokens: dict[str, str] = {}
    in_colors = False
    for line in front.splitlines():
        if not in_colors:
            if line == "colors:":
                in_colors = True
            continue
        if line and not line.startswith(" "):
            break
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s+(.+?)\s*$", line)
        if match:
            tokens[match.group(1)] = match.group(2).strip().strip('"')
    return tokens


def markdown_section(text: str, heading: str) -> str:
    lines = text.splitlines()
    start = None
    marker = f"## {heading}"
    for index, line in enumerate(lines):
        if line.strip() == marker:
            start = index + 1
            break
    if start is None:
        return ""
    collected: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        collected.append(line)
    return "\n".join(collected).strip()


def guardrails(text: str) -> str:
    for heading in ("Do's and Don'ts", "Do’s and Don’ts", "Agent Prompt Guide", "Iteration Guide"):
        section = markdown_section(text, heading)
        if section:
            return section
    return ""


def display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(_REPO_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _read_doc(slug: str, path: Path) -> DesignDoc:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DesignError(f"could not read {path.name}: {exc.strerror}") from exc
    meta = _frontmatter(text)
    name = meta.get("name") or _first_heading(text) or slug
    description = meta.get("description") or _first_heading(text)
    return DesignDoc(slug=slug, name=name, description=description, path=path, text=text)


def _rank(description: str, slug: str) -> int | None:
    if _contains(description, slug):
        return 2
    alias = _alias(slug)
    if alias is not None and _contains(description, alias):
        return 1
    return None


def _alias(slug: str) -> str | None:
    head = slug.split(".")[0].split("-")[0]
    if head == slug or len(head) < 4:
        return None
    return head


def _contains(description: str, term: str) -> bool:
    return re.search(
        rf"(?<![\w.-]){re.escape(term)}(?![\w.-])",
        description,
        re.IGNORECASE,
    ) is not None


def _frontmatter_body(text: str) -> str:
    if not text.startswith("---\n"):
        return ""
    end = text.find("\n---\n", 3)
    if end == -1:
        return ""
    return text[4:end]


def _frontmatter(text: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in _frontmatter_body(text).splitlines():
        if not line or line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"')
    return meta


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""
