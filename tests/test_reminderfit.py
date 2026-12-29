import asyncio
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, settings, upcoming
from hub.parts.reminders import duereminders, reminderfit
from tests.test_duereminders import CLIENT, NOON, Base

LIGHTS = "Lights out. Finish the chapter and put the phone down."
VIDEO_DESK = {"window": "0x1a firefox", "title": "Ten cats in a box - YouTube", "visible": [], "sound": ["Firefox"]}
CODE_DESK = {"window": "0x2b code", "title": "notes.py - Editor", "visible": [], "sound": []}
NO_PHONE = {"screen": None, "app": "", "doing": None}
PHONE_OFF = {"screen": "off", "app": "", "doing": None}
READER = {"screen": "on", "app": "Webtoon", "doing": "reading"}


def model(answer=None, error=None):
    calls = []

    async def ask(text, moment):
        calls.append((text, reminderfit.prompt(text, moment)))
        if error:
            raise error
        return answer

    ask.calls = calls
    return ask


class FitBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        reminderfit._cache.clear()
        self.addCleanup(reminderfit._cache.clear)
        plan = mock.patch.object(upcoming, "evening_words", return_value="")
        plan.start()
        self.addCleanup(plan.stop)

    def fit(self, text, moment, ask, now=NOON):
        looked = []

        def look():
            looked.append(True)
            return moment

        out = asyncio.run(reminderfit.fit(text, look, now, ask))
        return out, looked


class CueCase(unittest.TestCase):
    def test_what_the_words_assume(self):
        self.assertEqual(reminderfit.cues(LIGHTS), {"reading", "phone"})
        self.assertEqual(reminderfit.cues("Close the video and sleep."), {"video"})
        self.assertEqual(reminderfit.cues("Stretch your legs."), set())
        self.assertEqual(reminderfit.cues("Take your creatine."), set())

    def test_a_video_in_the_browser_is_a_video(self):
        found = reminderfit.desk_scene(VIDEO_DESK)
        self.assertEqual((found["app"], found["doing"]), ("firefox", "video"))
        self.assertIsNone(reminderfit.desk_scene(CODE_DESK)["doing"])
        self.assertEqual(reminderfit.desk_scene({"window": "0x3c mpv", "title": "clip.mkv"})["doing"], "video")
        self.assertEqual(reminderfit.desk_scene({"window": "0x4d steam_app_123", "title": "A game"})["doing"], "game")
        self.assertEqual(reminderfit.desk_scene({"window": "0x5e firefox", "title": "Chapter 12 | Manhwa site"})["doing"], "reading")

    def test_a_video_in_view_with_sound_counts_when_the_focus_is_elsewhere(self):
        desk = dict(CODE_DESK, sound=["Firefox"], visible=[{"class": "firefox", "title": "A talk - YouTube"}])
        self.assertEqual(reminderfit.desk_scene(desk)["doing"], "video")
        self.assertIsNone(reminderfit.desk_scene(dict(desk, sound=[]))["doing"])

    def test_at_the_desk_on_a_video_the_phone_and_the_chapter_clash(self):
        moment = reminderfit.scene("desk", VIDEO_DESK, NO_PHONE)
        self.assertEqual(moment["at"], "desk")
        self.assertEqual(reminderfit.clash(LIGHTS, moment), {"reading", "phone"})
        self.assertEqual(reminderfit.clash("Close the video and sleep.", moment), set())

    def test_nothing_known_is_no_clash(self):
        self.assertEqual(reminderfit.clash(LIGHTS, reminderfit.scene("away", None, NO_PHONE)), set())
        self.assertEqual(reminderfit.clash(LIGHTS, None), set())

    def test_reading_on_the_phone_fits_the_chapter_wording(self):
        moment = reminderfit.scene("away", None, READER)
        self.assertEqual(moment["at"], "phone")
        self.assertEqual(reminderfit.clash(LIGHTS, moment), set())

    def test_what_a_screen_the_hub_cannot_read_shows_is_never_a_clash(self):
        moment = reminderfit.scene("away", None, {"screen": "on", "app": "", "doing": None})
        self.assertEqual(reminderfit.clash(LIGHTS, moment), set())
        self.assertEqual(reminderfit.clash("Close the video and sleep.", moment), set())
        self.assertEqual(reminderfit.clash("Shut the computer down.", moment), {"computer"})
        for old_desk in ({"window": "0x1a firefox", "sound": []}, {"window": "0x1a firefox", "title": None}):
            self.assertEqual(reminderfit.clash(LIGHTS, reminderfit.scene("desk", old_desk, NO_PHONE)), {"phone"})

    def test_the_phone_counts_at_the_desk_only_with_its_app_known(self):
        on_unknown = {"screen": "on", "app": "", "doing": None}
        self.assertNotIn("phone", reminderfit.scene("desk", CODE_DESK, on_unknown)["holds"])
        self.assertEqual(reminderfit.clash(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, on_unknown)), {"reading"})
        self.assertTrue({"phone", "reading"} <= reminderfit.scene("desk", CODE_DESK, READER)["holds"])


