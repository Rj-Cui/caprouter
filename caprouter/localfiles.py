"""Read cheap local metadata for directories found by the drive scanner.

The drive scan only collects directory metadata, so entries created from it used
to carry the placeholder description ``"Local project"`` and a keyword list of
just the directory name. That made real skills unreachable: ``D:\\coldwar-studio``
has a 3 KB ``SKILL.md`` describing a Cold-War writing studio, yet no query could
match it.

This module reads only small manifest/skill files. It never walks the tree and
never hashes content, so scanning stays cheap.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .util import parse_frontmatter, split_keywords

#: Cheap HTML tag stripper: READMEs commonly lead with centred logo markup.
_TAG_RE = re.compile(r"<[^>]+>")

#: Files that carry a human description, in priority order.
DESCRIPTION_FILES = ("SKILL.md", "plugin.json", "README.md", "readme.md", "AGENTS.md")
MANIFEST_FILES = (
    "plugin.json",
    ".claude-plugin/plugin.json",
    "package.json",
)
MAX_READ_BYTES = 64_000


def _read(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            return handle.read(MAX_READ_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


def first_paragraph(text: str, limit: int = 240) -> str:
    """First line of prose, skipping fences, tables and HTML-only lines.

    A leading heading is a poor description ("Ponytail"), so it is only used as
    a fallback when the file has no prose at all.
    """
    fallback = ""
    in_fence = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = _TAG_RE.sub("", raw).strip()
        if not line:
            continue
        if line.startswith(("---", "|", "=")):
            continue
        if line.startswith("#"):
            if not fallback:
                fallback = line.lstrip("#").strip()[:limit]
            continue
        return line[:limit]
    return fallback


def describe_directory(path: Path | str, entry_type: str = "") -> tuple[str, list[str], str]:
    """Return ``(description, keywords, body_text)`` for one local directory."""
    root = Path(path)
    if not root.is_dir():
        return "", [], ""

    description = ""
    keywords: list[str] = []
    body = ""

    skill_file = root / "SKILL.md"
    if skill_file.is_file():
        text = _read(skill_file)
        meta, body = parse_frontmatter(text)
        description = str(meta.get("description") or "").strip()
        keywords = split_keywords(meta.get("keywords"))

    if not description and entry_type == "plugin":
        for name in MANIFEST_FILES:
            manifest = root / name
            if not manifest.is_file():
                continue
            try:
                data = json.loads(_read(manifest) or "{}")
            except ValueError:
                data = {}
            if isinstance(data, dict):
                description = str(data.get("description") or "").strip()
                keywords = keywords or split_keywords(data.get("keywords"))
            if description:
                break

    if not description:
        for name in DESCRIPTION_FILES:
            candidate = root / name
            if not candidate.is_file():
                continue
            loaded = _read(candidate)
            body = body or loaded
            description = first_paragraph(loaded)
            if description:
                break

    if not keywords:
        keywords = keyword_seed(description, body)
    return description, keywords, body


def keyword_seed(description: str, body: str, limit: int = 12) -> list[str]:
    """Cheap keyword seed for entries that ship no keyword field."""
    from collections import Counter

    from .route import tokenize

    counts = Counter(tokenize(" ".join(part for part in (description, body[:4000]) if part)))
    return [token for token, _count in counts.most_common(limit)]
