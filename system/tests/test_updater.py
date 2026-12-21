"""Path of Building updates without network: a local zip stands in for the download.

    python -m unittest discover -s tests
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from poe2_assistant import updater  # noqa: E402


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class Updater(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.pob = os.path.join(root, "pob")
        _write(os.path.join(self.pob, ".version"), "v1\n")
        _write(os.path.join(self.pob, "runtime", "lua51.dll"), "old")
        _write(os.path.join(self.pob, "src", "Settings.xml"), "<login/>")
        _write(os.path.join(self.pob, "src", "Builds", "mine.xml"), "<Build/>")
        # The new version as GitHub packs it: one folder with runtime/ and src/
        self.zip = os.path.join(root, "new.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("PathOfBuilding-PoE2-v2/runtime/lua51.dll", "new")
            z.writestr("PathOfBuilding-PoE2-v2/src/Launch.lua", "-- new")
        self.url = pathlib.Path(self.zip).as_uri()

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, *parts):
        with open(os.path.join(self.pob, *parts), encoding="utf-8") as f:
            return f.read().strip()

    def test_update_keeps_login_and_builds(self):
        with mock.patch.object(updater, "latest_version", return_value=("v2", self.url)), \
                mock.patch.object(updater, "pob_window_open", return_value=False), \
                mock.patch.object(updater, "probe", return_value={"ok": True}):
            st = updater.check_and_update(self.pob, log=lambda s: None)
        self.assertEqual(st["current"], "v2")
        self.assertEqual(self.read(".version"), "v2")
        self.assertEqual(self.read("runtime", "lua51.dll"), "new")
        self.assertEqual(self.read("src", "Settings.xml"), "<login/>")
        self.assertEqual(self.read("src", "Builds", "mine.xml"), "<Build/>")
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["new.zip", "pob"])  # no leftovers

    def test_new_version_that_fails_its_test_is_not_swapped_in(self):
        with mock.patch.object(updater, "latest_version", return_value=("v2", self.url)), \
                mock.patch.object(updater, "pob_window_open", return_value=False), \
                mock.patch.object(updater, "probe", side_effect=RuntimeError("test calculation failed")):
            st = updater.check_and_update(self.pob, log=lambda s: None)
        self.assertIn("test calculation failed", st["message"])
        self.assertEqual(self.read(".version"), "v1")
        self.assertEqual(self.read("runtime", "lua51.dll"), "old")
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["new.zip", "pob"])

    def test_waits_while_pob_is_open(self):
        with mock.patch.object(updater, "latest_version", return_value=("v2", self.url)), \
                mock.patch.object(updater, "pob_window_open", return_value=True):
            st = updater.check_and_update(self.pob, log=lambda s: None)
        self.assertEqual(st["state"], "waiting")
        self.assertEqual(self.read(".version"), "v1")

    def test_up_to_date_and_offline(self):
        with mock.patch.object(updater, "latest_version", return_value=("v1", self.url)):
            self.assertEqual(updater.check_and_update(self.pob)["state"], "idle")
        with mock.patch.object(updater, "latest_version", side_effect=OSError("offline")):
            st = updater.check_and_update(self.pob)
        self.assertIn("offline", st["message"])
        self.assertEqual(self.read(".version"), "v1")

    def test_own_pob_folder_is_left_alone(self):
        os.remove(os.path.join(self.pob, ".version"))
        self.assertEqual(updater.check_and_update(self.pob)["state"], "unmanaged")


def _git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return r.stdout.strip()


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class ToolUpdateGit(unittest.TestCase):
    """A clone that is behind GitHub is fast-forwarded, one with local changes is left alone."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.origin = os.path.join(root, "origin.git")
        _git(root, "init", "--bare", "-b", "main", self.origin)
        self.author = os.path.join(root, "author")
        _git(root, "clone", "-q", self.origin, self.author)
        _write(os.path.join(self.author, "a.txt"), "1")
        _git(self.author, "add", "a.txt")
        _git(self.author, "commit", "-qm", "one")
        _git(self.author, "push", "-q", "origin", "HEAD:main")
        self.user = os.path.join(root, "user")
        _git(root, "clone", "-q", self.origin, self.user)
        _write(os.path.join(self.author, "a.txt"), "2")
        _git(self.author, "commit", "-qam", "two")
        _git(self.author, "push", "-q", "origin", "HEAD:main")

    def tearDown(self):
        self.tmp.cleanup()

    def test_fast_forward(self):
        st = updater.check_tool(self.user, log=lambda s: None)
        self.assertTrue(st["updated"])
        self.assertEqual(st["current"], _git(self.author, "rev-parse", "HEAD"))
        with open(os.path.join(self.user, "a.txt")) as f:
            self.assertEqual(f.read(), "2")

    def test_failed_test_undoes_the_update(self):
        updater.tool_status["updated"] = None
        before = _git(self.user, "rev-parse", "HEAD")

        def broken(root):
            raise RuntimeError("does not load")
        st = updater.check_tool(self.user, log=lambda s: None, verify=broken)
        self.assertIsNone(st["updated"])
        self.assertIn("undone", st["message"])
        self.assertEqual(_git(self.user, "rev-parse", "HEAD"), before)
        with open(os.path.join(self.user, "a.txt")) as f:
            self.assertEqual(f.read(), "1")

    def test_local_changes_block_the_update(self):
        updater.tool_status["updated"] = None
        _write(os.path.join(self.user, "a.txt"), "mine")
        st = updater.check_tool(self.user, log=lambda s: None)
        self.assertIsNone(st["updated"])
        self.assertIn("local changes", st["message"])
        with open(os.path.join(self.user, "a.txt")) as f:
            self.assertEqual(f.read(), "mine")


