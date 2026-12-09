import datetime as dt
import importlib.machinery
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MEALCARD = Path(__file__).resolve().parent.parent / "meals" / "mealcard"


def load_mealcard(home):
    with mock.patch.dict(os.environ, {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
                                      "XDG_STATE_HOME": str(home / ".local/state")}):
        loader = importlib.machinery.SourceFileLoader("mealcard_under_test", str(MEALCARD))
        spec = importlib.util.spec_from_loader("mealcard_under_test", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


def at(hour, minute=0, day=8):
    return dt.datetime(2026, 12, day, hour, minute).timestamp()


class TestDue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mc = load_mealcard(Path(self.tmp.name))
        self.cfg = dict(self.mc.DEFAULTS)

    def test_due_after_hours_since_the_last_meal(self):
        due = self.mc.next_due(self.cfg, at(12), None, at(9))
        self.assertEqual(due, at(16, 30))

    def test_again_after_a_not_yet(self):
        due = self.mc.next_due(self.cfg, at(10), at(15), at(9))
        self.assertEqual(due, at(16, 30))

    def test_milim_asking_aloud_counts_as_a_card(self):
        self.assertIsNone(self.mc.last_card_ts({"last": None}))
        self.assertEqual(self.mc.last_card_ts({"asked_at": at(15)}), at(15))
        due = self.mc.next_due(self.cfg, at(10), self.mc.last_card_ts({"asked_at": at(15)}), at(9))
        self.assertEqual(due, at(16, 30))

    def test_a_meal_told_to_milim_counts(self):
        self.assertEqual(self.mc.last_meal_ts({"last": {"ts": at(9)}, "ate_at": at(12)}), at(12))
        self.assertEqual(self.mc.last_meal_ts({"last": {"ts": at(9)}}), at(9))
        self.assertIsNone(self.mc.last_meal_ts({"last": None}))

    def test_nothing_logged_waits_for_an_hour_of_activity(self):
        self.assertEqual(self.mc.next_due(self.cfg, None, None, at(10)), at(11))

    def test_away_means_no_card(self):
        self.assertIsNone(self.mc.next_due(self.cfg, at(10), None, None))

    def test_settles_after_coming_back(self):
        self.assertEqual(self.mc.next_due(self.cfg, at(6), None, at(14)), at(14, 5))

    def test_night_waits_for_the_window(self):
        due = self.mc.next_due(self.cfg, at(21), None, at(9))
        self.assertEqual(due, at(9, day=9))

    def test_window_past_midnight(self):
        self.assertTrue(self.mc.in_window(at(0, 30, day=9), "09:00-01:00"))
        self.assertFalse(self.mc.in_window(at(3), "09:00-01:00"))
        self.assertTrue(self.mc.in_window(at(3), "00:00-00:00"))

    def test_bad_config_falls_back(self):
        path = Path(self.tmp.name) / "c.toml"
        path.write_text('window = "late"\ndue_after_h = -1\nagain_after_min = 30\n')
        cfg = self.mc.load_config(path)
        self.assertEqual(cfg["window"], "09:00-01:00")
        self.assertEqual(cfg["due_after_h"], 4.5)
        self.assertEqual(cfg["again_after_min"], 30)

    def test_settle_keeps_a_draft_when_the_hub_is_down(self):
        out = self.mc.settle({"result": "later", "draft": "two eggs"}, now=at(12))
        self.assertIn("text kept", out)
        self.assertEqual(self.mc.DRAFT.read_text(), "two eggs")
        self.mc.settle({"result": "logged", "meal": {"what": "Two eggs", "kcal": 160}}, now=at(12, 5))
        self.assertFalse(self.mc.DRAFT.exists())
        self.assertEqual(self.mc.read_float(self.mc.LAST_CARD), at(12, 5))

    def test_a_lock_close_is_not_a_card(self):
        self.assertEqual(self.mc.settle({"result": "stopped"}, now=at(12)), "stopped")
        self.assertFalse(self.mc.LAST_CARD.exists())

    def test_a_lock_close_keeps_what_was_typed(self):
        self.mc.settle({"result": "stopped", "draft": "soup", "client_id": "c1"}, now=at(12))
        self.assertFalse(self.mc.LAST_CARD.exists())
        self.assertEqual(self.mc.card_args({"last": None})[1:], ["--draft=soup", "--client-id=c1"])
        self.mc.settle({"result": "logged", "meal": {"what": "Soup", "kcal": 200}}, now=at(12, 5))
        self.assertFalse(self.mc.DRAFT_ID.exists())

    def test_since_text(self):
        self.assertEqual(self.mc.since_text(5 * 3600 + 20 * 60), "5h 20m")
        self.assertEqual(self.mc.since_text(26 * 3600), "1d 2h")


if __name__ == "__main__":
    unittest.main()
