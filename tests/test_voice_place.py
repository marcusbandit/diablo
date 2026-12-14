"""How far into a written reply the voice got: hub/heard.py, POST /v1/voice/place and the ears' report."""

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import cutoffs, db, heard, server
from voice import captions, ears, timeline

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
REPLY = ("Two things today. The **example report** is due at three.\n\n- The garden lamps are off\n"
         "- The oven is off\n\nSee [the notes](https://example.com/notes). Shall I draft the opening?")


class TestPlace(unittest.TestCase):
    def test_a_cut_mid_line_ends_on_the_last_word_heard(self):
        found = heard.place(REPLY, ["Two things today.", "The example report is"])
        self.assertEqual(found["word"], 7)
        self.assertEqual(found["text"], "things today. The example report is")

    def test_a_sum_up_or_an_intro_moves_it_nowhere(self):
        said = ["Let me look.", "Two things today.", "That ran rather long, sir: the report and the lamps. Shall I read it all?"]
        self.assertEqual(heard.place(REPLY, said)["word"], 3)
        self.assertIsNone(heard.place(REPLY, said[2:]))

    def test_the_whole_reply_has_no_place(self):
        whole = ["Two things today.", "The example report is due at three.", "The garden lamps are off", "The oven is off",
                 "See the notes.", "Shall I draft the opening?"]
        self.assertIsNone(heard.place(REPLY, whole))

    def test_the_words_kept_are_found_once(self):
        text = "The oven is hot. Is the lamp by the door off now? The bed is made. Is the lamp by the door off now? Yes, all of it."
        found = heard.place(text, ["The oven is hot.", "Is the lamp by the door off now?", "The bed is made.", "Is the lamp by the door off now?"])
        self.assertEqual(found["word"], 24)
        self.assertEqual(text.count(found["text"]), 1)
        self.assertTrue(found["text"].startswith("made. Is the lamp"))

    def test_code_and_links_are_never_a_place(self):
        self.assertEqual(heard.place("Run this:\n```\nls -la\n```\nThen tell me what you see there.", ["Run this:", "Then tell me"])["word"], 5)


class TestStored(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        heard._pending.clear()
        patch = mock.patch.object(server, "CONFIG", {"hub_token": TOKEN}, create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def place(self, message):
        return (db.get_message(message)["meta"] or {}).get("voice_place")

    def reply(self, client="ears-1"):
        return db.add_message("voice", "assistant", REPLY, {"client_id": client})

    def test_a_report_after_the_reply_is_written_on_it_and_goes_once_it_is_read_out(self):
        reply = self.reply()
        self.assertEqual(heard.note(["Two things today."], False, client_id="ears-1", now=5.0), (True, reply))
        self.assertEqual(self.place(reply), {"text": "Two things today.", "word": 3, "words": len(heard.words(REPLY)), "at": 5.0})
        self.assertEqual(heard.note(["Two things today."], False, client_id="ears-1"), (True, None))
        self.assertEqual(heard.note(["Nothing of the sort."], False, message=str(reply)), (True, None))
        self.assertEqual(self.place(reply)["word"], 3)
        self.assertEqual(heard.note(["Two things"], True, message=str(reply)), (True, reply))
        self.assertIsNone(self.place(reply))

    def test_a_reply_cut_off_and_finished_later_is_no_longer_cut_off(self):
        for state, left in (("cut", True), ("all", False)):
            with self.subTest(state):
                reply = self.reply("ears-" + state)
                heard.note(["Two things today."], False, client_id="ears-" + state, state="cut")
                cutoffs.note("ears-" + state, ["Two things today."], "The example")
                heard.note(["Two things today.", "Shall I draft the opening?"], state == "all", client_id="ears-" + state, state=state)
                meta = db.get_message(reply)["meta"]
                self.assertEqual("cut_off" in meta, left)
                self.assertEqual(heard.aloud(meta), state)

    def test_the_mark_stays_until_he_has_heard_the_end(self):
        for name, state, said, left in (("start", "part", ["Two things today."], True), ("half", "all", ["Two things today.", "Shall I draft"], True),
                                        ("end", "part", ["Two things today.", "Shall I draft the opening?"], False)):
            with self.subTest(name):
                reply = self.reply("ears-" + name)
                heard.note(["Two"], False, client_id="ears-" + name, state="cut")
                cutoffs.note("ears-" + name, [], "Two things today.")
                heard.note(said, False, client_id="ears-" + name, state=state)
                self.assertEqual("cut_off" in db.get_message(reply)["meta"], left)

    def test_a_report_before_the_reply_waits_for_it(self):
        self.assertEqual(heard.note(["Two things today."], False, client_id="ears-1"), (False, None))
        reply = self.reply()
        self.assertEqual(heard.stored("ears-1", reply), reply)
        self.assertEqual(self.place(reply)["word"], 3)

    def test_his_own_line_never_gets_one(self):
        said = db.add_message("voice", "user", REPLY, {"client_id": "ears-1"})
        self.assertEqual(heard.note(["Two things today."], False, message=str(said)), (True, None))


class TestEars(unittest.TestCase):
    def report(self, tl, cut=False, first=False, until=None):
        captions.begin()
        captions.heard({"text": "Two things today. The report is due.", "words": [[i * 0.5, i * 0.5 + 0.4] for i in range(7)]}, 100.0)
        captions.over(until or 200.0)
        with mock.patch.object(ears.hubclient, "report_place") as sent:
            ears.place_heard({}, tl, cut, first)
        return sent.call_args

    def turn(self, **info):
        tl = timeline.Timeline("wake")
        tl.note(**info)
        return tl

    def test_a_cut_is_told_up_to_the_word(self):
        with mock.patch.object(captions.presence, "take_voiced", return_value=None):
            call = self.report(self.turn(client_id="ears-1"), cut=True, until=102.1)
        self.assertEqual(call.args[1:], (["Two things today.", "The report"], False))
        self.assertEqual(call.kwargs["client_id"], "ears-1")

    def test_a_reply_said_to_the_end_is_over_and_a_long_one_is_not(self):
        with mock.patch.object(captions.presence, "take_voiced", return_value=None):
            self.assertTrue(self.report(self.turn(client_id="ears-1")).args[2])
            self.assertFalse(self.report(self.turn(client_id="ears-1", unread=True)).args[2])

    def test_a_stopped_read_aloud_keeps_its_place(self):
        tl = self.turn(message="42")
        tl.cancel = threading.Event()
        tl.cancel.set()
        with mock.patch.object(captions.presence, "take_voiced", return_value=None):
            call = self.report(tl, until=101.1)
        self.assertEqual((call.args[1:], call.kwargs["message"]), ((["Two things today."], False), "42"))

    def test_a_mute_is_a_stop_and_a_sum_up_is_never_counted(self):
        with mock.patch.object(captions.presence, "take_voiced", return_value=None), \
                mock.patch.object(ears.hubclient, "report_place") as sent:
            captions.begin()
            ears.place_heard({}, self.turn(client_id="ears-1"), False, False, mock.Mock(short=True))
            self.assertFalse(sent.call_args.args[2])
            self.assertEqual(self.report(self.turn(client_id="ears-1", summed=True, unread=True)).args[1], None)

    def test_first_lines_wait_for_the_rest_of_the_answer(self):
        tl = self.turn(client_id="ears-1")
        with mock.patch.object(captions.presence, "take_voiced", return_value=None):
            self.assertIsNone(self.report(tl, first=True))
            self.assertEqual(len(self.report(tl).args[1]), 4)


if __name__ == "__main__":
    unittest.main()
