"""Smoke tests for the web server without PoB and without OpenCode Go.

    python -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from http.server import ThreadingHTTPServer  # noqa: E402

from poe2_assistant.config import Config  # noqa: E402
from poe2_assistant.server import App, make_handler  # noqa: E402


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(cls.tmp.name, "chars", "ranger"))
        os.makedirs(os.path.join(cls.tmp.name, "chars", "witch"))
        with open(os.path.join(cls.tmp.name, "chars", "witch", "character.toml"), "w") as f:
            f.write('build = "missing.xml"\n')
        os.makedirs(os.path.join(cls.tmp.name, "chars", "remote"))
        with open(os.path.join(cls.tmp.name, "chars", "remote", "build.xml"), "w") as f:
            f.write("<PathOfBuilding2/>")
        with open(os.path.join(cls.tmp.name, "chars", "remote", "character.toml"), "w") as f:
            f.write('build = "build.xml"\nrefresh_url = "http://example.com/import"\n')
        with open(os.path.join(cls.tmp.name, "secret.txt"), "w") as f:
            f.write("do not serve")
        cfg = Config(pob_path=cls.tmp.name, opencode_url="http://127.0.0.1:1/openai/v1", model="m",
                     characters_dir=os.path.join(cls.tmp.name, "chars"), language="English",
                     api_key_path=os.path.join(cls.tmp.name, ".api-key.dpapi"),
                     config_path=os.path.join(cls.tmp.name, "config.toml"))
        cls.cfg = cfg
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(cfg)))
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_index_is_served(self):
        code, body = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn(b"PoE2 Build Assistant", body)

    def test_characters(self):
        code, body = self.get("/api/characters")
        self.assertEqual(json.loads(body)["characters"], ["ranger", "remote", "witch"])

    def test_refresh_url_must_be_on_this_pc(self):
        req = urllib.request.Request(self.base + "/api/c/remote/refresh", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        with cm.exception as e:
            self.assertEqual(e.code, 400)
            self.assertIn("on this PC", json.loads(e.read())["error"])

    def test_character_toml_with_missing_build(self):
        code, body = self.get("/api/c/witch/overview")
        self.assertEqual(code, 400)
        self.assertIn("does not exist", json.loads(body)["error"])

    def test_no_files_outside_the_web_folder(self):
        for p in ("/../secret.txt", "/..%2f..%2fsecret.txt", "/%2e%2e/%2e%2e/config.py", "/treeimg/x/../../secret.txt"):
            self.assertEqual(self.get(p)[0], 404, p)

    def test_unknown_character(self):
        code, body = self.get("/api/c/nobody/overview")
        self.assertEqual(code, 404)
        self.assertIn("not found", json.loads(body)["error"])

    def test_settings_model_is_saved_and_key_never_returned(self):
        code, body = self.get("/api/settings")
        self.assertEqual(code, 200)
        settings = json.loads(body)
        self.assertEqual(settings["model"], "m")
        self.assertFalse(settings["hasApiKey"])
        self.assertNotIn("apiKey", settings)

        code, body = self.post("/api/settings", {"model": "kimi-k3"})
        self.assertEqual(code, 200, body)
        self.assertEqual(body["model"], "kimi-k3")
        with open(os.path.join(self.tmp.name, "config.toml"), encoding="utf-8") as f:
            self.assertIn('model = "kimi-k3"', f.read())
        code, body = self.get("/api/settings")
        self.assertEqual(json.loads(body)["model"], "kimi-k3")

        # a bad model name is rejected and changes nothing
        code, body = self.post("/api/settings", {"model": "not a model!"})
        self.assertEqual(code, 400, body)
        self.assertEqual(self.cfg.model, "kimi-k3")
        # clearing a key that was never saved is fine
        code, body = self.post("/api/settings", {"clearApiKey": True})
        self.assertEqual(code, 200, body)
        self.assertFalse(body["hasApiKey"])

    @unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
    def test_settings_api_key_is_saved_encrypted(self):
        code, body = self.post("/api/settings", {"apiKey": "sk-test-1234"})
        self.assertEqual(code, 200, body)
        self.assertTrue(body["hasApiKey"])
        self.assertEqual(body["apiKeyHint"], "…1234")
        self.assertNotIn("sk-test-1234", json.dumps(body))
        path = os.path.join(self.tmp.name, ".api-key.dpapi")
        with open(path, encoding="ascii") as f:
            self.assertNotIn("sk-test-1234", f.read())  # encrypted, not plain text
        from poe2_assistant import secrets  # noqa: E402
        self.assertEqual(secrets.load_api_key(path), "sk-test-1234")
        code, body = self.post("/api/settings", {"clearApiKey": True})
        self.assertEqual(code, 200, body)
        self.assertFalse(body["hasApiKey"])
        self.assertFalse(os.path.exists(path))

    def test_compare_many_route(self):
        from unittest import mock  # noqa: E402
        from poe2_assistant.tools import Toolbox  # noqa: E402
        text = "Item Class: Rings\nRarity: Rare\nX\n--------\nItem Level: 1"
        with mock.patch("poe2_assistant.tools.pob.compare_item", return_value={"error": "bad item"}), \
                mock.patch.object(Toolbox, "_with_chaos", lambda self, out: out):
            code, body = self.post("/api/c/remote/compare-many", {"text": text})
        self.assertEqual(code, 200, body)
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["rows"], [])
        self.assertEqual(body["errors"][0]["error"], "bad item")

    def test_skill_candidates_route(self):
        from unittest import mock  # noqa: E402
        payload = {"mainSkill": "Killing Palm", "mainDps": 12.6,
                   "candidates": [{"name": "Ice Strike", "dps": 11.3, "percentOfMain": 89.8}]}
        with mock.patch("poe2_assistant.server.pob.gem_candidates", return_value=payload) as m:
            code, body = self.get("/api/c/remote/skill-candidates")
        self.assertEqual(code, 200, body)
        data = json.loads(body)
        self.assertEqual(data["candidates"][0]["name"], "Ice Strike")
        m.assert_called_once()

    def test_fulltree_route_with_level(self):
        from unittest import mock  # noqa: E402
        payload = {"respec": {"remove": [], "add": [{"name": "N", "points": 1, "id": 5, "ids": [5]}],
                              "fullTree": True, "targetLevel": 100}}
        with mock.patch("poe2_assistant.server.pob.passive_respec", return_value=payload) as m:
            code, body = self.get("/api/c/remote/fulltree?level=100")
        self.assertEqual(code, 200, body)
        data = json.loads(body)
        self.assertTrue(data["respec_suggestion"]["fullTree"])
        self.assertTrue(m.call_args.kwargs.get("full"))
        self.assertEqual(m.call_args.kwargs.get("target_level"), 100)

    def test_test_connection_route(self):
        from unittest import mock  # noqa: E402
        ok = {"ok": True, "latencyMs": 42, "modelsCount": 1, "models": [{"id": "m1", "name": "M1"}], "model": "m1"}
        with mock.patch("poe2_assistant.server.test_opencode_connection", return_value=ok) as tc:
            code, body = self.post("/api/settings/test-connection", {"apiKey": "sk-x", "model": "m1"})
        self.assertEqual(code, 200, body)
        self.assertEqual(body["modelsCount"], 1)
        self.assertEqual(tc.call_args.args[1], "sk-x")   # the typed key is used, not saved
        with mock.patch("poe2_assistant.server.test_opencode_connection", side_effect=ValueError("invalid_key")):
            code, body = self.post("/api/settings/test-connection", {"apiKey": "bad"})
        self.assertEqual(code, 400, body)
        self.assertEqual(body["error"], "invalid_key")

    def test_poe_login_routes(self):
        from unittest import mock  # noqa: E402
        with mock.patch("poe2_assistant.server.poe_login.status",
                        return_value={"state": "idle", "connected": False, "pobLoginSaved": True}):
            code, body = self.get("/api/poe-login/status")
        self.assertEqual(code, 200, body)
        self.assertTrue(json.loads(body)["pobLoginSaved"])
        with mock.patch("poe2_assistant.server.poe_login.begin", return_value="https://www.pathofexile.com/oauth/authorize?x=1") as begin, \
                mock.patch("poe2_assistant.server.poe_login.status", return_value={"state": "waiting", "connected": False}):
            code, body = self.post("/api/poe-login/start", {})
        self.assertEqual(code, 200, body)
        self.assertIn("oauth/authorize", body["url"])
        begin.assert_called_once()

    def test_delete_character(self):
        folder = os.path.join(self.tmp.name, "chars", "todelete")
        os.makedirs(folder)
        code, body = self.post("/api/characters/delete", {"name": "todelete"})
        self.assertEqual(code, 200, body)
        self.assertNotIn("todelete", body["characters"])
        self.assertFalse(os.path.exists(folder))
        code, body = self.post("/api/characters/delete", {"name": "todelete"})
        self.assertEqual(code, 404, body)

    def test_character_without_build_reports_error(self):
        code, body = self.get("/api/c/ranger/overview")
        self.assertEqual(code, 400)
        self.assertIn("exactly one build XML", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
