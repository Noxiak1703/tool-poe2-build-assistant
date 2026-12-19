"""Tests ohne PoB und ohne Ollama: Item-Erkennung und Verdichtung der PoB-Ergebnisse.

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistent.agent import items_herausloesen  # noqa: E402
from poe2_assistent.werkzeuge import verdichte_vergleich  # noqa: E402

DOLCH = """Item Class: Daggers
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


class ItemsHerausloesen(unittest.TestCase):
    def test_frage_vor_item(self):
        frage, items = items_herausloesen("Lohnt sich der?\n" + DOLCH)
        self.assertEqual(frage, "Lohnt sich der?")
        self.assertEqual(items, [DOLCH])

    def test_zwei_items_ohne_item_class(self):
        _, items = items_herausloesen(DOLCH + "\n" + RING)
        self.assertEqual(items, [DOLCH, RING])

    def test_leerzeile_beendet_item(self):
        frage, items = items_herausloesen(DOLCH + "\n\nUnd für Slot 2?")
        self.assertEqual(items, [DOLCH])
        self.assertEqual(frage, "Und für Slot 2?")

    def test_ohne_item(self):
        self.assertEqual(items_herausloesen("Wie ist mein Build?"), ("Wie ist mein Build?", []))


def _stats(**kw):
    s = {"Life": 1000, "Str": 50, "Dex": 80, "Int": 40, "ReqStr": 0, "ReqDex": 60, "ReqInt": 0,
         "FireResist": 75, "ColdResist": 60, "LightningResist": 75, "ChaosResist": 0,
         "MissingFireResist": 0, "MissingColdResist": 15, "MissingLightningResist": 0, "MissingChaosResist": 75}
    s.update(kw)
    return s


class VerdichteVergleich(unittest.TestCase):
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

    def test_hauptskill_ohne_schaden_wird_ersetzt(self):
        # "Buff" macht keinen Schaden, also zählt der stärkste Schadensskill
        self.assertEqual(verdichte_vergleich(self.r)["hauptskill"], "Stab")

    def test_beste_option_zuerst(self):
        out = verdichte_vergleich(self.r)
        self.assertEqual([o["slot"] for o in out["optionen"]], ["Weapon 2", "Weapon 1"])
        self.assertEqual(out["optionen"][0]["hauptskill_schaden_prozent"], 20.0)

    def test_fehlende_attribute(self):
        best = verdichte_vergleich(self.r)["optionen"][0]
        self.assertFalse(best["alle_attribut_anforderungen_erfuellt"])
        self.assertEqual(best["fehlende_attribute"], {"Dex": 5})

    def test_resistenzen_immer_mit_vorher_nachher(self):
        res = verdichte_vergleich(self.r)["optionen"][1]["resistenzen"]
        self.assertEqual(res["Cold"], {"vorher": 60, "nachher": 60})

    def test_resistenzen_unter_maximum(self):
        opt = verdichte_vergleich(self.r)["optionen"][0]
        self.assertEqual(opt["resistenzen_unter_maximum_nachher"], ["Cold 60 % (fehlen 15)", "Chaos 0 % (fehlen 75)"])
        self.assertNotIn("MissingColdResist", opt["andere_werte_geaendert"])

    def test_fehler_wird_durchgereicht(self):
        self.assertEqual(verdichte_vergleich({"error": "kaputt"}), {"error": "kaputt"})


if __name__ == "__main__":
    unittest.main()
