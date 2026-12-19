"""Tools the language model can call. The numbers always come from PoB.

Results are condensed (changes only, facts precomputed) so the model reads them reliably.
"""
import json

from . import pob

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "build_overview",
            "description": "Returns class, level, stats (life, EHP, resistances, attributes), damage per skill, "
                           "equipped items and skill gems of the current character, calculated by Path of Building.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_item",
            "description": "Equips an item the user pasted in Path of Building as a trial and returns how damage, life, "
                           "EHP, resistances and attributes change compared to the current item. "
                           "For rings and one-handed weapons both slots are checked.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_nr": {"type": "integer", "description": "Number of the pasted item, e.g. 1 for [Item 1]"},
                    "slot": {"type": "string",
                             "description": "Only set this if the user explicitly names a slot "
                                            "('Weapon 1', 'Ring 2', 'Helmet' ...). Otherwise leave it out: "
                                            "then all matching slots are compared."},
                },
                "required": ["item_nr"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "suggest_passives",
            "description": "Calculates in Path of Building which unallocated passive nodes within reach give the most "
                           "damage per point and the most effective HP (EHP) per point, including the points needed for "
                           "the path to them. Use it for questions like 'where should I put my next points?'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_points": {"type": "integer",
                                   "description": "Maximum number of points per suggestion including the path "
                                                  "(default 4; the user's available points if they mention them)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_passive",
            "description": "Calculates in Path of Building what one passive node does for this character. For an "
                           "unallocated node: the gain when allocating it including its path. For an allocated node: "
                           "the loss when removing it (respec), including nodes that are only connected through it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Exact node name as in the passive tree, e.g. 'Moment of Truth'"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gem_options",
            "description": "Calculates in Path of Building how much each current support gem of a skill is worth, which "
                           "other support gems would add the most damage, and the best swap for the weakest support. "
                           "Takes about half a minute.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string",
                              "description": "Skill gem name, e.g. 'Blade of Night'. Leave out for the main damage skill."},
                },
            },
        },
    },
]

# Smaller changes are rounding noise
MIN_DELTA = 0.05
RES = ("FireResist", "ColdResist", "LightningResist", "ChaosResist")


def _stat_changes(before: dict, after: dict) -> dict:
    res = {}
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(b - a) >= MIN_DELTA:
            res[k] = {"before": a, "after": b, "diff": round(b - a, 1)}
    return res


def _dps_changes(before: dict, after: dict) -> dict:
    res = {}
    for skill in sorted(set(before) | set(after)):
        a = before.get(skill, {}).get("dps", 0)
        b = after.get(skill, {}).get("dps", 0)
        res[skill] = {"before": a, "after": b, "percent": round((b / a - 1) * 100, 1) if a else None}
    return res


def main_damage_skill(selected: str | None, dps: dict) -> str | None:
    """The skill whose damage counts. If the skill selected in PoB deals no damage (e.g. a buff),
    the strongest damage skill is used instead."""
    if selected in dps or not dps:
        return selected
    return max(dps, key=lambda s: dps[s]["dps"])


def condense_overview(r: dict) -> dict:
    if "error" in r:
        return r
    out = dict(r)
    main = main_damage_skill(r.get("mainSkill"), r.get("dps") or {})
    out.pop("mainSkill", None)
    out["main_damage_skill"] = main
    out["main_damage_skill_dps"] = (r.get("dps") or {}).get(main, {}).get("dps")
    if main != r.get("mainSkill"):
        out["skill_selected_in_pob_deals_no_damage"] = r.get("mainSkill")
    return out


def condense_comparison(r: dict) -> dict:
    if "error" in r:
        return r
    before = r["before"]
    main = main_damage_skill(r.get("mainSkill"), before["dps"])
    out = {
        "item": r["item"],
        "main_skill": main,
        "requirements": r.get("requirements"),
        "attributes_now": {k: before["stats"].get(k) for k in ("Str", "Dex", "Int")},
        "lines_not_calculated": r.get("unsupportedLines") or [],
        "options": [],
    }
    for o in r["options"]:
        if "error" in o:
            out["options"].append(o)
            continue
        after = o["stats"]
        stats = _stat_changes(before["stats"], after)
        for k in RES:  # resistances are listed separately, always with before/after
            stats.pop(k, None)
            stats.pop("Missing" + k, None)
        below_max = [f"{k.removesuffix('Resist')} {after.get(k)} % (missing {after.get('Missing' + k)})"
                     for k in RES if (after.get("Missing" + k) or 0) > 0]
        missing_attr = {a: after.get("Req" + a, 0) - after.get(a, 0) for a in ("Str", "Dex", "Int")
                        if (after.get("Req" + a) or 0) > (after.get(a) or 0)}
        damage = _dps_changes(before["dps"], o["dps"])
        m = damage.get(main)
        out["options"].append({
            "slot": o["slot"],
            "replaces": o["replaces"],
            "all_attribute_requirements_met": not missing_attr,
            "missing_attributes": missing_attr,
            "main_skill_damage_percent": m["percent"] if m else None,
            # Ready-made text, because models tend to swap before and after
            "main_skill_damage_summary": (f"{main}: {m['before']} -> {m['after']} DPS ({m['percent']:+.1f} %)"
                                          if m and m["percent"] is not None else None),
            "damage": damage,
            "other_stats_changed": stats,
            "resistances": {k.removesuffix("Resist"): {"before": before["stats"].get(k), "after": after.get(k)}
                            for k in RES},
            "resistances_below_max_after": below_max,
        })
    # Best option first (by main skill damage)
    out["options"].sort(key=lambda o: -(o.get("main_skill_damage_percent") or 0))
    return out


