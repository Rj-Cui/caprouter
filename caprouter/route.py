from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Any, Iterable

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is",
    "it", "of", "on", "or", "that", "the", "to", "with", "用", "把", "的", "了",
    "和", "与", "一个", "一篇", "这个", "那个", "请", "帮我", "需要", "进行",
}

ALIAS_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "润色": ("改写", "transform", "rewrite", "polish"),
    "改写": ("润色", "transform", "rewrite"),
    "网页": ("页面", "官网", "落地页", "landing page", "ui", "web design"),
    "页面": ("网页", "ui", "landing page"),
    "设计": ("design", "ui", "visual", "视觉"),
    "界面": ("ui", "ux", "界面设计"),
    "样式": ("css", "design", "ui", "视觉"),
    "调研": ("research", "survey", "search", "retrieve"),
    "搜索": ("search", "retrieve", "research"),
    "检索": ("search", "retrieve", "research"),
    "收集": ("collect", "retrieve", "search"),
    "资料": ("source", "research", "retrieve"),
    "来源": ("source", "research", "citation"),
    "引用": ("citation", "source", "reference"),
    "核查": ("verify", "check", "review", "audit"),
    "核对": ("核实", "核查", "事实", "fact", "verify", "check", "citation", "source"),
    "核实": ("核对", "fact", "verify", "check"),
    "事实": ("fact", "claim", "verify"),
    "史实": ("历史", "事实", "history", "historical fact", "fact"),
    "市场": ("market", "research"),
    "竞品": ("competitor", "compare", "analysis"),
    "报告": ("report", "write", "generate"),
    "撰写": ("write", "generate", "draft"),
    "续写": ("continue", "write", "generate"),
    "对白": ("dialogue", "conversation"),
    "台词": ("dialogue", "conversation"),
    "对话": ("dialogue", "conversation"),
    "提取": ("extract", "transform"),
    "转换": ("convert", "transform"),
    "整理": ("organize", "transform", "format"),
    "检查": ("check", "verify", "review"),
    "审查": ("review", "audit", "verify"),
    "质量": ("quality", "verify", "check"),
    "测试": ("test", "testing", "verify"),
    "安全": ("security", "safety", "verify"),
    "图片": ("image", "picture", "photo"),
    "处理": ("process", "edit", "transform"),
    "调整": ("resize", "adjust", "transform"),
    "尺寸": ("size", "resize"),
    "格式": ("format", "convert"),
    "视频": ("video",),
    "音频": ("audio",),
    "ai味": ("ai tone", "de-ai", "tone", "deslop"),
    "去ai味": ("去 AI 味", "deslop", "ai tone", "de-ai", "润色", "改写"),
    "降ai味": ("去 AI 味", "deslop", "ai tone", "de-ai"),
    "提示词优化": ("prompt optimization", "prompt optimizer"),
    "提示词": ("prompt", "prompting"),
    "三国": ("sanguo", "three kingdoms"),
    "红楼": ("hongloumeng", "red chamber"),
    "西游": ("xiyouji", "journey to the west"),
    "榜单": ("ranking", "list", "market"),
    "平台": ("platform", "source"),
    "分析": ("analyze", "analysis", "compare"),
    "对比": ("compare", "analyze"),
    "翻译": ("translate", "transform"),
    "总结": ("summarize", "transform"),
    "代码": ("code", "programming", "implementation"),
    "脚本": ("script", "code"),
    "写作": ("write", "generate", "content"),
    "文案": ("copywriting", "write", "content"),
    "小说": ("fiction", "story", "narrative"),
    "表格": ("table", "excel", "csv", "spreadsheet"),
    "幻灯片": ("ppt", "slide", "presentation"),
}

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.+-]*")
_CJK_RE = re.compile(r"[㐀-鿿]+")
MODALITY_TERMS = ("pdf", "docx", "xlsx", "pptx", "html", "markdown")
INTENT_NAME_SEGMENTS: dict[str, tuple[str, ...]] = {
    "对白": ("dialogue",),
    "台词": ("dialogue",),
    "对话": ("dialogue",),
    "诗歌": ("poetry", "poem"),
    "诗词": ("poetry", "poem"),
    "海报": ("poster",),
    "图片": ("image",),
    "审查": ("review",),
    "提取": ("extract",),
    "转换": ("convert",),
    "测试": ("test",),
    "表格": ("table", "sheet"),
    "pdf": ("pdf",),
    "docx": ("doc", "docx"),
    "人物": ("character",),
}


def normalize_text(text: Any) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).lower()


