"""Settings from config.toml (template: config.example.toml)."""
import json
import os
import re
import tomllib
from dataclasses import dataclass

from . import secrets

# Layout: the application code lives in system/, the user folder above it (start.cmd, config.toml,
# characters/, pob/, python/) is REPO. APP_ROOT is system/ itself.
APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPO = os.path.dirname(APP_ROOT)

# OpenCode Go (OpenAI-compatible chat completions). The model must support tool calling;
# the Settings view lists the ones available on Go.
DEFAULT_OPENCODE_URL = "https://opencode.ai/inference/go/openai/v1"
DEFAULT_MODEL = "deepseek-v4.1-flash"
# Encrypted API key (DPAPI, see secrets.py), written by the Settings view next to config.toml
API_KEY_FILE = ".api-key.dpapi"


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    pob_path: str
    opencode_url: str
    model: str
    characters_dir: str
    language: str
    api_key: str = ""                      # OpenCode key: OPENCODE_API_KEY env or the encrypted file
    api_key_path: str = ""                 # where the Settings view stores the key (DPAPI blob)
    config_path: str = ""                  # config.toml the Settings view writes the model back to
    builds_dir: str | None = None          # optional extra folder with PoB builds
    tls_cert: str | None = None            # optional: certificate and key so the browser UI also answers https
    tls_key: str | None = None
    update_pob: bool = True                # keep the Path of Building that setup installed up to date (updater.py)
    update_tool: bool = True               # update the tool itself from GitHub and restart (updater.py)
    update_repo: str = "prevenom/tool-poe2-build-assistant"   # GitHub repo the tool updates itself from
    update_branch: str = "main"              # branch of that repo to follow (zip installs; clones must be on it)


def read_toml(path: str) -> dict:
    """Reads a TOML file; a UTF-8 byte order mark (written by some Windows editors) is ignored."""
    with open(path, encoding="utf-8-sig") as f:
        return tomllib.loads(f.read())


# Where setup.ps1 puts Path of Building if config.toml names no other folder
DEFAULT_POB = os.path.join(REPO, "pob")


def load(path: str | None = None) -> Config:
    """Reads config.toml. Without it (or without [pob] path) the defaults of a fresh install apply:
    Path of Building in <repo>/pob, OpenCode Go in the cloud, characters in <repo>/characters.

    The API key comes from the OPENCODE_API_KEY environment variable if set, else from the encrypted
    file the Settings view wrote next to config.toml (secrets.py)."""
    path = path or os.path.join(REPO, "config.toml")
    d = {}
    if os.path.exists(path):
        d = read_toml(path)
    pob = d.get("pob", {}).get("path") or DEFAULT_POB
    if not os.path.isabs(pob):
        pob = os.path.join(REPO, pob)
    if not os.path.isdir(os.path.join(pob, "src")):
        raise ConfigError(f"Path of Building was not found in {pob}. Run setup (setup.cmd) once, or set "
                          "[pob] path in config.toml to a Path of Building folder (with runtime/ and src/).")
    characters = d.get("characters", {}).get("dir", "characters")
    if not os.path.isabs(characters):
        characters = os.path.join(REPO, characters)
    oc = d.get("opencode", {})
    key_path = os.path.join(os.path.dirname(os.path.abspath(path)), API_KEY_FILE)
    return Config(
        pob_path=pob,
        opencode_url=str(oc.get("url") or DEFAULT_OPENCODE_URL).rstrip("/"),
        model=str(oc.get("model") or DEFAULT_MODEL),
        characters_dir=characters,
        language=d.get("assistant", {}).get("language", "English"),
        api_key=os.environ.get("OPENCODE_API_KEY") or secrets.load_api_key(key_path) or "",
        api_key_path=key_path,
        config_path=os.path.abspath(path),
        builds_dir=d.get("pob", {}).get("builds_dir"),
        tls_cert=_path(d.get("server", {}).get("tls_cert")),
        tls_key=_path(d.get("server", {}).get("tls_key")),
        update_pob=bool(d.get("updates", {}).get("pob", True)),
        update_tool=bool(d.get("updates", {}).get("tool", True)),
        update_repo=str(d.get("updates", {}).get("repo") or "prevenom/tool-poe2-build-assistant"),
        update_branch=str(d.get("updates", {}).get("branch") or "main"),
    )


def save_model(path: str, model: str) -> None:
    """Writes the model into config.toml's [opencode] section, leaving everything else untouched.
    Creates the file (with just that section) when there is none yet; the other defaults then apply."""
    lines = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    section = next((i for i, ln in enumerate(lines) if ln.strip() == "[opencode]"), None)
    entry = f"model = {json.dumps(model)}"
    if section is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += ["[opencode]", entry]
    else:
        end = next((i for i in range(section + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
        done = False
        for i in range(section + 1, end):
            if re.match(r"\s*model\s*=", lines[i]):
                lines[i] = entry
                done = True
                break
        if not done:
            lines.insert(end, entry)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)


def _path(p: str | None) -> str | None:
    if not p:
        return None
    p = p if os.path.isabs(p) else os.path.join(REPO, p)
    if not os.path.isfile(p):
        raise ConfigError(f"File from [server] in config.toml does not exist: {p}")
    return p
