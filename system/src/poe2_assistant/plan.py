"""Upgrade plan per character: an ordered list of planned upgrades.

Stored as plan.json in the character's folder. plan.md next to it is a readable copy that is
rewritten on every change (edit plan.json, not plan.md, if you change the plan by hand).

An entry can have a measurable target (a stat from the build overview and a target value);
the tool then checks the current build to see whether the target is reached.
"""
import datetime
import json
import os

PLAN_JSON = "plan.json"
PLAN_MD = "plan.md"
FIELDS = ("title", "slot", "reason", "gain", "stat", "target", "search_hints", "test_item")


class PlanError(ValueError):
    pass


class Plan:
    def __init__(self, folder: str):
        self.folder = folder
        self.path = os.path.join(folder, PLAN_JSON)
        self.entries: list[dict] = []
        self.next_id = 1
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.entries = d.get("entries", [])
            self.next_id = d.get("next_id", max((e["id"] for e in self.entries), default=0) + 1)

    def _find(self, entry_id: int) -> dict:
        for e in self.entries:
            if e["id"] == entry_id:
                return e
        raise PlanError(f"There is no plan entry #{entry_id}. Entries: {[e['id'] for e in self.entries] or 'none'}")

    def _move(self, entry: dict, position: int | None) -> None:
        if position is None:
            return
        self.entries.remove(entry)
        pos = min(max(int(position), 1), len(self.entries) + 1)
        self.entries.insert(pos - 1, entry)

    def add(self, title: str, position: int | None = None, item_in_slot: str | None = None, **fields) -> dict:
        if not title or not title.strip():
            raise PlanError("A plan entry needs a title.")
        entry = {"id": self.next_id, "title": title.strip(), "status": "open", "added": _today(),
                 "added_at": datetime.datetime.now().isoformat(timespec="minutes")}
        if item_in_slot:
            entry["item_in_slot"] = item_in_slot  # the item the entry means to replace
        entry.update({k: v for k, v in fields.items() if k in FIELDS and v not in (None, "", [])})
        self.next_id += 1
        self.entries.append(entry)
        self._move(entry, position)
        self.save()
        return entry

    def update(self, entry_id: int, position: int | None = None, status: str | None = None, **fields) -> dict:
        entry = self._find(entry_id)
        if status is not None:
            if status not in ("open", "done"):
                raise PlanError("status must be 'open' or 'done'.")
            entry["status"] = status
            if status == "done":
                entry["done"] = _today()
            else:
                entry.pop("done", None)
        for k, v in fields.items():
            if k in FIELDS and v is not None:
                if v in ("", []):
                    entry.pop(k, None)
                else:
                    entry[k] = v
        self._move(entry, position)
        self.save()
        return entry

    def set_calculation(self, entry_id: int, calculation: dict, item_in_slot: str | None) -> dict:
        """Result of comparing the entry's test item with the current build (replaces the old numbers)."""
        entry = self._find(entry_id)
        entry["calculation"] = calculation
        if item_in_slot:
            entry["item_in_slot"] = item_in_slot  # the item the calculation replaces
        self.save()
        return entry

    def remove(self, entry_id: int) -> dict:
        entry = self._find(entry_id)
        self.entries.remove(entry)
        self.save()
        return entry

    def save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"next_id": self.next_id, "entries": self.entries}, f, ensure_ascii=False, indent=1)
        with open(os.path.join(self.folder, PLAN_MD), "w", encoding="utf-8") as f:
            f.write(render_markdown(self.entries))


def progress(entry: dict, stats: dict) -> dict | None:
    """Current value of an entry's target stat, and whether the target is reached."""
    stat, target = entry.get("stat"), entry.get("target")
    if not stat or target is None:
        return None
    if stat not in stats:
        return {"error": f"Stat '{stat}' is not in the build overview."}
    current = stats[stat]
    return {"current": current, "target": target, "reached": current >= target}


WEAPON_SLOTS = ("Weapon 1", "Weapon 2")


def _snapshot_at_add(entry: dict, history: list[dict], calculated: bool = False) -> dict | None:
    """The build as it was when the entry was added (or, with calculated, when its numbers were last
    calculated). Older entries only have a date: then the first snapshot of that day (before later
    changes that day), or the last one before it."""
    at = ((entry.get("calculation") or {}).get("at") if calculated else None) or entry.get("added_at")
    if at:
        before = [h for h in history if h["at"] <= at]
        return before[-1]["snapshot"] if before else None
    day = entry.get("added") or ""
    same_day = [h for h in history if h["at"][:10] == day]
    if same_day:
        return same_day[0]["snapshot"]
    before = [h for h in history if h["at"][:10] < day]
    return before[-1]["snapshot"] if before else None


