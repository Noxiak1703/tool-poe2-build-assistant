"""Werkzeuge, die das Sprachmodell aufrufen kann. Die Zahlen kommen immer aus PoB.

Die Ergebnisse werden verdichtet (nur Änderungen), damit das Modell sie sicher liest.
"""
import json

from . import pob

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "build_uebersicht",
            "description": "Liefert Klasse, Level, Werte (Leben, EHP, Resistenzen, Attribute), Schaden je Skill, "
                           "ausgerüstete Items und Skill-Gems des aktuellen Charakters, berechnet von Path of Building.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "item_vergleichen",
            "description": "Rüstet ein vom Nutzer eingefügtes Item probeweise in Path of Building aus und liefert, "
                           "wie sich Schaden, Leben, EHP, Resistenzen und Attribute gegenüber dem jetzigen Item ändern. "
                           "Bei Ringen und Einhandwaffen werden beide Slots geprüft.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_nr": {"type": "integer", "description": "Nummer des eingefügten Items, z. B. 1 für [Item 1]"},
                    "slot": {"type": "string",
                             "description": "Nur angeben, wenn der Nutzer ausdrücklich einen Slot nennt "
                                            "('Weapon 1', 'Ring 2', 'Helmet' ...). Sonst weglassen: "
                                            "Dann werden alle passenden Slots verglichen."},
                },
                "required": ["item_nr"],
            },
        },
    },
]

# Kleine Änderungen sind Rundungsrauschen
MIN_DELTA = 0.05


def _stat_changes(before: dict, after: dict) -> dict:
    res = {}
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(b - a) >= MIN_DELTA:
            res[k] = {"vorher": a, "nachher": b, "diff": round(b - a, 1)}
    return res


def _dps_changes(before: dict, after: dict) -> dict:
    res = {}
    for skill in sorted(set(before) | set(after)):
        a = before.get(skill, {}).get("dps", 0)
        b = after.get(skill, {}).get("dps", 0)
        res[skill] = {"vorher": a, "nachher": b, "prozent": round((b / a - 1) * 100, 1) if a else None}
    return res


RES = ("FireResist", "ColdResist", "LightningResist", "ChaosResist")


def verdichte_vergleich(r: dict) -> dict:
    if "error" in r:
        return r
    before = r["before"]
    haupt = r.get("mainSkill")
    if haupt not in before["dps"] and before["dps"]:
        # Gewählter Hauptskill macht keinen Schaden (z. B. ein Buff): stärksten Schadensskill nehmen
        haupt = max(before["dps"], key=lambda s: before["dps"][s]["dps"])
    out = {
        "item": r["item"],
        "hauptskill": haupt,
        "anforderungen": r.get("requirements"),
        "attribute_jetzt": {k: before["stats"].get(k) for k in ("Str", "Dex", "Int")},
        "nicht_berechnete_zeilen": r.get("unsupportedLines") or [],
        "optionen": [],
    }
    for o in r["options"]:
        if "error" in o:
            out["optionen"].append(o)
            continue
        stats = _stat_changes(before["stats"], o["stats"])
        for k in RES:  # Resistenzen stehen getrennt und immer mit vorher/nachher da
            stats.pop(k, None)
            stats.pop("Missing" + k, None)
        nach = o["stats"]
        unter_max = [f"{k.removesuffix('Resist')} {nach.get(k)} % (fehlen {nach.get('Missing' + k)})"
                     for k in RES if (nach.get("Missing" + k) or 0) > 0]
        schaden = _dps_changes(before["dps"], o["dps"])
        s = o["stats"]
        fehlend = {a: s.get("Req" + a, 0) - s.get(a, 0) for a in ("Str", "Dex", "Int")
                   if (s.get("Req" + a) or 0) > (s.get(a) or 0)}
        out["optionen"].append({
            "slot": o["slot"],
            "ersetzt": o["replaces"],
            "alle_attribut_anforderungen_erfuellt": not fehlend,
            "fehlende_attribute": fehlend,
            "hauptskill_schaden_prozent": schaden.get(haupt, {}).get("prozent"),
            "schaden": schaden,
            "andere_werte_geaendert": stats,
            "resistenzen": {k.removesuffix("Resist"): {"vorher": before["stats"].get(k), "nachher": o["stats"].get(k)}
                            for k in RES},
            "resistenzen_unter_maximum_nachher": unter_max,
        })
    # Beste Option zuerst (nach Schaden des Hauptskills)
    out["optionen"].sort(key=lambda o: -(o.get("hauptskill_schaden_prozent") or 0))
    return out


class Werkzeugkasten:
    def __init__(self, pob_pfad: str, build_xml: str):
        self.pob_pfad = pob_pfad
        self.build_xml = build_xml
        self.items: list[str] = []  # Item-Texte, wie der Nutzer sie eingefügt hat
        self._uebersicht = None

    def neues_item(self, text: str) -> int:
        self.items.append(text)
        return len(self.items)

    def ausfuehren(self, name: str, args: dict) -> str:
        try:
            if name == "build_uebersicht":
                if self._uebersicht is None:
                    self._uebersicht = pob.build_info(self.pob_pfad, self.build_xml)
                return json.dumps(self._uebersicht, ensure_ascii=False)
            if name == "item_vergleichen":
                nr = int(args.get("item_nr", 0))
                if not 1 <= nr <= len(self.items):
                    return json.dumps({"error": f"Es gibt kein [Item {nr}]. Eingefügte Items: {len(self.items)}"})
                r = pob.item_vergleich(self.pob_pfad, self.build_xml, self.items[nr - 1], args.get("slot") or "auto")
                return json.dumps(verdichte_vergleich(r), ensure_ascii=False)
            return json.dumps({"error": f"Unbekanntes Werkzeug: {name}"})
        except pob.PobError as e:
            return json.dumps({"error": str(e)}, ensure_ascii=False)
