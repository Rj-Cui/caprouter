"""Multi-subtask routing and local-metadata enrichment."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _path in (ROOT, HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from caprouter.capabilities import plan_capabilities  # noqa: E402
from caprouter.localfiles import describe_directory, first_paragraph  # noqa: E402
from caprouter.mcp_server import _dispatch  # noqa: E402
from caprouter.paths import registry_path  # noqa: E402
from caprouter.scan import build_registry, project_entry  # noqa: E402
from caprouter.util import write_json_atomic  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class LocalMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-local-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def test_skill_description_and_keywords_are_read(self) -> None:
        skill = self.tmp / "coldwar-studio"
        _write(
            skill / "SKILL.md",
            "---\nname: coldwar-studio\ndescription: 冷战风格创作工作台，负责国策新闻与长叙事。\n---\n\n# Cold War Studio\n",
        )
        description, keywords, _body = describe_directory(skill, "skill")
        self.assertIn("冷战", description)
        self.assertTrue(keywords)

    def test_html_readme_is_stripped(self) -> None:
        root = self.tmp / "ponytail"
        _write(root / "README.md", "<p align=\"center\">\n<em>He says nothing. He writes one line.</em>\n</p>\n")
        description, _keywords, _body = describe_directory(root, "plugin")
        self.assertEqual(description, "He says nothing. He writes one line.")

    def test_empty_manifest_falls_through_to_readme(self) -> None:
        root = self.tmp / "plugin-empty"
        _write(root / "plugin.json", "")
        _write(root / "README.md", "# Title\n\nReal description line.\n")
        description, _keywords, _body = describe_directory(root, "plugin")
        self.assertEqual(description, "Real description line.")

    def test_first_paragraph_skips_fences(self) -> None:
        self.assertEqual(first_paragraph("```\ncode\n```\n\nprose here\n"), "prose here")
        # A leading heading is only a fallback: the prose line wins.
        self.assertEqual(first_paragraph("# Heading\n\nBody line.\n"), "Body line.")
        self.assertEqual(first_paragraph("# Only a heading\n"), "Only a heading")

    def test_project_entry_uses_real_metadata(self) -> None:
        root = self.tmp / "coldwar2"
        _write(
            root / "SKILL.md",
            "---\nname: coldwar2\ndescription: 冷战时期的军事工业与历史背景研究。\n---\n",
        )
        entry = project_entry({"path": str(root), "name": "coldwar2", "type": "skill", "markers": [], "mtime": ""})
        self.assertIn("冷战", entry["description"])
        self.assertNotEqual(entry["description"], "Local project")
        self.assertIn("coldwar2", entry["keywords"])
        self.assertTrue(entry["keywords"])


class PlanCapabilitiesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-plan-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        skills = self.tmp / "skills"
        _write(
            skills / "scifi-writing" / "SKILL.md",
            "---\nname: scifi-writing\ndescription: 科幻小说写作，世界观、场景与人物。\n"
            "keywords: 科幻, 小说, 世界观\n---\n",
        )
        _write(
            skills / "history" / "SKILL.md",
            "---\nname: coldwar-history\ndescription: 冷战时期军事工业与历史背景研究。\n"
            "keywords: 冷战, 历史, 军事, 工业\n---\n",
        )
        _write(
            skills / "design" / "SKILL.md",
            "---\nname: landing-design\ndescription: 落地页视觉设计与审美规范。\n"
            "keywords: 设计, 审美, 落地页, 视觉\n---\n",
        )
        registry = build_registry(
            self.tmp,
            skill_roots=[skills],
            plugin_roots=[],
            include_agents=False,
            include_mcp=False,
        )
        write_json_atomic(registry_path(self.tmp), registry)

    def test_one_plan_per_subtask(self) -> None:
        result = plan_capabilities(
            self.tmp,
            ["写科幻小说", "冷战军事历史背景", "设计落地页审美"],
            top=2,
        )
        self.assertEqual(result["schema"], "caprouter.capability-plan.v1")
        self.assertEqual(result["count"], 3)
        self.assertEqual([plan["need"] for plan in result["plans"]], ["写科幻小说", "冷战军事历史背景", "设计落地页审美"])
        for plan in result["plans"]:
            self.assertIn("decision", plan)
            self.assertIn("candidates", plan)

    def test_different_subtasks_pick_different_capabilities(self) -> None:
        result = plan_capabilities(self.tmp, ["写科幻小说", "冷战军事历史背景"], top=2)
        picked = [plan["candidates"][0]["id"] for plan in result["plans"] if plan["candidates"]]
        self.assertEqual(len(picked), 2)
        self.assertNotEqual(picked[0], picked[1])

    def test_duplicate_needs_are_collapsed(self) -> None:
        result = plan_capabilities(self.tmp, ["写科幻小说", "写科幻小说", "  "], top=1)
        self.assertEqual(result["needs"], ["写科幻小说"])
        self.assertEqual(result["count"], 1)

    def test_empty_needs(self) -> None:
        result = plan_capabilities(self.tmp, [], top=1)
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["selected_ids"], [])

    def test_mcp_dispatch_accepts_needs(self) -> None:
        result = _dispatch(
            self.tmp,
            "capability_search",
            {"needs": ["写科幻小说", "冷战军事历史背景"], "top": 1},
        )
        self.assertEqual(result["count"], 2)
        self.assertEqual(len(result["selected_ids"]), 2)
        self.assertEqual(json.loads(json.dumps(result))["schema"], "caprouter.capability-plan.v1")

    def test_mcp_dispatch_keeps_single_task_working(self) -> None:
        result = _dispatch(self.tmp, "capability_search", {"task": "写科幻小说", "top": 1})
        self.assertIn("decision", result)
        self.assertNotIn("plans", result)

    def test_mcp_dispatch_requires_task_or_needs(self) -> None:
        with self.assertRaises(ValueError):
            _dispatch(self.tmp, "capability_search", {})


if __name__ == "__main__":
    unittest.main()
