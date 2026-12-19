"""Führt ein Lua-Skript mit der LuaJIT-DLL von Path of Building aus (headless).

Aufruf:  python lua_runner.py <pob-pfad> <skript.lua> [argumente ...]

Das Skript läuft mit Arbeitsverzeichnis <pob-pfad>/src (wie PoB selbst) und bekommt
die Argumente in der globalen Tabelle POBTOOL_ARGS. POBTOOL_DIR zeigt auf den Ordner
mit den Lua-Skripten dieses Tools.

Läuft als eigener Prozess, weil PoB viele globale Zustände setzt und jeder Aufruf
einen frischen Lua-Zustand braucht.
"""
import ctypes
import os
import sys

LUA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lua")
LUA_GLOBALSINDEX = -10002


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    pob = os.path.abspath(sys.argv[1])
    script = os.path.abspath(sys.argv[2])
    args = sys.argv[3:]
    runtime = os.path.join(pob, "runtime")
    src = os.path.join(pob, "src")
    if not os.path.exists(os.path.join(runtime, "lua51.dll")) or not os.path.isdir(src):
        print(f"Kein Path-of-Building-Ordner (runtime/lua51.dll und src/ fehlen): {pob}", file=sys.stderr)
        return 2

    os.add_dll_directory(runtime)
    lua = ctypes.CDLL(os.path.join(runtime, "lua51.dll"))
    lua.luaL_newstate.restype = ctypes.c_void_p
    lua.luaL_openlibs.argtypes = [ctypes.c_void_p]
    lua.luaL_loadbuffer.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lua.lua_pcall.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lua.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
    lua.lua_tolstring.restype = ctypes.c_char_p
    lua.lua_pushstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lua.lua_setfield.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]

    L = lua.luaL_newstate()
    lua.luaL_openlibs(L)

    def setglobal(name: str, value: str) -> None:
        lua.lua_pushstring(L, value.encode("utf-8"))
        lua.lua_setfield(L, LUA_GLOBALSINDEX, name.encode())

    setglobal("POBTOOL_SCRIPT", script.replace("\\", "/"))
    setglobal("POBTOOL_DIR", LUA_DIR.replace("\\", "/"))
    for i, a in enumerate(args, start=1):
        setglobal(f"POBTOOL_ARG{i}", a)

    os.chdir(src)
    boot = f"""
io.stdout:setvbuf("no")
package.path = "../runtime/lua/?.lua;../runtime/lua/?/init.lua;" .. package.path
package.cpath = "../runtime/?.dll;" .. package.cpath
arg = {{ [0] = POBTOOL_SCRIPT }}
POBTOOL_ARGS = {{}}
for i = 1, {len(args)} do POBTOOL_ARGS[i] = _G["POBTOOL_ARG" .. i] end
dofile(POBTOOL_SCRIPT)
"""
    code = boot.encode("utf-8")
    if lua.luaL_loadbuffer(L, code, len(code), b"=lua_runner") != 0 or lua.lua_pcall(L, 0, 0, 0) != 0:
        msg = lua.lua_tolstring(L, -1, None)
        sys.stdout.flush()
        print("\nLua-Fehler:", msg.decode("utf-8", "replace") if msg else "?", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
