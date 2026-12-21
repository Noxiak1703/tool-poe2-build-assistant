"""PoE account login: PKCE pair shape and the encrypted own-token store.

    python -m unittest discover -s tests
"""
import base64
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import poe_api, poe_login  # noqa: E402


class Pkce(unittest.TestCase):
    def test_challenge_matches_verifier(self):
        verifier, challenge = poe_login.pkce_pair()
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        self.assertEqual(challenge, expected)
        self.assertGreaterEqual(len(verifier), 43)


@unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
class OwnToken(unittest.TestCase):
    def test_roundtrip_and_no_plain_text(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, ".poe-token.dpapi")
            with mock.patch.object(poe_api, "TOKEN_FILE", path):
                self.assertIsNone(poe_api.own_token())
                poe_api.save_own_token("access-123", "refresh-456", 3600)
                d = poe_api.own_token()
                self.assertEqual(d["access"], "access-123")
                self.assertEqual(d["refresh"], "refresh-456")
                self.assertGreater(d["expiry"], 0)
                with open(path, encoding="ascii") as f:
                    self.assertNotIn("access-123", f.read())


class Callback(unittest.TestCase):
    def test_code_lands_on_the_server_result(self):
        # Regression: the waiting thread must see the code the handler received (it previously
        # read a class attribute while the handler wrote an instance attribute, so the exchange
        # never happened and only the timeout fired).
        import threading
        import urllib.request
        from http.server import ThreadingHTTPServer

        server = ThreadingHTTPServer(("127.0.0.1", 0), poe_login._Callback)
        server.callback_result = {}
        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/?code=abc&state=xyz", timeout=10) as r:
            self.assertEqual(r.status, 200)
        t.join(timeout=10)
        server.server_close()
        self.assertEqual(server.callback_result.get("code"), "abc")
        self.assertEqual(server.callback_result.get("state"), "xyz")


if __name__ == "__main__":
    unittest.main()
