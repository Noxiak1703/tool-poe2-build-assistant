"""Gesprächsschleife: Nutzer ↔ lokales Sprachmodell (Ollama) ↔ Werkzeuge (Path of Building)."""
import json
import re
import urllib.error
import urllib.request

from .werkzeuge import TOOLS, Werkzeugkasten

SYSTEM = """Du bist ein Build-Assistent für Path of Exile 2. Antworte immer auf Deutsch, knapp und konkret.

Regeln:
- Zahlen (Schaden, Leben, EHP, Resistenzen, Attribute) nennst du nur aus Werkzeug-Ergebnissen. Rechne nichts selbst und erfinde keine Werte.
- Für Fragen zu einem eingefügten Item rufst du item_vergleichen auf. Für Fragen zum Build rufst du build_uebersicht auf.
- Path of Exile 2 ist nicht Path of Exile 1. Übertrage keine Mechaniken, Gems oder Mods aus PoE 1.
- Nenne keine Gems, Uniques oder Mods, die nicht in den Werkzeug-Ergebnissen oder den Notizen vorkommen, ohne dazuzusagen, dass du dir nicht sicher bist.
- Wenn ein Item-Vergleich "nicht_berechnete_zeilen" enthält, weise darauf hin: Diese Zeilen fehlen in der Rechnung.
- Ob die Attribute nach dem Tausch reichen, steht in "alle_attribut_anforderungen_erfuellt". Ist das true, ist ein sinkendes Attribut kein Problem.
- Werden mehrere Slots verglichen, empfiehl den Slot mit dem größten Gewinn (die Optionen sind danach sortiert) und nenne die anderen nur kurz.
- Welche Resistenzen unter dem Maximum liegen, steht in "resistenzen_unter_maximum_nachher". Nur diese Liste zählt; schätze das nicht selbst.
- Du kaufst und verkaufst nichts und schreibst keine Händler an. Du kannst höchstens beschreiben, worauf man bei der Suche achten sollte.

Bei einem Item-Vergleich: Nenne zuerst das Urteil (lohnt sich / lohnt sich nicht / kommt drauf an), dann die wichtigsten Änderungen bei Schaden des Hauptskills, Leben/EHP und Resistenzen."""

ITEM_START = re.compile(r"^(Item Class:|Rarity:)", re.M)


def items_herausloesen(text: str) -> tuple[str, list[str]]:
    """Trennt eingefügte Item-Texte (Strg+C im Spiel) von der eigentlichen Frage.

    Ein Item beginnt mit "Item Class:" oder "Rarity:" und endet an einer Leerzeile
    oder am nächsten Item.
    """
    lines = text.splitlines()
    rest, items, cur = [], [], None
    for line in lines:
        starts = line.startswith("Item Class:") or (line.startswith("Rarity:") and not (cur and cur[-1].startswith("Item Class:")))
        if starts:
            if cur:
                items.append("\n".join(cur))
            cur = [line]
        elif cur is not None and line.strip() == "":
            items.append("\n".join(cur))
            cur = None
        elif cur is not None:
            cur.append(line)
        else:
            rest.append(line)
    if cur:
        items.append("\n".join(cur))
    return "\n".join(rest).strip(), items


class Assistent:
    def __init__(self, ollama_url: str, modell: str, werkzeuge: Werkzeugkasten, notizen: str = "", log=print):
        self.url = ollama_url
        self.modell = modell
        self.werkzeuge = werkzeuge
        self.log = log
        system = SYSTEM
        if notizen:
            system += "\n\nNotizen des Spielers zu diesem Charakter (können veraltet sein, Werkzeug-Ergebnisse haben Vorrang):\n" + notizen
        self.messages = [{"role": "system", "content": system}]

    def _chat(self) -> dict:
        body = {"model": self.modell, "messages": self.messages, "tools": TOOLS, "stream": False, "think": True,
                "options": {"num_ctx": 32768}}
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                return json.load(r)["message"]
        except urllib.error.URLError as e:
            raise RuntimeError(f"Ollama ist nicht erreichbar ({self.url}). Läuft Ollama? {e}") from None

    def frage(self, text: str) -> str:
        frage, items = items_herausloesen(text)
        teile = []
        for it in items:
            nr = self.werkzeuge.neues_item(it)
            teile.append(f"[Item {nr}]\n{it}")
            self.log(f"(Item {nr} erkannt)")
        inhalt = "\n\n".join(teile + [frage or "Lohnt sich dieses Item für mich?"])
        self.messages.append({"role": "user", "content": inhalt})

        for _ in range(8):  # Obergrenze für Werkzeug-Runden
            msg = self._chat()
            antwort = msg.get("content") or ""
            # Manche Modelle schreiben ihre Überlegungen trotzdem in den Text
            if "</think>" in antwort:
                antwort = antwort.split("</think>", 1)[1]
            calls = msg.get("tool_calls") or []
            self.messages.append({"role": "assistant", "content": antwort, "tool_calls": calls} if calls
                                 else {"role": "assistant", "content": antwort})
            if not calls:
                return antwort.strip()
            for c in calls:
                fn = c["function"]
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    args = json.loads(args or "{}")
                self.log(f"(PoB: {fn['name']} {json.dumps(args, ensure_ascii=False) if args else ''})")
                ergebnis = self.werkzeuge.ausfuehren(fn["name"], args)
                self.messages.append({"role": "tool", "tool_name": fn["name"], "content": ergebnis})
        return "Abgebrochen: zu viele Werkzeug-Aufrufe hintereinander."