class PhoneCase(FitBase):
    def test_a_fresh_report_says_whether_the_screen_is_on(self):
        self.assertEqual(reminderfit.phone_scene(NOON, {"screen_on": False}, NOON - 60, {})["screen"], "off")
        self.assertEqual(reminderfit.phone_scene(NOON, {"screen_on": True}, NOON - 60, {})["screen"], "on")
        self.assertIsNone(reminderfit.phone_scene(NOON, {"screen_on": True}, NOON - 3600, {})["screen"])
        self.assertIsNone(reminderfit.phone_scene(NOON, {}, NOON - 60, {})["screen"])

    def test_the_bedtime_look_names_the_app_in_front(self):
        front = {"screen_on": True, "package": "com.naver.linewebtoon", "label": "Webtoon", "at": NOON - 60}
        self.assertEqual(reminderfit.phone_scene(NOON, {}, 0, front), {"screen": "on", "app": "Webtoon", "doing": "reading"})
        video = dict(front, package="com.google.android.youtube", label="YouTube")
        self.assertEqual(reminderfit.phone_scene(NOON, {}, 0, video)["doing"], "video")
        self.assertEqual(reminderfit.phone_scene(NOON, {}, 0, dict(front, at=NOON - 3600))["screen"], None)
        self.assertEqual(reminderfit.phone_scene(NOON, {"screen_on": True}, NOON - 120, dict(front, screen_on=False))["screen"], "off")

    def test_the_newer_of_the_report_and_the_look_says_whether_the_screen_is_on(self):
        front = {"screen_on": True, "package": "com.naver.linewebtoon", "label": "Webtoon", "at": NOON - 540}
        self.assertEqual(reminderfit.phone_scene(NOON, {"screen_on": False}, NOON - 30, front)["screen"], "off")
        self.assertEqual(reminderfit.phone_scene(NOON, {"screen_on": False}, NOON - 600, dict(front, at=NOON - 30))["screen"], "on")

    def test_the_report_is_read_from_settings(self):
        settings.set_setting("phone.report", json.dumps({"screen_on": False}))
        settings.set_setting("phone.received", str(NOON - 30))
        self.assertEqual(reminderfit.phone_scene(NOON, front={})["screen"], "off")


