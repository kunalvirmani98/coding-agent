"""Load Impeccable skills from the vendor submodule.

The frontend agent reads this catalog on every run. The skill files stay in
the submodule; this module does not copy them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SKILL_ROOT = _REPO_ROOT / "vendor" / "impeccable" / ".cursor" / "skills" / "impeccable"

_ALWAYS = ("impeccable", "craft-floor")
_DEFAULT_PLAYBOOK = "new-work"


class ImpeccableError(Exception):
    """The Impeccable skill files could not be loaded."""


@dataclass(frozen=True)
class Skill:
    name: str
    title: str
    description: str
    path: Path
    text: str


@dataclass(frozen=True)
class SkillBundle:
    root: Path
    skills: tuple[Skill, ...]

    def get(self, name: str) -> Skill:
        for skill in self.skills:
            if skill.name == name:
                return skill
        raise ImpeccableError(f"Impeccable skill {name} is not in the catalog")

    def names(self) -> tuple[str, ...]:
        return tuple(skill.name for skill in self.skills)


@dataclass(frozen=True)
class Involvement:
    """The skills a frontend run loaded and the ones it applied."""

    bundle: SkillBundle
    applied: tuple[Skill, ...]
    mode: str
    mode_line: str

    @property
    def applied_names(self) -> tuple[str, ...]:
        return tuple(skill.name for skill in self.applied)


def load_skills(root: Path | None = None) -> SkillBundle:
    skill_root = (DEFAULT_SKILL_ROOT if root is None else root).resolve()
    skill_file = skill_root / "SKILL.md"
    reference = skill_root / "reference"
    if not skill_file.is_file() or not reference.is_dir():
        raise ImpeccableError(
            "Impeccable skills are missing. Run git submodule update --init vendor/impeccable."
        )
    skills = [_read_skill("impeccable", skill_file, skill_root)]
    for path in sorted(reference.rglob("*.md")):
        relative = path.relative_to(reference).as_posix()
        skills.append(_read_skill(relative[: -len(".md")], path, skill_root))
    return SkillBundle(root=skill_root, skills=tuple(skills))


def involvement_for(description: str, root: Path | None = None) -> Involvement:
    bundle = load_skills(root)
    applied_names = [_ALWAYS[0], _ALWAYS[1]]
    matched = [skill.name for skill in bundle.skills if _mentioned(description, skill.name)]
    applied_names.extend(matched or [_DEFAULT_PLAYBOOK])
    mode = surface_mode(description)
    return Involvement(
        bundle=bundle,
        applied=tuple(bundle.get(name) for name in applied_names),
        mode=mode,
        mode_line=mode_sentence(bundle.get("impeccable").text, mode),
    )


def surface_mode(description: str) -> str:
    text = description.lower()
    if re.search(r"\b(docs?|documentation|articles?|guides?)\b", text):
        return "Read"
    if re.search(r"\b(landing|marketing|pricing|hero)\b", text):
        return "Persuade"
    if re.search(r"\b(portfolios?|galleries|gallery|showcases?)\b", text):
        return "Experience"
    return "Operate"


def mode_sentence(skill_text: str, mode: str) -> str:
    needle = f"**{mode}:**"
    for line in skill_text.splitlines():
        if needle in line:
            return line.strip().lstrip("- ").strip()
    return mode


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


def display_root(root: Path) -> str:
    try:
        return root.resolve().relative_to(_REPO_ROOT).as_posix()
    except ValueError:
        return root.resolve().as_posix()


def _mentioned(description: str, name: str) -> bool:
    if not _is_command(name):
        return False
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", description, re.IGNORECASE) is not None


def _is_command(name: str) -> bool:
    return name not in _ALWAYS and "/" not in name and "." not in name


def _read_skill(name: str, path: Path, root: Path) -> Skill:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ImpeccableError(f"could not read {path.name}: {exc.strerror}") from exc
    meta = _frontmatter(text)
    title = meta.get("name") or _first_heading(text) or name
    description = meta.get("description") or _first_heading(text)
    return Skill(
        name=name,
        title=title,
        description=description,
        path=path.relative_to(root),
        text=text,
    )


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 3)
    if end == -1:
        return {}
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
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
