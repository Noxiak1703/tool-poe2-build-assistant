"""Tests for finding saved PoB builds and adding a character (no PoB needed).

    python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import builds  # noqa: E402
from poe2_assistant.__main__ import build_xml  # noqa: E402
from poe2_assistant.config import Config  # noqa: E402

BUILD = '<?xml version="1.0"?>\n<PathOfBuilding2>\n\t<Build className="Ranger" ascendClassName="Deadeye" level="42">\n</PathOfBuilding2>\n'


class Builds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        os.makedirs(os.path.join(root, "pob", "src", "Builds", "League"))
        os.makedirs(os.path.join(root, "chars"))
        with open(os.path.join(root, "pob", "src", "Builds", "League", "My Ranger.xml"), "w") as f:
            f.write(BUILD)
        with open(os.path.join(root, "pob", "src", "Builds", "notes.xml"), "w") as f:
            f.write("<notes/>")  # not a build
        self.cfg = Config(pob_path=os.path.join(root, "pob"), opencode_url="", model="",
                          characters_dir=os.path.join(root, "chars"), language="English")
        # Keep the real Documents folder out of the test
        self.patch = mock.patch.object(builds, "_documents", return_value=[])
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_lists_only_builds_with_class_and_level(self):
        found = builds.list_builds(self.cfg)
        self.assertEqual([(b["name"], b["class"], b["ascendancy"], b["level"], b["folder"]) for b in found],
                         [("My Ranger", "Ranger", "Deadeye", 42, "League")])

    def test_custom_build_path_from_pob_settings(self):
        other = os.path.join(self.tmp.name, "elsewhere")
        os.makedirs(other)
        with open(os.path.join(other, "Witch.xml"), "w") as f:
            f.write(BUILD.replace("Ranger", "Witch"))
        with open(os.path.join(self.cfg.pob_path, "src", "Settings.xml"), "w") as f:
            f.write(f'<PathOfBuilding2><Misc buildPath="{other}"/></PathOfBuilding2>')
        self.assertIn("Witch", [b["name"] for b in builds.list_builds(self.cfg)])

    def test_add_character_points_at_the_build(self):
        path = builds.list_builds(self.cfg)[0]["path"]
        self.assertEqual(builds.add_character(self.cfg, " ranger ", path), "ranger")
        self.assertEqual(os.path.normcase(build_xml(os.path.join(self.cfg.characters_dir, "ranger"))),
                         os.path.normcase(os.path.normpath(path)))

    def test_rejects_unlisted_files_names_and_duplicates(self):
        path = builds.list_builds(self.cfg)[0]["path"]
        with self.assertRaises(ValueError):  # a file that is not one of the listed builds
            builds.add_character(self.cfg, "x", os.path.join(self.tmp.name, "pob", "src", "Builds", "notes.xml"))
        with self.assertRaises(ValueError):
            builds.add_character(self.cfg, "../evil", path)
        builds.add_character(self.cfg, "ranger", path)
        with self.assertRaises(ValueError):
            builds.add_character(self.cfg, "ranger", path)


if __name__ == "__main__":
    unittest.main()
