"""Routing contract: correct default mode and multi-capability composite plans."""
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

import caprouter.capabilities as caps  # noqa: E402
from caprouter.mcp_server import _dispatch  # noqa: E402
from caprouter.paths import registry_path  # noqa: E402
from caprouter.scan import build_registry  # noqa: E402
from caprouter.util import write_json_atomic  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _skill(root: Path, name: str, description: str, keywords: str = "") -> None:
    front = f"---\nname: {name}\ndescription: {description}\n"
    if keywords:
        front += f"keywords: {keywords}\n"
    _write(root / name / "SKILL.md", front + "---\n")


class RoutingFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caprouter-route-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        skills = self.tmp / "skills"
        _skill(skills, "story", "网络小说写作工具箱，长篇小说与短篇创作。", "小说,写作,长篇")
        _skill(skills, "deslop-router", "去 AI 味润色路由，检测并改写小说文本。", "去AI味,润色,改写")
        _skill(skills, "story-deslop", "网文去 AI 味润色，诊断表达与叙事用笔。", "去AI味,润色,正文")
        _skill(skills, "veriresearch", "可验证调研与事实核查：逐条核对来源与证据。", "核查,事实,来源,史实")
        _skill(skills, "fact-check", "核对内容的事实准确性与可靠性。", "事实,核查,准确性")
        registry = build_registry(
            self.tmp,
            skill_roots=[skills],
            plugin_roots=[],
            include_agents=False,
            include_mcp=False,
        )
        write_json_atomic(registry_path(self.tmp), registry)

    def _search(self, need: str, **kwargs):
        return caps.search_capabilities(self.tmp, need, top=3, **kwargs)

    def test_default_mode_selected_for_deslop(self) -> None:
        result = self._search("给小说做去AI味润色")
        self.assertEqual(result["decision"], "select", result.get("abstain_reason"))
        self.assertEqual(result["selected"]["id"], "skill:deslop-router")

    def test_default_mode_is_two_stage(self) -> None:
        self.assertEqual(caps.AUGMENT_MODE, "two-stage")

    def test_composite_task_returns_distinct_plans(self) -> None:
        result = _dispatch(
            self.tmp,
            "capability_search",
            {"task": "写一部二战科幻小说，写完做去AI味润色，并核对史实", "top": 3},
            host="cherry",
        )
        self.assertIn("plans", result)
        plans = result["plans"]
        self.assertGreaterEqual(len(plans), 3)
        intents = [plan.get("intent") for plan in plans]
        self.assertIn("generate", intents)
        self.assertIn("transform", intents)
        self.assertIn("verify", intents)
        selected = [plan["selected"]["id"] for plan in plans if plan.get("selected")]
        self.assertEqual(len(selected), len(set(selected)), selected)
        self.assertEqual(result["selected_ids"], selected)
        # Every selected capability matches the role its subtask asked for.
        for plan in plans:
            if not plan.get("selected"):
                continue
            card = caps.get_capability(self.tmp, plan["selected"]["id"])
            self.assertIn(plan["intent"], card["capabilities"], plan)

    def test_single_intent_task_has_no_plans(self) -> None:
        result = _dispatch(self.tmp, "capability_search", {"task": "写小说", "top": 3})
        self.assertNotIn("plans", result)

    def test_needs_plan_never_selects_abstain(self) -> None:
        result = _dispatch(
            self.tmp,
            "capability_search",
            {"needs": ["写小说", "证明黎曼猜想的严格数学推导"], "top": 2},
            host="cherry",
        )
        self.assertIn("plans", result)
        abstained = {plan["need"] for plan in result["plans"] if plan["decision"] != "select"}
        selected_needs = {item["need"] for item in result["recommended"]}
        self.assertFalse(abstained & selected_needs)
        self.assertEqual(set(result["review"]), abstained)

    def test_selection_survives_close_candidates(self) -> None:
        # Two verifiers are both valid for a fact-check subtask; the intent-scoped
        # plan must still yield one instead of abstaining and dropping the task.
        result = _dispatch(
            self.tmp,
            "capability_search",
            {"task": "写小说，然后核对史实", "top": 3},
            host="cherry",
        )
        verify_plans = [plan for plan in result.get("plans") or [] if plan.get("intent") == "verify"]
        self.assertTrue(verify_plans)
        self.assertIsNotNone(verify_plans[0]["selected"])


if __name__ == "__main__":
    unittest.main()
