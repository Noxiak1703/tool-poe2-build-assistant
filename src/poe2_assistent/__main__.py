"""Startet den Assistenten im Terminal.

    python -m poe2_assistent [--charakter NAME] [--frage TEXT]

Jeder Charakter hat einen Ordner unter charaktere/ mit genau einer Build-XML aus PoB
und optional Notizen als .md-Dateien.
"""
import argparse
import glob
import os
import sys

from . import config
from .agent import Assistent
from .werkzeuge import Werkzeugkasten

MAX_NOTIZEN = 12000  # Zeichen, damit der Kontext nicht überläuft


def charakter_waehlen(ordner: str, name: str | None) -> str:
    if not os.path.isdir(ordner):
        sys.exit(f"Charakter-Ordner fehlt: {ordner}")
    vorhanden = sorted(d for d in os.listdir(ordner) if os.path.isdir(os.path.join(ordner, d)))
    if name:
        if name not in vorhanden:
            sys.exit(f"Charakter '{name}' nicht gefunden. Vorhanden: {', '.join(vorhanden) or '(keine)'}")
        return os.path.join(ordner, name)
    if len(vorhanden) == 1:
        return os.path.join(ordner, vorhanden[0])
    sys.exit(f"Bitte --charakter angeben. Vorhanden: {', '.join(vorhanden) or '(keine)'}")


def build_xml(pfad: str) -> str:
    xmls = glob.glob(os.path.join(pfad, "*.xml"))
    if len(xmls) != 1:
        sys.exit(f"In {pfad} muss genau eine Build-XML liegen (gefunden: {len(xmls)}).")
    return xmls[0]


def notizen(pfad: str) -> str:
    teile = []
    for md in sorted(glob.glob(os.path.join(pfad, "*.md"))):
        with open(md, encoding="utf-8") as f:
            teile.append(f"## {os.path.basename(md)}\n{f.read()}")
    text = "\n\n".join(teile)
    return text[:MAX_NOTIZEN]


def eingabe() -> str | None:
    """Mehrzeilige Eingabe: endet mit einer Leerzeile (damit Item-Texte eingefügt werden können)."""
    print("\nDu (Leerzeile zum Senden, 'exit' zum Beenden):")
    zeilen = []
    while True:
        try:
            z = input()
        except EOFError:
            return None
        if not zeilen and z.strip().lower() in ("exit", "quit"):
            return None
        if z.strip() == "" and zeilen:
            return "\n".join(zeilen)
        if z.strip() or zeilen:
            zeilen.append(z)


def main() -> int:
    ap = argparse.ArgumentParser(description="Lokaler PoE2-Build-Assistent")
    ap.add_argument("--charakter")
    ap.add_argument("--frage", help="Eine Frage stellen und beenden (Text oder @datei)")
    a = ap.parse_args()

    try:
        cfg = config.load()
    except config.ConfigError as e:
        sys.exit(str(e))
    pfad = charakter_waehlen(cfg.charakter_ordner, a.charakter)
    assistent = Assistent(cfg.ollama_url, cfg.modell, Werkzeugkasten(cfg.pob_pfad, build_xml(pfad)), notizen(pfad),
                          log=lambda s: print(s, file=sys.stderr))
    print(f"Charakter: {os.path.basename(pfad)} · Modell: {cfg.modell}", file=sys.stderr)

    if a.frage:
        text = a.frage
        if text.startswith("@"):
            with open(text[1:], encoding="utf-8") as f:
                text = f.read()
        print(assistent.frage(text))
        return 0

    while (text := eingabe()) is not None:
        print("\nAssistent:\n" + assistent.frage(text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
