import json
import unittest
from pathlib import Path
from unittest.mock import patch

from kairos.agent import Agent
from kairos.service import OfflineSearch
from evaluate import Tools, run, summarise

DEV = Path(__file__).resolve().parents[1] / "starter_kit" / "dev.jsonl"


class OfflineAgent(Agent):
    def __init__(self, tools):
        super().__init__(tools, rezolve=OfflineSearch())


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.agent = OfflineAgent(Tools())
        self.agent.start("test")

    def test_unusual_words_do_not_raise(self):
        requests = [
            "a and five thousand under up to 9UK not only black",
            "mujhe 34W ya W34 kaala shoes saadhe teen hazaar tak mila?",
            "make that — ₹0 ... ₹1,500/- size-XXL 🛒 \"" + "9" * 350,
            "teal blørple correction: revise that to uh-huh please",
        ]
        for text in requests:
            with self.subTest(text=text):
                self.agent.start("unusual")
                for word in text.split():
                    self.assertIsInstance(self.agent.observe(word), dict)
                self.assertIn(type(self.agent.finish()), (str, type(None)))

    def test_internal_failure_waits_and_finish_is_safe(self):
        with patch.object(self.agent.parser, "read", side_effect=RuntimeError("parser failed")):
            self.assertEqual(self.agent.observe("hello"), {"filters": {}, "confidence": 0.0})
            with patch.object(self.agent.tools, "search", side_effect=RuntimeError("search failed")):
                self.assertIsNone(self.agent.finish())

    def test_open_correction_cannot_commit_even_with_one_candidate_and_zero_risk(self):
        with patch.object(self.agent.gate, "p_wrong", return_value=1.0):
            for word in "olive Urbanyx size 6 UK slides".split():
                self.assertNotIn("commit", self.agent.observe(word))
        with patch.object(self.agent.gate, "p_wrong", return_value=0.0):
            for word in "no, change that to".split():
                with self.subTest(word=word):
                    result = self.agent.observe(word)
                    self.assertEqual(self.agent.events[-1]["candidates"], 1)
                    self.assertNotIn("commit", result)
            self.assertIn("commit", self.agent.observe("grey"))

    def test_official_dev_score_floor(self):
        requests = [json.loads(line) for line in DEV.read_text(encoding="utf-8").splitlines()]
        results, _ = run(OfflineAgent, requests)
        self.assertGreaterEqual(summarise(results)["score"], 45.0)


if __name__ == "__main__":
    unittest.main()