def _passive_entry(n: dict) -> dict:
    pts = n["points"]
    out = {
        # Ready-made text, so the model does not mix up totals and per-point values
        "summary": f"{n['name']} ({n['type']}, {pts} point{'s' if pts != 1 else ''}): "
                   f"DPS {n['dpsPercent']:+.1f} %, EHP {n['ehpPercent']:+.1f} %",
        "stats": n.get("stats") or [],
        "dps_percent_per_point": n["dpsPercentPerPoint"],
        "ehp_percent_per_point": n["ehpPercentPerPoint"],
        "changes": n.get("change") or {},
    }
    if n.get("via"):
        out["path_through"] = n["via"]
    if n.get("attributeNodesOnPath"):
        out["attribute_nodes_on_path"] = n["attributeNodesOnPath"]
    return out


def condense_passives(r: dict) -> dict:
    if "error" in r:
        return r
    return {
        "main_skill": r.get("mainSkill"),
        "max_points_per_suggestion": r.get("maxPoints"),
        "best_for_damage": [_passive_entry(n) for n in r.get("bestForDamage") or []],
        "best_for_defence": [_passive_entry(n) for n in r.get("bestForDefence") or []],
        "note": r.get("note"),
    }


def condense_passive_node(r: dict) -> dict:
    if "error" in r:
        return r
    n = r["node"]
    if not n.get("allocated"):
        return {"main_skill": r.get("mainSkill"), "allocated": False, **_passive_entry(n), "note": r.get("note")}
    pts = n["pointsFreedIfRemoved"]
    return {
        "main_skill": r.get("mainSkill"),
        "allocated": True,
        "summary": f"Removing {n['name']} frees {pts} point{'s' if pts != 1 else ''}: "
                   f"DPS {n['dpsPercentIfRemoved']:+.1f} %, EHP {n['ehpPercentIfRemoved']:+.1f} %",
        "stats": n.get("stats") or [],
        "changes_if_removed": n.get("changeIfRemoved") or {},
    }


def condense_gems(r: dict) -> dict:
    if "error" in r:
        return r

    def add_line(c: dict) -> str:
        line = f"{c['name']} (tier {c['tier']}): DPS {c['dpsPercentIfAdded']:+.1f} % if added (needs a free support socket)"
        if c.get("replacesSameFamily"):
            line += f"; same gem family as {c['replacesSameFamily']}, so it would replace it"
        if c.get("usedInOtherSkills"):
            line += f"; already used in: {', '.join(c['usedInOtherSkills'])}"
        return line

    return {
        "skill": r.get("skill"),
        "dps": r.get("dps"),
        "current_supports": [f"{s['name']}: worth {-s['dpsPercentIfRemoved']:.1f} % DPS (lost if removed)"
                             for s in r.get("currentSupports") or []],
        "best_swaps": [f"Replace {s['remove']} with {s['add']} (tier {s['tier']}): DPS {s['dpsPercent']:+.1f} %"
                       for s in r.get("bestSwaps") or [] if s["dpsPercent"] > 0],  # swaps that lose damage are no option
        "best_to_add": [add_line(c) for c in r.get("bestToAdd") or []],
        "unverified_availability": [f"{c['name']}: DPS {c['dpsPercentIfAdded']:+.1f} % if added"
                                    for c in r.get("unverifiedAvailability") or []],
        "note": "Gems in unverified_availability have no gem tier in PoB's data. Some no longer exist in the live game "
                "(e.g. 'Bleed I-IV'), others are lineage supports that only drop. Never recommend them as a plain option: "
                "the player must first check that the gem appears in the in-game Gemcutting window or on the trade site.",
    }


class Toolbox:
    def __init__(self, pob_path: str, build_xml: str):
        self.pob_path = pob_path
        self.build_xml = build_xml
        self.items: list[str] = []  # item texts as the user pasted them
        self._overview = None

    def add_item(self, text: str) -> int:
        self.items.append(text)
        return len(self.items)

    def run(self, name: str, args: dict) -> str:
        try:
            if name == "build_overview":
                if self._overview is None:
                    self._overview = condense_overview(pob.build_info(self.pob_path, self.build_xml))
                return json.dumps(self._overview, ensure_ascii=False)
            if name == "compare_item":
                nr = int(args.get("item_nr", 0))
                if not 1 <= nr <= len(self.items):
                    return json.dumps({"error": f"There is no [Item {nr}]. Items pasted: {len(self.items)}"})
                r = pob.compare_item(self.pob_path, self.build_xml, self.items[nr - 1], args.get("slot") or "auto")
                return json.dumps(condense_comparison(r), ensure_ascii=False)
            if name == "suggest_passives":
                max_points = min(max(int(args.get("max_points") or 4), 1), 8)  # larger values get slow
                r = pob.suggest_passives(self.pob_path, self.build_xml, max_points)
                return json.dumps(condense_passives(r), ensure_ascii=False)
            if name == "evaluate_passive":
                r = pob.passive_node(self.pob_path, self.build_xml, str(args.get("name") or ""))
                return json.dumps(condense_passive_node(r), ensure_ascii=False)
            if name == "gem_options":
                r = pob.gem_options(self.pob_path, self.build_xml, str(args.get("skill") or ""))
                return json.dumps(condense_gems(r), ensure_ascii=False)
            return json.dumps({"error": f"Unknown tool: {name}"})
        except pob.PobError as e:
            return json.dumps({"error": str(e)}, ensure_ascii=False)
