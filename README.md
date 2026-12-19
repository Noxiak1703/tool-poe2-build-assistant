# PoE2 Build-Assistent

Ein lokaler KI-Assistent für Path of Exile 2, der mit **jedem Charakter** funktioniert.
Er läuft komplett auf dem eigenen Rechner: Ein lokales Sprachmodell (über [Ollama](https://ollama.com))
rechnet nicht selbst, sondern ruft [Path of Building (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
als Werkzeug auf. Die Zahlen kommen also immer aus PoB, nicht aus dem Gedächtnis des Modells.

> Status: frühe Entwicklung, noch nicht nutzbar.

## Geplante Aufgaben

- Item-Text aus dem Spiel einfügen → Vergleich mit dem ausgerüsteten Item (DPS, effektive Lebenspunkte, Resistenzen, Attribute) → Empfehlung
- Build zusammenfassen und Schwachstellen nennen
- Passivpunkte und Gem-Optionen durchrechnen
- Einen Upgrade-Plan pro Charakter führen

## Grundsätze

- **Kein Fine-Tuning:** Ein trainiertes Modell würde Mods und Gems erfinden und wäre nach jedem Patch veraltet.
  Stattdessen liefert PoB die Daten und Berechnungen.
- **Charakterdaten bleiben lokal** in einem eigenen Ordner pro Charakter und gehören nicht ins Repo.
- **Kein automatisiertes Handeln:** Das Tool sucht und kauft nichts auf der Trade-Seite und schreibt keine Händler an.
  Es kann höchstens Suchfilter vorschlagen; handeln tust du selbst.

## Voraussetzungen

- Windows mit einer Grafikkarte mit genug Grafikspeicher für das gewählte Modell
- [Ollama](https://ollama.com) mit einem Modell, das Werkzeuge aufrufen kann (getestet: `qwen3:30b`)
- Ein lokaler Klon von [PathOfBuilding-PoE2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
- Python 3.11 oder neuer

## Einrichtung

1. `config.example.toml` nach `config.toml` kopieren und die Pfade anpassen.
2. Pro Charakter einen Ordner unter `charaktere/` anlegen, z. B. `charaktere/mein-ranger/`.
3. Den Build in PoB speichern und die XML-Datei in diesen Ordner kopieren (genau eine XML pro Ordner).
   PoB speichert Builds unter `Dokumente\Path of Building (PoE2)\Builds`.
4. Optional: Notizen als `.md`-Dateien in denselben Ordner legen (Ziele, Plan). Der Assistent liest sie mit.

## Benutzung

```
python -m poe2_assistent --charakter mein-ranger
```

Frage eintippen oder einen Item-Text einfügen (im Spiel mit der Maus über das Item und Strg+C),
dann mit einer Leerzeile absenden. Liegt nur ein Charakter im Ordner, kann `--charakter` entfallen.

Eine einzelne Frage ohne Gespräch:

```
python -m poe2_assistent --frage "Fass meinen Build kurz zusammen."
```

## Aufbau

- `poe2_assistent/lua/`: Lua-Skripte, die in PoB laufen (Build-Übersicht, Item-Vergleich)
- `poe2_assistent/lua_runner.py`: startet PoB ohne Fenster mit PoBs eigener LuaJIT-Laufzeit
- `poe2_assistent/werkzeuge.py`: Werkzeuge für das Modell; verdichtet PoBs Ergebnisse auf die Änderungen
- `poe2_assistent/agent.py`: Gesprächsschleife mit Ollama