def checks(entry: dict, equipment: dict, stats: dict, history: list[dict]) -> list[dict]:
    """Reasons to look at an entry again, measured against the current build (empty if none).
    Each has a "kind" with its values (the UI words them) and an English "text"."""
    out = []
    snap = _snapshot_at_add(entry, history)
    slot = entry.get("slot")
    original = entry.get("item_in_slot") or (snap or {}).get("equipment", {}).get(slot) if slot else None
    if slot and original:
        # Dual wielding: the item counts as still there if it is in either weapon slot (hands can be swapped)
        where = WEAPON_SLOTS if slot in WEAPON_SLOTS else (slot,)
        still = any(equipment.get(s_) == original for s_ in where)
        if entry["status"] == "done" and still:
            out.append({"kind": "doneButStillThere", "slot": slot, "item": original,
                        "text": f"marked done, but {slot} still holds the item it was meant to replace: {original}"})
        if entry["status"] == "open" and not still:
            out.append({"kind": "itemReplaced", "slot": slot, "item": original, "now": equipment.get(slot),
                        "text": f"{original} is no longer in {slot} (now {equipment.get(slot) or 'empty'}): "
                                "already done, or check whether the entry is still needed"})
    prog = progress(entry, stats)
    if prog and "error" not in prog:
        if entry["status"] == "open" and prog["reached"]:
            out.append({"kind": "targetReached", "stat": entry["stat"], "current": prog["current"], "target": prog["target"],
                        "text": f"target reached ({entry['stat']} {prog['current']} of {prog['target']}): maybe mark it done"})
        if entry["status"] == "done" and not prog["reached"]:
            out.append({"kind": "targetNotReached", "stat": entry["stat"], "current": prog["current"], "target": prog["target"],
                        "text": f"marked done, but the target is not reached ({entry['stat']} {prog['current']} of {prog['target']})"})
    snap = _snapshot_at_add(entry, history, calculated=True)
    if entry["status"] == "open" and snap and history:
        now = history[-1]["snapshot"]
        changed = [k for k in ("level", "points") if snap.get(k) != now.get(k)]
        slots = [s_ for s_ in sorted(set(snap.get("equipment", {})) | set(now.get("equipment", {})))
                 if snap.get("equipment", {}).get(s_) != now.get("equipment", {}).get(s_)]
        if changed or slots:
            out.append({"kind": "buildChanged", "changed": changed, "slots": slots, "canRecalculate": bool(entry.get("test_item")),
                        "text": "the build has changed since the entry was added or calculated (" + ", ".join(changed + [f"{x} item" for x in slots])
                                + "): its gain and reason were calculated before; recalculate before acting on them"})
    return out


def render_markdown(entries: list[dict]) -> str:
    lines = ["# Upgrade plan", "", "Written by the assistant; change it by asking, or edit plan.json.", ""]
    open_entries = [e for e in entries if e["status"] == "open"]
    done = [e for e in entries if e["status"] == "done"]
    if not entries:
        lines.append("(empty)")
    for n, e in enumerate(open_entries, start=1):
        head = f"{n}. **{e['title']}**" + (f" ({e['slot']})" if e.get("slot") else "") + f" [#{e['id']}]"
        lines.append(head)
        c = e.get("calculation")
        if c:
            lines.append(f"   - Calculated {c['at'][:10]} with the test item: DPS {c['dpsPercent']:+.1f} %, EHP {c['ehpPercent']:+.1f} %")
        for label, key in (("Gain", "gain"), ("Why", "reason")):
            if e.get(key):
                lines.append(f"   - {label}{' (older)' if c and key == 'gain' else ''}: {e[key]}")
        if e.get("stat"):
            lines.append(f"   - Target: {e['stat']} >= {e['target']}")
        for h in e.get("search_hints") or []:
            lines.append(f"   - Search: {h}")
    if done:
        lines += ["", "## Done", ""]
        lines += [f"- ~~{e['title']}~~ ({e.get('done', '')}) [#{e['id']}]" for e in done]
    return "\n".join(lines) + "\n"


def _today() -> str:
    return datetime.date.today().isoformat()
