"""Local web server for the browser UI.

    poe2-assistant --serve [--port 8766] [--host 127.0.0.1]

Serves the UI from web/ and a small JSON API. Every character folder under characters/ is
available; results are cached until the character's build XML changes.

The server has no login. It listens on 127.0.0.1 unless --host says otherwise; only open it
to your local network (--host 0.0.0.0) if you trust that network.
"""
import json
import shutil
import mimetypes
import os
import re
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import builds, config as app_config, ddsconv, history, inventory, poe_login, pob, secrets
from .__main__ import build_xml, character_settings, read_notes
from . import importer, poe_api, updater
from .agent import Assistant, extract_items, from_trade_site
from .tools import (Toolbox, condense_comparison, condense_overview, condense_passive_node, condense_passives, condense_respec,
                    appraisal_summary, is_endgame, weak_spots)

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
NAME = re.compile(r"^[\w\- ]{1,64}$")


class Character:
    """Cached state for one character folder. Rebuilt when the build XML changes."""

    def __init__(self, cfg, name: str):
        self.cfg = cfg
        self.name = name
        self.folder = os.path.join(cfg.characters_dir, name)
        self.lock = threading.Lock()       # one PoB-heavy request per character at a time
        self.chat_lock = threading.Lock()
        self.mtime = None
        self._reset()

    def _reset(self):
        self.xml = build_xml(self.folder)
        self.mtime = os.path.getmtime(self.xml)
        self.toolbox = Toolbox(self.cfg.pob_path, self.xml, self.folder)
        self.assistant = Assistant(self.cfg.opencode_url, self.cfg.model, self.toolbox, read_notes(self.folder),
                                   language=self.cfg.language, log=self._log, on_text=self._partial,
                                   api_key=self.cfg.api_key)
        self.chat_partial = ""
        self.cache = {}
        self.chat_log: list[str] = []

    def fresh(self) -> "Character":
        xml = build_xml(self.folder)
        if xml != self.xml or os.path.getmtime(xml) != self.mtime:
            self._reset()
        return self

    def _partial(self, text: str) -> None:
        self.chat_partial = text

    def _log(self, line: str) -> None:
        self.chat_log.append(line)

    def cached(self, key: str, fn):
        if key not in self.cache:
            with self.lock:
                if key not in self.cache:
                    self.cache[key] = fn()
        return self.cache[key]


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.chars: dict[str, Character] = {}
        self.lock = threading.Lock()

    def names(self) -> list[str]:
        d = self.cfg.characters_dir
        if not os.path.isdir(d):
            return []
        return sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n)) and NAME.match(n))

    def probe_build(self) -> tuple[str, str] | None:
        """A character's build for the updater's test calculations (the first one), or None."""
        for name in self.names():
            folder = os.path.join(self.cfg.characters_dir, name)
            try:
                return build_xml(folder), os.path.join(folder, "quests.json")
            except ValueError:
                continue
        return None

    def forget_all(self) -> None:
        """After a Path of Building update every cached result is outdated."""
        with self.lock:
            self.chars = {}

    def char(self, name: str) -> Character:
        if name not in self.names():
            raise LookupError(f"Character '{name}' not found.")
        with self.lock:
            if name not in self.chars:
                self.chars[name] = Character(self.cfg, name)
            return self.chars[name].fresh()


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "poe2-assistant"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store"):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", cache)
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:
                # The browser closed the connection (reload, restart.cmd, tab closed): nobody to answer
                self.close_connection = True

        def _json(self, data, code: int = 200):
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                raise ValueError("Request too large.")
            return json.loads(self.rfile.read(n) or b"{}")

        def _route(self, method: str):
            url = urlparse(self.path)
            path, q = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if method == "GET" and path.startswith("/treeimg/"):
                    return self._tree_image(path)
                if method == "GET" and not path.startswith("/api/"):
                    return self._static(path)
                if path == "/api/characters" and method == "GET":
                    return self._json({"characters": app.names(), "model": app.cfg.model, "language": app.cfg.language,
                                       "pob": updater.status, "tool": updater.tool_status})
                if path == "/api/characters" and method == "POST":
                    body = self._body()
                    if body.get("poeCharacter"):
                        # A character from the game: imported from the PoE API into its own build file
                        name = builds.add_character_from_game(app.cfg, str(body.get("name") or ""),
                                                              str(body.get("poeCharacter") or ""))
                    else:
                        name = builds.add_character(app.cfg, str(body.get("name") or ""), str(body.get("build") or ""))
                    return self._json({"created": name, "characters": app.names()})
                if path == "/api/characters/delete" and method == "POST":
                    # Deletes the character's whole local folder (build, notes, plan, quests): this PC only
                    if self.client_address[0] not in LOOPBACK:
                        return self._json({"error": "Characters can only be deleted from this PC."}, 403)
                    name = str(self._body().get("name") or "")
                    if name not in app.names():
                        raise LookupError(f"Character '{name}' not found.")
                    shutil.rmtree(os.path.join(app.cfg.characters_dir, name))
                    with app.lock:
                        app.chars.pop(name, None)
                    return self._json({"characters": app.names()})
                if path == "/api/settings" and method == "GET":
                    return self._json(settings_payload(app.cfg))
                if path == "/api/settings" and method == "POST":
                    # The key is a secret and this server has no login: only this PC may change it
                    if self.client_address[0] not in LOOPBACK:
                        return self._json({"error": "Settings can only be changed from this PC."}, 403)
                    return self._json(save_settings(app, self._body()))
                if path == "/api/models" and method == "GET":
                    return self._json({"models": list_models(app.cfg)})
                if path == "/api/settings/test-connection" and method == "POST":
                    # Live check with the typed (or saved) key; the typed key is NOT saved by testing
                    if self.client_address[0] not in LOOPBACK:
                        return self._json({"error": "Settings can only be changed from this PC."}, 403)
                    body = self._body()
                    key = str(body.get("apiKey") or "").strip() or app.cfg.api_key
                    return self._json(test_opencode_connection(app.cfg, key, str(body.get("model") or "").strip()))
                if path == "/api/updates/check" and method == "POST":
                    if self.client_address[0] not in LOOPBACK:
                        return self._json({"error": "Updates can only be checked from this PC."}, 403)
                    return self._json(_start_update_check(app))
                if path == "/api/poe-login/status" and method == "GET":
                    return self._json(poe_login.status(app.cfg.pob_path))
                if path in ("/api/poe-login/start", "/api/poe-login/disconnect") and method == "POST":
                    # Starting/removing a login changes stored credentials: only from this PC
                    if self.client_address[0] not in LOOPBACK:
                        return self._json({"error": "The PoE login can only be changed from this PC."}, 403)
                    if path.endswith("/disconnect"):
                        poe_login.disconnect()
                        return self._json(poe_login.status(app.cfg.pob_path))
                    try:
                        url = poe_login.begin()
                    except poe_api.ImportFailed as e:
                        raise ValueError(str(e)) from None
                    return self._json({"url": url, **poe_login.status(app.cfg.pob_path)})
                if path == "/api/builds":
                    linked = {}
                    for n in app.names():
                        try:
                            linked[build_xml(os.path.join(app.cfg.characters_dir, n)).replace("\\", "/").lower()] = n
                        except ValueError:
                            pass
                    found = builds.list_builds(app.cfg)
                    for b in found:
                        b["character"] = linked.get(b["path"].lower())
                    return self._json({"dirs": builds.build_dirs(app.cfg), "builds": found})
                m = re.fullmatch(r"/api/c/([^/]+)/([\w/-]+)", path)
                if not m:
                    return self._json({"error": "Not found."}, 404)
                c = app.char(m.group(1))
                self._json(self._api(c, method, m.group(2), q))
            except LookupError as e:
                self._json({"error": str(e)}, 404)
            except (ValueError, pob.PobError) as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:  # keep the server alive, but report the error
                traceback.print_exc()
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def _api(self, c: Character, method: str, what: str, q: dict):
            tb = c.toolbox
            if method == "GET":
                if what == "overview":
                    ov = c.cached("overview", tb.overview)
                    history.record(c.folder, ov, c.mtime)  # snapshot when the build file has changed
                    return {**ov, "weak_spots": weak_spots(ov)} if "error" not in ov else ov
                if what == "craft/bases":
                    return c.cached("craft/bases", lambda: pob.craft(c.cfg.pob_path, c.xml, "bases", config=tb.config))  # cached() locks
                if what == "tradefilter":
                    slot = q.get("slot") or ""
                    return c.cached(f"tradefilter:{slot}", lambda: tb.trade_filter(slot))
                if what == "slots":
                    r = c.cached("slots", lambda: pob.slot_needs(c.cfg.pob_path, c.xml, config=tb.config))
                    return {**r, "endgame": is_endgame(c.cached("overview", tb.overview))} if "error" not in r else r
                if what == "tree":
                    return c.cached("tree", lambda: pob.tree(c.cfg.pob_path, c.xml, config=tb.config))
                if what == "passives":
                    pts = min(max(int(q.get("max_points") or 4), 1), 8)
                    return c.cached(f"passives{pts}", lambda: pob.suggest_passives(c.cfg.pob_path, c.xml, pts, 8, config=tb.config))
                if what == "passive":
                    node = q.get("node") or ""
                    r = c.cached(f"passive:{node}", lambda: pob.passive_node(c.cfg.pob_path, c.xml, node, config=tb.config))
                    return {**r, "condensed": condense_passive_node(r)} if "error" not in r else r
                if what == "gems":
                    skill = q.get("skill") or ""
                    max_tier = int(q.get("maxTier") or 0)
                    extra = int(q.get("extra") or 0)
                    r = c.cached(f"gems:{skill}:{max_tier}:{extra}", lambda: pob.gem_options(
                        c.cfg.pob_path, c.xml, skill, 8, max_tier=max_tier, extra_sockets=extra, config=tb.config))
                    if r.get("noDamage"):  # not a failure: the UI lists the allowed supports instead
                        r = {k: v for k, v in r.items() if k != "error"}
                    mana = (weak_spots(c.cached("overview", tb.overview)).get("mana") or {})
                    if mana.get("balance_without_leech", 0) < 0:  # also for skills without damage (e.g. Clarity on a buff)
                        # Negative mana balance: also show supports that help it (Spirit, leech, regeneration)
                        r = {**r, "manaFixes": c.cached("mana", lambda: pob.mana_supports(c.cfg.pob_path, c.xml, config=tb.config))}
                    return r
                if what == "skill-candidates":
                    return c.cached("skill-candidates", lambda: pob.gem_candidates(c.cfg.pob_path, c.xml, 8, config=tb.config))
                if what == "plan":
                    return json.loads(tb.run("show_plan", {}))
                if what == "history":
                    return {"entries": list(reversed(history.load(c.folder)))}
                if what == "power":
                    pts = min(max(int(q.get("max_points") or 4), 1), 8)
                    return c.cached(f"power{pts}", lambda: pob.passive_power(c.cfg.pob_path, c.xml, pts, config=tb.config))
                if what == "respec":
                    # Whole-tree plan: weakest allocated branches out, best targets in (DPS and EHP 1:1).
                    # Cached like the other PoB results; a build change rebuilds the character and its cache.
                    return c.cached("respec", lambda: json.loads(tb.run("passive_respec", {})))
                if what == "fulltree":
                    # The whole tree for this class built from scratch (same point budget, or ?level=100
                    # for the whole endgame tree): peel every calculated branch, then greedily re-allocate.
                    lvl = int(q.get("level") or 0)
                    return c.cached(f"fulltree:{lvl}", lambda: condense_respec_full(c, lvl))
                if what == "nextpoints":
                    # Where the next n level-up points should go, in walking order (no pruning).
                    n = min(max(int(q.get("n") or 4), 1), 12)
                    return c.cached(f"nextpoints:{n}", lambda: condense_respec(
                        pob.passive_respec(c.cfg.pob_path, c.xml, 12, config=c.toolbox.config, next_points=n)))
                if what == "quests":
                    return c.cached("quests", lambda: pob.quests(c.cfg.pob_path, c.xml, config=tb.config))
                if what == "inventory":
                    # Stage 0 of the inventory scanner: what does the API response carry besides the
                    # equipped items? Fetches the character fresh (same login as the import).
                    settings = character_settings(c.folder)
                    name = str(settings.get("poe_character") or "").strip()
                    if not name:
                        raise ValueError("This character was added from a build file, not imported from the game, "
                                         "so there is no API data to check. Import it by its in-game name first.")
                    try:
                        body = poe_api.fetch_character(c.cfg.pob_path, name, str(settings.get("realm") or "poe2"))
                    except poe_api.ImportFailed as e:
                        raise ValueError(str(e)) from None
                    return inventory.summarize(body)
                if what == "chat":
                    return {"messages": [m for m in c.assistant.messages if m["role"] in ("user", "assistant") and m.get("content")]}
                if what == "chat/status":  # progress while an answer is being worked out
                    return {"busy": c.chat_lock.locked(), "steps": list(c.chat_log), "partial": c.chat_partial}
            if method == "POST":
                body = self._body()
                if what == "compare":
                    text = body.get("text") or ""
                    if isinstance(text, dict):  # Windows PowerShell 5 sends Get-Content output as {"value": ...}
                        text = text.get("value") or ""
                    text = str(text).strip()
                    if not text:
                        raise ValueError("Paste an item text first.")
                    text = from_trade_site(text) or text  # text copied from the trade site has no "Rarity:" line
                    with c.lock:
                        r = pob.compare_item(c.cfg.pob_path, c.xml, text, str(body.get("slot") or "auto"), config=tb.config)
                    # Jewels: the UI shows the sockets itself, so it gets the structured result
                    if r.get("kind") == "jewel":
                        return r
                    out = condense_comparison(r)
                    if "error" not in out and out.get("options"):
                        with c.lock:
                            app = pob.appraise(c.cfg.pob_path, c.xml, text, out["options"][0]["slot"], config=tb.config)
                        out["appraisal"] = appraisal_summary(app, out)
                    return out
                if what == "compare-many":
                    # Many pasted items at once (hover each in game, Ctrl+C, paste them in one text):
                    # every item is tried against the worn gear, the result is one ranking per slot.
                    text = str(body.get("text") or "").strip()
                    if not text:
                        raise ValueError("Paste at least one item text first.")
                    _, items = extract_items(text)
                    if not items:
                        items = [from_trade_site(text) or text]
                    if len(items) > 60:
                        raise ValueError(f"That is {len(items)} items. Please paste at most 60 at a time.")
                    with c.lock:
                        return tb.compare_many(items, str(body.get("slot") or "auto"))
                if what in ("craft/mods", "craft/evaluate"):
                    args = {k: body.get(k) for k in ("base", "ilvl", "slot", "mods", "roll", "rank", "sockets", "runes")}
                    if what == "craft/mods":
                        key = f"craft/mods|{args['base']}|{args['ilvl']}"
                        return c.cached(key, lambda: pob.craft(c.cfg.pob_path, c.xml, "mods", args, config=tb.config))  # cached() locks
                    with c.lock:
                        return pob.craft(c.cfg.pob_path, c.xml, "evaluate", args, config=tb.config)
                if what == "plan":
                    op = body.pop("op", "")
                    if op not in ("add_plan_entry", "update_plan_entry", "remove_plan_entry", "recalculate_plan_entry"):
                        raise ValueError(f"Unknown plan operation: {op}")
                    return json.loads(tb.run(op, body))
                if what == "chat":
                    msg = str(body.get("message") or "").strip()
                    if not msg:
                        raise ValueError("Empty message.")
                    # One answer at a time per character: a second message waits instead of failing
                    if not c.chat_lock.acquire(timeout=600):
                        raise ValueError("The assistant is still busy with an earlier message. Try again in a moment.")
                    try:
                        c.chat_log = []
                        c.chat_partial = ""
                        t = time.time()
                        answer = c.assistant.ask(msg)
                        return {"answer": answer, "steps": c.chat_log, "seconds": round(time.time() - t, 1)}
                    except RuntimeError as e:  # OpenCode Go not reachable or no key
                        raise ValueError(str(e)) from None
                    finally:
                        c.chat_lock.release()
                if what == "refresh":
                    return refresh(c)
                if what == "quests":
                    return save_quests(c, body.get("values") or {})
                if what == "chat/reset":
                    c._reset()
                    return {"ok": True}
            raise LookupError("Not found.")

        def _static(self, path: str):
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            f = os.path.normpath(os.path.join(WEB, rel))
            if not f.startswith(WEB + os.sep) or not os.path.isfile(f):
                return self._send(404, b"not found", "text/plain")
            with open(f, "rb") as fh:
                body = fh.read()
            ctype = mimetypes.guess_type(f)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, body, ctype)

        def _tree_image(self, path: str):
            # Tree graphics from PoB's TreeData (only .webp/.png, only file names). Current PoB ships
            # .dds.zst atlases: a .png request for one is converted on the server (ddsconv) and
            # served from the local .tree-cache folder next to the PoB folder.
            m = re.fullmatch(r"/treeimg/(\w+)/([\w\-]+\.(webp|png))", path)
            f = m and os.path.join(app.cfg.pob_path, "src", "TreeData", m.group(1), m.group(2))
            if m and not os.path.isfile(f) and m.group(2).endswith(".png"):
                f = _converted_atlas(app, m.group(1), m.group(2))
            if not f or not os.path.isfile(f):
                return self._send(404, b"not found", "text/plain")
            with open(f, "rb") as fh:
                self._send(200, fh.read(), f"image/{m.group(3)}", "max-age=86400")

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

    return Handler


