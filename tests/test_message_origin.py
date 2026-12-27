import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, db, devices, hisline, lockguard, origin, questions, server
from hub.parts.desktop import interview

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


def no_settings(key):
    return {"lock.host": "deskbox", "lock.enabled": "on"}.get(key, "")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        patched = mock.patch("hub.settings.get", side_effect=no_settings)
        patched.start()
        self.addCleanup(patched.stop)


class TestRecord(Base):
    def phone(self, name="Test Fold"):
        return {"master": False, "device": {"name": name}}

    def test_phone_app_typed(self):
        rec = origin.record(self.phone(), "phone", where=["Workout", "Weight field"])
        self.assertEqual(rec["client"], "phone")
        self.assertEqual(rec["device"], "Test Fold")
        self.assertEqual(rec["kind"], "phone")
        self.assertEqual(rec["input"], "typed")
        self.assertEqual(rec["title"], "Phone app on Test Fold")
        self.assertEqual(rec["attached"], [{"kind": "place", "label": "In the app", "value": "Workout > Weight field"}])
        self.assertEqual(rec["rows"], [{"label": "Device", "value": "Test Fold"}, {"label": "Client", "value": "Phone app"},
                                       {"label": "Input", "value": "Typed"}])

    def test_assist_is_voice_with_screen_text_and_shot(self):
        rec = origin.record(self.phone(), "phone", client="assist", input_mode="voice", context=["A page", "  "],
                            images=1, transcript="hub")
        self.assertEqual(rec["client"], "assist")
        self.assertEqual(rec["input"], "voice")
        self.assertEqual(rec["title"], "Spoken to the phone assistant on Test Fold")
        kinds = [thing["kind"] for thing in rec["attached"]]
        self.assertEqual(kinds, ["screen_text", "screenshot", "transcript"])
        self.assertEqual(rec["attached"][0]["value"], "A page")

    def test_watch_is_its_own_client_on_the_phone_source(self):
        rec = origin.record(self.phone("Test Watch"), "phone", client="watch", input_mode="voice", transcript="hub")
        self.assertEqual((rec["client"], rec["input"]), ("watch", "voice"))
        self.assertEqual(rec["title"], "Spoken to the watch app on Test Watch")
        self.assertEqual(origin.record(self.phone("Test Watch"), "web", client="watch")["client"], "web")

    def test_ears_name_the_desk_box(self):
        rec = origin.record({"master": True}, "voice")
        self.assertEqual((rec["client"], rec["device"], rec["kind"], rec["input"]), ("ears", "deskbox", "desktop", "voice"))
        self.assertEqual(rec["title"], "Spoken at deskbox")
        self.assertIn({"kind": "transcript", "label": "Transcribed by", "value": "Whisper"}, rec["attached"])

    def test_launcher_on_a_listed_laptop(self):
        with mock.patch("hub.settings.get", side_effect=lambda k: "lapbox" if k == "origin.laptops" else no_settings(k)):
            rec = origin.record(self.phone("lapbox shell"), "desktop", client="launcher")
        self.assertEqual((rec["client"], rec["kind"], rec["input"]), ("launcher", "laptop", "typed"))
        self.assertEqual(rec["title"], "Launcher on lapbox shell")

    def test_client_may_say_its_device_kind(self):
        rec = origin.record(self.phone("anything"), "web", kind="laptop")
        self.assertEqual(rec["kind"], "laptop")

    def test_unknown_values_are_cleaned(self):
        rec = origin.record(self.phone(), "phone", client="<b>bad</b>", input_mode="shouting", kind="toaster")
        self.assertEqual(rec["client"], "phone")
        self.assertEqual(rec["input"], "typed")
        self.assertEqual(rec["kind"], "phone")

    def test_phone_place_is_added_without_coordinates(self):
        report = {"location": {"lat": 1.5, "lon": 2.5, "place": "Example Park", "ts": time.time() - 300}}
        with mock.patch("hub.settings.get", side_effect=lambda k: json.dumps(report) if k == "phone.report" else no_settings(k)):
            rec = origin.record(self.phone(), "phone", phone_device=True)
            other = origin.record(self.phone("Other Phone"), "phone")
        place = [thing for thing in rec["attached"] if thing["kind"] == "location"]
        self.assertEqual(place, [{"kind": "location", "label": "Location", "value": "Example Park, 5 min before"}])
        self.assertNotIn("1.5", json.dumps(rec))
        self.assertFalse([thing for thing in other["attached"] if thing["kind"] == "location"])

    def test_a_client_counts_only_on_its_own_source(self):
        self.assertEqual(origin.record({"master": True}, "voice", client="assist")["client"], "ears")
        self.assertEqual(origin.record(self.phone(), "phone", client="ears")["client"], "phone")

    def test_laptop_names_with_odd_characters_match(self):
        with mock.patch("hub.settings.get", side_effect=lambda k: "lap_box.local" if k == "origin.laptops" else no_settings(k)):
            self.assertEqual(origin.record(self.phone("lap_box"), "desktop", client="launcher")["kind"], "laptop")

    def test_desktop_counts_only(self):
        rec = origin.record({"master": True}, "voice", desktop={"windows": [{"title": "secret"}, {}], "players": [{}]})
        desk = [thing for thing in rec["attached"] if thing["kind"] == "desktop"][0]
        self.assertEqual(desk["value"], "2 windows open, 1 media player")
        self.assertNotIn("secret", json.dumps(rec))

    def test_screen_lock_goes_first(self):
        rec = origin.with_screen(origin.record({"master": True}, "voice"), "locked")
        self.assertEqual(rec["attached"][0], {"kind": "lock", "label": "Screen lock", "value": "Locked"})
        self.assertIs(origin.with_screen(rec, "nonsense"), rec)


