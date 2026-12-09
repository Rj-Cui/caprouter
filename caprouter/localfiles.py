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
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

#: Files that carry a human description, in priority order.
DESCRIPTION_FILES = ("SKILL.md", "plugin.json", "README.md", "readme.md", "AGENTS.md")
MANIFEST_FILES = (
    "plugin.json",
    ".claude-plugin/plugin.json",
    "package.json",
)
MAX_READ_BYTES = 16_000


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


def keyword_seed(description: str, body: str, limit: int = 12, cjk_only: bool = True) -> list[str]:
    """Cheap keyword seed for entries that ship no keyword field.

    The entry **description is already tokenised at query time**, so storing raw
    English words from it as keywords only creates false overlaps (``armed
    forces`` colliding with ``Forces the simplest ...``). Keep the seed to CJK
    tokens, which carry the domain vocabulary; English coverage comes from the
    curated glossary terms added separately.
    """
    from collections import Counter

    from .route import tokenize

    counts = Counter(tokenize(" ".join(part for part in (description, body[:4000]) if part)))
    # The description is the author's own summary, so its terms matter far more
    # than body bigrams. Without this weighting a term that appears once in the
    # summary ("冷战") loses to sliding-window noise from the body ("考层").
    head = Counter(tokenize(description))
    scored = []
    for token, count in counts.items():
        if cjk_only and not _CJK_RE.search(token):
            continue
        scored.append((count + head.get(token, 0) * 3, token))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [token for _score, token in scored[:limit]]
