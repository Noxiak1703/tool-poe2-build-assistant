"""Runs Path of Building headless and returns the results as Python data."""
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


def run(pob_path: str, script: str, *args: str, timeout: int = 180) -> dict:
    cmd = [sys.executable, "-I", "-X", "utf8", RUNNER, pob_path, os.path.join(LUA_DIR, script), *args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    for line in p.stdout.splitlines():
        if line.startswith(MARKER):
            return json.loads(line[len(MARKER):])
    err = (p.stderr or p.stdout).strip()[-2000:]
    raise PobError(f"PoB call {script} returned no result (exit code {p.returncode}): {err}")


# Paths are made absolute because the Lua scripts run in PoB's src/ folder.

def build_info(pob_path: str, build_xml: str) -> dict:
    return run(pob_path, "build_info.lua", os.path.abspath(build_xml))


def compare_item(pob_path: str, build_xml: str, item_text: str, slot: str = "auto") -> dict:
    fd, path = tempfile.mkstemp(suffix=".txt", prefix="poe2-item-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(item_text)
        r = run(pob_path, "compare_item.lua", os.path.abspath(build_xml), path, slot)
    finally:
        os.remove(path)
    if r.get("isJewel"):
        # A jewel goes into a passive tree socket: compare it there instead
        socket = slot if slot.lower().startswith(("jewel", "#")) or slot.isdigit() else "auto"
        j = compare_jewel(pob_path, build_xml, item_text, socket)
        # A socket named by the notable next to it ("near Conservative Casting"): keep only those
        name = slot.lower().removeprefix("near ").strip()
        if socket == "auto" and name not in ("", "auto") and "options" in j:
            near = [o for o in j["options"] if (o.get("near") or "").lower() == name]
            if near:
                j["options"] = near
        return {"kind": "jewel", **j}
    return {"kind": "item", **r}


def suggest_passives(pob_path: str, build_xml: str, max_points: int = 4, top: int = 6) -> dict:
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "suggest", str(max_points), str(top))


def passive_node(pob_path: str, build_xml: str, name: str) -> dict:
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "node", name)


def gem_options(pob_path: str, build_xml: str, skill: str = "", top: int = 6) -> dict:
    return run(pob_path, "gems.lua", os.path.abspath(build_xml), skill, str(top), timeout=600)


def tree(pob_path: str, build_xml: str) -> dict:
    return run(pob_path, "tree.lua", os.path.abspath(build_xml))


def compare_jewel(pob_path: str, build_xml: str, jewel_text: str, socket: str = "auto", max_points: int = 4) -> dict:
    fd, path = tempfile.mkstemp(suffix=".txt", prefix="poe2-jewel-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(jewel_text)
        return run(pob_path, "jewels.lua", os.path.abspath(build_xml), path, socket, str(max_points))
    finally:
        os.remove(path)
