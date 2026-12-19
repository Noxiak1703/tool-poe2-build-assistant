"""Tests for the build history (no PoB needed).

    python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import history  # noqa: E402


def overview(level=64, points=85, dps=3000, life=2100, ring="Storm Twirl", gem_level=15):
    return {"level": level, "points": points, "main_damage_skill": "Stab", "main_damage_skill_dps": dps,
            "stats": {"Life": life, "ColdResist": 67},
            "equipment": [{"slot": "Ring 1", "item": {"name": ring}}, {"slot": "Flask 1", "item": {"name": "Flask"}}],
            "skills": [{"gems": [{"name": "Stab", "level": gem_level}]}]}


class History(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_snapshot_then_changes(self):
        self.assertTrue(history.record(self.dir, overview(), 100))
        self.assertTrue(history.record(self.dir, overview(level=66, points=87, dps=3394, ring="New Ring", gem_level=16), 200))
        entries = history.load(self.dir)
        self.assertEqual(len(entries), 2)
        kinds = {(c["kind"], c.get("key") or c.get("slot") or c.get("name")) for c in entries[1]["changes"]}
        self.assertIn(("level", None), kinds)
        self.assertIn(("points", None), kinds)
        self.assertIn(("item", "Ring 1"), kinds)
        self.assertIn(("gem", "Stab"), kinds)
        self.assertIn(("stat", "dps"), kinds)
        self.assertNotIn(("item", "Flask 1"), kinds)  # flasks and charms are left out

    def test_same_file_or_no_change_adds_nothing(self):
        history.record(self.dir, overview(), 100)
        self.assertFalse(history.record(self.dir, overview(level=70), 100))  # file not newer
        history.record(self.dir, overview(), 150)                            # newer file, nothing changed
        self.assertEqual(len(history.load(self.dir)), 1)
        self.assertEqual(history.load(self.dir)[0]["buildTime"], 150)

    def test_errors_are_not_recorded(self):
        self.assertFalse(history.record(self.dir, {"error": "x"}, 100))


if __name__ == "__main__":
    unittest.main()