class FitCase(FitBase):
    def test_the_desk_moment_rewords_a_phone_reminder(self):
        ask = model("Lights out. Close the video and head to bed.")
        out, looked = self.fit(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, PHONE_OFF), ask)
        self.assertEqual(out, "Lights out. Close the video and head to bed.")
        self.assertEqual(len(ask.calls), 1)
        text, said = ask.calls[0]
        self.assertEqual(text, LIGHTS)
        self.assertIn("Ten cats in a box - YouTube", said)
        self.assertIn("watching a video", said)
        self.assertIn("not using his phone", said)

    def test_a_failed_rewrite_falls_back_to_the_bedtime_rule(self):
        out, _ = self.fit(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, NO_PHONE), model(error=TimeoutError()))
        self.assertEqual(out, "Lights out. " + reminderfit.BED_LINES["desk_video"])
        out, _ = self.fit(LIGHTS, reminderfit.scene("desk", CODE_DESK, NO_PHONE), model(error=RuntimeError()))
        self.assertEqual(out, "Lights out. " + reminderfit.BED_LINES["desk"])

    def test_the_prompt_never_claims_an_unknown_phone_is_unused(self):
        said = reminderfit.prompt(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, NO_PHONE))
        self.assertNotIn("not using his phone", said)
        self.assertIn("Nothing says he is on his phone", said)

    def test_the_bedtime_rule_never_drops_an_ask(self):
        for text, moment in (("Charge your phone and go to bed.", reminderfit.scene("desk", VIDEO_DESK, PHONE_OFF)),
                             ("Lights out. Shut down the computer and go to bed.", reminderfit.scene("away", None, READER))):
            reminderfit._cache.clear()
            with self.subTest(text=text):
                out, _ = self.fit(text, moment, model(error=TimeoutError()))
                self.assertEqual(out, text)

    def test_the_bedtime_rule_drops_what_only_assumed_the_phone(self):
        for text in ("Lights out. Wrap up the chapter you're on and set the phone down.", "Get off the phone and go to sleep.",
                     "Lights out. Stop scrolling. Put your phone away and sleep."):
            reminderfit._cache.clear()
            with self.subTest(text=text):
                out, _ = self.fit(text, reminderfit.scene("desk", VIDEO_DESK, PHONE_OFF), model(error=TimeoutError()))
                self.assertTrue(out.endswith(reminderfit.BED_LINES["desk_video"]))
                self.assertNotIn("phone", out.lower())

    def test_an_answer_over_several_lines_is_odd(self):
        out, _ = self.fit(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, NO_PHONE), model("Lights out.\nHere is why."))
        self.assertEqual(out, "Lights out. " + reminderfit.BED_LINES["desk_video"])

    def test_two_fits_at_once_make_one_call(self):
        calls = []

        async def slow(text, moment):
            calls.append(text)
            await asyncio.sleep(0.3)
            return f"Close the video {len(calls)}."

        moment = reminderfit.scene("desk", VIDEO_DESK, NO_PHONE)
        out = []
        workers = [threading.Thread(target=lambda: out.append(reminderfit.fit_now(LIGHTS, lambda: moment, NOON, slow)))
                   for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(out, ["Close the video 1."] * 2)

    def test_a_failed_rewrite_outside_bedtime_keeps_the_text(self):
        text = "Charge your phone before the trip."
        out, _ = self.fit(text, reminderfit.scene("desk", CODE_DESK, NO_PHONE), model(error=RuntimeError()))
        self.assertEqual(out, text)

    def test_same_keeps_the_text(self):
        text = "Charge your phone before the trip."
        for answer in ("SAME", "Same.", "", None):
            reminderfit._cache.clear()
            with self.subTest(answer=answer):
                out, _ = self.fit(text, reminderfit.scene("desk", CODE_DESK, NO_PHONE), model(answer))
                self.assertEqual(out, text)

    def test_an_odd_answer_is_not_said(self):
        out, _ = self.fit(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, NO_PHONE), model("word " * 200))
        self.assertEqual(out, "Lights out. " + reminderfit.BED_LINES["desk_video"])

    def test_dashes_are_taken_out(self):
        out, _ = self.fit(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, NO_PHONE), model("Lights out \u2014 close the video."))
        self.assertNotIn("\u2014", out)

    def test_words_that_assume_nothing_are_never_looked_at(self):
        ask = model("never")
        out, looked = self.fit("Stretch your legs.", reminderfit.scene("desk", VIDEO_DESK, NO_PHONE), ask)
        self.assertEqual((out, looked, ask.calls), ("Stretch your legs.", [], []))

    def test_no_moment_or_no_clash_keeps_the_text_with_no_model(self):
        for moment in (reminderfit.scene("away", None, NO_PHONE), reminderfit.scene("away", None, READER), None):
            ask = model("never")
            with self.subTest(moment=moment and moment["at"]):
                out, _ = self.fit(LIGHTS, moment, ask)
                self.assertEqual((out, ask.calls), (LIGHTS, []))

    def test_a_failed_look_keeps_the_text(self):
        def look():
            raise OSError("ssh down")

        self.assertEqual(asyncio.run(reminderfit.fit(LIGHTS, look, NOON, model("never"))), LIGHTS)

    def test_one_rewrite_per_moment(self):
        ask = model("Lights out. Close the video and head to bed.")
        moment = reminderfit.scene("desk", VIDEO_DESK, NO_PHONE)
        self.fit(LIGHTS, moment, ask)
        self.fit(LIGHTS, moment, ask, NOON + 60)
        self.assertEqual(len(ask.calls), 1)
        self.fit(LIGHTS, moment, ask, NOON + reminderfit.CACHE_S + 61)
        self.assertEqual(len(ask.calls), 2)
        self.fit(LIGHTS, reminderfit.scene("desk", CODE_DESK, NO_PHONE), ask, NOON + reminderfit.CACHE_S + 62)
        self.assertEqual(len(ask.calls), 3)

    def test_off_sends_it_as_written(self):
        settings.set_setting("reminders.fit", "off")
        ask = model("never")
        out, looked = self.fit(LIGHTS, reminderfit.scene("desk", VIDEO_DESK, NO_PHONE), ask)
        self.assertEqual((out, looked, ask.calls), (LIGHTS, [], []))

    def test_from_a_worker_thread(self):
        ask = model("Lights out. Close the video and head to bed.")
        moment = reminderfit.scene("desk", VIDEO_DESK, NO_PHONE)
        self.assertEqual(reminderfit.fit_now(LIGHTS, lambda: moment, NOON, ask), "Lights out. Close the video and head to bed.")


