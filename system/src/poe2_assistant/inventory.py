"""What the PoE API character response carries besides the equipped items.

The character import (importer.py) feeds the whole JSON to Path of Building and then deletes it.
PoB imports the equipped items (and the weapon swap); anything else it ignores is lost. Before
building an inventory scanner on top of that response, this module answers, from one fresh fetch:

- is there an item list in the response at all, and where (character.items, top-level items, ...)?
- how many items, grouped by inventoryId ("Body" = equipped, weapon swap, "MainInventory", ...)?
- which fields does an item have (internal in PoB, the API may use different names)?

Only a summary is produced: counts, field names, and for one item per location a few harmless
fields (name, rarity, item level, grid position). No credentials, no character data beyond that.
"""
import json

# Fields worth showing for the sample item of each location (when present)
SAMPLE_FIELDS = ("inventoryId", "name", "typeLine", "baseType", "rarity", "itemLevel",
                 "x", "y", "w", "h", "identified", "corrupted", "frameType", "ilvl", "reqLevel")


def find_items(data) -> tuple[str, list] | tuple[None, list]:
    """Locates the item list in a character response of unknown exact shape.

    Walks nested JSON and collects lists of dicts that look like items (an inventoryId, a typeLine
    or an itemLevel on the first entries). Returns (path, items) of the largest such list,
    preferring paths that mention "item"; (None, []) when the response carries no items.
    """
    candidates: list[tuple[str, list]] = []

    def walk(node, path):
        if isinstance(node, list):
            if node and all(isinstance(x, dict) for x in node) and any(
                    ("inventoryId" in x or "typeLine" in x or "itemLevel" in x) for x in node[:5]):
                candidates.append((path, node))
            for i, x in enumerate(node[:1]):  # first element only: item lists are leaves here
                walk(x, f"{path}[{i}]")
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else str(k))

    walk(data, "")
    if not candidates:
        return None, []

    def rank(c):
        return (len(c[1]), "item" in c[0].lower())

    path, items = max(candidates, key=rank)
    return path, items


def summarize(body: str) -> dict:
    """Summary of the item list in a character API response (JSON text)."""
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return {"itemsFound": False, "error": "The API response was not valid JSON."}
    path, items = find_items(data)
    if path is None:
        return {"itemsFound": False, "total": 0, "byInventory": {},
                "error": "No item list found in the character response."}
    by_inventory: dict[str, int] = {}
    fields: set[str] = set()
    samples: dict[str, dict] = {}
    for it in items:
        loc = str(it.get("inventoryId") or it.get("inventory_id") or "(no inventoryId)")
        by_inventory[loc] = by_inventory.get(loc, 0) + 1
        fields.update(it.keys())
        if loc not in samples:
            samples[loc] = {k: it[k] for k in SAMPLE_FIELDS if k in it}
    char = data.get("character") if isinstance(data, dict) else None
    lists = {k: len(v) for k, v in char.items() if isinstance(v, list)} if isinstance(char, dict) else {}
    return {
        "itemsFound": True,
        "character": {"name": char.get("name"), "level": char.get("level"), "class": char.get("class")}
        if isinstance(char, dict) else None,
        "characterLists": lists,  # every list in the response (equipment, skills, jewels, ...): absence is the finding
        "itemsPath": path,
        "total": len(items),
        "byInventory": dict(sorted(by_inventory.items())),
        "fields": sorted(fields),
        "samples": samples,
    }
