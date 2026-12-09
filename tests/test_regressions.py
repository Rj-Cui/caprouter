"""Regression tests for the patch-review findings (P0-1, P0-2, P1-2)."""
from __future__ import annotations

import json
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


class DuplicateCopyTests(unittest.TestCase):
    """Copies of one capability must collapse to a single registry entry."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-dup-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        description = "Audit an existing report for citation problems and produce a per-claim evidence pack."
        self.skills = self.tmp / "skills"
        _write(self.skills / "alpha" / "SKILL.md", f"---\nname: alpha\ndescription: {description}\n---\n")
        _write(self.skills / "beta" / "SKILL.md", f"---\nname: beta\ndescription: {description}\n---\n")

    def test_copies_collapse_to_one_entry(self) -> None:
        registry = build_registry(self.tmp, skill_roots=[self.skills], plugin_roots=[],
                                  include_agents=False, include_mcp=False)
        names = {e["name"] for e in registry["entries"] if e["type"] == "skill"}
        self.assertTrue({"alpha", "beta"} & names)
        self.assertEqual(len({"alpha", "beta"} & names), 1)
        reasons = {d.get("reason") for d in registry.get("duplicates") or []}
        self.assertIn("duplicate_description", reasons)

    def test_installed_copy_wins_over_source(self) -> None:
        installed = self.tmp / ".caprouter" / "installed" / "skills" / "gamma"
        _write(installed / "SKILL.md",
               "---\nname: gamma\ndescription: A managed skill copy used for uninstall checks.\n---\n")
        source = self.tmp / "extra" / "gamma"
        _write(source / "SKILL.md",
               "---\nname: gamma\ndescription: A managed skill copy used for uninstall checks.\n---\n")
        registry = build_registry(self.tmp, skill_roots=[source.parent, installed.parent],
                                  plugin_roots=[], include_agents=False, include_mcp=False)
        entry = next(e for e in registry["entries"] if e["name"] == "gamma")
        self.assertIn("installed", entry["path"].replace("\\", "/").lower())


class PlanHostAnnotationTests(unittest.TestCase):
    """P1-1: multi-task plans must carry the same host verdict as one search."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-host-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        _make_workspace(self.tmp, {"scifi": "Sci-fi novel writing: worldbuilding, scenes and characters."})
        self._mode = caps.AUGMENT_MODE
        self.addCleanup(setattr, caps, "AUGMENT_MODE", self._mode)

    def test_needs_result_is_host_annotated(self) -> None:
        from caprouter.mcp_server import _dispatch

        result = _dispatch(self.tmp, "capability_search",
                           {"needs": ["sci-fi novel"], "top": 1}, host="cherry")
        self.assertEqual(result.get("current_host"), "cherry")
        for plan in result.get("plans") or []:
            selected = plan.get("selected")
            if selected:
                self.assertIsInstance(selected.get("host"), dict)
                self.assertEqual(selected["host"].get("current_host"), "cherry")


class EvalModeTests(unittest.TestCase):
    """P2-1: eval must measure the same augmentation the router uses."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-eval-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        _make_workspace(self.tmp, {"scifi": "Sci-fi novel writing: worldbuilding and scenes."})
        self.entries = json.loads(registry_path(self.tmp).read_text(encoding="utf-8"))["entries"]
        self.cases = [{"id": "c1", "need": "科幻小说", "expect_any": []}]

    def test_each_mode_is_reported(self) -> None:
        from caprouter.eval import evaluate

        for mode in ("off", "single", "two-stage"):
            result = evaluate(self.entries, self.cases, mode=mode)
            self.assertEqual(result["mode"], mode)
            self.assertEqual(result["cases"], 1)

    def test_unknown_mode_is_rejected(self) -> None:
        from caprouter.eval import evaluate

        with self.assertRaises(ValueError):
            evaluate(self.entries, self.cases, mode="nope")


class SkillHashTests(unittest.TestCase):
    """The scan fingerprint is the SKILL.md content, not the whole tree."""

    def test_hash_matches_skill_md_content(self) -> None:
        from caprouter.util import sha256_text

        tmp = Path(tempfile.mkdtemp(prefix="caprouter-hash-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        text = "---\nname: hashed\ndescription: A skill used to check the scan fingerprint.\n---\n"
        _write(tmp / "skills" / "hashed" / "SKILL.md", text)
        registry = build_registry(tmp, skill_roots=[tmp / "skills"], plugin_roots=[],
                                  include_agents=False, include_mcp=False)
        entry = next(e for e in registry["entries"] if e["name"] == "hashed")
        self.assertEqual(entry["hash"], sha256_text(text))


if __name__ == "__main__":
    unittest.main()
