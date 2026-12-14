"""Diablo on screen: quick answers with no model, the cards the orb draws, and the state it reads."""

import datetime
import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from voice import presence, quick

_spec = importlib.util.spec_from_file_location("presence_feed", Path(__file__).resolve().parents[1] / "presence" / "busy.py")
feed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(feed)


class Reply:
    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


HOME = {"home_name": "Testby", "home_lat": 55.0, "home_lon": 12.0}
BUS = {"bus_stop_id": "000000001", "bus_stop_name": "Teststop", "bus_line": "42", "bus_toward": "Centrum"}


class TestQuick(unittest.TestCase):
    def test_no_home_or_stop_set_means_not_quick(self):
        self.assertIsNone(quick.weather_answer(cfg={}))
        self.assertIsNone(quick.bus_answer(cfg={}))

    def test_the_time_needs_nothing(self):
        words, card = quick.answer("What time is it?", now=datetime.datetime(2026, 11, 11, 5, 2))
        self.assertEqual(words, "It's 05:02.")
        self.assertEqual(card["big"], "05:02")

    def test_the_bus_reads_the_board_for_his_line_and_direction(self):
        now = datetime.datetime(2026, 11, 11, 7, 50)
        board = {"DepartureBoard": {"Departure": [
            {"line": "42", "direction": "Centrum St.", "time": "07:54", "date": "11.11.26", "rtTime": "07:55"},
            {"line": "42", "direction": "Havnen St.", "time": "07:52", "date": "11.11.26"},
            {"line": "7A", "direction": "Centrum St.", "time": "07:53", "date": "11.11.26"},
            {"line": "42", "direction": "Centrum St.", "time": "08:10", "date": "11.11.26"}]}}
        client = mock.Mock(get=mock.Mock(return_value=Reply(board)))
        words, card = quick.bus_answer(cfg=BUS, now=now, client=client)
        self.assertEqual(words, "The 42 to Centrum comes in 5 minutes, then 20.")
        self.assertEqual(card["big"], "5 min")
        self.assertNotIn("no live data", card["lines"][1])

    def test_the_weather_card_and_line(self):
        body = {"current": {"temperature_2m": 7.2, "apparent_temperature": 4.1, "weather_code": 3, "wind_speed_10m": 4},
                "daily": {"temperature_2m_min": [6, 4], "temperature_2m_max": [8, 8], "weather_code": [3, 61],
                          "precipitation_probability_max": [40, 71]}, "hourly": {}}
        client = mock.Mock(get=mock.Mock(return_value=Reply(body)))
        words, card = quick.weather_answer(cfg=HOME, client=client)
        self.assertEqual(words, "7 degrees and cloudy.")
        self.assertEqual(card["big"], "7°")
        words, card = quick.weather_answer(tomorrow=True, cfg=HOME, client=client)
        self.assertTrue(words.startswith("Tomorrow 4 to 8 degrees, light rain"))

    def test_other_lines_are_not_quick(self):
        for line in ("Turn off the lights", "Open the bus map in the browser please now", "Dictate."):
            self.assertIsNone(quick.answer(line), line)