class ToolUpdateZip(unittest.TestCase):
    """A zip install is replaced file by file; settings, characters and installed parts stay."""

    def test_replace_but_keep_personal_files(self):
        with tempfile.TemporaryDirectory() as root:
            _write(os.path.join(root, "src", "poe2_assistant", "server.py"), "old")
            _write(os.path.join(root, "src", "poe2_assistant", "gone.py"), "removed upstream")
            _write(os.path.join(root, "config.toml"), "mine")
            _write(os.path.join(root, "characters", "a", "build.xml"), "<Build/>")
            _write(os.path.join(root, "pob", ".version"), "v1")
            src_zip = os.path.join(tempfile.gettempdir(), "tool-update-test.zip")
            with zipfile.ZipFile(src_zip, "w") as z:
                z.writestr("tool-abc/src/poe2_assistant/server.py", "new")
                z.writestr("tool-abc/README.md", "readme")
                z.writestr("tool-abc/config.toml", "from github")  # must not win over the user's
            try:
                with mock.patch.object(updater, "_get_json", return_value={"sha": "abc123"}), \
                        mock.patch.object(updater, "_download", side_effect=lambda url, dest: shutil.copy(src_zip, dest)):
                    updater.tool_status["updated"] = None
                    st = updater.check_tool(root, log=lambda s: None)
            finally:
                os.remove(src_zip)
            self.assertEqual(st["current"], "abc123")
            read = lambda *p: pathlib.Path(root, *p).read_text(encoding="utf-8")  # noqa: E731
            self.assertEqual(read("src", "poe2_assistant", "server.py"), "new")
            self.assertFalse(os.path.exists(os.path.join(root, "src", "poe2_assistant", "gone.py")))
            self.assertEqual(read("config.toml"), "mine")
            self.assertEqual(read("characters", "a", "build.xml"), "<Build/>")
            self.assertEqual(read("pob", ".version"), "v1")
            self.assertEqual(read(".tool-version").strip(), "abc123")
            self.assertEqual(sorted(os.listdir(root)), [".tool-version", "README.md", "characters", "config.toml", "pob", "src"])

    def test_failed_test_restores_the_old_files(self):
        with tempfile.TemporaryDirectory() as root:
            _write(os.path.join(root, "src", "poe2_assistant", "server.py"), "old")
            _write(os.path.join(root, ".tool-version"), "v1")
            src_zip = os.path.join(tempfile.gettempdir(), "tool-update-test2.zip")
            with zipfile.ZipFile(src_zip, "w") as z:
                z.writestr("tool-abc/src/poe2_assistant/server.py", "broken")
                z.writestr("tool-abc/NEW.md", "new file")

            def broken(r):
                raise RuntimeError("does not load")
            try:
                with mock.patch.object(updater, "_get_json", return_value={"sha": "abc123"}), \
                        mock.patch.object(updater, "_download", side_effect=lambda url, dest: shutil.copy(src_zip, dest)):
                    updater.tool_status["updated"] = None
                    st = updater.check_tool(root, log=lambda s: None, verify=broken)
            finally:
                os.remove(src_zip)
            self.assertIn("undone", st["message"])
            read = lambda *p: pathlib.Path(root, *p).read_text(encoding="utf-8")  # noqa: E731
            self.assertEqual(read("src", "poe2_assistant", "server.py"), "old")
            self.assertEqual(read(".tool-version"), "v1")
            self.assertEqual(sorted(os.listdir(root)), [".tool-version", "src"])


if __name__ == "__main__":
    unittest.main()