LOOPBACK = ("127.0.0.1", "localhost", "::1")
_convert_lock = threading.Lock()


def _sprite_spec(app: "App", version: str, png_name: str) -> dict | None:
    """Conversion spec (source atlas, used slices, grid) for a tree PNG, from a loaded character's
    cached tree data (tree.lua's spriteFiles). None when no character has loaded its tree yet."""
    with app.lock:
        chars = list(app.chars.values())
    for c in chars:
        tree = c.cache.get("tree") or {}
        spec = (tree.get("spriteFiles") or {}).get(png_name)
        if spec:
            return spec
    return None


def _converted_atlas(app: "App", version: str, png_name: str) -> str | None:
    """Path to the PNG converted from PoB's .dds.zst atlas, converting and caching it on first use.
    Returns None when the atlas or conversion is unavailable (e.g. a BC7 atlas): the canvas then
    falls back to drawing the node frame itself."""
    pob_dir = os.path.join(app.cfg.pob_path, "src", "TreeData", version)
    src = os.path.join(pob_dir, png_name[:-4] + ".dds.zst")
    if not os.path.isfile(src):
        return None
    cache_dir = os.path.join(os.path.dirname(os.path.abspath(app.cfg.pob_path)), ".tree-cache", version)
    dst = os.path.join(cache_dir, png_name)
    if os.path.isfile(dst):
        return dst
    spec = _sprite_spec(app, version, png_name) or {}
    with _convert_lock:
        if os.path.isfile(dst):
            return dst
        try:
            ddsconv.convert(src, dst, dll_path=os.path.join(app.cfg.pob_path, "runtime", "zstd.dll"),
                            slices=spec.get("slices"), cols=spec.get("cols"))
        except Exception:
            traceback.print_exc()
            return None
    return dst if os.path.isfile(dst) else None