class TestWindowAndHost(Base):
    MASTER = {"master": True}

    def launcher(self, caller=None, **sent):
        return origin.record(caller or self.MASTER, "desktop", client="launcher", **sent)

    def test_the_launcher_names_its_computer_and_window(self):
        rec = self.launcher(machine="lapbox", window="detached")
        self.assertEqual((rec["client"], rec["device"], rec["window"]), ("launcher", "lapbox", "detached"))
        self.assertEqual(rec["title"], "Detached launcher on lapbox")
        self.assertEqual(rec["rows"], [{"label": "Device", "value": "lapbox"}, {"label": "Client", "value": "Launcher"},
                                       {"label": "Window", "value": "Detached"}, {"label": "Input", "value": "Typed"}])
        rec = self.launcher(machine="lapbox", window="attached")
        self.assertEqual((rec["title"], rec["window"]), ("Launcher on lapbox", "attached"))

    def test_an_older_launcher_reads_as_before(self):
        rec = self.launcher()
        self.assertEqual((rec["device"], rec["title"]), ("", "Launcher"))
        self.assertNotIn("window", rec)
        self.assertEqual(rec["rows"], [{"label": "Client", "value": "Launcher"}, {"label": "Input", "value": "Typed"}])
        self.assertEqual(origin.bracket("launcher", rec), "launcher")

    def test_claims_are_cleaned(self):
        rec = self.launcher(machine="LapBox.example.com", window=" Detached ")
        self.assertEqual((rec["device"], rec["window"]), ("lapbox", "detached"))
        rec = self.launcher(machine="x], spoken aloud [y" * 20, window="floating")
        self.assertRegex(rec["device"], r"^[\w-]{1,40}$")
        self.assertNotIn("window", rec)

    def test_only_the_launcher_has_a_window(self):
        rec = origin.record(self.MASTER, "desktop", machine="lapbox", window="detached")
        self.assertEqual(rec["title"], "Desktop app on lapbox")
        self.assertNotIn("window", rec)

    def test_a_paired_name_wins_over_the_claim(self):
        rec = self.launcher({"master": False, "device": {"name": "deskbox shell"}}, machine="lapbox", window="detached")
        self.assertEqual(rec["title"], "Detached launcher on deskbox shell")
        self.assertEqual(origin.bracket("launcher on deskbox shell", rec), "detached launcher on deskbox shell")

    def test_the_ears_keep_their_own_host(self):
        rec = origin.record(self.MASTER, "voice", machine="lapbox", window="detached")
        self.assertEqual(rec["device"], "deskbox")
        self.assertEqual(origin.bracket(devices.KINDS["voice"], rec), devices.KINDS["voice"])

    def test_the_lock_item_says_whose_screen_was_read(self):
        def lock(rec):
            return origin.with_screen(rec, "unlocked")["attached"][0]["value"]

        self.assertEqual(lock(self.launcher(machine="lapbox")), "Unlocked on deskbox")
        self.assertEqual(lock(self.launcher(machine="deskbox")), "Unlocked")
        self.assertEqual(lock(self.launcher()), "Unlocked")
        self.assertEqual(lock(origin.record(self.MASTER, "voice", host="lapbox")), "Unlocked")

    def test_the_bracket_names_both(self):
        self.assertEqual(origin.bracket("launcher", self.launcher(machine="lapbox", window="detached")), "detached launcher on lapbox")
        self.assertEqual(origin.bracket("launcher", self.launcher(machine="lapbox", window="attached")), "launcher on lapbox")
        self.assertEqual(origin.bracket("launcher", None), "launcher")


