"""Tests for the OpenCode Go chat client, the encrypted key store and config.toml writing.

    python -m unittest discover -s tests
"""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import config, secrets  # noqa: E402
from poe2_assistant.agent import Assistant  # noqa: E402
from poe2_assistant.server import list_models  # noqa: E402
from poe2_assistant.tools import Toolbox  # noqa: E402


def sse(chunks):
    lines = []
    for c in chunks:
        lines.append(b"data: " + (c if isinstance(c, bytes) else json.dumps(c).encode()) + b"\n\n")
    lines.append(b"data: [DONE]\n\n")
    return io.BytesIO(b"".join(lines))


def fake_response(data: bytes):
    return io.BytesIO(data)


class ChatClient(unittest.TestCase):
    def assistant(self, **kw):
        return Assistant("https://opencode.ai/inference/go/openai/v1", "kimi-k3", mock.Mock(spec=Toolbox),
                         api_key="sk-test", **kw)

    def test_streamed_text_and_tool_call_are_assembled(self):
        chunks = [
            {"choices": [{"delta": {"content": "Hel"}}]},
            {"choices": [{"delta": {"reasoning_content": "thinking aloud"}}]},
            {"choices": [{"delta": {"content": "lo"}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1",
                                                     "function": {"name": "build_overview", "arguments": ""}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]}}]},
        ]
        seen = {}
        seen_text = []

        def fake_urlopen(req, timeout=None):
            seen["url"] = req.full_url
            seen["headers"] = {k.lower(): v for k, v in req.headers.items()}
            seen["body"] = json.loads(req.data)
            return sse(chunks)

        a = self.assistant(on_text=seen_text.append)
        with mock.patch("poe2_assistant.agent.urllib.request.urlopen", fake_urlopen):
            msg = a._chat()
        self.assertEqual(msg["content"], "Hello")
        self.assertEqual(msg["tool_calls"], [{"id": "call_1", "type": "function",
                                              "function": {"name": "build_overview", "arguments": "{}"}}])
        self.assertEqual(seen_text[-1], "Hello")  # reasoning_content never shown as answer text
        self.assertEqual(seen["url"], "https://opencode.ai/inference/go/openai/v1/chat/completions")
        self.assertEqual(seen["headers"]["authorization"], "Bearer sk-test")
        self.assertEqual(seen["headers"]["x-opencode-session"], a.session_id)
        self.assertTrue(seen["headers"]["user-agent"].startswith("poe2-build-assistant/"))
        self.assertEqual(seen["body"]["model"], "kimi-k3")
        self.assertTrue(seen["body"]["stream"])

    def test_missing_key_fails_before_any_request(self):
        a = Assistant("https://opencode.ai/inference/go/openai/v1", "kimi-k3", mock.Mock(spec=Toolbox))
        with self.assertRaises(RuntimeError) as cm:
            a._chat()
        self.assertIn("Settings", str(cm.exception))

    def test_tool_result_is_sent_back_with_tool_call_id(self):
        tb = mock.Mock(spec=Toolbox)
        tb.run.return_value = '{"dps": 1}'
        tb.add_item.return_value = 1
        chunks = [
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_9",
                                                    "function": {"name": "build_overview", "arguments": "{}"}}]}}]},
            {"choices": [{"delta": {"content": "Done. "}}]},
        ]
        final = [{"choices": [{"delta": {"content": "Your DPS is 1."}}]}]
        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            return sse(chunks if calls["n"] == 1 else final)

        a = Assistant("https://x/openai/v1", "m", tb, api_key="k")
        with mock.patch("poe2_assistant.agent.urllib.request.urlopen", fake_urlopen):
            self.assertEqual(a.ask("summarise"), "Your DPS is 1.")
        tb.run.assert_called_once_with("build_overview", {})
        tool_msg = a.messages[-2]
        self.assertEqual(tool_msg["role"], "tool")
        self.assertEqual(tool_msg["tool_call_id"], "call_9")
        sent = a.messages[2]  # system, user, assistant(tool_calls), tool, assistant(answer)
        self.assertEqual(sent["tool_calls"][0]["id"], "call_9")


class ModelList(unittest.TestCase):
    def test_only_chat_models_with_tools_are_listed(self):
        payload = {"data": [
            {"id": "kimi-k3", "name": "Kimi K3", "type": "chat", "capabilities": {"tools": {"supported": True}}},
            {"id": "gemini-decision-1", "type": "decision", "capabilities": {"tools": {"supported": True}}},
            {"id": "text-embedding-3-small", "type": "embedding", "capabilities": {"tools": {"supported": True}}},
            {"id": "no-tools", "type": "chat", "capabilities": {"tools": {"supported": False}}},
        ]}
        cfg = mock.Mock(opencode_url="https://opencode.ai/inference/go/openai/v1")
        with mock.patch("poe2_assistant.server.urllib.request.urlopen",
                        lambda req, timeout=None: fake_response(json.dumps(payload).encode())):
            self.assertEqual(list_models(cfg), [{"id": "kimi-k3", "name": "Kimi K3"}])


class ConfigSave(unittest.TestCase):
    def test_save_model_rewrites_only_the_model_line(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "config.toml")
            with open(path, "w", encoding="utf-8") as f:
                f.write('[pob]\npath = "pob"\n\n[opencode]\nmodel = "old"\nurl = "https://x"\n\n[assistant]\nlanguage = "Polish"\n')
            config.save_model(path, "kimi-k3")
            d = config.read_toml(path)
            self.assertEqual(d["opencode"], {"model": "kimi-k3", "url": "https://x"})
            self.assertEqual(d["assistant"], {"language": "Polish"})
            self.assertEqual(d["pob"], {"path": "pob"})

    def test_save_model_creates_section_and_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "config.toml")
            config.save_model(path, "glm-5.3")
            self.assertEqual(config.read_toml(path)["opencode"]["model"], "glm-5.3")


@unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
class SecretStore(unittest.TestCase):
    def test_roundtrip_and_no_plain_text(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, ".api-key.dpapi")
            self.assertIsNone(secrets.load_api_key(path))
            secrets.save_api_key(path, "sk-secret-99")
            with open(path, encoding="ascii") as f:
                stored = f.read()
            self.assertNotIn("sk-secret-99", stored)
            self.assertEqual(secrets.load_api_key(path), "sk-secret-99")
            secrets.clear_api_key(path)
            self.assertIsNone(secrets.load_api_key(path))

    def test_garbage_file_loads_as_none(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, ".api-key.dpapi")
            with open(path, "w", encoding="ascii") as f:
                f.write("not base64 at all!!!")
            self.assertIsNone(secrets.load_api_key(path))


if __name__ == "__main__":
    unittest.main()
