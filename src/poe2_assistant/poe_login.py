"""The app's own PoE account login (OAuth 2.0 + PKCE, mirroring Path of Building's flow).

begin() opens the browser at pathofexile.com/oauth/authorize; GGG redirects to a tiny loopback
server on localhost (ports 49082-49084, the same PoB uses for its client), which exchanges the
code for tokens and stores them encrypted (DPAPI, poe_api.save_own_token). The password is only
ever entered on pathofexile.com. Tokens are never returned to the browser: status() reports only
whether a login exists and when it expires.

Scopes are deliberately narrower than PoB's: profile/leagues/characters, no trade (this tool
never trades). The client id is PoB's public one ("pob"), like the import token reuse before it.
"""
import base64
import hashlib
import json
import secrets as py_secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import poe_api

SCOPES = ["account:profile", "account:leagues", "account:characters"]
PORTS = (49082, 49083, 49084)
TIMEOUT = 180

_lock = threading.Lock()
state = {"state": "idle", "message": ""}   # idle | waiting | done | error


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge) for one login attempt."""
    verifier = _b64url(py_secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def status(pob_path: str = "") -> dict:
    own = poe_api.own_token()
    return {"state": state["state"], "message": state["message"],
            "connected": bool(own), "expiresAt": own.get("expiry") if own else None,
            "pobLoginSaved": poe_api.pob_login_saved(pob_path) if pob_path else False}


def disconnect() -> dict:
    with _lock:
        state.update(state="idle", message="")
    try:
        import os
        if os.path.isfile(poe_api.TOKEN_FILE):
            os.remove(poe_api.TOKEN_FILE)
    except OSError:
        pass
    return status()


class _Callback(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # quiet
        pass

    def _page(self, ok: bool, text: str):
        body = (f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8">
<title>PoE2 Build Assistant</title><style>body{{background:#121212;color:#fff;font-family:system-ui;
display:flex;height:100vh;margin:0;align-items:center;justify-content:center}}div{{text-align:center}}
h1{{color:{'#4CAF50' if ok else '#e5534b'}}}</style></head><body><div><h1>{text}</h1>
<p>Możesz wrócić do programu.</p></div></body></html>""").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        code = (q.get("code") or [None])[0]
        err = (q.get("error_description") or q.get("error") or [None])[0]
        self.server.callback_result = {"code": code, "state": (q.get("state") or [None])[0], "error": err}
        self._page(code is not None and not err, "Połączenie udane" if code else "Logowanie nieudane")


def _exchange(code: str, verifier: str, redirect_uri: str) -> dict:
    body = urllib.parse.urlencode({
        "client_id": poe_api.CLIENT_ID, "grant_type": "authorization_code", "code": code,
        "redirect_uri": redirect_uri, "scope": " ".join(SCOPES), "code_verifier": verifier}).encode()
    req = urllib.request.Request(poe_api.TOKEN_URL, data=body, headers={
        "User-Agent": "poe2-build-assistant", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = (json.loads(e.read()).get("error_description") or "")
        except Exception:
            msg = ""
        raise poe_api.ImportFailed(f"PoE login failed (HTTP {e.code}){': ' + msg if msg else ''}") from None


def begin() -> str:
    """Starts the login flow in a thread and returns the authorization URL (also opened in the browser)."""
    verifier, challenge = pkce_pair()
    expected_state = py_secrets.token_hex(16)
    server = None
    for port in PORTS:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), _Callback)
            break
        except OSError:
            continue
    if server is None:
        raise poe_api.ImportFailed("Ports 49082-49084 are busy (Path of Building may be logging in). Try again in a moment.")
    actual_port = server.server_address[1]
    redirect_uri = f"http://localhost:{actual_port}"
    url = ("https://www.pathofexile.com/oauth/authorize?"
           + urllib.parse.urlencode({"client_id": poe_api.CLIENT_ID, "response_type": "code",
                                     "scope": " ".join(SCOPES), "state": expected_state,
                                     "code_challenge": challenge, "code_challenge_method": "S256",
                                     "redirect_uri": redirect_uri}))
    with _lock:
        state.update(state="waiting", message="")

    def wait_for_login():
        try:
            server.timeout = TIMEOUT
            deadline = time.time() + TIMEOUT
            server.callback_result = {}
            while time.time() < deadline and not server.callback_result.get("code") and not server.callback_result.get("error"):
                server.handle_request()
            res = server.callback_result
            if res.get("error"):
                raise poe_api.ImportFailed(f"PoE login was cancelled or failed: {res['error']}")
            if not res.get("code"):
                raise poe_api.ImportFailed("PoE login timed out. Try again from Settings.")
            if res.get("state") != expected_state:
                raise poe_api.ImportFailed("PoE login state mismatch. Try again from Settings.")
            tok = _exchange(res["code"], verifier, redirect_uri)
            poe_api.save_own_token(tok["access_token"], tok.get("refresh_token") or "", tok["expires_in"])
            with _lock:
                state.update(state="done", message="")
        except Exception as e:
            with _lock:
                state.update(state="error", message=str(e))
        finally:
            server.server_close()

    threading.Thread(target=wait_for_login, daemon=True).start()
    try:
        webbrowser.open(url)
    except Exception:
        pass   # the URL is also returned, the UI shows it as a fallback link
    return url