class TestReplyLine(unittest.TestCase):
    def test_each_client_names_where_the_answer_goes(self):
        self.assertEqual(origin.reply_line({"client": "launcher", "device": "lapbox", "input": "typed"}),
                         "(Came in typed through the launcher on lapbox. Your answer goes back to the launcher on lapbox, as text.)")
        self.assertEqual(origin.reply_line({"client": "ears", "device": "deskbox", "input": "voice"}),
                         "(Came in spoken through the ears on deskbox. Your answer is spoken aloud by the ears on deskbox.)")
        self.assertEqual(origin.reply_line({"client": "assist", "device": "Test Fold", "input": "voice"}),
                         "(Came in spoken through the phone assistant on Test Fold. Your answer is spoken aloud by the "
                         "phone assistant on Test Fold and shown in the app.)")
        self.assertEqual(origin.reply_line({"client": "watch", "device": "Test Watch", "input": "voice"}),
                         "(Came in spoken through the watch app on Test Watch. Your answer is shown on the small round "
                         "screen of the watch on Test Watch and read aloud there, so keep it short.)")
        self.assertEqual(origin.reply_line({"client": "telegram", "input": "voice note"}),
                         "(Came in a voice note through Telegram. Your answer goes back to the Telegram chat.)")
        self.assertIn("the Telegram chat", origin.reply_line(origin.chat_app("telegram", "Telegram", voice=True)))
        self.assertIsNone(origin.reply_line(None))


class TestOriginFor(unittest.TestCase):
    def test_launcher_and_assist_only_on_their_sources(self):
        caller = {"master": False, "device": {"name": "deskbox shell"}}
        self.assertEqual(devices.origin_for(caller, "desktop", client="launcher"), "launcher on deskbox shell")
        self.assertEqual(devices.origin_for(caller, "phone", client="assist"), "phone assistant on deskbox shell")
        self.assertEqual(devices.origin_for(caller, "web", client="launcher"), "web app on deskbox shell")
        self.assertEqual(devices.origin_for(caller, "phone", client="watch"), "watch app on deskbox shell")
        self.assertEqual(devices.origin_for(caller, "voice", client="assist"), devices.KINDS["voice"] + " on deskbox shell")

    def test_launcher_on_the_lock_box_is_guarded(self):
        with mock.patch.object(lockguard, "host", return_value="deskbox"):
            self.assertEqual(lockguard.kind_of("launcher on deskbox shell"), "desktop")
            self.assertEqual(lockguard.kind_of("launcher"), "desktop")
            self.assertEqual(lockguard.kind_of("launcher on lapbox"), "")


