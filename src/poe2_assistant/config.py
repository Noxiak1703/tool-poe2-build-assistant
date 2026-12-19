"""Settings from config.toml (template: config.example.toml)."""
import os
import tomllib
from dataclasses import dataclass

# Repository root (src/poe2_assistant/config.py -> two levels up)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    pob_path: str
    ollama_url: str
    model: str
    characters_dir: str
    language: str


def load(path: str | None = None) -> Config:
    path = path or os.path.join(REPO, "config.toml")
    if not os.path.exists(path):
        raise ConfigError(f"{path} is missing. Copy config.example.toml to config.toml and fill in your paths.")
    with open(path, "rb") as f:
        d = tomllib.load(f)
    try:
        pob = d["pob"]["path"]
    except KeyError:
        raise ConfigError("config.toml is missing [pob] path.") from None
    if not os.path.isdir(os.path.join(pob, "src")):
        raise ConfigError(f"[pob] path does not point to a Path of Building folder (src/ missing): {pob}")
    characters = d.get("characters", {}).get("dir", "characters")
    if not os.path.isabs(characters):
        characters = os.path.join(REPO, characters)
    ollama = d.get("ollama", {})
    return Config(
        pob_path=pob,
        ollama_url=ollama.get("url", "http://127.0.0.1:11434").rstrip("/"),
        model=ollama.get("model", "qwen3:30b"),
        characters_dir=characters,
        language=d.get("assistant", {}).get("language", "English"),
    )
