"""Fetches a character from the official Path of Exile API with the login that Path of Building saved.

It is the same request PoB makes when you press "Import" (GET /character/<realm>/<name>). The OAuth token
is read from PoB's Settings.xml. If the access token has expired, it is renewed with the refresh token, but
only while the PoB window is closed: PoB keeps the old refresh token in memory and would write it back on
exit, which would log PoB out.
"""
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from . import secrets

API = "https://api.pathofexile.com"
TOKEN_URL = "https://www.pathofexile.com/oauth/token"
# The app's own PoE login (Settings / Add character dialog, poe_login.py), stored encrypted (DPAPI)
# next to config.toml. It is preferred over the login Path of Building saved; that stays a fallback.
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # user folder (system/ is one level below it)
TOKEN_FILE = os.path.join(REPO, ".poe-token.dpapi")
CLIENT_ID = "pob"   # Path of Building's public OAuth client; the login flow mirrors PoB's (poe_login.py)
# PoB's program file: installed releases use spaces, the source layout (runtime/) keeps the placeholder
POB_EXES = ("Path of Building-PoE2.exe", "Path{space}of{space}Building-PoE2.exe")


class ImportFailed(RuntimeError):
    pass


def _settings_path(pob: str) -> str:
    """PoB keeps its settings in src/Settings.xml of its folder (pob = the folder from config.toml)."""
    for p in (os.path.join(pob, "src", "Settings.xml"), os.path.join(pob, "Settings.xml")):
        if os.path.isfile(p):
            return p
    return os.path.join(pob, "src", "Settings.xml")


def _user_agent(pob_src: str) -> str:
    """The same user agent PoB sends (its version from manifest.xml)."""
    for p in (os.path.join(pob_src, "manifest.xml"), os.path.join(pob_src, "src", "manifest.xml")):
        if os.path.isfile(p):
            m = re.search(r'<Version number="([^"]+)"', open(p, encoding="utf-8").read())
            if m:
                return "Path of Building/" + m.group(1)
    return "Path of Building/?"


def _accounts(pob_src: str) -> tuple[str, dict]:
    p = _settings_path(pob_src)
    if not os.path.exists(p):
        raise ImportFailed("PoB's settings were not found. Import the character once in PoB so that the login is saved.")
    xml = open(p, encoding="utf-8").read()
    m = re.search(r"<Accounts\b[^>]*/?>", xml)
    if not m:
        raise ImportFailed("No PoE login is saved in PoB. Import the character once in PoB.")
    return xml, dict(re.findall(r'(\w+)="([^"]*)"', m.group(0)))


def pob_window_open() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                             errors="replace", timeout=20).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return True  # unknown: behave as if open, so the refresh token is never rotated under PoB
    return any(f'"{exe.lower()}"' in out for exe in POB_EXES)


def _refresh(pob_src: str, xml: str, attrs: dict) -> str:
    if pob_window_open():
        raise ImportFailed("The PoE login has expired and the PoB window is open. Either import once in PoB (that renews "
                           "the login) or close PoB and try again.")
    body = urllib.parse.urlencode({"client_id": "pob", "grant_type": "refresh_token",
                                   "refresh_token": attrs.get("lastRefreshToken", "")}).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, headers={"User-Agent": _user_agent(pob_src),
                                                                "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.load(r)
    except urllib.error.HTTPError as e:
        raise ImportFailed(f"The login could not be renewed (HTTP {e.code}). Import once in PoB and log in there again.") from None
    new = {"lastToken": tok["access_token"], "lastRefreshToken": tok.get("refresh_token", attrs.get("lastRefreshToken", "")),
           "tokenExpiry": str(int(time.time()) + int(tok["expires_in"]))}

    def patch(tag: str) -> str:
        for k, v in new.items():
            tag = (re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', tag) if re.search(rf'\b{k}="', tag)
                   else tag.replace("<Accounts", f'<Accounts {k}="{v}"', 1))
        return tag
    xml = re.sub(r"<Accounts\b[^>]*/?>", lambda m: patch(m.group(0)), xml, count=1)
    p = _settings_path(pob_src)
    with open(p + ".tmp", "w", encoding="utf-8", newline="") as f:
        f.write(xml)
    os.replace(p + ".tmp", p)
    return new["lastToken"]


def own_token() -> dict | None:
    """The app's own saved PoE login ({access, refresh, expiry} epoch seconds), or None."""
    raw = secrets.load_secret(TOKEN_FILE)
    if not raw:
        return None
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) and d.get("access") else None
    except ValueError:
        return None


