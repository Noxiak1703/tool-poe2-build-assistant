"""Bulk item comparison: ranking per slot, verdicts, duplicates (no PoB needed, PoB is mocked).

    python -m unittest discover -s tests
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant.tools import Toolbox, condense_many, condense_respec  # noqa: E402


def option(slot, dmg, ehp=0, res_below=(), attrs_ok=True, life=None, res_before=None, res_after=None):
    o = {"slot": slot, "replaces": {"name": "Worn " + slot}, "all_attribute_requirements_met": attrs_ok,
         "missing_attributes": {} if attrs_ok else {"Str": 12},
         "main_skill_damage_percent": dmg, "ehp_percent": ehp, "other_stats_changed": {},
         "resistances_below_max_after": list(res_below),
         "resistances_missing_after": {r.split()[0]: 10 for r in res_below},
         "resistances": {}}
    if res_before is not None or res_after is not None:
        o["resistances"] = {k: {"before": (res_before or {}).get(k), "after": (res_after or {}).get(k)}
                            for k in set((res_before or {}).keys()) | set((res_after or {}).keys())}
    if life is not None:
        o["other_stats_changed"]["Life"] = {"before": 500, "after": 500 + life, "diff": life}
    return o


def comparison(name, *opts):
    return {"item": {"name": name, "base": "Base", "rarity": "Rare"}, "options": list(opts)}


class Ranking(unittest.TestCase):
    def rows_by_name(self, out):
        return {r["item"]: r for r in out["rows"]}

    def test_grouped_per_slot_best_first(self):
        out = condense_many([
            comparison("Weak Ring", option("Ring 1", 2)),
            comparison("Strong Ring", option("Ring 1", 15), option("Ring 2", 15)),
            comparison("Helmet A", option("Helmet", 5)),
        ])
        slots = [r["slot"] for r in out["rows"]]
        self.assertEqual(slots, ["Helmet", "Ring 1", "Ring 1", "Ring 2"])  # SLOT_ORDER grouping
        by_name = self.rows_by_name(out)
        self.assertEqual(by_name["Strong Ring"]["verdict"], "equip")
        # Strong Ring tried in both ring slots: two rows (one per slot), both best in their slot
        strong = [r for r in out["rows"] if r["item"] == "Strong Ring"]
        self.assertTrue(all(r["bestInSlot"] for r in strong))
        self.assertEqual(by_name["Weak Ring"]["verdict"], "equip")  # +2 % is a gain, nothing breaks
        self.assertFalse(by_name["Weak Ring"]["bestInSlot"])  # but Strong Ring wins Ring 1

    def test_resistance_break_is_flagged_and_penalised(self):
        out = condense_many([
            comparison("Glass Cannon", option("Amulet", 40, res_below=("Fire 65 % (missing 10)",),
                                               res_before={"Fire": 75}, res_after={"Fire": 65})),
            comparison("Safe Amulet", option("Amulet", 12)),
        ])
        by_name = self.rows_by_name(out)
        self.assertEqual(by_name["Glass Cannon"]["verdict"], "equip_breaks_res")
        self.assertGreater(by_name["Safe Amulet"]["score"], by_name["Glass Cannon"]["score"])
        self.assertTrue(by_name["Safe Amulet"]["bestInSlot"])

    def test_unmet_attributes_cannot_equip(self):
        out = condense_many([comparison("Heavy Bow", option("Weapon 1", 50, attrs_ok=False))])
        row = out["rows"][0]
        self.assertEqual(row["verdict"], "cannot_equip")
        self.assertFalse(row["bestInSlot"])
        self.assertEqual(row["missingAttributes"], {"Str": 12})

    def test_already_low_resistance_unchanged_is_not_penalised(self):
        # Low level: resistances are far below max before the swap too; only worsening counts.
        out = condense_many([
            comparison("Low Res Ring", option("Ring 1", 5, res_below=("Fire 10 % (missing 65)",),
                                              res_before={"Fire": 10}, res_after={"Fire": 10})),
            comparison("Worse Ring", option("Ring 1", 5, res_below=("Fire 0 % (missing 75)",),
                                            res_before={"Fire": 10}, res_after={"Fire": 0})),
        ])
        by_name = self.rows_by_name(out)
        self.assertEqual(by_name["Low Res Ring"]["verdict"], "equip")
        self.assertEqual(by_name["Low Res Ring"]["resWorsened"], {})
        self.assertEqual(by_name["Worse Ring"]["verdict"], "equip_breaks_res")
        self.assertTrue(by_name["Low Res Ring"]["bestInSlot"])

    def test_no_gain_keeps_current(self):
        out = condense_many([comparison("Same Ring", option("Ring 1", -3, ehp=-4))])
        self.assertEqual(out["rows"][0]["verdict"], "keep_current")
        self.assertFalse(out["rows"][0]["bestInSlot"])  # a worn item compared with itself is not "best in slot"

    def test_errors_and_jewels_listed_apart(self):
        out = condense_many([
            {"error": "PoB could not read the item (unknown base type)."},
            {"kind": "jewel", "item": {"name": "J", "base": "Emerald"}, "sockets_best_first": ["Socket near X: DPS +5 %"]},
            comparison("Ok Ring", option("Ring 2", 7)),
        ])
        self.assertEqual(len(out["errors"]), 1)
        self.assertEqual(out["jewels"][0]["best"], "Socket near X: DPS +5 %")
        self.assertEqual(out["count"], 3)


def raw_for(name, dmg):
    stats = {"TotalEHP": 1000, "Life": 500, "Str": 50, "Dex": 20, "Int": 10,
             "ReqStr": 0, "ReqDex": 0, "ReqInt": 0,
             "FireResist": 75, "MissingFireResist": 0, "ColdResist": 75, "MissingColdResist": 0,
             "LightningResist": 75, "MissingLightningResist": 0, "ChaosResist": 0, "MissingChaosResist": 0}
    return {"item": {"name": name, "base": "Ring", "rarity": "Rare"}, "mainSkill": "Skill",
            "before": {"stats": dict(stats), "dps": {"Skill": {"dps": 100}}},
            "options": [{"slot": "Ring 1", "replaces": {"name": "Old Ring"}, "stats": dict(stats),
                         "dps": {"Skill": {"dps": 100 + dmg}}}]}


class CompareMany(unittest.TestCase):
    def test_dedupes_and_calls_pob_once_per_unique_item(self):
        tb = Toolbox("pob", "build.xml", "chars/x")
        calls = []

        def fake_compare(pob_path, xml, text, slot, config=None):
            calls.append(text)
            return raw_for(text, 10)

        tb._with_chaos = lambda out: out  # skip the overview call: not under test here
        with mock.patch("poe2_assistant.tools.pob.compare_item", fake_compare):
            out = tb.compare_many(["Ring A", "Ring A", "Ring B"], "auto")
        self.assertEqual(calls, ["Ring A", "Ring B"])
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["duplicatesSkipped"], 1)
        self.assertEqual(len(out["rows"]), 2)


class CondenseRespec(unittest.TestCase):
    def test_plan_ids_pass_through(self):
        out = condense_respec({"respec": {
            "remove": [{"name": "Weak Branch", "points": 3, "ids": [11, 12, 13]}],
            "add": [{"name": "Strong Notable", "points": 3, "id": 42, "ids": [40, 41]}],
            "dpsPercent": 12.5, "ehpPercent": -1.0, "pointsLeftOver": 0}})
        s = out["respec_suggestion"]
        self.assertEqual(s["remove"], [{"name": "Weak Branch", "points": 3, "ids": [11, 12, 13]}])
        self.assertEqual(s["add"][0]["id"], 42)
        self.assertEqual(s["add"][0]["ids"], [40, 41])
        self.assertEqual(s["dpsPercent"], 12.5)


if __name__ == "__main__":
    unittest.main()
