"""Stage 0 of the inventory scanner: locating the item list in a character API response.

    python -m unittest discover -s tests
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import inventory  # noqa: E402


def item(inv, **kw):
    d = {"inventoryId": inv, "name": "X", "typeLine": "Ring", "rarity": "Rare", "itemLevel": 70,
         "explicitMods": ["+40 to maximum Life"]}
    d.update(kw)
    return d


class Summarize(unittest.TestCase):
    def test_items_inside_character(self):
        body = json.dumps({"character": {"name": "Test", "level": 80, "class": "Witch", "items": [
            item("Body"), item("Body"), item("Weapon1"), item("MainInventory"), item("MainInventory")]}})
        s = inventory.summarize(body)
        self.assertTrue(s["itemsFound"])
        self.assertEqual(s["itemsPath"], "character.items")
        self.assertEqual(s["total"], 5)
        self.assertEqual(s["byInventory"], {"Body": 2, "MainInventory": 2, "Weapon1": 1})
        self.assertIn("explicitMods", s["fields"])
        self.assertEqual(s["characterLists"], {"items": 5})
        self.assertEqual(s["samples"]["MainInventory"]["inventoryId"], "MainInventory")
        self.assertEqual(s["character"]["name"], "Test")

    def test_items_at_top_level(self):
        body = json.dumps({"character": {"name": "Test"}, "items": [item("Body"), item("Flask")]})
        s = inventory.summarize(body)
        self.assertTrue(s["itemsFound"])
        self.assertEqual(s["itemsPath"], "items")
        self.assertEqual(s["byInventory"], {"Body": 1, "Flask": 1})

    def test_largest_list_wins_over_smaller_lookalike(self):
        body = json.dumps({"character": {"name": "T", "items": [item("Body")]},
                           "items": [item("Body"), item("Body"), item("MainInventory")]})
        s = inventory.summarize(body)
        self.assertEqual(s["total"], 3)

    def test_no_items(self):
        s = inventory.summarize(json.dumps({"character": {"name": "T", "level": 1}}))
        self.assertFalse(s["itemsFound"])
        self.assertEqual(s["total"], 0)

    def test_invalid_json(self):
        self.assertFalse(inventory.summarize("not json")["itemsFound"])

    def test_item_without_inventory_id(self):
        body = json.dumps({"character": {"items": [{"typeLine": "Ring", "itemLevel": 5}]}})
        s = inventory.summarize(body)
        self.assertEqual(s["byInventory"], {"(no inventoryId)": 1})


if __name__ == "__main__":
    unittest.main()
