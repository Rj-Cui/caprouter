"""Bilingual normalisation, artifact exclusion and augmentation modes."""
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

import caprouter.capabilities as caps  # noqa: E402
from caprouter.bilingual import (  # noqa: E402
    augment_query,
    chinese_terms,
    english_terms,
    index_terms,
)
from caprouter.paths import registry_path  # noqa: E402
from caprouter.scan import build_registry  # noqa: E402
from caprouter.util import write_json_atomic  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class GlossaryTests(unittest.TestCase):
    def test_chinese_need_yields_english_terms(self) -> None:
        terms = english_terms("冷战时期的军事工业")
        self.assertIn("cold war", terms)
        self.assertIn("military", terms)

    def test_english_need_yields_chinese_terms(self) -> None:
        terms = chinese_terms("verify the fact with citation and evidence")
        self.assertIn("核查", terms)

    def test_augment_keeps_original_text(self) -> None:
        query = "核查事实"
        augmented = augment_query(query)
        self.assertTrue(augmented.startswith(query))
        self.assertIn("verify", augmented)

    def test_english_words_already_present_are_kept(self) -> None:
        self.assertIn("landing", english_terms("landing page layout"))

    def test_index_terms_are_bounded(self) -> None:
        terms = index_terms("设计 配色 布局 排版 视觉 审美 海报 落地页 界面 交互", limit=5)
        self.assertLessEqual(len(terms), 5)


class CrossLanguageRecallTests(unittest.TestCase):
    """A Chinese need must be able to reach an English-only description.

    The query term is deliberately one the legacy ``ALIAS_EXPANSIONS`` table in
    route.py does not cover, so the test measures the new glossary only.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-bi-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        skills = self.tmp / "skills"
        _write(
            skills / "coldwar-notes" / "SKILL.md",
            "---\nname: coldwar-notes\ndescription: Cold War era military industry "
            "and historical background research workbench.\n---\n",
        )
        registry = build_registry(
            self.tmp,
            skill_roots=[skills],
            plugin_roots=[],
            include_agents=False,
            include_mcp=False,
        )
        write_json_atomic(registry_path(self.tmp), registry)
        self._mode = caps.AUGMENT_MODE
        self.addCleanup(setattr, caps, "AUGMENT_MODE", self._mode)

    def test_off_mode_cannot_match_chinese_need(self) -> None:
        caps.AUGMENT_MODE = "off"
        result = caps.search_capabilities(self.tmp, "冷战时期的军事工业与历史背景", top=3)
        ids = [item["id"] for item in (result.get("candidates") or [])]
        self.assertNotIn("skill:coldwar-notes", ids)

    def test_single_mode_matches_english_description_from_chinese(self) -> None:
        caps.AUGMENT_MODE = "single"
        result = caps.search_capabilities(self.tmp, "冷战时期的军事工业与历史背景", top=3)
        ids = [item["id"] for item in (result.get("candidates") or [])]
        self.assertIn("skill:coldwar-notes", ids)


class ArtifactExclusionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-clean-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        skills = self.tmp / "skills"
        for name in ("patch-src3", "final-check4", "apply-test", "VeriResearch.backup-20261126", "real-skill"):
            _write(
                skills / name / "SKILL.md",
                f"---\nname: {name}\ndescription: Real capability description for {name}.\n---\n",
            )
        self.registry = build_registry(
            self.tmp,
            skill_roots=[skills],
            plugin_roots=[],
            include_agents=False,
            include_mcp=False,
        )
        self.ids = {entry["id"] for entry in self.registry["entries"]}

    def test_backup_and_audit_artifacts_are_not_indexed(self) -> None:
        for name in ("patch-src3", "final-check4", "apply-test", "VeriResearch.backup-20261126"):
            self.assertNotIn(f"skill:{name}", self.ids)

    def test_real_skill_still_indexed(self) -> None:
        self.assertIn("skill:real-skill", self.ids)


class DefaultModeTests(unittest.TestCase):
    def test_default_mode_is_two_stage(self) -> None:
        self.assertEqual(caps.AUGMENT_MODE, "two-stage")


if __name__ == "__main__":
    unittest.main()