#: Bounded memo for tokenize(); entries dominate and their text rarely changes.
_TOKEN_CACHE: dict[str, tuple[str, ...]] = {}
_TOKEN_CACHE_MAX = 8192


def tokenize(text: Any) -> list[str]:
    # Memoise on the raw text: a registry entry's token vector is stable across
    # queries, and recomputing it per entry per search dominates large registries.
    key = text if isinstance(text, str) else str(text or "")
    cached = _TOKEN_CACHE.get(key)
    if cached is not None:
        return list(cached)
    lowered = normalize_text(key)
    tokens: list[str] = []
    for word in _TOKEN_RE.findall(lowered):
        if word in STOPWORDS:
            continue
        if len(word) == 1 and word not in {"a", "i"}:
            continue
        tokens.append(word)
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            tokens.append(word[:-1])
    for run in _CJK_RE.findall(lowered):
        if run in STOPWORDS:
            continue
        if len(run) <= 4:
            tokens.append(run)
        for index in range(len(run) - 1):
            bigram = run[index : index + 2]
            if bigram not in STOPWORDS:
                tokens.append(bigram)
    if len(_TOKEN_CACHE) < _TOKEN_CACHE_MAX:
        _TOKEN_CACHE[key] = tuple(tokens)
    return tokens


_EXPAND_CACHE: dict[str, tuple[str, ...]] = {}
_EXPAND_CACHE_MAX = 1024


def expand_query(query: Any) -> list[str]:
    key = str(query or "")
    cached = _EXPAND_CACHE.get(key)
    if cached is not None:
        return list(cached)
    lowered = normalize_text(key)
    tokens = tokenize(lowered)
    extras: list[str] = []
    for alias, expansions in ALIAS_EXPANSIONS.items():
        if alias in lowered:
            for expansion in expansions:
                extras.extend(tokenize(expansion))
    value = tuple(dict.fromkeys(tokens + extras))
    if len(_EXPAND_CACHE) >= _EXPAND_CACHE_MAX:
        _EXPAND_CACHE.clear()
    _EXPAND_CACHE[key] = value
    return list(value)


def _text_of(entry: dict[str, Any]) -> str:
    # Names and keywords are repeated: a capability that names the task wins
    # over one that merely mentions it in prose.
    name = str(entry.get("name") or entry.get("id") or "")
    description = str(entry.get("description") or "")
    keywords = " ".join(str(value) for value in (entry.get("keywords") or []))
    capabilities = " ".join(str(value) for value in (entry.get("capabilities") or []))
    relative = str(entry.get("relative_path") or "")
    return " ".join([name, name, name, keywords, keywords, description, capabilities, relative])


def _normalized_path(value: Any) -> str:
    return str(value or "").replace("\\", "/").lower()


