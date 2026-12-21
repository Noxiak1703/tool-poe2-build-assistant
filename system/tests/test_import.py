import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from poe2_assistant import poe_api  # noqa: E402


class KeepConfigTest(unittest.TestCase):
    def test_config_of_the_current_build_is_kept(self):
        fresh = '<PathOfBuilding2><Build level="72"/><Config><Input name="resistancePenalty" number="0"/></Config><Items/></PathOfBuilding2>'
        current = '<PathOfBuilding2><Build level="71"/><Config><Input name="resistancePenalty" number="-60"/></Config></PathOfBuilding2>'
        merged = poe_api.keep_config(fresh, current)
        self.assertIn('level="72"', merged)       # tree, items and skills come from the import
        self.assertIn('number="-60"', merged)      # the Configuration stays
        self.assertIn("<Items/>", merged)

    def test_missing_config_is_an_error(self):
        with self.assertRaises(poe_api.ImportFailed):
            poe_api.keep_config("<PathOfBuilding2/>", "<PathOfBuilding2><Config/></PathOfBuilding2>")


if __name__ == "__main__":
    unittest.main()
