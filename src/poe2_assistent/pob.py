"""Ruft Path of Building headless auf und liefert die Ergebnisse als Python-Daten."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "lua_runner.py")
LUA_DIR = os.path.join(HERE, "lua")
MARKER = "###JSON###"


class PobError(RuntimeError):
    pass


def run(pob_pfad: str, script: str, *args: str, timeout: int = 180) -> dict:
    cmd = [sys.executable, "-I", "-X", "utf8", RUNNER, pob_pfad, os.path.join(LUA_DIR, script), *args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    for line in p.stdout.splitlines():
        if line.startswith(MARKER):
            return json.loads(line[len(MARKER):])
    err = (p.stderr or p.stdout).strip()[-2000:]
    raise PobError(f"PoB-Aufruf {script} lieferte kein Ergebnis (Code {p.returncode}): {err}")


def build_info(pob_pfad: str, build_xml: str) -> dict:
    return run(pob_pfad, "build_info.lua", os.path.abspath(build_xml))


def item_vergleich(pob_pfad: str, build_xml: str, item_text: str, slot: str = "auto") -> dict:
    fd, path = tempfile.mkstemp(suffix=".txt", prefix="poe2-item-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(item_text)
        return run(pob_pfad, "item_vergleich.lua", os.path.abspath(build_xml), path, slot)
    finally:
        os.remove(path)
