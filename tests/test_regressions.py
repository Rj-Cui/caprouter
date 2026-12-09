"""Regression tests for the patch-review findings (P0-1, P0-2, P1-2)."""
from __future__ import annotations

import os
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
from caprouter.paths import registry_path  # noqa: E402
from caprouter.scan import build_registry, scan_agents  # noqa: E402
from caprouter.util import write_json_atomic  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_workspace(root: Path, skills: dict[str, str]) -> None:
    skill_root = root / "skills"
    for name, description in skills.items():
        _write(
            skill_root / name / "SKILL.md",
            f"---\nname: {name}\ndescription: {description}\n---\n",
        )
    registry = build_registry(
        root,
        skill_roots=[skill_root],
        plugin_roots=[],
        include_agents=False,
        include_mcp=False,
    )
    write_json_atomic(registry_path(root), registry)


class PlanAbstainTests(unittest.TestCase):
    """P0-2: an abstaining subtask must never be offered as a choice."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-p0-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        _make_workspace(self.tmp, {"irrelevant": "Completely unrelated helper for nothing."})
        self._mode = caps.AUGMENT_MODE
        self.addCleanup(setattr, caps, "AUGMENT_MODE", self._mode)

    def test_abstain_is_not_recommended(self) -> None:
        result = caps.plan_capabilities(self.tmp, ["量子烹饪技巧"], top=2)
        self.assertEqual(result["count"], 1)
        plan = result["plans"][0]
        self.assertEqual(plan["decision"], "abstain")
        self.assertEqual(result["selected_ids"], [])
        self.assertEqual(result["recommended"], [])
        self.assertEqual(result["review"], ["量子烹饪技巧"])


class DefaultModeDecisionTests(unittest.TestCase):
    """P0-1: cross-language augmentation must not freeze every score at 1.0."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-p0b-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        _make_workspace(
            self.tmp,
            {
                "scifi-novel": "写二战科幻战场小说：战场场景、二战背景、科幻设定与长篇小说结构，负责完整短篇创作。",
                "story-hub": "网络小说写作工具箱。",
                "code-review": "审查代码质量与测试覆盖。",
            },
        )
        self._mode = caps.AUGMENT_MODE
        self.addCleanup(setattr, caps, "AUGMENT_MODE", self._mode)

    def test_strong_match_is_selected_not_abstained(self) -> None:
        caps.AUGMENT_MODE = "single"
        result = caps.search_capabilities(self.tmp, "写二战科幻战场小说", top=3)
        self.assertEqual(result.get("decision"), "select", result.get("abstain_reason"))
        self.assertGreater(float(result.get("margin") or 0.0), 0.0)
        self.assertIsNotNone((result.get("selected") or {}).get("id"))

    def test_margin_is_not_computed_from_clamped_scores(self) -> None:
        """Two candidates showing 1.0 must still be separable."""
        caps.AUGMENT_MODE = "single"
        result = caps.search_capabilities(self.tmp, "写二战科幻战场小说", top=3)
        candidates = result.get("candidates") or []
        self.assertGreaterEqual(len(candidates), 2)
        # Both displayed scores may be clamped to 1.0; the decision must still
        # find separation on the unclamped ranking values.
        if candidates[0]["score"] == candidates[1]["score"] == 1.0:
            self.assertGreater(float(result.get("margin") or 0.0), 0.0)


class ScanAgentsConfigTests(unittest.TestCase):
    """P1-2: a rescan without mise on PATH must not drop configured agents."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-p1-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.shims = self.tmp / "shims"
        self.shims.mkdir()
        self._old = os.environ.get("CAPROUTER_AGENT_DIRS")
        os.environ["CAPROUTER_AGENT_DIRS"] = str(self.shims)
        self.addCleanup(self._restore_env)

    def _restore_env(self) -> None:
        if self._old is None:
            os.environ.pop("CAPROUTER_AGENT_DIRS", None)
        else:
            os.environ["CAPROUTER_AGENT_DIRS"] = self._old

    def test_shim_directory_is_used(self) -> None:
        (self.shims / "fakeagent.cmd").write_text("@echo off\n", encoding="utf-8")
        entries = scan_agents(["fakeagent"])
        self.assertEqual([e["id"] for e in entries], ["cli-agent:fakeagent"])

    def test_unknown_agent_is_not_invented(self) -> None:
        self.assertEqual(scan_agents(["definitely-not-installed"]), [])


if __name__ == "__main__":
    unittest.main()
