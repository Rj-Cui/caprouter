"""Deterministic Chinese→English term normalisation for routing.

Why this exists
---------------
Capability descriptions in the wild are a mix of Chinese and English. Matching a
Chinese need against an English description (or the reverse) loses recall even
though both describe the same capability. A translation model per query would add
seconds of latency and per-call cost, so this module uses a curated glossary
instead: it is deterministic, dependency-free, runs in microseconds, and costs
zero tokens.

Scope
-----
This is *term* normalisation, not machine translation. It maps domain vocabulary
(设计→design, 核查→verify, 冷战→cold war ...) in both directions of use:

* query side  — ``english_terms(need)`` adds canonical English terms to a query
* index side  — the scanner adds the same terms to an entry's keywords

Both sides share one glossary, so a Chinese need can reach an English description
and an English need can reach a Chinese entry.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Iterable

#: Chinese term -> canonical English terms. Keep entries short and domain-general;
#: this is a routing lexicon, not a dictionary.
GLOSSARY: dict[str, tuple[str, ...]] = {
    # --- writing / literature ---
    "小说": ("novel", "fiction", "story"),
    "科幻": ("sci-fi", "science fiction"),
    "短篇": ("short story",),
    "长篇": ("long-form",),
    "网文": ("web novel", "serial fiction"),
    "世界观": ("worldbuilding", "setting"),
    "人物": ("character",),
    "角色": ("character", "role"),
    "情节": ("plot",),
    "剧情": ("plot", "narrative"),
    "对话": ("dialogue",),
    "场景": ("scene",),
    "叙事": ("narrative",),
    "文风": ("writing style", "prose style"),
    "文笔": ("prose", "writing quality"),
    "润色": ("polish", "rewrite"),
    "改写": ("rewrite", "transform"),
    "续写": ("continue writing",),
    "去ai味": ("de-ai", "natural tone", "humanize"),
    "诗歌": ("poetry",),
    "散文": ("prose", "essay"),
    "古典": ("classical",),
    "历史": ("history", "historical"),
    "二战": ("wwii", "world war ii", "second world war"),
    "冷战": ("cold war",),
    "战争": ("war", "military"),
    "军事": ("military",),
    "工业": ("industry", "industrial"),
    # --- research / verification ---
    "调研": ("research", "survey"),
    "研究": ("research", "study"),
    "资料": ("source", "material"),
    "来源": ("source",),
    "引用": ("citation", "reference"),
    "核对": ("verify", "check"),
    "查证": ("verify", "check"),
    "求证": ("verify", "prove"),
    "史实": ("historical fact", "history"),
    "事实核查": ("fact-check", "fact checking"),
    "引用核查": ("citation check", "verify citations"),
    "核查": ("verify", "fact-check"),
    "核实": ("verify", "validate"),
    "事实": ("fact",),
    "证据": ("evidence", "proof"),
    "报告": ("report",),
    "审计": ("audit", "review"),
    "竞品": ("competitor",),
    "市场": ("market",),
    "尽调": ("due diligence",),
    "政策": ("policy",),
    # --- design / visual ---
    "设计": ("design",),
    "配色": ("color", "palette", "color scheme"),
    "颜色": ("color",),
    "版式": ("layout",),
    "排版": ("typeset", "layout"),
    "视觉": ("visual",),
    "审美": ("aesthetics", "taste"),
    "海报": ("poster",),
    "落地页": ("landing page",),
    "官网": ("website", "homepage"),
    "界面": ("ui", "interface"),
    "交互": ("ux", "interaction"),
    "图标": ("icon",),
    "字体": ("font", "typography"),
    "幻灯片": ("slides", "presentation"),
    "课件": ("courseware", "slides"),
    "品牌": ("brand",),
    "插画": ("illustration",),
    # --- office / documents ---
    "文档": ("document", "doc"),
    "表格": ("spreadsheet", "sheet"),
    "演示": ("presentation", "slides"),
    "合同": ("contract",),
    "法律": ("legal", "law"),
    "公文": ("official document",),
    "汇报": ("report", "briefing"),
    "总结": ("summary", "summarize"),
    "翻译": ("translate", "translation"),
    "提取": ("extract",),
    "转换": ("convert", "transform"),
    "格式": ("format",),
    # --- engineering ---
    "后端": ("backend", "server"),
    "前端": ("frontend", "web ui"),
    "接口": ("api", "interface"),
    "数据库": ("database", "db"),
    "测试": ("test", "testing"),
    "调试": ("debug", "troubleshoot"),
    "部署": ("deploy", "deployment"),
    "发布": ("release", "ship"),
    "性能": ("performance", "optimize"),
    "安全": ("security", "hardening"),
    "重构": ("refactor",),
    "简化": ("simplify", "minimal"),
    "过度设计": ("over-engineering", "yagni"),
    "代码": ("code", "coding"),
    "脚本": ("script",),
    "自动化": ("automation", "ci"),
    "监控": ("observability", "monitoring"),
    "架构": ("architecture",),
    "依赖": ("dependency",),
    # --- data / AI ---
    "数据": ("data",),
    "模型": ("model",),
    "提示词": ("prompt",),
    "评测": ("evaluation", "benchmark"),
    "智能体": ("agent",),
    "工作流": ("workflow", "pipeline"),
    "检索": ("retrieve", "search"),
    "搜索": ("search",),
    "索引": ("index", "indexing"),
    "知识库": ("knowledge base", "kb"),
    "向量": ("vector", "embedding"),
    # --- media ---
    "图片": ("image", "picture"),
    "视频": ("video",),
    "音频": ("audio",),
    "音乐": ("music",),
    "剪辑": ("editing", "cut"),
    # --- meta / capability bus ---
    "技能": ("skill",),
    "插件": ("plugin",),
    "项目": ("project",),
    "安装": ("install",),
    "卸载": ("uninstall",),
    "版本": ("version",),
    "路由": ("route", "routing"),
    "能力": ("capability",),
    "调用": ("invoke", "call"),
    "验证": ("verify",),
    "创建": ("create", "generate"),
    "生成": ("generate",),
    "写": ("write", "draft"),
    "分析": ("analyze", "analysis"),
    "对比": ("compare", "comparison"),
    "审查": ("review",),
    "检查": ("check",),
    "规划": ("plan", "planning"),
    "任务": ("task",),
    "拆分": ("decompose", "breakdown"),
}

#: English -> Chinese, so an English need can reach Chinese-only descriptions.
_REVERSE: dict[str, tuple[str, ...]] = {}
for _zh, _ens in GLOSSARY.items():
    for _en in _ens:
        _REVERSE.setdefault(_en.lower(), ())
        _REVERSE[_en.lower()] += (_zh,)

_EN_WORD = re.compile(r"[a-z][a-z0-9+._-]{1,}")

#: One alternation for the whole reverse glossary. The previous implementation
#: compiled and ran one regex per glossary entry on every query (~200 regexes).
_REVERSE_RE = re.compile(
    r"\b(" + "|".join(re.escape(term) for term in sorted(_REVERSE, key=len, reverse=True)) + r")\b"
)


def _norm(text: str) -> str:
    return str(text or "").lower()


def english_terms(text: str, limit: int = 24) -> list[str]:
    """Canonical English terms implied by a (mostly Chinese) text."""
    lowered = _norm(text)
    out: list[str] = []
    for zh, ens in GLOSSARY.items():
        if zh in lowered:
            for term in ens:
                if term not in out:
                    out.append(term)
    # English already present in the text is already canonical.
    for word in _EN_WORD.findall(lowered):
        if len(out) >= limit:
            break
        if word not in out:
            out.append(word)
    return out[:limit]


def chinese_terms(text: str, limit: int = 24) -> list[str]:
    """Chinese terms implied by an English text (reverse direction)."""
    lowered = _norm(text)
    out: list[str] = []
    for match in _REVERSE_RE.finditer(lowered):
        for zh in _REVERSE.get(match.group(1), ()):
            if zh not in out:
                out.append(zh)
    return out[:limit]


@lru_cache(maxsize=2048)
def _augment_cached(text: str, limit: int) -> str:
    extra = english_terms(text, limit) + chinese_terms(text, limit)
    if not extra:
        return str(text or "")
    seen: list[str] = []
    for term in extra:
        if term not in seen:
            seen.append(term)
    return f"{text} {' '.join(seen)}"


def augment_query(text: str, limit: int = 24) -> str:
    """Return the original text plus its canonical cross-language terms."""
    return _augment_cached(str(text or ""), int(limit))


def index_terms(*texts: str, limit: int = 16) -> list[str]:
    """Keyword seeds to attach to an entry at scan time."""
    merged: list[str] = []
    for text in texts:
        for term in english_terms(text, limit):
            if term not in merged:
                merged.append(term)
        if len(merged) >= limit:
            break
    return merged[:limit]
