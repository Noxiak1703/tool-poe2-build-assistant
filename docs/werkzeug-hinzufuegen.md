# Ein Werkzeug hinzufügen

Ein Werkzeug besteht aus drei Teilen: einem Lua-Skript, das in PoB rechnet, einer Python-Funktion, die es aufruft,
und einer Beschreibung für das Sprachmodell.

## 1. Lua-Skript in `src/poe2_assistent/lua/`

Das Skript läuft mit Arbeitsverzeichnis `<PoB>/src`. Argumente stehen in `POBTOOL_ARGS`, gemeinsame Hilfen in `common.lua`:

```lua
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])            -- Build-XML laden, PoB-Meldungen unterdrücken

local calc = build.calcsTab:GetMiscCalculator()
local base = calc({})                   -- Ausgabe mit dem aktuellen Stand
local node = build.spec.nodes[nodeId]   -- Schlüssel sind Knoten-Objekte, keine IDs
local mit = calc({ addNodes = { [node] = true } })   -- z. B. Passivpunkt probeweise dazu

C.emit({ vorher = C.stats(base), nachher = C.stats(mit) })   -- genau eine JSON-Zeile ausgeben
```

Nützliche Optionen für `calc(...)`: `mainSocketGroup` (Skill wählen), `repSlotName` + `repItem` (Item tauschen),
`addNodes` / `removeNodes` (Passivpunkte). `C.dpsBySkill(calc, extra)` rechnet den Schaden aller Skills mit denselben Optionen.

Fehler, die der Nutzer beheben kann, als `C.emit({ error = "..." })` melden statt abzubrechen.

## 2. Python-Aufruf in `pob.py`

```python
def passiv_test(pob_pfad, build_xml, node_id):
    return run(pob_pfad, "passiv_test.lua", os.path.abspath(build_xml), str(node_id))
```

Pfade immer absolut übergeben, weil Lua in einem anderen Ordner läuft.

## 3. Werkzeug in `werkzeuge.py`

- Eintrag in `TOOLS` mit Name, Beschreibung und Parametern. Die Beschreibung entscheidet, wann das Modell das Werkzeug wählt:
  kurz sagen, was es liefert und wann es zu nutzen ist.
- Zweig in `Werkzeugkasten.ausfuehren`.
- **Ergebnis verdichten**, bevor es ans Modell geht: nur Änderungen, beste Option zuerst, Ja/Nein-Fragen
  (reicht etwas, wird etwas schlechter) fertig ausgerechnet. Kleine Modelle lesen rohe Zahlenlisten unzuverlässig und erfinden sonst Werte.

## 4. Testen

- Verdichtung als Test in `tests/` mit erfundenen Zahlen (ohne PoB).
- Danach einmal echt mit einem Build: `poe2-assistent --frage "..."` und die Antwort mit den Zahlen in PoB vergleichen.
