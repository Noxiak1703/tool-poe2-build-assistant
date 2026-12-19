"""History of a character's build: a snapshot whenever the build file has changed (e.g. after an import),
with what changed compared to the previous snapshot. Stored as history.json in the character folder."""
import datetime
import json
import os

HISTORY = "history.json"
KEEP = 200
STATS = ("Life", "TotalEHP", "Mana", "Spirit", "FireResist", "ColdResist", "LightningResist", "ChaosResist", "Str", "Dex", "Int")


def snapshot(ov: dict) -> dict:
    s = ov.get("stats") or {}
    gems, quality = {}, {}
    for g in ov.get("skills") or []:
        for gem in g.get("gems") or []:
            gems[gem["name"]] = max(gem.get("level") or 0, gems.get(gem["name"], 0))
            if gem.get("quality") is not None:
                quality[gem["name"]] = max(gem.get("quality") or 0, quality.get(gem["name"], 0))
    items = {e["slot"]: e["item"] for e in ov.get("equipment") or [] if not e["slot"].startswith(("Flask", "Charm"))}
    return {
        "level": ov.get("level"), "points": ov.get("points"),
        "mainSkill": ov.get("main_damage_skill"), "dps": ov.get("main_damage_skill_dps"),
        "stats": {k: s.get(k) for k in STATS},
        "equipment": {e["slot"]: e["item"]["name"] for e in ov.get("equipment") or []
                      if not e["slot"].startswith(("Flask", "Charm"))},
        "gems": gems,
        "gemQuality": quality,
        # quality and weapon damage per slot: they change without the item name changing
        "itemQuality": {slot: it.get("quality") for slot, it in items.items() if it.get("quality") is not None},
        "weaponDps": {slot: {"physical": it.get("physicalDps"), "total": it.get("totalDps")}
                      for slot, it in items.items() if it.get("physicalDps") is not None or it.get("totalDps") is not None},
    }


def diff(a: dict, b: dict) -> list[dict]:
    """Structured changes (the UI words them in its language)."""
    out = []
    if a.get("level") != b.get("level"):
        out.append({"kind": "level", "from": a.get("level"), "to": b.get("level")})
    if a.get("points") != b.get("points") and a.get("points") is not None and b.get("points") is not None:
        out.append({"kind": "points", "diff": b["points"] - a["points"]})
    for slot in sorted(set(a.get("equipment", {})) | set(b.get("equipment", {}))):
        x, y = a.get("equipment", {}).get(slot), b.get("equipment", {}).get(slot)
        if x != y:
            out.append({"kind": "item", "slot": slot, "from": x, "to": y})
    names = set(a.get("gems", {})) | set(b.get("gems", {}))
    # Snapshots taken over from another tool may list only active skill gems: compare just those
    for partial in (a, b):
        if partial.get("activeGemsOnly"):
            names &= set(partial.get("gems", {}))
    for name in sorted(names):
        x, y = a.get("gems", {}).get(name), b.get("gems", {}).get(name)
        if x != y:
            out.append({"kind": "gem", "name": name, "from": x, "to": y})
    def moved(x, y):  # differences below 0.5 are rounding, not a change
        return x is not None and y is not None and abs(y - x) >= 0.5

    # Quality and weapon damage: only compared when both snapshots have them (older ones do not)
    if "gemQuality" in a and "gemQuality" in b:
        for name in sorted(set(a["gemQuality"]) & set(b["gemQuality"])):
            x, y = a["gemQuality"][name], b["gemQuality"][name]
            if x != y:
                out.append({"kind": "gemQuality", "name": name, "from": x, "to": y})
    if "itemQuality" in a and "itemQuality" in b:
        for slot in sorted(set(a["itemQuality"]) & set(b["itemQuality"])):
            x, y = a["itemQuality"][slot], b["itemQuality"][slot]
            if x != y and a.get("equipment", {}).get(slot) == b.get("equipment", {}).get(slot):
                out.append({"kind": "itemQuality", "slot": slot, "from": x, "to": y})
    if "weaponDps" in a and "weaponDps" in b:
        for slot in sorted(set(a["weaponDps"]) & set(b["weaponDps"])):
            if a.get("equipment", {}).get(slot) != b.get("equipment", {}).get(slot):
                continue  # a new weapon is reported as an item change
            x, y = a["weaponDps"][slot].get("physical"), b["weaponDps"][slot].get("physical")
            if moved(x, y):
                out.append({"kind": "weaponDps", "slot": slot, "from": x, "to": y})

    if moved(a.get("dps"), b.get("dps")):
        out.append({"kind": "stat", "key": "dps", "skill": b.get("mainSkill"), "from": a.get("dps"), "to": b.get("dps")})
    for k in STATS:
        x, y = a.get("stats", {}).get(k), b.get("stats", {}).get(k)
        if moved(x, y):  # a value one snapshot does not have is not a change either
            out.append({"kind": "stat", "key": k, "from": x, "to": y})
    return out


def load(folder: str) -> list[dict]:
    p = os.path.join(folder, HISTORY)
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def record(folder: str, ov: dict, build_mtime: float) -> bool:
    """Adds a snapshot if the build file is newer than the last recorded one and something changed."""
    if "error" in ov:
        return False
    entries = load(folder)
    snap = snapshot(ov)
    last = entries[-1] if entries else None
    if last and last.get("buildTime", 0) >= build_mtime:
        # Same build as the last snapshot: fill in fields that older versions did not record yet
        # (quality, weapon damage), so the next change can be compared on them
        missing = [k for k in ("gemQuality", "itemQuality", "weaponDps") if k not in last["snapshot"]]
        if not missing:
            return False
        for k in missing:
            last["snapshot"][k] = snap[k]
        with open(os.path.join(folder, HISTORY), "w", encoding="utf-8") as f:
            json.dump(entries[-KEEP:], f, ensure_ascii=False, indent=1)
        return True
    changes = diff(last["snapshot"], snap) if last else []
    if last and not changes:
        last["buildTime"] = build_mtime  # same build, newer file: just remember it
    else:
        entries.append({"at": datetime.datetime.now().isoformat(timespec="minutes"), "buildTime": build_mtime,
                        "snapshot": snap, "changes": changes})
    with open(os.path.join(folder, HISTORY), "w", encoding="utf-8") as f:
        json.dump(entries[-KEEP:], f, ensure_ascii=False, indent=1)
    return True
