"""Sticky state machine: 2-pass promotion; demotion only on hard rule."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from radar.state import CandidateState


class TestStateMachine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "candidates.json"
        self.state = CandidateState(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_promotion_requires_two_passes(self) -> None:
        r1 = self.state.update_from_score(
            "mintA", "AAA", "Token A", band="survivor", total=70,
            hard_set_aside=False, hard_rules=[],
        )
        self.assertEqual(r1["state"], "WATCH")
        self.assertEqual(r1["consecutive_passes"], 1)

        r2 = self.state.update_from_score(
            "mintA", "AAA", "Token A", band="survivor", total=72,
            hard_set_aside=False, hard_rules=[],
        )
        self.assertEqual(r2["state"], "SURVIVOR")
        self.assertEqual(r2["consecutive_passes"], 2)

    def test_broken_streak_resets_promotion(self) -> None:
        self.state.update_from_score(
            "mintB", "BBB", "B", band="survivor", total=70,
            hard_set_aside=False, hard_rules=[],
        )
        # watch-band pass breaks consecutive survivor streak
        r = self.state.update_from_score(
            "mintB", "BBB", "B", band="watch", total=50,
            hard_set_aside=False, hard_rules=[],
        )
        self.assertEqual(r["state"], "WATCH")
        self.assertEqual(r["consecutive_passes"], 0)

        # one more survivor-eligible is not enough
        r = self.state.update_from_score(
            "mintB", "BBB", "B", band="survivor", total=68,
            hard_set_aside=False, hard_rules=[],
        )
        self.assertEqual(r["state"], "WATCH")
        self.assertEqual(r["consecutive_passes"], 1)

    def test_demotion_only_on_hard_rule(self) -> None:
        self.state.update_from_score(
            "mintC", "CCC", "C", band="survivor", total=70,
            hard_set_aside=False, hard_rules=[],
        )
        self.state.update_from_score(
            "mintC", "CCC", "C", band="survivor", total=71,
            hard_set_aside=False, hard_rules=[],
        )
        self.assertEqual(self.state.get("mintC")["state"], "SURVIVOR")

        # soft set-aside score should NOT demote
        r = self.state.update_from_score(
            "mintC", "CCC", "C", band="set_aside", total=30,
            hard_set_aside=False, hard_rules=[],
        )
        self.assertEqual(r["state"], "SURVIVOR")

        # hard rule demotes
        r = self.state.update_from_score(
            "mintC", "CCC", "C", band="set_aside", total=30,
            hard_set_aside=True, hard_rules=["honeypot_yes"],
        )
        self.assertEqual(r["state"], "SET_ASIDE")

    def test_persistence(self) -> None:
        self.state.update_from_score(
            "mintD", "DDD", "D", band="survivor", total=70,
            hard_set_aside=False, hard_rules=[],
        )
        self.state.save()
        other = CandidateState(self.path)
        self.assertEqual(other.get("mintD")["state"], "WATCH")


if __name__ == "__main__":
    unittest.main()
