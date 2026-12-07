"""Knowledge-base indexing.

Documents under a knowledge root become ``type="knowledge"`` registry entries so
the existing ``capability_search`` / ``capability_get`` pipeline can retrieve
them without any new MCP tool.

Only a short summary and a keyword vector are stored; file bodies are never
copied into the registry. That keeps the registry small and search fast.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .route import tokenize
from .util import now_iso

#: Plain-text formats that can be indexed without extra dependencies.
TEXT_SUFFIXES = frozenset(
    {".md", ".markdown", ".txt", ".rst", ".adoc", ".org", ".csv", ".log", ".json"}
)

#: Guard rails: a knowledge root is user data and can be huge.
MAX_FILES = 2000
MAX_BYTES = 200_000
KEYWORD_LIMIT = 12
SNIPPET_CHARS = 200

_SLUG_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff._-]+")


def _slug(text: str) -> str:
    out = _SLUG_RE.sub("-", str(text or "").strip()).strip("-._")
    return out or "doc"


def _read_head(path: Path, max_bytes: int) -> str:
    try:
        with path.open("rb") as handle:
            raw = handle.read(max_bytes)
    except OSError:
        return ""
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _summary(text: str) -> str:
    for raw in text.splitlines():
        line = raw.strip().lstrip("#").strip()
        if not line or line.startswith(("---", "```", "|")):
            continue
        return line[:SNIPPET_CHARS]
    return ""


def _keywords(text: str, name: str) -> list[str]:
    counts = Counter(tokenize(text))
    title_tokens = tokenize(name)
    scored = {token: count + (3 if token in title_tokens else 0) for token, count in counts.items()}
    ordered = sorted(scored.items(), key=lambda item: (-item[1], item[0]))
    keywords: list[str] = []
    for token in title_tokens:
        if token not in keywords:
            keywords.append(token)
    for token, _score in ordered:
        if token not in keywords:
            keywords.append(token)
        if len(keywords) >= KEYWORD_LIMIT:
            break
    return keywords[:KEYWORD_LIMIT]


def knowledge_roots(workspace: Path | str, config: dict[str, Any] | None = None) -> list[Path]:
    """Configured knowledge roots, else ``<workspace>/knowledge`` when present."""
    workspace = Path(workspace)
    configured = (config or {}).get("knowledge_roots")
    if isinstance(configured, list) and configured:
        roots = []
        for item in configured:
            path = Path(str(item)).expanduser()
            if not path.is_absolute():
                path = workspace / path
            roots.append(path)
        return roots
    default = workspace / "knowledge"
    return [default] if default.is_dir() else []


def _entry(path: Path, root: Path, text: str) -> dict[str, Any]:
    rel = path.relative_to(root)
    folder = rel.parent.as_posix()
    domain = "knowledge" if folder in {"", "."} else f"knowledge/{folder}"
    name = path.stem
    summary = _summary(text) or f"{name} ({path.suffix.lstrip('.')} document)"
    digest = hashlib.sha256(str(rel).encode("utf-8")).hexdigest()[:8]
    identifier = f"kb:{_slug(folder) if folder not in {'', '.'} else 'root'}/{_slug(name)}-{digest}"
    try:
        stat = path.stat()
        updated = now_iso()
        size = stat.st_size
    except OSError:
        updated, size = now_iso(), 0
    return {
        "id": identifier,
        "type": "knowledge",
        "name": name,
        "description": summary,
        "path": str(path),
        "domain": domain,
        "domains": [domain],
        "capabilities": ["retrieve"],
        "keywords": _keywords(text, name),
        "status": "available",
        "updated": updated,
        "size": size,
        "source": "knowledge",
    }


def scan_knowledge_root(
    root: Path | str,
    *,
    max_files: int = MAX_FILES,
    max_bytes: int = MAX_BYTES,
) -> list[dict[str, Any]]:
    """Index one knowledge root into registry entries."""
    root = Path(root)
    if not root.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if len(entries) >= max_files:
            break
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        # Skip hidden folders such as .git and node_modules.
        if any(part.startswith(".") or part == "node_modules" for part in path.relative_to(root).parts[:-1]):
            continue
        text = _read_head(path, max_bytes)
        if not text.strip():
            continue
        entries.append(_entry(path, root, text))
    return entries