def save_own_token(access: str, refresh: str, expires_in: int) -> dict:
    d = {"access": access, "refresh": refresh, "expiry": int(time.time()) + int(expires_in)}
    secrets.save_secret(TOKEN_FILE, json.dumps(d))
    return d


def _refresh_own(d: dict) -> dict:
    """Renews the app's own login (refresh tokens rotate: the new pair is saved at once)."""
    body = urllib.parse.urlencode({"client_id": CLIENT_ID, "grant_type": "refresh_token",
                                   "refresh_token": d.get("refresh") or ""}).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, headers={"User-Agent": _user_agent(""),
                                                                "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.load(r)
    except Exception as e:
        raise ImportFailed(f"The saved PoE login could not be renewed ({e}). Reconnect it in Settings.") from None
    return save_own_token(tok["access_token"], tok.get("refresh_token") or d.get("refresh") or "", tok["expires_in"])


def _own_access_token() -> str | None:
    """Access token from the app's own login, renewed first when expired. None to fall back to PoB's login."""
    d = own_token()
    if not d:
        return None
    if int(d.get("expiry") or 0) >= time.time() + 60:
        return d["access"]
    try:
        return _refresh_own(d)["access"]
    except Exception:
        return None   # the PoB login may still work; the caller falls back to it


def pob_login_saved(pob_src: str) -> bool:
    """Whether Path of Building has a PoE login saved (Settings.xml has a token)."""
    try:
        _xml, attrs = _accounts(pob_src)
        return bool(attrs.get("lastToken"))
    except Exception:
        return False


def fetch_character(pob_src: str, name: str, realm: str = "poe2") -> str:
    """The character data as JSON text, as the API returns it.
    Uses the app's own login when connected (Settings), else the login saved in Path of Building."""
    token = _own_access_token()
    xml = attrs = None
    if not token:
        xml, attrs = _accounts(pob_src)
        token = attrs.get("lastToken")
        if not token:
            raise ImportFailed("No PoE login yet. Connect your account in Settings (or log in once in Path of Building).")
        if int(float(attrs.get("tokenExpiry") or 0)) < time.time() + 60:
            token = _refresh(pob_src, xml, attrs)
    req = urllib.request.Request(f"{API}/character/{realm}/{urllib.parse.quote(name)}",
                                 headers={"Authorization": "Bearer " + token, "User-Agent": _user_agent(pob_src)})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise ImportFailed("The PoE API says: too many requests. Try again in a few minutes.") from None
        if e.code == 401:
            raise ImportFailed("The PoE API rejects the login. Import once in PoB and log in there again.") from None
        if e.code == 404:
            raise ImportFailed(f"The PoE API does not know a character named '{name}' on this account.") from None
        raise ImportFailed(f"PoE API error HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise ImportFailed(f"The PoE API is not reachable: {e.reason}") from None
    if not body or body == "false" or '"character"' not in body:
        raise ImportFailed("The PoE API returned no character data.")
    return body


def keep_config(fresh_xml: str, current_xml: str) -> str:
    """The freshly imported build with the <Config> block of the current build (quests, act, enemy settings)."""
    cfg = re.search(r"<Config\b.*?</Config>", current_xml, re.S)
    if not cfg or not re.search(r"<Config\b.*?</Config>", fresh_xml, re.S):
        raise ImportFailed("The Configuration block was not found in the build file.")
    return re.sub(r"<Config\b.*?</Config>", lambda _: cfg.group(0), fresh_xml, count=1, flags=re.S)
