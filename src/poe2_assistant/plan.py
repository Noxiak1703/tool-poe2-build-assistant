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
FIELDS = ("title", "slot", "reason", "gain", "stat", "target", "search_hints")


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

    def add(self, title: str, position: int | None = None, **fields) -> dict:
        if not title or not title.strip():
            raise PlanError("A plan entry needs a title.")
        entry = {"id": self.next_id, "title": title.strip(), "status": "open", "added": _today()}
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


def render_markdown(entries: list[dict]) -> str:
    lines = ["# Upgrade plan", "", "Written by the assistant; change it by asking, or edit plan.json.", ""]
    open_entries = [e for e in entries if e["status"] == "open"]
    done = [e for e in entries if e["status"] == "done"]
    if not entries:
        lines.append("(empty)")
    for n, e in enumerate(open_entries, start=1):
        head = f"{n}. **{e['title']}**" + (f" ({e['slot']})" if e.get("slot") else "") + f" [#{e['id']}]"
        lines.append(head)
        for label, key in (("Gain", "gain"), ("Why", "reason")):
            if e.get(key):
                lines.append(f"   - {label}: {e[key]}")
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