MODEL_NAME = re.compile(r"^[\w.\-]{1,80}$")


def settings_payload(cfg) -> dict:
    """Settings for the Settings view. Never the key itself, only whether one is saved and its last 4 characters."""
    return {"model": cfg.model, "hasApiKey": bool(cfg.api_key),
            "apiKeyHint": ("…" + cfg.api_key[-4:]) if cfg.api_key else None,
            "keyFromEnv": "OPENCODE_API_KEY" in os.environ}


def save_settings(app: "App", body: dict) -> dict:
    """Applies Settings from the browser: a new API key (stored encrypted, secrets.py), a cleared key,
    and/or the model (written back to config.toml). Cached characters are rebuilt so the chat picks
    the new key/model up at once; that also starts a fresh conversation."""
    cfg = app.cfg
    if body.get("clearApiKey"):
        secrets.clear_api_key(cfg.api_key_path)
        cfg.api_key = ""
    key = str(body.get("apiKey") or "").strip()
    if key:
        if cfg.api_key_path:
            secrets.save_api_key(cfg.api_key_path, key)  # DPAPI errors surface as a 400 for the user
        cfg.api_key = key
    model = str(body.get("model") or "").strip()
    if model:
        if not MODEL_NAME.match(model):
            raise ValueError("Unknown model name.")
        cfg.model = model
        if cfg.config_path:
            app_config.save_model(cfg.config_path, model)
    app.forget_all()
    return settings_payload(cfg)


