# PoE2 Build-Assistent

Ein lokaler KI-Assistent für Path of Exile 2, der mit **jedem Charakter** funktioniert.
Er läuft komplett auf dem eigenen Rechner: Ein lokales Sprachmodell (über [Ollama](https://ollama.com))
rechnet nicht selbst, sondern ruft [Path of Building (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
als Werkzeug auf. Die Zahlen kommen also immer aus PoB, nicht aus dem Gedächtnis des Modells.

> Status: frühe Entwicklung (Version 0.1). Build-Übersicht und Item-Vergleich funktionieren.

## Zweck

Für Spieler, die Build-Entscheidungen mit echten Zahlen treffen wollen, ohne jedes Mal PoB von Hand zu bedienen:

- Item-Text aus dem Spiel einfügen → Vergleich mit dem ausgerüsteten Item (Schaden je Skill, Leben, EHP, Resistenzen, Attribute) → Empfehlung
- Build zusammenfassen und Schwachstellen nennen

Geplant: Passivpunkte und Gem-Optionen durchrechnen, einen Upgrade-Plan pro Charakter führen.

Fachlich verantwortlich: [prevenom](https://github.com/prevenom). Fragen und Fehler bitte als Issue melden.

### Grundsätze

- **Kein Fine-Tuning:** Ein trainiertes Modell würde Mods und Gems erfinden und wäre nach jedem Patch veraltet.
  Stattdessen liefert PoB die Daten und Berechnungen.
- **Was sich ausrechnen lässt, rechnet das Tool, nicht das Modell:** welcher Slot am meisten bringt, ob die Attribute reichen,
  wie sich Resistenzen ändern. Das Modell formuliert nur die Antwort.
- **Charakterdaten bleiben lokal** in einem eigenen Ordner pro Charakter und gehören nicht ins Repo.
- **Kein automatisiertes Handeln:** Das Tool sucht und kauft nichts auf der Trade-Seite und schreibt keine Händler an.
  Es kann höchstens beschreiben, worauf man bei der Suche achten sollte; handeln tust du selbst.

## Technischer Aufbau

- **Python 3.11+**, nur Standardbibliothek
- **Ollama** mit einem Modell, das Werkzeuge aufrufen kann (getestet: `qwen3:30b` auf einer Grafikkarte mit 32 GB)
- **Path of Building (PoE2)** als Rechenkern, ohne Fenster gestartet über PoBs eigene LuaJIT-Laufzeit

```
Nutzer ── Frage / Item-Text ──▶ agent.py ──▶ Ollama (Sprachmodell)
                                   ▲               │ Werkzeug-Aufruf
                                   │               ▼
                              werkzeuge.py ◀── pob.py ── lua_runner.py ── PoB (lua/*.lua)
                           (verdichtet auf
                            die Änderungen)
```

| Pfad | Inhalt |
|---|---|
| `src/poe2_assistent/__main__.py` | Start im Terminal, Charakter-Auswahl, Notizen einlesen |
| `src/poe2_assistent/agent.py` | Gesprächsschleife mit Ollama, Systemanweisung, Item-Erkennung |
| `src/poe2_assistent/werkzeuge.py` | Werkzeuge für das Modell; verdichtet PoBs Ergebnisse |
| `src/poe2_assistent/pob.py` | Ruft die Lua-Skripte auf und liest das JSON-Ergebnis |
| `src/poe2_assistent/lua_runner.py` | Startet PoB ohne Fenster (eigener Prozess je Aufruf) |
| `src/poe2_assistent/lua/` | Lua-Skripte, die in PoB laufen: `build_info.lua`, `item_vergleich.lua` |
| `docs/` | Technische Dokumentation, z. B. [wie man ein Werkzeug hinzufügt](docs/werkzeug-hinzufuegen.md) |
| `tests/` | Tests ohne PoB und ohne Ollama |
| `config.example.toml` | Beispielkonfiguration (enthält keine Zugangsdaten) |

## Schnittstellen

- **Ollama:** HTTP-API `POST /api/chat` mit Werkzeug-Definitionen (Adresse in `config.toml`, Standard `http://127.0.0.1:11434`).
- **Path of Building:** lokaler Klon von PathOfBuilding-PoE2. Genutzt werden `src/HeadlessWrapper.lua`, die Build-Berechnung
  (`calcsTab:GetMiscCalculator`) und die Item-Klasse. PoB selbst wird nicht verändert.
- **Build-Dateien:** PoB-Builds als XML, so wie PoB sie speichert.
- **Keine Anmeldung bei GGG** und kein Internetzugriff außer dem, was Ollama zum Herunterladen von Modellen braucht.

## Einrichtung

1. [Ollama](https://ollama.com) installieren und ein Modell laden: `ollama pull qwen3:30b`
2. [PathOfBuilding-PoE2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) klonen.
3. Dieses Repo klonen und im Repo-Ordner installieren: `pip install -e .`
4. `config.example.toml` nach `config.toml` kopieren und den Pfad zu PoB eintragen.
5. Pro Charakter einen Ordner unter `charaktere/` anlegen, z. B. `charaktere/mein-ranger/`.
6. Den Build in PoB speichern und die XML-Datei in diesen Ordner kopieren (genau eine XML pro Ordner).
   PoB speichert Builds unter `Dokumente\Path of Building (PoE2)\Builds`.
7. Optional: Notizen als `.md`-Dateien in denselben Ordner legen (Ziele, Plan). Der Assistent liest sie mit.

## Benutzung

```
poe2-assistent --charakter mein-ranger
```

Frage eintippen oder einen Item-Text einfügen (im Spiel mit der Maus über das Item und Strg+C),
dann mit einer Leerzeile absenden. Liegt nur ein Charakter im Ordner, kann `--charakter` entfallen.

Eine einzelne Frage ohne Gespräch:

```
poe2-assistent --frage "Fass meinen Build kurz zusammen."
```

## Betrieb, Wartung und Weiterentwicklung

- **Nach einem PoE2-Patch:** PoB aktualisieren (`git pull` im PoB-Klon). Das Tool selbst braucht dafür meist keine Änderung,
  weil alle Spieldaten aus PoB kommen.
- **Nach einem Re-Import des Charakters:** die neue Build-XML in den Charakter-Ordner kopieren.
- **Anderes Modell:** in `config.toml` unter `[ollama] modell` eintragen. Das Modell muss Werkzeug-Aufrufe beherrschen.
- **Neues Werkzeug:** siehe [docs/werkzeug-hinzufuegen.md](docs/werkzeug-hinzufuegen.md).
- **Tests:** `python -m unittest discover -s tests`
- **Laufzeit:** Jeder PoB-Aufruf lädt den Build neu (etwa 3 Sekunden), eine Antwort dauert insgesamt 15–35 Sekunden.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Path of Building ist ein eigenes Projekt der PoB-Community und wird hier nur aufgerufen, nicht mitgeliefert.
