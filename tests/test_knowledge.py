"""Knowledge-base indexing: documents become retrievable registry entries."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _path in (ROOT, HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from caprouter.capabilities import search_capabilities  # noqa: E402
from caprouter.knowledge import (  # noqa: E402
    knowledge_roots,
    scan_knowledge_root,
)
from caprouter.paths import registry_path  # noqa: E402
from caprouter.scan import build_registry  # noqa: E402
from caprouter.util import write_json_atomic  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class KnowledgeIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-kb-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.kb = self.tmp / "knowledge"
        _write(self.kb / "design" / "brand-colors.md", "# 品牌配色规范\n主色深蓝 #123456，辅助色琥珀。\n")
        _write(self.kb / "design" / "landing-page.md", "# 落地页结构\n首屏主标题、副标题、行动按钮。\n")
        _write(self.kb / "ops" / "release.md", "# 发布检查单\n跑全量测试，写好回滚方案。\n")
        _write(self.kb / "ops" / "binary.bin", "")
        _write(self.kb / ".hidden" / "secret.md", "# 不应被索引\n")

    def test_each_file_becomes_an_entry(self) -> None:
        entries = scan_knowledge_root(self.kb)
        self.assertEqual(len(entries), 3)
        for entry in entries:
            self.assertEqual(entry["type"], "knowledge")
            self.assertTrue(entry["id"].startswith("kb:"))
            self.assertTrue(entry["description"])
            self.assertTrue(entry["keywords"])
            self.assertEqual(entry["capabilities"], ["retrieve"])

    def test_folder_becomes_domain(self) -> None:
        entries = {Path(e["path"]).name: e for e in scan_knowledge_root(self.kb)}
        self.assertEqual(entries["brand-colors.md"]["domain"], "knowledge/design")
        self.assertEqual(entries["release.md"]["domain"], "knowledge/ops")

    def test_hidden_folders_are_skipped(self) -> None:
        names = {Path(e["path"]).name for e in scan_knowledge_root(self.kb)}
        self.assertNotIn("secret.md", names)

    def test_max_files_guard(self) -> None:
        entries = scan_knowledge_root(self.kb, max_files=2)
        self.assertEqual(len(entries), 2)

    def test_missing_root_is_empty(self) -> None:
        self.assertEqual(scan_knowledge_root(self.tmp / "nope"), [])

    def test_default_root_is_workspace_knowledge(self) -> None:
        self.assertEqual(knowledge_roots(self.tmp), [self.kb])

    def test_configured_roots_win(self) -> None:
        other = self.tmp / "elsewhere"
        other.mkdir()
        roots = knowledge_roots(self.tmp, {"knowledge_roots": [str(other)]})
        self.assertEqual(roots, [other])

    def test_relative_configured_root_resolves_against_workspace(self) -> None:
        roots = knowledge_roots(self.tmp, {"knowledge_roots": ["knowledge"]})
        self.assertEqual(roots, [self.tmp / "knowledge"])


class KnowledgeRetrievalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-kb2-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.kb = self.tmp / "knowledge"
        _write(self.kb / "design" / "brand-colors.md", "# 品牌配色规范\n主色深蓝，辅助色琥珀。落地页标题用主色。\n")
        _write(self.kb / "ops" / "release.md", "# 发布检查单\n跑全量测试，写好回滚方案。\n")
        registry = build_registry(
            self.tmp,
            skill_roots=[],
            plugin_roots=[],
            include_agents=False,
            include_mcp=False,
            knowledge_roots=[self.kb],
        )
        write_json_atomic(registry_path(self.tmp), registry)

    def test_registry_counts_knowledge(self) -> None:
        import json

        data = json.loads(registry_path(self.tmp).read_text(encoding="utf-8"))
        self.assertEqual(data["stats"].get("knowledge"), 2)
        self.assertEqual(len(data["roots"]["knowledge"]), 1)

    def test_search_returns_the_right_document(self) -> None:
        result = search_capabilities(self.tmp, "落地页 配色", types=["knowledge"], top=3)
        ids = [item["id"] for item in result.get("candidates") or []]
        self.assertTrue(any("brand-colors" in item for item in ids), ids)

    def test_search_can_exclude_knowledge(self) -> None:
        result = search_capabilities(self.tmp, "落地页 配色", types=["skill"], top=3)
        ids = [item["id"] for item in result.get("candidates") or []]
        self.assertFalse([i for i in ids if i.startswith("kb:")])

    def test_invoke_returns_the_document_body(self) -> None:
        from caprouter.capabilities import invoke_capability

        result = search_capabilities(self.tmp, "落地页 配色", types=["knowledge"], top=1)
        candidates = result.get("candidates") or []
        self.assertTrue(candidates)
        invoked = invoke_capability(self.tmp, candidates[0]["id"])
        self.assertEqual(invoked.get("status"), "prompt", invoked)
        self.assertIn("配色", invoked.get("content") or "")


if __name__ == "__main__":
    unittest.main()