class TestChat(Base):
    def setUp(self):
        super().setUp()
        self.client = TestClient(server.app)

    def pair(self, name):
        token = f"device-{name}"
        db.create_device(name, devices._hash(token))
        return {"X-Diablo-Token": token}

    def chat(self, headers, **body):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Done.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=headers, json={"text": "hi", **body})
        self.assertEqual(response.status_code, 200, response.text)
        return ask.call_args.kwargs, response.json()

    def test_line_carries_origin_and_bracket_says_where_to_answer(self):
        with mock.patch.object(lockguard, "host", return_value="deskbox"):
            kwargs, out = self.chat(self.pair("deskbox shell"), source="desktop", client="launcher")
        self.assertEqual(kwargs["origin"], "launcher on deskbox shell")
        self.assertEqual(kwargs["notes"][0], "(Came in typed through the launcher on deskbox shell. "
                                             "Your answer goes back to the launcher on deskbox shell, as text.)")
        stored = db.get_message(out["user_id"])
        self.assertEqual(stored["meta"]["origin"]["client"], "launcher")
        self.assertEqual(stored["meta"]["origin"]["title"], "Launcher on deskbox shell")

    def test_the_window_and_host_reach_the_brain_and_the_record_only(self):
        kwargs, out = self.chat(HEADERS, source="desktop", client="launcher", host="lapbox", window="detached")
        self.assertEqual(kwargs["origin"], "launcher")
        self.assertEqual(kwargs["shown_origin"], "detached launcher on lapbox")
        self.assertEqual(kwargs["notes"][0], "(Came in typed through the detached launcher on lapbox. "
                                             "Your answer goes back to the detached launcher on lapbox, as text.)")
        stored = db.get_message(out["user_id"])["meta"]["origin"]
        self.assertEqual((stored["device"], stored["window"], stored["title"]),
                         ("lapbox", "detached", "Detached launcher on lapbox"))
        kwargs, _ = self.chat(HEADERS, source="desktop", client="launcher")
        self.assertNotIn("shown_origin", kwargs)

    def test_a_claimed_host_never_loosens_the_lock(self):
        for sent in ({}, {"host": "lapbox", "window": "attached"}, {"host": "lapbox", "window": "detached"}):
            kwargs, _ = self.chat(HEADERS, source="desktop", client="launcher", **sent)
            guard = lockguard.for_turn(kwargs["origin"], look=lambda: "locked")
            self.assertTrue(guard.restricted, sent)

    def test_a_locked_desk_refuses_a_tap_that_claims_another_host(self):
        with mock.patch.object(lockguard, "host", return_value="deskbox"), mock.patch.object(lockguard, "screen", return_value="locked"):
            asked = questions.ask("main", {"question": "Shall I delete the old lamp notes?", "options": [{"label": "Yes, delete them"}, {"label": "No, keep the notes"}]})
            response = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=HEADERS, json={
                "choices": [0], "source": "desktop", "client": "launcher", "host": "lapbox", "window": "detached"})
        self.assertEqual(response.status_code, 423, response.text)

    def test_a_tap_on_a_card_carries_the_window_and_host(self):
        asked = questions.ask("main", {"question": "Tea or coffee?", "options": [{"label": "Tea"}, {"label": "Coffee"}]})
        ask = mock.AsyncMock(return_value=brains.Turn(text="Tea it is.", backend="claude"))
        unlocked = mock.patch.object(lockguard, "screen", return_value="unlocked")
        with unlocked, mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=HEADERS, json={
                "choices": [0], "source": "desktop", "client": "launcher", "host": "lapbox", "window": "detached"})
        self.assertEqual(response.status_code, 200, response.text)
        stored = db.get_message(response.json()["user_id"])["meta"]["origin"]
        self.assertEqual(stored["title"], "Detached launcher on lapbox")
        self.assertEqual(ask.call_args.kwargs["shown_origin"], "detached launcher on lapbox")

    def test_a_spoken_tap_never_picks_whose_lock_guards_it(self):
        asked = questions.ask("main", {"question": "Tea or coffee?", "options": [{"label": "Tea"}, {"label": "Coffee"}]})
        ask = mock.AsyncMock(return_value=brains.Turn(text="Tea it is.", backend="claude"))
        with mock.patch.object(server.selfrestart, "ears_known", return_value=True), \
                mock.patch.object(lockguard, "screen", return_value="unlocked"), \
                mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=HEADERS,
                                        json={"choices": [0], "source": "voice", "host": "lapbox"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(ask.call_args.kwargs["origin"], devices.KINDS["voice"])

    def test_a_tap_in_the_assistant_is_not_speech(self):
        asked = questions.ask("main", {"question": "Tea or coffee?", "options": [{"label": "Tea"}, {"label": "Coffee"}]})
        ask = mock.AsyncMock(return_value=brains.Turn(text="Tea it is.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            out = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=self.pair("Test Fold"),
                                   json={"choices": [0], "source": "phone", "client": "assist"}).json()
        self.assertEqual(db.get_message(out["user_id"])["meta"]["origin"]["title"], "Phone assistant on Test Fold")

    def test_a_tap_on_an_action_card_keeps_its_origin_and_never_waits_on_the_lock(self):
        asked = questions.ask("main", {"question": "Is the lamp fix done?", "options": [{"label": "Yes, it is done"}, {"label": "No, it still needs work"}]},
                              action={"kind": "test"})
        answer = mock.AsyncMock(return_value={"reply": "ok"})
        with mock.patch.object(hisline, "may_answer", mock.AsyncMock(return_value=True)), \
                mock.patch.object(server.delivery, "answer_action", answer), \
                mock.patch.object(server, "read_lock", side_effect=AssertionError("waited on the lock")) as read:
            response = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=HEADERS, json={
                "choices": [0], "source": "desktop", "client": "launcher", "host": "lapbox", "window": "attached"})
        self.assertEqual(response.status_code, 200, response.text)
        read.assert_not_called()
        self.assertEqual(answer.call_args.kwargs["origin"]["title"], "Launcher on lapbox")

    def test_history_shows_origin_on_his_lines_only(self):
        _, out = self.chat(self.pair("Test Fold"), source="phone")
        lines = self.client.get("/v1/history", headers=HEADERS).json()["messages"]
        mine = [line for line in lines if line["id"] == out["user_id"]][0]
        reply = [line for line in lines if line["id"] == out["id"]][0]
        self.assertEqual(mine["origin"]["title"], "Phone app on Test Fold")
        self.assertNotIn("origin", reply)

    def test_old_lines_have_no_origin(self):
        old = db.add_message("phone", "user", "from before", {"section": "diablo"})
        lines = self.client.get("/v1/history", headers=HEADERS).json()["messages"]
        self.assertNotIn("origin", [line for line in lines if line["id"] == old][0])

    def test_lock_state_is_on_the_line_when_it_is_stored(self):
        stored = []
        real_add = db.add_message

        def add(source, role, text, meta):
            stored.append((role, dict(meta or {})))
            return real_add(source, role, text, meta)

        with mock.patch.object(lockguard, "host", return_value="deskbox"), \
                mock.patch.object(lockguard, "probe", return_value="unlocked"), \
                mock.patch.object(server, "read_lock", lockguard.for_turn), \
                mock.patch.object(server.db, "add_message", side_effect=add):
            self.chat(self.pair("deskbox desktop"), source="desktop")
        first = stored[0]
        self.assertEqual(first[0], "user")
        self.assertEqual(first[1]["origin"]["attached"][0], {"kind": "lock", "label": "Screen lock", "value": "Unlocked"})

    def test_answer_again_names_where_this_request_came_from(self):
        _, out = self.chat(self.pair("Test Fold"), source="phone")
        kwargs, _ = self.chat(self.pair("deskbox desktop"), source="desktop", regenerates=out["id"])
        self.assertIn("through the desktop app on deskbox desktop", kwargs["notes"][0])
        stored = db.get_message(out["user_id"])["meta"]["origin"]
        self.assertEqual(stored["client"], "phone")

    def test_a_line_answered_without_the_brain_still_gets_its_origin(self):
        found = {"interview": {"id": "i1"}, "reply": "Next one.", "say": "", "done": False}
        with mock.patch.object(interview, "answer", return_value=found), mock.patch("hub.events.publish"):
            out = self.client.post("/v1/chat", headers=self.pair("Test Fold"), json={"text": "blue", "source": "phone"}).json()
        self.assertEqual(out["backend"], "interview")
        self.assertEqual(db.get_message(out["user_id"])["meta"]["origin"]["client"], "phone")

if __name__ == "__main__":
    unittest.main()
