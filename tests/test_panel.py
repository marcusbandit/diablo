import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from voice import panel, presence

OPEN = {"open": True, "view": "settings", "card": None}
SHUT = {"open": False, "view": "settings", "card": None}
CARD = {"id": "a", "title": "Weather", "big": "7°", "lines": ["cloudy"], "at": 0, "ttl": 60}


class TestIntent(unittest.TestCase):
    def test_opening_him_up(self):
        for line in ("Open up", "Diablo, expand yourself.", "Expand", "Could you come to the middle?", "go big"):
            self.assertEqual(panel.intent(line, SHUT, []), "open", line)

    def test_opening_the_history(self):
        for line in ("Show my history", "Diablo, open the history.", "open history please", "Can you show me our conversation history?",
                     "pull up the chat history", "show me everything I've said", "Open the whole history", "go to history"):
            self.assertEqual(panel.intent(line, SHUT, []), "history", line)
            self.assertEqual(panel.intent(line, OPEN, [CARD]), "history", line)

    def test_other_histories_are_left_alone(self):
        for line in ("Show my browser history", "open the history of Rome", "clear my history", "show the history tab in Firefox"):
            self.assertIsNone(panel.intent(line, SHUT, []), line)

    def test_opening_the_tasks(self):
        for line in ("Show my tasks", "Diablo, open the task list.", "show me the running tasks please", "pull up your tasks",
                     "go to tasks", "Can you show me the background jobs?", "let me see the tasks"):
            self.assertEqual(panel.intent(line, SHUT, []), "tasks", line)
            self.assertEqual(panel.intent(line, OPEN, [CARD]), "tasks", line)
        for line in ("What is waiting for me?", "show my tasks in Todoist", "add a task", "what tasks are running",
                     "show me open jobs", "show me the jobs"):
            self.assertIsNone(panel.intent(line, SHUT, []), line)

    def test_asking_for_his_settings(self):
        for line in ("Show me your settings", "open your settings please", "Go to your settings.", "Diablo, go to your settings",
                     "I want to go to your settings", "take me to your settings", "open the settings", "pull up your settings", "open settings",
                     "Can you bring up your settings?"):
            self.assertEqual(panel.intent(line, SHUT, []), "settings", line)
            self.assertEqual(panel.intent(line, OPEN, [CARD]), "settings", line)

    def test_training_his_voice(self):
        for line in ("Train your voice", "Diablo, teach you my voice.", "retrain your ears", "train your ears again",
                     "Can you learn my voice?", "teach yourself my voice please", "train the wake word", "retrain you on my voice"):
            self.assertEqual(panel.intent(line, SHUT, []), "voice", line)

    def test_enlarging_a_card_needs_one(self):
        for line in ("Enlarge this", "Can you enlarge it?", "make it bigger", "Expand this.", "zoom in on that", "show it big please"):
            self.assertEqual(panel.intent(line, SHUT, [CARD]), "enlarge", line)
            self.assertIsNone(panel.intent(line, SHUT, []), line)
        self.assertEqual(panel.intent("enlarge it", dict(OPEN, card=CARD), []), "enlarge")

    def test_closing_only_counts_while_open(self):
        for line in ("Close", "close it", "Shrink", "make it small again", "put it away", "close your settings"):
            self.assertEqual(panel.intent(line, OPEN, []), "close", line)
            self.assertIsNone(panel.intent(line, SHUT, []), line)

    def test_as_a_window_only_a_line_that_names_him_closes_the_card(self):
        for line in ("close it", "close", "make it small again", "close that"):
            self.assertEqual(panel.intent(line, OPEN, [], window=False), "close", line)
            self.assertIsNone(panel.intent(line, OPEN, [], window=True), line)
        for line in ("close yourself", "close the card", "close your settings"):
            self.assertEqual(panel.intent(line, OPEN, [], window=True), "close", line)

    def test_other_lines_are_left_alone(self):
        for line in ("Open Spotify", "close the window", "What is the weather?", "enlarge the font in my editor",
                     "Open up the terminal", "expand the folder", "open the settings in firefox", "go to the settings page of spotify",
                     "train your voice on this podcast", "teach me your voice", "open my settings", "go to settings",
                     "go to the settings", "train my voice", "pull up the settings"):
            self.assertIsNone(panel.intent(line, OPEN, [CARD]), line)


class TestApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        state = Path(self.tmp.name)
        for target, name, value in ((presence, "STATE_DIR", state), (presence, "FILE", state / "presence.json"),
                                    (panel, "FILE", state / "panel.json")):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_open_writes_the_settings_view(self):
        self.assertEqual(panel.apply("open"), "")
        state = json.loads(panel.FILE.read_text())
        self.assertTrue(state["open"])
        self.assertEqual(state["view"], "settings")

    def test_history_opens_on_its_page(self):
        self.assertEqual(panel.apply("history"), "")
        state = panel.read()
        self.assertEqual((state["open"], state["view"]), (True, "history"))

    def test_settings_and_voice_name_the_page(self):
        presence.show("Weather", "7°", ["cloudy"], ttl=60)
        panel.apply("enlarge")
        self.assertEqual(panel.apply("settings"), "")
        state = panel.read()
        self.assertEqual((state["open"], state["view"], state["page"]), (True, "settings", "settings"))
        self.assertEqual(state["card"]["title"], "Weather")
        panel.apply("voice")
        self.assertEqual((panel.read()["view"], panel.read()["page"]), ("settings", "voice"))
        panel.apply("enlarge")
        self.assertEqual((panel.read()["view"], panel.read()["page"]), ("now", ""))

    def test_enlarge_moves_the_newest_card_in(self):
        presence.show("Weather", "7°", ["cloudy"], ttl=60)
        presence.show("Next bus", "5 min", ["then 20"], ttl=60)
        self.assertEqual(panel.apply("enlarge"), "")
        state = panel.read()
        self.assertEqual((state["open"], state["view"], state["card"]["title"]), (True, "now", "Next bus"))

    def test_enlarge_with_nothing_says_so(self):
        self.assertIn("nothing", panel.apply("enlarge").lower())
        self.assertFalse(panel.read()["open"])

    def test_the_window_mode_is_read_from_the_presence_settings(self):
        kept = Path(self.tmp.name) / "presence-settings.json"
        self.assertFalse(panel.windowed())
        for text, window in (('{"follow": true}', False), ('{"panel": {"window": true, "place": null}}', True), ("[]", False), ("x", False)):
            kept.write_text(text)
            self.assertIs(panel.windowed(), window, text)

    def test_close_puts_him_back(self):
        panel.apply("open")
        panel.apply("close")
        self.assertFalse(panel.read()["open"])
        self.assertGreater(panel.read()["at"], time.time() - 5)


if __name__ == "__main__":
    unittest.main()