class TestCards(unittest.TestCase):
    def test_cards_are_written_kept_short_and_expire(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "presence.json"
            with mock.patch.object(presence, "FILE", path), mock.patch.object(presence, "STATE_DIR", Path(tmp)):
                for n in range(5):
                    presence.show(f"card {n}", "1", ["a line"])
                cards = json.loads(path.read_text())["cards"]
                self.assertEqual([c["title"] for c in cards], ["card 2", "card 3", "card 4"])
                presence.show_reply("Spoken words to read along.")
                self.assertEqual(json.loads(path.read_text())["cards"][-1]["kind"], "reply")
                with mock.patch.object(presence.time, "time", return_value=cards[-1]["at"] + 3600):
                    self.assertEqual(presence._read(), [])


    def test_replies_sent_away_are_marked_and_the_mark_outlasts_later_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "presence.json"
            with mock.patch.object(presence, "FILE", path), mock.patch.object(presence, "STATE_DIR", Path(tmp)):
                presence.show_reply("At once, sir.", persona="diablo")
                presence.show_reply("Leave it to me!", persona="milim")
                before = time.time()
                presence.clear("reply", "milim")
                body = json.loads(path.read_text())
                self.assertEqual([c["persona"] for c in body["cards"]], ["diablo"])
                self.assertEqual(list(body["away"]), ["milim"])
                self.assertGreaterEqual(body["away"]["milim"], before)
                presence.show("The time", "05:02", [])
                self.assertEqual(json.loads(path.read_text())["away"], body["away"])
                presence.clear("reply")
                self.assertEqual(set(json.loads(path.read_text())["away"]), {"diablo", "milim"})
                presence.clear("practice")
                self.assertEqual(set(json.loads(path.read_text())["away"]), {"diablo", "milim"})

    def test_a_reply_card_is_headed_with_who_says_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "presence.json"
            with mock.patch.object(presence, "FILE", path), mock.patch.object(presence, "STATE_DIR", Path(tmp)):
                presence.show_reply("At once, sir.")
                presence.show_reply("Leave it to me!", persona="milim")
                cards = json.loads(path.read_text())["cards"]
                self.assertEqual([(c["title"], c["persona"]) for c in cards], [("Diablo", "diablo"), ("Milim", "milim")])

    def test_when_the_other_persona_speaks_her_words_get_a_card_of_their_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "presence.json"
            with mock.patch.object(presence, "FILE", path), mock.patch.object(presence, "STATE_DIR", Path(tmp)):
                first = presence.show_reply("At once, sir.", persona="diablo")
                grown = presence.show_reply("At once, sir. It is done.", card_id=first, persona="diablo")
                hers = presence.show_reply("My turn!", card_id=first, persona="milim")
                cards = json.loads(path.read_text())["cards"]
                self.assertEqual(grown, first)
                self.assertNotEqual(hers, first)
                self.assertEqual([(c["title"], c["lines"]) for c in cards],
                                 [("Diablo", ["At once, sir. It is done."]), ("Milim", ["My turn!"])])

    def test_a_long_reply_is_kept_whole(self):
        words = " ".join(f"Sentence {n} of a long answer that goes on for a while." for n in range(60))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "presence.json"
            with mock.patch.object(presence, "FILE", path), mock.patch.object(presence, "STATE_DIR", Path(tmp)):
                presence.show_reply(words)
                card = json.loads(path.read_text())["cards"][-1]
                self.assertEqual(card["lines"], [words])
                self.assertGreater(card["ttl"], len(words) / 15)

class TestOrbState(unittest.TestCase):
    def test_modes_stick_across_state_writes(self):
        from voice import ears

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "ears.json"
            with mock.patch.object(ears, "STATE_FILE", state), mock.patch.object(ears, "STATE_DIR", Path(tmp)), \
                    mock.patch.object(ears, "LIVE", None), mock.patch.object(ears, "REPORT", None), \
                    mock.patch.dict(ears.STICKY, {"loop": False, "dictation": False, "thinking": 0}):
                ears.set_state("listening", loop=True)
                ears.set_state("speaking")
                self.assertTrue(json.loads(state.read_text())["loop"])
                ears.set_state("speaking", loop=False)
                self.assertFalse(json.loads(state.read_text())["loop"])



class TestRecordings(unittest.TestCase):
    def test_each_request_is_kept_with_its_transcript_and_found_again(self):
        import numpy as np

        from voice import recordings

        clock = iter([1000.0, 1001.0, 1002.0, 1003.0, 1004.0, 1005.0])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(recordings, "DIR", Path(tmp)), \
                mock.patch.object(recordings, "KEEP", 2), \
                mock.patch.object(recordings.time, "time", side_effect=lambda: next(clock)):
            ids = [recordings.keep(np.zeros(16000, dtype=np.float32), f"line {n}") for n in range(3)]
            self.assertEqual(len(list(Path(tmp).glob("*.wav"))), 2)
            rows = recordings.listed()
            self.assertEqual([r["text"] for r in rows], ["line 1", "line 2"])
            self.assertEqual(recordings.path("last").name, f"{ids[-1]}.wav")
            self.assertIsNone(recordings.path("nope"))

class FeedCase(unittest.TestCase):
    def setUp(self):
        for store in (feed.TURNS, feed.TASKS, feed.QUESTIONS):
            store.clear()
            self.addCleanup(store.clear)
        feed.SKEW[0] = 0.0
        feed.TURNS_AT[0] = 0.0
        feed.LAST_NEEDS[0] = None
        feed.HUB_NEEDS[0] = None
        feed.NEEDS_EVENTS[0] = 0


def busy(*turns):
    return {"kind": "busy", "turns": list(turns)}


def turn(id, words="thinking", since=100.0, conv="main", origin="desktop app on box-a"):
    return {"id": id, "conv": conv, "origin": origin, "since": since, "words": words, "step": ""}


class TestLiveLine(FeedCase):
    def test_step_words_read_as_what_he_is_doing_now(self):
        self.assertEqual(feed.live_text("checking mail"), "Reading your mail")
        self.assertEqual(feed.live_text("reading files"), "Reading files")
        self.assertEqual(feed.live_text("on box-b"), "Working on box-b")
        self.assertEqual(feed.live_text("T3 on box-b"), "Running T3 on box-b")
        self.assertEqual(feed.live_text("launching on box-b"), "Starting on box-b")
        self.assertEqual(feed.live_text("the shopping list"), "Checking the shopping list")
        self.assertEqual(feed.live_text(""), "Thinking")
        self.assertLessEqual(len(feed.live_text("x" * 200)), feed.LIVE_CHARS)
        for words in list(feed.LIVE) + ["on box-b", "the shopping list"]:
            self.assertNotRegex(feed.live_text(words), "[\u2013\u2014]")

    def test_the_time_is_how_long_the_current_step_has_run(self):
        line = feed.turns_line(busy(turn(1, since=100.0)), now=104.0)
        self.assertEqual(line["live"], {"text": "Thinking", "since": 100.0})
        self.assertEqual(line["turns"], [{"words": "thinking", "origin": "desktop app on box-a", "since": 100.0}])
        line = feed.turns_line(busy(turn(1, "checking mail", since=100.0)), now=110.0)
        self.assertEqual(line["live"], {"text": "Reading your mail", "since": 110.0})
        line = feed.turns_line(busy(turn(1, "checking mail", since=100.0)), now=150.0)
        self.assertEqual(line["live"]["since"], 110.0)

    def test_a_turn_first_seen_mid_step_counts_from_when_it_was_seen(self):
        line = feed.turns_line(busy(turn(1, "reading files", since=10.0)), now=500.0)
        self.assertEqual(line["live"]["since"], 500.0)

    def test_gone_when_idle(self):
        feed.turns_line(busy(turn(1)), now=1.0)
        line = feed.turns_line(busy(), now=2.0)
        self.assertIsNone(line["live"])
        self.assertEqual(line["heard"], 0.0)
        self.assertEqual(feed.TURNS, {})


class TestReceipt(FeedCase):
    def test_speaking_mid_turn_is_heard_and_the_line_stays_on_the_running_turn(self):
        feed.turns_line(busy(turn(1, "checking mail", since=100.0)), now=101.0)
        line = feed.turns_line(busy(turn(1, "checking mail", since=100.0),
                                    turn(2, since=130.0, origin="spoken aloud at his desk")), now=130.5)
        self.assertEqual(line["heard"], 130.5)
        self.assertEqual(line["live"]["text"], "Reading your mail")
        line = feed.turns_line(busy(turn(2, "searching the web", since=130.0, origin="spoken aloud at his desk")), now=140.0)
        self.assertEqual(line["live"], {"text": "Searching the web", "since": 140.0})

    def test_no_receipt_for_a_first_turn_a_watcher_or_another_conversation(self):
        self.assertEqual(feed.turns_line(busy(turn(1), turn(2, since=101.0)), now=102.0)["heard"], 0.0)
        line = feed.turns_line(busy(turn(1), turn(2, since=101.0), turn(3, since=103.0, origin="t3 watcher")), now=103.0)
        self.assertEqual(line["heard"], 0.0)
        line = feed.turns_line(busy(turn(1), turn(2, since=101.0), turn(3, since=103.0, origin="t3 watcher"),
                                    turn(4, since=104.0, conv="web-7", origin="web app")), now=104.0)
        self.assertEqual(line["heard"], 0.0)
        line = feed.turns_line(busy(turn(1), turn(5, since=105.0, origin="approved mail task")), now=105.0)
        self.assertEqual(line["heard"], 0.0)
        line = feed.turns_line(busy(turn(1), turn(6, since=106.0, origin="telegram")), now=106.0)
        self.assertEqual(line["heard"], 106.0)


    def test_a_queued_turn_counts_from_when_the_one_ahead_ends(self):
        feed.turns_line(busy(turn(1, "checking mail")), now=100.0)
        feed.turns_line(busy(turn(1, "checking mail"), turn(2, since=110.0, origin="web app")), now=110.0)
        line = feed.turns_line(busy(turn(2, since=110.0, origin="web app")), now=220.0)
        self.assertEqual(line["live"], {"text": "Thinking", "since": 220.0})

    def test_an_old_snapshot_never_brings_back_an_ended_turn_or_a_false_receipt(self):
        feed.turns_line({**busy(turn(1, "checking mail"), turn(2, since=110.0)), "at": 110.0}, now=110.0)
        feed.turns_line({**busy(turn(2, since=110.0)), "at": 120.0}, now=120.0)
        self.assertIsNone(feed.turns_line({**busy(turn(1, "checking mail"), turn(2, since=110.0)), "at": 115.0}, now=121.0))
        self.assertEqual(list(feed.TURNS), ["2"])

    def test_on_a_fresh_start_a_waiting_turn_is_queued_without_a_receipt(self):
        line = feed.turns_line(busy(turn(1, "reading files"), turn(2, since=110.0)), now=120.0)
        self.assertEqual(line["live"]["text"], "Reading files")
        self.assertEqual(line["heard"], 0.0)


class TestNeedsYou(FeedCase):
    def test_pending_questions_and_waiting_tasks_are_counted_oldest_first(self):
        self.assertTrue(feed.track_question({"id": "q1", "state": "pending", "header": "Deploy", "question": "Ship it tonight?",
                                             "created": 50.0, "expires": 5000.0}))
        feed.track({"id": "t1", "state": "waiting", "title": "Rename the button", "step": "Waits on you", "started_at": 20,
                    "ask": {"kind": "question", "question": "Which name?"}})
        feed.track({"id": "t2", "state": "waiting", "title": "Book a table", "step": "Waits on you", "started_at": 60})
        feed.track({"id": "t3", "state": "working", "title": "Busy", "started_at": 10})
        needs = feed.needs_line(now=100.0)["needs"]
        self.assertEqual([(n["id"], n["kind"], n["title"], n["text"]) for n in needs], [
            ("t1", "task", "Rename the button", "Which name?"),
            ("q1", "question", "Deploy", "Ship it tonight?"),
            ("t2", "task", "Book a table", "Waits on you")])

    def test_an_answered_or_expired_question_leaves(self):
        feed.track_question({"id": "q1", "state": "pending", "question": "A?", "created": 1.0, "expires": 200.0})
        feed.track_question({"id": "q2", "state": "pending", "question": "B?", "created": 2.0, "expires": 50.0})
        self.assertEqual([n["id"] for n in feed.needs_line(now=100.0)["needs"]], ["q1"])
        self.assertTrue(feed.track_question({"id": "q1", "state": "answered"}))
        self.assertFalse(feed.track_question({"id": "q9", "state": "cancelled"}))
        self.assertEqual(feed.needs_line(now=100.0), {"needs": []})

    def test_a_listing_never_undoes_a_question_event_that_came_while_it_was_fetched(self):
        before = feed.QUESTION_EVENTS[0]
        feed.track_question({"id": "q1", "state": "answered"})
        self.assertFalse(feed.replace_questions([{"id": "q1", "state": "pending", "question": "A?"}], before))
        self.assertTrue(feed.replace_questions([{"id": "q2", "state": "pending", "question": "B?"}, "junk"]))
        self.assertEqual(list(feed.QUESTIONS), ["q2"])

    def test_questions_are_listed_even_when_the_task_list_fails(self):
        def opened(request, timeout):
            reply = mock.MagicMock()
            if "/v1/tasks" in request.full_url:
                raise OSError("timed out")
            body = {"turns": [], "at": 0} if "/v1/busy" in request.full_url else {
                "questions": [{"id": "q1", "state": "pending", "question": "A?", "created": 1.0}]}
            reply.__enter__.return_value.read.return_value = json.dumps(body).encode()
            return reply

        with mock.patch.object(feed.urllib.request, "urlopen", side_effect=opened), mock.patch.object(feed, "say"), \
                mock.patch.object(feed.sys, "stderr"):
            feed.ask("http://hub.example", {})
        self.assertEqual(list(feed.QUESTIONS), ["q1"])

    def serve(self, needs):
        def opened(request, timeout):
            if "/v1/needs" in request.full_url and needs is None:
                raise feed.urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
            body = {"needs": needs} if "/v1/needs" in request.full_url else {}
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = json.dumps(body).encode()
            return reply

        return mock.patch.object(feed.urllib.request, "urlopen", side_effect=opened)

    def test_the_count_is_the_list_the_hub_will_ask_him_from(self):
        feed.track({"id": "t1", "state": "waiting", "title": "Already settled", "started_at": 1})
        feed.track_question({"id": "q1", "state": "pending", "question": "A due reminder?", "created": 2.0})
        feed.SKEW[0] = 5.0
        with self.serve([{"id": "t2", "kind": "task", "title": "Rename the button", "text": "Which name?", "since": 20.0}, "junk"]):
            feed.ask_needs("http://hub.example", {})
        self.assertEqual(feed.needs_line(now=100.0)["needs"], [
            {"id": "t2", "kind": "task", "title": "Rename the button", "text": "Which name?", "since": 25.0}])
        feed.keep_needs([])
        self.assertEqual(feed.needs_line(now=100.0), {"needs": []})

    def test_a_hub_without_the_list_is_counted_the_old_way(self):
        feed.track({"id": "t1", "state": "waiting", "title": "Rename the button", "started_at": 1})
        with self.serve(None):
            feed.ask_needs("http://hub.example", {})
        self.assertEqual([n["id"] for n in feed.needs_line(now=100.0)["needs"]], ["t1"])

    def test_a_slow_read_never_undoes_a_newer_needs_event(self):
        before = feed.NEEDS_EVENTS[0]
        feed.keep_needs([])
        feed.keep_needs([{"id": "q1", "kind": "question", "text": "A?", "since": 1.0}], before)
        self.assertEqual(feed.needs_line(now=100.0), {"needs": []})

    def test_the_same_needs_are_printed_once(self):
        feed.track_question({"id": "q1", "state": "pending", "question": "A?"})
        with mock.patch.object(feed, "say") as said:
            feed.say_needs()
            feed.say_needs()
        self.assertEqual(said.call_count, 1)


if __name__ == "__main__":
    unittest.main()
