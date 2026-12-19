"""Tests without PoB and without Ollama: item detection and condensing PoB results.

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant.agent import extract_items  # noqa: E402
from poe2_assistant.tools import condense_comparison, condense_overview  # noqa: E402

DAGGER = """Item Class: Daggers
Rarity: Rare
Grim Fang
Expert Dagger
--------
Item Level: 65
--------
+120 to Accuracy Rating"""

RING = """Rarity: Magic
Sapphire Ring of the Penguin
--------
+20% to Cold Resistance"""


class ExtractItems(unittest.TestCase):
    def test_question_before_item(self):
        question, items = extract_items("Is this one worth it?\n" + DAGGER)
        self.assertEqual(question, "Is this one worth it?")
        self.assertEqual(items, [DAGGER])

    def test_two_items_without_item_class(self):
        _, items = extract_items(DAGGER + "\n" + RING)
        self.assertEqual(items, [DAGGER, RING])

    def test_empty_line_ends_item(self):
        question, items = extract_items(DAGGER + "\n\nAnd for slot 2?")
        self.assertEqual(items, [DAGGER])
        self.assertEqual(question, "And for slot 2?")

    def test_no_item(self):
        self.assertEqual(extract_items("How is my build?"), ("How is my build?", []))


def _stats(**kw):
    s = {"Life": 1000, "Str": 50, "Dex": 80, "Int": 40, "ReqStr": 0, "ReqDex": 60, "ReqInt": 0,
         "FireResist": 75, "ColdResist": 60, "LightningResist": 75, "ChaosResist": 0,
         "MissingFireResist": 0, "MissingColdResist": 15, "MissingLightningResist": 0, "MissingChaosResist": 75}
    s.update(kw)
    return s


class CondenseComparison(unittest.TestCase):
    def setUp(self):
        self.r = {
            "item": {"name": "Test"}, "mainSkill": "Buff", "requirements": {"dex": 60},
            "unsupportedLines": [],
            "before": {"stats": _stats(), "dps": {"Stab": {"dps": 100}, "Throw": {"dps": 50}}},
            "options": [
                {"slot": "Weapon 1", "replaces": {"name": "A"}, "stats": _stats(),
                 "dps": {"Stab": {"dps": 105}, "Throw": {"dps": 52}}},
                {"slot": "Weapon 2", "replaces": {"name": "B"}, "stats": _stats(Dex=55),
                 "dps": {"Stab": {"dps": 120}, "Throw": {"dps": 60}}},
            ],
        }

    def test_main_skill_without_damage_is_replaced(self):
        # "Buff" deals no damage, so the strongest damage skill counts
        self.assertEqual(condense_comparison(self.r)["main_skill"], "Stab")

    def test_best_option_first(self):
        out = condense_comparison(self.r)
        self.assertEqual([o["slot"] for o in out["options"]], ["Weapon 2", "Weapon 1"])
        self.assertEqual(out["options"][0]["main_skill_damage_percent"], 20.0)

    def test_missing_attributes(self):
        best = condense_comparison(self.r)["options"][0]
        self.assertFalse(best["all_attribute_requirements_met"])
        self.assertEqual(best["missing_attributes"], {"Dex": 5})

    def test_resistances_always_with_before_after(self):
        res = condense_comparison(self.r)["options"][1]["resistances"]
        self.assertEqual(res["Cold"], {"before": 60, "after": 60})

    def test_resistances_below_max(self):
        opt = condense_comparison(self.r)["options"][0]
        self.assertEqual(opt["resistances_below_max_after"], ["Cold 60 % (missing 15)", "Chaos 0 % (missing 75)"])
        self.assertNotIn("MissingColdResist", opt["other_stats_changed"])

    def test_damage_summary_keeps_before_and_after_in_order(self):
        best = condense_comparison(self.r)["options"][0]
        self.assertEqual(best["main_skill_damage_summary"], "Stab: 100 -> 120 DPS (+20.0 %)")

    def test_overview_names_damage_skill_not_buff(self):
        out = condense_overview({"mainSkill": "Buff", "dps": {"Stab": {"dps": 100}, "Throw": {"dps": 50}}})
        self.assertEqual(out["main_damage_skill"], "Stab")
        self.assertEqual(out["main_damage_skill_dps"], 100)
        self.assertEqual(out["skill_selected_in_pob_deals_no_damage"], "Buff")

    def test_error_is_passed_through(self):
        self.assertEqual(condense_comparison({"error": "broken"}), {"error": "broken"})


if __name__ == "__main__":
    unittest.main()
