import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import owner

BARE = {key: "" for key in ("DIABLO_OWNER_NAME", "DIABLO_OWNER_FULL_NAME", "DIABLO_OWNER_TITLE",
                            "DIABLO_PEER_NAME", "DIABLO_PEER_OWNER", "DIABLO_TIMEZONE")}


class TestOwner(unittest.TestCase):
    def test_the_tokens_fill_from_local_env(self):
        with mock.patch.dict(os.environ, {"DIABLO_OWNER_NAME": "Alex", "DIABLO_OWNER_TITLE": "boss"}):
            text = owner.fill("{owner_full} asks {peer} to tell {peer_owner}. Yes, {title}. {owner}")
        self.assertEqual(text, "Alex Example asks Robin to tell Sam. Yes, boss. Alex")

    def test_with_nothing_set_the_texts_stay_neutral(self):
        with mock.patch.dict(os.environ, BARE):
            self.assertEqual(owner.fill("{owner} and {owner_full}, {title}: {peer} for {peer_owner}"),
                             "your owner and your owner, sir: the peer agent for its owner")
            self.assertEqual(owner.full_name(), "")

    def test_fill_all_reaches_into_tool_lists(self):
        tools = [{"name": "mail_agent", "description": "Mail {peer}.", "input_schema": {"enum": ("{peer_owner}",)}}]
        self.assertEqual(owner.fill_all(tools),
                         [{"name": "mail_agent", "description": "Mail Robin.", "input_schema": {"enum": ("Sam",)}}])

    def test_the_time_zone_comes_from_local_env_else_the_box(self):
        self.assertEqual(owner.zone_name(), "Europe/Berlin")
        with mock.patch.dict(os.environ, {"DIABLO_TIMEZONE": "Nowhere/Atlantis", "TZ": "Asia/Tokyo"}):
            self.assertEqual(owner.zone_name(), "Asia/Tokyo")
        with mock.patch.dict(os.environ, {"DIABLO_TIMEZONE": "", "TZ": ""}), \
                mock.patch.object(owner, "_system_zone", return_value="UTC"):
            owner._zone_name.cache_clear()
            self.assertEqual(str(owner.zone()), "UTC")
        owner._zone_name.cache_clear()


if __name__ == "__main__":
    unittest.main()
