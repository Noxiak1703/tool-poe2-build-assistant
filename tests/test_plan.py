"""Tests for the upgrade plan and the weak spot check (no PoB, no OpenCode Go).

    python -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant.plan import Plan, PlanError, checks, progress  # noqa: E402
from poe2_assistant.tools import Toolbox, weak_spots  # noqa: E402


class PlanStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_saves_and_reloads(self):
        Plan(self.dir).add("Off-hand dagger", slot="Weapon 2", gain="+57 % DPS")
        p = Plan(self.dir)
        self.assertEqual([(e["id"], e["title"], e["slot"]) for e in p.entries], [(1, "Off-hand dagger", "Weapon 2")])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "plan.md")))

    def test_position_and_move(self):
        p = Plan(self.dir)
        p.add("A")
        p.add("B")
        p.add("C", position=1)
        self.assertEqual([e["title"] for e in p.entries], ["C", "A", "B"])
        p.update(1, position=3)  # A (id 1) to the end
        self.assertEqual([e["title"] for e in Plan(self.dir).entries], ["C", "B", "A"])

    def test_ids_are_not_reused_after_remove(self):
        p = Plan(self.dir)
        p.add("A")
        p.add("B")
        p.remove(2)
        self.assertEqual(Plan(self.dir).add("C")["id"], 3)

    def test_done_and_reopen(self):
        p = Plan(self.dir)
        p.add("A")
        self.assertIn("done", p.update(1, status="done"))
        with open(os.path.join(self.dir, "plan.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("~~A~~", md)
        self.assertNotIn("done", p.update(1, status="open"))

    def test_empty_value_removes_field(self):
        p = Plan(self.dir)
        p.add("A", reason="old")
        self.assertNotIn("reason", p.update(1, reason=""))

    def test_errors(self):
        p = Plan(self.dir)
        with self.assertRaises(PlanError):
            p.add("  ")
        with self.assertRaises(PlanError):
            p.update(9, status="done")
        p.add("A")
        with self.assertRaises(PlanError):
            p.update(1, status="later")


class Progress(unittest.TestCase):
    def test_reached_and_not_reached(self):
        e = {"stat": "ColdResist", "target": 75}
        self.assertEqual(progress(e, {"ColdResist": 67}), {"current": 67, "target": 75, "reached": False})
        self.assertTrue(progress(e, {"ColdResist": 75})["reached"])

    def test_without_target(self):
        self.assertIsNone(progress({"title": "x"}, {}))

    def test_unknown_stat(self):
        self.assertIn("error", progress({"stat": "Nope", "target": 1}, {}))


OVERVIEW = {
    "level": 64,
    "stats": {"FireResist": 75, "ColdResist": 67, "LightningResist": 74, "ChaosResist": 0,
              "MissingFireResist": 0, "MissingColdResist": 8, "MissingLightningResist": 1, "MissingChaosResist": 75,
              "Str": 96, "Dex": 97, "Int": 40, "ReqStr": 0, "ReqDex": 60, "ReqInt": 44, "Life": 2104},
    "equipment": [
        {"slot": "Body Armour", "item": {"name": "Coat", "baseLevel": 15}},
        {"slot": "Helmet", "item": {"name": "Hood", "baseLevel": 33}},
        {"slot": "Charm 1", "item": {"name": "Charm", "baseLevel": 1}},
        {"slot": "Ring 2", "item": {"name": "Ruby Ring", "baseLevel": 8}},
    ],
    "emptySlots": ["Belt"],
    "main_damage_skill_dps": 3036.5,
}


class WeakSpots(unittest.TestCase):
    def test_facts(self):
        w = weak_spots(OVERVIEW)
        self.assertEqual(w["elemental_resistances_below_max"], ["Cold 67 % (missing 8)", "Lightning 74 % (missing 1)"])
        self.assertEqual(w["chaos_resistance"], "0 % (max 75 %)")
        self.assertEqual(w["missing_attributes"], {"Int": 4})
        self.assertEqual(w["empty_slots"], ["Belt"])
        # Only weapons and armour (no charms, no jewellery); oldest base first
        bases = w["weapons_and_armour_with_lowest_base_level"]
        self.assertEqual(bases[0], "Body Armour: Coat (base level 15, 49 below character level)")
        self.assertEqual(len(bases), 2)
        self.assertEqual(w["trade_search_limits"]["max_level_requirement"], 64)


class PlanTools(unittest.TestCase):
    """The plan tools through the Toolbox, with a fixed overview instead of PoB."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.box = Toolbox("unused", os.path.join(self.tmp.name, "build.xml"), self.tmp.name)
        self.box._overview = OVERVIEW

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, name, **args):
        return json.loads(self.box.run(name, args))

    def test_add_with_target_shows_progress(self):
        out = self.run_tool("add_plan_entry", title="Cold res to max", stat="ColdResist", target=75)
        self.assertEqual(out["plan"]["open"][0]["progress"], {"current": 67, "target": 75, "reached": False})

    def test_main_skill_dps_target(self):
        out = self.run_tool("add_plan_entry", title="4k DPS", stat="MainSkillDPS", target=4000)
        self.assertEqual(out["plan"]["open"][0]["progress"], {"current": 3036.5, "target": 4000, "reached": False})

    def test_percentage_as_target_is_rejected(self):
        # "+14.1 % DPS" passed as target 14.1 would count as reached at once
        out = self.run_tool("add_plan_entry", title="Hit and Run", stat="MainSkillDPS", target=14.1)
        self.assertIn("Target already reached", out["error"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "plan.json")))

    def test_changing_target_is_checked_against_stored_stat(self):
        self.run_tool("add_plan_entry", title="Cold", stat="ColdResist", target=75)
        self.assertIn("Target already reached", self.run_tool("update_plan_entry", id=1, target=60)["error"])
        self.assertEqual(self.run_tool("update_plan_entry", id=1, target=76)["updated"]["target"], 76)

    def test_unknown_stat_is_rejected(self):
        out = self.run_tool("add_plan_entry", title="x", stat="Damage", target=1)
        self.assertIn("Unknown stat", out["error"])

    def test_stat_needs_target(self):
        self.assertIn("needs a target", self.run_tool("add_plan_entry", title="x", stat="Life")["error"])

    def test_done_moves_to_done_list(self):
        self.run_tool("add_plan_entry", title="A")
        out = self.run_tool("update_plan_entry", id=1, status="done")
        self.assertEqual([e["title"] for e in out["plan"]["done"]], ["A"])
        self.assertEqual(out["plan"]["open"], [])