class RouteIndex:
    """Precomputed BM25 postings plus per-entry boost metadata.

    Rebuilding token counts, document frequencies and normalised text for every
    query was the profile hotspot: routing 200 entries took ~7 ms because every
    entry was re-normalised ~40 times. Building it once per registry drops a
    query to tens of microseconds.
    """

    __slots__ = (
        "entries", "keys", "documents", "doc_len", "avgdl", "term_freq",
        "doc_freq", "idf", "postings", "name_norm", "kw_norm", "name_seg",
        "entry_text", "doc_tokens", "types", "capabilities", "domains",
        "paths", "ids", "k1", "b",
    )

    def __init__(self, entries: list[dict[str, Any]], *, k1: float = 1.5, b: float = 0.75):
        self.entries = entries
        self.k1 = k1
        self.b = b
        self.keys = [str(entry.get("id")) for entry in entries]
        self.documents = [tokenize(_text_of(entry)) for entry in entries]
        self.doc_len = [len(document) for document in self.documents]
        count = len(self.documents)
        self.avgdl = (sum(self.doc_len) / count) if count else 1.0
        self.term_freq = [Counter(document) for document in self.documents]
        self.doc_freq: Counter[str] = Counter()
        for document in self.documents:
            self.doc_freq.update(set(document))
        self.idf = {
            term: math.log(1.0 + (count - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in self.doc_freq.items()
        }
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for position, frequencies in enumerate(self.term_freq):
            for term, frequency in frequencies.items():
                self.postings.setdefault(term, []).append((position, frequency))
        self.name_norm = [normalize_text(entry.get("name")) for entry in entries]
        self.kw_norm = [
            [normalize_text(keyword) for keyword in (entry.get("keywords") or [])]
            for entry in entries
        ]
        self.name_seg = [
            [segment for segment in re.split(r"[-_]+", name) if segment]
            for name in self.name_norm
        ]
        self.entry_text = [
            f"{name} {normalize_text(entry.get('description'))}"
            for name, entry in zip(self.name_norm, entries)
        ]
        self.doc_tokens = [set(document) for document in self.documents]
        self.types = [entry.get("type") for entry in entries]
        self.capabilities = [
            {str(value) for value in (entry.get("capabilities") or [])}
            for entry in entries
        ]
        self.domains = [str(entry.get("domain") or "general").lower() for entry in entries]
        self.paths = [_normalized_path(entry.get("path")) for entry in entries]
        self.ids = [str(entry.get("id") or "") for entry in entries]

    def __len__(self) -> int:
        return len(self.entries)

    def matching(self, *, types: set[str] | None, capabilities: set[str] | None,
                 domains: set[str] | None, path_excludes: tuple[str, ...],
                 id_excludes: tuple[str, ...]) -> list[int]:
        selected: list[int] = []
        for position, entry in enumerate(self.entries):
            if not isinstance(entry, dict) or entry.get("status") == "stale":
                continue
            if types is not None and self.types[position] not in types:
                continue
            if capabilities is not None and not (capabilities & self.capabilities[position]):
                continue
            if domains is not None and self.domains[position] not in domains:
                continue
            path = self.paths[position]
            if any(pattern in path for pattern in path_excludes):
                continue
            if any(self.ids[position].startswith(prefix) for prefix in id_excludes):
                continue
            selected.append(position)
        return selected

    def search(self, need: str, *, top_k: int = 5, min_score: float = 0.0,
               positions: list[int] | None = None) -> dict[str, Any]:
        query_tokens = expand_query(need)
        lowered_need = normalize_text(need)
        k1, b, avgdl = self.k1, self.b, self.avgdl
        raw = [0.0] * len(self.entries)
        for term in query_tokens:
            posting = self.postings.get(term)
            if not posting:
                continue
            idf = self.idf.get(term, 0.0)
            for position, frequency in posting:
                denominator = frequency + k1 * (1.0 - b + b * self.doc_len[position] / avgdl)
                raw[position] += idf * (frequency * (k1 + 1.0)) / denominator

        if positions is None:
            positions = list(range(len(self.entries)))
            filter_all = True
        else:
            filter_all = len(positions) == len(self.entries)

        boosted: list[tuple[float, int]] = []
        # A candidate must already share a token with the query to reach the
        # boost stage: every boost source (name, keyword, segment, modality,
        # intent segment) is itself part of the indexed text, so a zero raw
        # score cannot collect a boost.
        for position in positions:
            raw_score = raw[position]
            if raw_score <= 0.0:
                continue
            score = raw_score / (raw_score + 8.0)
            name = self.name_norm[position]
            if name and name in lowered_need:
                score += 0.25
            keyword_hits = [keyword for keyword in self.kw_norm[position]
                            if keyword and keyword in lowered_need]
            if keyword_hits:
                score += min(0.16, 0.08 * len(keyword_hits))
            segment_hits = [segment for segment in self.name_seg[position] if segment in lowered_need]
            if segment_hits:
                score += min(0.24, 0.08 * len(segment_hits))
            entry_text = self.entry_text[position]
            modality_hits = [term for term in MODALITY_TERMS if term in lowered_need and term in entry_text]
            if modality_hits:
                score += min(0.2, 0.1 * len(modality_hits))
            intent_segments: list[str] = []
            segments = self.name_seg[position]
            for key, values in INTENT_NAME_SEGMENTS.items():
                if key in lowered_need:
                    intent_segments.extend(value for value in values if value in segments)
            if intent_segments:
                score += min(0.24, 0.12 * len(set(intent_segments)))
            if score > min_score:
                boosted.append((score, position))

        boosted.sort(key=lambda item: (-item[0], self.ids[item[1]]))
        results: list[dict[str, Any]] = []
        for score, position in boosted[: max(1, int(top_k))]:
            entry = self.entries[position]
            document_tokens = self.doc_tokens[position]
            matched = [token for token in query_tokens if token in document_tokens]
            results.append(
                {
                    "id": entry.get("id"),
                    "type": entry.get("type"),
                    "name": entry.get("name"),
                    "path": entry.get("path"),
                    "description": entry.get("description"),
                    "domain": entry.get("domain") or "general",
                    "capabilities": entry.get("capabilities") or [],
                    "status": entry.get("status"),
                    "score": round(score, 4),
                    "raw": round(raw[position], 4),
                    "why": list(dict.fromkeys(matched))[:5],
                }
            )
        return {"schema": "caprouter.route.v1", "need": need, "count": len(results), "results": results}


#: RouteIndex cache keyed by the identity of the entries list. Long-lived
#: callers (the MCP server) keep passing the same cached list, so the index is
#: built once. The cache holds the list to keep its id from being reused.
_INDEX_CACHE: dict[int, tuple[list[dict[str, Any]], RouteIndex]] = {}
_INDEX_CACHE_MAX = 8

#: Filtered views (type/domain/path policies) keep their own index: BM25 scores
#: are relative to the candidate set, so scoring must not silently include the
#: entries the caller filtered out. Rebuilding that view per query was the
#: second routing hotspot, so the views are cached by filter signature.
_FILTER_CACHE: dict[tuple[int, tuple[Any, ...]], tuple[list[dict[str, Any]], RouteIndex]] = {}
_FILTER_CACHE_MAX = 16

#: Candidate positions for one filter signature. The status/type/domain/path
#: checks are cheap individually but run over every entry on every query.
_MATCH_CACHE: dict[tuple[int, tuple[Any, ...]], tuple[list[dict[str, Any]], list[int]]] = {}
_MATCH_CACHE_MAX = 32


def build_index(entries: list[dict[str, Any]]) -> RouteIndex:
    return RouteIndex(entries)


def cached_index(entries: list[dict[str, Any]]) -> RouteIndex:
    key = id(entries)
    cached = _INDEX_CACHE.get(key)
    if cached is not None and cached[0] is entries:
        return cached[1]
    if len(_INDEX_CACHE) >= _INDEX_CACHE_MAX:
        _INDEX_CACHE.pop(next(iter(_INDEX_CACHE)))
    index = RouteIndex(entries)
    _INDEX_CACHE[key] = (entries, index)
    return index


def filtered_index(index: RouteIndex, filter_key: tuple[Any, ...], positions: list[int]) -> RouteIndex:
    if len(positions) == len(index):
        return index
    key = (id(index.entries), filter_key)
    cached = _FILTER_CACHE.get(key)
    if cached is not None and cached[0] is index.entries:
        return cached[1]
    view = RouteIndex([index.entries[position] for position in positions])
    if len(_FILTER_CACHE) >= _FILTER_CACHE_MAX:
        _FILTER_CACHE.pop(next(iter(_FILTER_CACHE)))
    _FILTER_CACHE[key] = (index.entries, view)
    return view


def route(
    entries: list[dict[str, Any]],
    need: str,
    top_k: int = 5,
    types: Iterable[str] | None = None,
    capabilities: Iterable[str] | None = None,
    domains: Iterable[str] | None = None,
    min_score: float = 0.0,
    exclude_path_contains: Iterable[str] | None = None,
    exclude_id_prefixes: Iterable[str] | None = None,
    index: RouteIndex | None = None,
) -> dict[str, Any]:
    if index is None:
        index = cached_index(entries)
    allowed_types = {item for item in types} if types else None
    required_capabilities = {item for item in capabilities} if capabilities else None
    allowed_domains = {str(item).lower() for item in domains} if domains else None
    path_excludes = tuple(_normalized_path(item) for item in (exclude_path_contains or ()) if str(item).strip())
    id_excludes = tuple(str(item) for item in (exclude_id_prefixes or ()) if str(item).strip())

    filter_key = (
        tuple(sorted(allowed_types)) if allowed_types else None,
        tuple(sorted(required_capabilities)) if required_capabilities else None,
        tuple(sorted(allowed_domains)) if allowed_domains else None,
        path_excludes,
        id_excludes,
    )
    cache_key = (id(index.entries), filter_key)
    cached = _MATCH_CACHE.get(cache_key)
    if cached is not None and cached[0] is index.entries:
        positions = cached[1]
    else:
        positions = index.matching(
            types=allowed_types,
            capabilities=required_capabilities,
            domains=allowed_domains,
            path_excludes=path_excludes,
            id_excludes=id_excludes,
        )
        if len(_MATCH_CACHE) >= _MATCH_CACHE_MAX:
            _MATCH_CACHE.pop(next(iter(_MATCH_CACHE)))
        _MATCH_CACHE[cache_key] = (index.entries, positions)
    if not positions:
        return {"schema": "caprouter.route.v1", "need": need, "count": 0, "results": []}
    index = filtered_index(index, filter_key, positions)
    return index.search(need, top_k=top_k, min_score=min_score)
