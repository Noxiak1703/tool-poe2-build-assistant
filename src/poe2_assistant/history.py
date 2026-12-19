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
    gems = {}
    for g in ov.get("skills") or []:
        for gem in g.get("gems") or []:
            gems[gem["name"]] = max(gem.get("level") or 0, gems.get(gem["name"], 0))
    return {
        "level": ov.get("level"), "points": ov.get("points"),
        "mainSkill": ov.get("main_damage_skill"), "dps": ov.get("main_damage_skill_dps"),
        "stats": {k: s.get(k) for k in STATS},
        "equipment": {e["slot"]: e["item"]["name"] for e in ov.get("equipment") or []
                      if not e["slot"].startswith(("Flask", "Charm"))},
        "gems": gems,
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
        return False
    changes = diff(last["snapshot"], snap) if last else []
    if last and not changes:
        last["buildTime"] = build_mtime  # same build, newer file: just remember it
    else:
        entries.append({"at": datetime.datetime.now().isoformat(timespec="minutes"), "buildTime": build_mtime,
                        "snapshot": snap, "changes": changes})
    with open(os.path.join(folder, HISTORY), "w", encoding="utf-8") as f:
        json.dump(entries[-KEEP:], f, ensure_ascii=False, indent=1)
    return True