class DeliveryCase(Base):
    FITTED = "Lights out. Close the video and head to bed."

    def setUp(self):
        super().setUp()
        reminderfit._cache.clear()
        self.addCleanup(reminderfit._cache.clear)
        self.row = {"text": LIGHTS, "kind": "remind"}
        self.desk_extra = {"window": "0x1a firefox", "title": "Ten cats in a box - YouTube", "visible": []}
        self.ask = model(self.FITTED)
        self.plan = ""
        for patch in (mock.patch.object(reminderfit, "ask_model", self.ask),
                      mock.patch.object(upcoming, "evening_words", side_effect=lambda by, now=None: self.plan),
                      mock.patch.object(reminderfit, "phone_scene", return_value=NO_PHONE)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_card_and_the_spoken_line_fit_the_desk_and_the_text_stays(self):
        duereminders.arrive(CLIENT, f"A word, as promised. {LIGHTS}", now=NOON)
        self.ticks([NOON, NOON + 10, NOON + 20])
        cards = self.cards()
        self.assertTrue(cards)
        self.assertEqual(cards[0]["card"]["lines"], [self.FITTED])
        self.assertEqual(self.said[0][1], f"A word, as promised. {self.FITTED}")
        self.assertEqual(self.entry()["text"], LIGHTS)
        self.assertEqual(len(self.ask.calls), 1)

    def test_away_from_the_desk_the_ping_fits_what_is_known(self):
        duereminders.arrive(CLIENT, LIGHTS, now=NOON)
        send = mock.AsyncMock(return_value={"state": "done", "claimed": True})
        moment = reminderfit.scene("desk", dict(self.desk_extra), NO_PHONE)
        with mock.patch.object(duereminders._loop, "moment", return_value=moment):
            asyncio.run(duereminders.push(CLIENT, send, self.state))
        self.assertEqual(send.await_args.args[0]["text"], self.FITTED)
        self.assertEqual(self.entry()["text"], LIGHTS)

    def test_with_nothing_known_the_ping_is_the_reminder_as_written(self):
        duereminders.arrive(CLIENT, LIGHTS, now=NOON)
        send = mock.AsyncMock(return_value={"state": "done", "claimed": True})
        with mock.patch.object(duereminders._loop, "moment", return_value=reminderfit.scene("away", None, NO_PHONE)):
            asyncio.run(duereminders.push(CLIENT, send, self.state))
        self.assertEqual(send.await_args.args[0]["text"], LIGHTS)
        self.assertEqual(self.ask.calls, [])

    def test_a_bedtime_ping_ends_on_the_mornings_plan(self):
        self.plan = "You have under 6 hours of sleep left before 08:15 this morning: Call the bank."
        duereminders.arrive(CLIENT, LIGHTS, now=NOON)
        send = mock.AsyncMock(return_value={"state": "done", "claimed": True})
        moment = reminderfit.scene("desk", dict(self.desk_extra), NO_PHONE)
        with mock.patch.object(duereminders._loop, "moment", return_value=moment):
            asyncio.run(duereminders.push(CLIENT, send, self.state))
        self.assertEqual(send.await_args.args[0]["text"], f"{self.FITTED} {self.plan}")
        self.assertEqual(self.entry()["text"], LIGHTS)

    def test_the_plan_needs_no_moment_and_comes_once(self):
        self.plan = "You have under 6 hours of sleep left before 08:15 this morning: Call the bank."
        found = {"text": "Bedtime soon.", "said": "Bedtime soon.\n\nI shall remind you again tomorrow."}
        out = duereminders.delivered(found, found["said"], time.time(), lambda: reminderfit.scene("away", None, NO_PHONE))
        self.assertEqual(out, f"Bedtime soon. {self.plan}\n\nI shall remind you again tomorrow.")
        self.assertEqual(reminderfit.ahead(out, "Bedtime soon."), out)

    def test_a_reminder_not_about_sleep_gets_no_plan(self):
        self.plan = "You have under 6 hours of sleep left before 08:15 this morning: Call the bank."
        self.assertEqual(reminderfit.ahead("Change the bed sheets.", "Change the bed sheets."), "Change the bed sheets.")
        self.assertEqual(reminderfit.ahead("Take the creatine.", "Take the creatine."), "Take the creatine.")

    def test_the_next_time_line_stays_after_the_fitted_words(self):
        found = {"text": "", "said": LIGHTS + "\n\nI shall remind you again tomorrow."}
        moment = reminderfit.scene("desk", self.desk_extra, NO_PHONE)
        out = duereminders.delivered(found, found["said"], time.time(), lambda: moment)
        self.assertEqual(out, self.FITTED + "\n\nI shall remind you again tomorrow.")


class ProbeCase(unittest.TestCase):
    def test_the_probe_names_the_focused_title_and_the_windows_in_view(self):
        from voice import quiet, window

        answers = {
            "activewindow": {"address": "0x1a", "class": "firefox", "title": "Ten cats  in a box - YouTube"},
            "clients": [{"class": "firefox", "title": "Ten cats in a box - YouTube", "mapped": True, "workspace": {"id": 1}},
                        {"class": "kitty", "title": "shell", "mapped": True, "workspace": {"id": 4}}],
            "monitors": [{"activeWorkspace": {"id": 1}}],
        }
        with mock.patch.object(window, "_json", side_effect=lambda *args, **kwargs: answers[args[-1]]):
            title, visible = quiet.in_view()
        self.assertEqual(title, "Ten cats in a box - YouTube")
        self.assertEqual(visible, [{"class": "firefox", "title": "Ten cats in a box - YouTube"}])
        with mock.patch.object(window, "_json", return_value=None):
            self.assertEqual(quiet.in_view(), (None, None))
            self.assertEqual(quiet.window(), (None, None))

    def test_the_probe_asks_for_the_focused_window_once(self):
        from voice import quiet, window

        asked = []
        answers = {"activewindow": {"address": "0x1a", "class": "kitty", "title": "shell"}, "clients": [], "monitors": []}

        def hypr(*args, **kwargs):
            asked.append(args[-1])
            return answers.get(args[-1])

        with mock.patch.object(window, "_json", side_effect=hypr), mock.patch.object(quiet, "hypr", return_value=None), \
                mock.patch.object(quiet, "streams", return_value=None), \
                mock.patch.object(quiet, "players", return_value={}), mock.patch.object(quiet, "dictating", return_value=False), \
                mock.patch.object(quiet, "ears", return_value=None):
            found = quiet.probe()
        self.assertEqual(asked.count("activewindow"), 1)
        self.assertEqual((found["window"], found["title"], found["visible"]), ("0x1a kitty", "shell", []))


if __name__ == "__main__":
    unittest.main()
