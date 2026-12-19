"""Einstellungen aus config.toml (Vorlage: config.example.toml)."""
import os
import tomllib
from dataclasses import dataclass

# Hauptordner des Repos (src/poe2_assistent/config.py -> zwei Ebenen höher)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    pob_pfad: str
    ollama_url: str
    modell: str
    charakter_ordner: str


def load(path: str | None = None) -> Config:
    path = path or os.path.join(REPO, "config.toml")
    if not os.path.exists(path):
        raise ConfigError(f"{path} fehlt. Kopiere config.example.toml nach config.toml und trage deine Pfade ein.")
    with open(path, "rb") as f:
        d = tomllib.load(f)
    try:
        pob = d["pob"]["pfad"]
    except KeyError:
        raise ConfigError("In config.toml fehlt [pob] pfad.") from None
    if not os.path.isdir(os.path.join(pob, "src")):
        raise ConfigError(f"[pob] pfad zeigt auf keinen Path-of-Building-Ordner (src/ fehlt): {pob}")
    ordner = d.get("charaktere", {}).get("ordner", "charaktere")
    if not os.path.isabs(ordner):
        ordner = os.path.join(REPO, ordner)
    ollama = d.get("ollama", {})
    return Config(
        pob_pfad=pob,
        ollama_url=ollama.get("url", "http://127.0.0.1:11434").rstrip("/"),
        modell=ollama.get("modell", "qwen3:30b"),
        charakter_ordner=ordner,
    )