class PlanChecks(unittest.TestCase):
    HIST = [
        {"at": "2026-12-19T13:29", "snapshot": {"level": 64, "points": 70, "equipment": {
            "Weapon 1": "Apocalypse Etcher", "Weapon 2": "Ghoul Skewer", "Ring 1": "Storm Twirl"}}},
        {"at": "2026-12-19T22:22", "snapshot": {"level": 64, "points": 70, "equipment": {
            "Weapon 1": "Empyrean Needle", "Weapon 2": "Beast Barb", "Ring 1": "Storm Twirl"}}},
    ]

    def test_swapped_hands_do_not_count_as_still_there(self):
        e = {"id": 1, "status": "done", "slot": "Weapon 2", "added": "2026-12-19"}
        eq = {"Weapon 1": "Empyrean Needle", "Weapon 2": "Beast Barb"}
        self.assertEqual(checks(e, eq, {}, self.HIST), [])

    def test_done_but_item_still_equipped(self):
        e = {"id": 1, "status": "done", "slot": "Ring 1", "added": "2026-12-19"}
        c = checks(e, {"Ring 1": "Storm Twirl"}, {}, self.HIST)
        self.assertEqual(c[0]["kind"], "doneButStillThere")

    def test_open_entry_after_build_change(self):
        e = {"id": 3, "status": "open", "slot": "Ring 1", "added": "2026-12-19", "stat": "ColdResist", "target": 75}
        c = checks(e, {"Ring 1": "Storm Twirl"}, {"ColdResist": 75}, self.HIST)
        kinds = [x["kind"] for x in c]
        self.assertIn("targetReached", kinds)
        self.assertIn("buildChanged", kinds)
        self.assertEqual(c[-1]["slots"], ["Weapon 1", "Weapon 2"])

    def test_recalculated_entry_is_measured_from_its_calculation(self):
        e = {"id": 3, "status": "open", "slot": "Ring 1", "added": "2026-12-19",
             "calculation": {"at": "2026-12-19T23:00"}}
        self.assertEqual(checks(e, {"Ring 1": "Storm Twirl"}, {}, self.HIST), [])

    def test_set_calculation_stores_result_and_item(self):
        with tempfile.TemporaryDirectory() as d:
            p = Plan(d)
            p.add("Ring", slot="Ring 1", test_item="Rarity: Rare\nX\nPearl Ring")
            p.set_calculation(1, {"at": "2026-12-20T12:00", "dpsPercent": -6.0, "ehpPercent": 3.8}, "Storm Twirl")
            e = Plan(d).entries[0]
            self.assertEqual(e["calculation"]["dpsPercent"], -6.0)
            self.assertEqual(e["item_in_slot"], "Storm Twirl")
            self.assertIn("Calculated 2026-12-20", open(os.path.join(d, "plan.md"), encoding="utf-8").read())


class ChaosInEndgame(unittest.TestCase):
    def ov(self, penalty=None, chaos=5, hits=(2200, 2100)):
        cfg = [{"label": "Is the enemy a Boss?", "value": "Pinnacle"}]
        if penalty:
            cfg.append({"label": "Elemental Resistance penalty", "value": penalty})
        return {"level": 70, "config": cfg, "stats": {"ChaosResist": chaos, "MissingChaosResist": 75 - chaos,
                "PhysicalMaximumHitTaken": hits[0], "ChaosMaximumHitTaken": hits[1]}}

    def test_endgame_by_default_and_act_penalty_is_not(self):
        self.assertIn("chaos_resistance_endgame", weak_spots(self.ov()))
        self.assertNotIn("chaos_resistance_endgame", weak_spots(self.ov("Act 5 (-40%)")))

    def test_lowest_max_hit_is_flagged(self):
        w = weak_spots(self.ov())["chaos_resistance_endgame"]
        self.assertTrue(w["chaos_max_hit_is_the_lowest_of_all_types"])
        self.assertIn("Chaos Resistance", weak_spots(self.ov())["trade_search_limits"]["note"])

    def test_no_target_at_max(self):
        self.assertNotIn("chaos_resistance_endgame", weak_spots(self.ov(chaos=75)))


if __name__ == "__main__":
    unittest.main()