def _models_base(cfg) -> str:
    base = cfg.opencode_url
    return base[: -len("/openai/v1")] if base.endswith("/openai/v1") else base


def _http_error_code(e: Exception) -> str:
    """Maps a failed OpenCode request to a short code the UI translates."""
    if isinstance(e, urllib.error.HTTPError):
        return {401: "invalid_key", 403: "no_subscription"}.get(e.code, f"http_{e.code}")
    return "network"


def _fetch_tool_models(cfg, api_key: str) -> list:
    """Tool-capable chat models from OpenCode Go, fetched with the given key when there is one
    (with a key the list is what that key's plan actually covers). Raises ValueError(code)."""
    headers = {"User-Agent": "poe2-build-assistant"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(_models_base(cfg) + "/v1/models", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read()).get("data") or []
    except Exception as e:
        raise ValueError(_http_error_code(e)) from None
    return [{"id": m["id"], "name": m.get("name") or m["id"]} for m in data
            if m.get("type") == "chat" and ((m.get("capabilities") or {}).get("tools") or {}).get("supported")]


def list_models(cfg, api_key: str = "") -> list:
    """Tool-capable models for the Settings list. Empty on failure: typed model ids still work."""
    try:
        return _fetch_tool_models(cfg, api_key or getattr(cfg, "api_key", ""))
    except Exception:
        return []


def test_opencode_connection(cfg, api_key: str, model: str = "") -> dict:
    """Live check with a key: the model list with that key, then a one-word chat ping to the chosen
    model. Returns {ok, latencyMs, modelsCount, models, model}; raises ValueError(short code)."""
    if not api_key:
        raise ValueError("no_key")
    t0 = time.time()
    models = _fetch_tool_models(cfg, api_key)
    ids = [m["id"] for m in models]
    chosen = model if model in ids else (ids[0] if ids else (model or cfg.model))
    body = {"model": chosen, "messages": [{"role": "user", "content": "ping"}], "stream": False, "max_tokens": 1}
    req = urllib.request.Request(cfg.opencode_url + "/chat/completions", data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {api_key}",
        "User-Agent": "poe2-build-assistant/0.7.1", "x-opencode-session": _uuid4()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
    except Exception as e:
        raise ValueError(_http_error_code(e)) from None
    return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "modelsCount": len(models),
            "models": models, "model": chosen}


def _uuid4() -> str:
    import uuid
    return str(uuid.uuid4())


def _run_update_check(app: "App") -> None:
    """One update pass now (the same checks the background loop runs at startup and every 6 hours)."""
    cfg = app.cfg
    b = app.probe_build()
    if cfg.update_tool:
        updater.check_tool(log=lambda s: None, verify=lambda root: updater.verify_tool(root, cfg.pob_path, b),
                           repo=cfg.update_repo, branch=cfg.update_branch)
        if updater.tool_status.get("updated") and not updater.tool_status.get("restarting"):
            updater.tool_status["restart_needed"] = True   # a manual check never restarts the app by surprise
    if cfg.update_pob:
        before = updater.status.get("current")
        updater.check_and_update(cfg.pob_path, log=lambda s: None, build=b)
        if updater.status.get("updated") and updater.status.get("current") != before:
            app.forget_all()


def _start_update_check(app: "App") -> dict:
    threading.Thread(target=_run_update_check, args=(app,), daemon=True).start()
    return {"tool": updater.tool_status, "pob": updater.status}


def condense_respec_full(c: "Character", level: int = 0) -> dict:
    """Full-tree plan for the Tree view: passive_respec with full=True, condensed for the UI.
    level>0 budgets that target character level instead of the current one (the whole endgame tree)."""
    r = pob.passive_respec(c.cfg.pob_path, c.xml, 12, config=c.toolbox.config, full=True, target_level=level)
    return condense_respec(r)


def save_quests(c: "Character", values: dict) -> dict:
    """Stores quest progress and the act penalty in the character's quests.json.
    Only settings that PoB offers for quests (and the resistance penalty) are accepted."""
    known = c.cached("quests", lambda: pob.quests(c.cfg.pob_path, c.xml, config=c.toolbox.config))
    allowed = {"resistancePenalty": [o["value"] for o in known["penalty"]["options"]]}
    for q in known["quests"]:
        allowed[q["var"]] = [True, False] if q["type"] == "check" else q["options"]
    overlay = {}
    if os.path.isfile(c.toolbox.config):
        with open(c.toolbox.config, encoding="utf-8") as f:
            overlay = json.load(f)
    for k, v in values.items():
        if k not in allowed or v not in allowed[k]:
            raise ValueError(f"Unknown quest setting or value: {k} = {v!r}")
        overlay[k] = v
    with open(c.toolbox.config, "w", encoding="utf-8") as f:
        json.dump(overlay, f, ensure_ascii=False, indent=1)
    # Every number depends on these settings: drop all cached results
    c.cache = {}
    c.toolbox._overview = None
    return c.cached("quests", lambda: pob.quests(c.cfg.pob_path, c.xml, config=c.toolbox.config))


_import_times: dict[str, float] = {}
_import_lock = threading.Lock()


def import_from_api(c: "Character", settings: dict) -> dict:
    """Imports the character from the PoE API (poe_character in character.toml) into its build file.
    The build's own Configuration (quests, act, enemy settings) is kept; the old file is saved as .bak.
    With pob_gui_build set, the result is also copied into that PoB build while the PoB window is closed."""
    name = str(settings.get("poe_character") or "").strip()
    with _import_lock:
        last = _import_times.get(c.name, 0)
        if time.time() - last < 20:
            raise ValueError("Imported just now. Try again in a few seconds.")
        _import_times[c.name] = time.time()
    with c.lock:
        r = importer.run_import(c.cfg.pob_path, name, str(settings.get("realm") or "poe2"), c.xml)
    gui = settings.get("pob_gui_build")
    copied = None
    if gui:
        if poe_api.pob_window_open():
            copied = False  # PoB would overwrite it when saving
        else:
            shutil.copyfile(c.xml, gui)
            copied = True
    return {"character": r.get("character"), "level": r.get("level"), "copiedToPob": copied}


def refresh(c: "Character") -> dict:
    """Re-imports the character, then reads the build again: from the PoE API if character.toml names the
    character (poe_character), otherwise with its refresh_url (a local tool that rewrites the build file)."""
    settings = character_settings(c.folder)
    url = settings.get("refresh_url")
    before = os.path.getmtime(c.xml)
    result = {"imported": False, "changes": []}
    if settings.get("poe_character"):
        result.update(imported=True, importInfo=import_from_api(c, settings))
    elif url:
        u = urlparse(url)
        if u.scheme not in ("http", "https") or u.hostname not in LOOPBACK:
            raise ValueError("refresh_url in character.toml must be an http(s) address on this PC (127.0.0.1 or localhost).")
        req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                body = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except ValueError:
                msg = None
            raise ValueError(f"Import failed: {msg or e.reason}") from None
        except (urllib.error.URLError, OSError) as e:
            raise ValueError(f"The import at {url} is not reachable: {getattr(e, 'reason', e)}") from None
        if isinstance(body, dict) and body.get("error"):
            raise ValueError(f"Import failed: {body['error']}")
        changes = (body.get("importInfo") or {}).get("changes") if isinstance(body, dict) else None
        result.update(imported=True, changes=[str(x) for x in changes] if isinstance(changes, list) else [])
    c.fresh()
    result["buildChanged"] = os.path.getmtime(c.xml) != before
    return result


class DualServer(ThreadingHTTPServer):
    """Answers http and, if a certificate is configured, https on the same port.
    Some embedded browsers (e.g. display widgets) only open https addresses.
    The first byte of a connection tells whether the browser starts a TLS handshake."""
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second server bind the same port, and requests then reach either one
    # (an old version keeps answering). Bind exclusively instead: a second start fails with a clear error.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, addr, handler, cert: str | None = None, key: str | None = None):
        super().__init__(addr, handler)
        self.tls = None
        if cert and key:
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.load_cert_chain(cert, key)

    def finish_request(self, request, client_address):
        if self.tls:
            try:
                request.settimeout(5)
                if request.recv(1, socket.MSG_PEEK) == b"\x16":  # TLS handshake
                    request = self.tls.wrap_socket(request, server_side=True)
                request.settimeout(None)
            except (OSError, ssl.SSLError):
                return  # e.g. the browser rejected the certificate
        super().finish_request(request, client_address)

    def handle_error(self, request, client_address):
        # A connection the browser dropped is normal (reload, restart.cmd); print only real errors
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)


def serve(cfg, host: str = "127.0.0.1", port: int = 8766) -> None:
    app = App(cfg)
    try:
        httpd = DualServer((host, port), make_handler(app), cfg.tls_cert, cfg.tls_key)
    except OSError:
        sys.exit(f"Port {port} is already in use, probably by an assistant that is still running. "
                 "Use restart.cmd, or stop the other program first.")
    updater.tool_status["current"] = updater.tool_version()  # the page reloads when this changes after an update
    if os.path.isfile(os.path.join(cfg.pob_path, ".version")):
        updater.status["current"] = updater.current_version(cfg.pob_path)
    if cfg.update_pob or cfg.update_tool:
        # Game data comes from Path of Building, and the tool itself from GitHub: keep both current
        # (checks now and every few hours). restart.cmd only knows the standard port.
        updater.run_in_background(cfg.pob_path, on_update=app.forget_all, update_pob=cfg.update_pob,
                                  update_tool=cfg.update_tool, can_restart=port == 8766, build=app.probe_build,
                                  repo=cfg.update_repo, branch=cfg.update_branch)
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print(f"PoE2 build assistant: http://{shown}:{port}" + (f"  and  https://{shown}:{port}" if httpd.tls else "")
          + "  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
