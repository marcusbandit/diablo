import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import answering, brains, db, deskbox, devices, duty, events, gatekeeper, questions, server, settings
from hub.parts.desktop import deskcards, proactive, said
from voice import ears_api, quiet

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
NOON = dt.datetime(2026, 12, 7, 14, 0).timestamp()
CFG = {"enabled": True, "quiet_min": 20, "active_min": 5, "cooldown_min": 75, "daily_cap": 3,
       "night": "23:00-09:00", "poll_s": 60}


def snapshot(**extra):
    out = {"sound": [], "quiet_s": 25 * 60, "idle_s": 30, "call": None, "fullscreen": False, "dictating": False,
           "ears": "asleep", "stretch": NOON - 25 * 60}
    out.update(extra)
    return out


class TriggerCase(unittest.TestCase):
    def test_quiet_long_enough_fires(self):
        self.assertIsNone(proactive.music_trigger(snapshot(), CFG))

    def test_sound_playing_or_not_quiet_long_enough_holds(self):
        self.assertEqual(proactive.music_trigger(snapshot(sound=["Spotify"]), CFG), "sound is playing")
        self.assertEqual(proactive.music_trigger(snapshot(quiet_s=5 * 60), CFG), "not quiet for long enough yet")
        self.assertEqual(proactive.music_trigger(snapshot(sound=None, quiet_s=None), CFG), "the sound could not be read")

    def test_a_clear_moment_has_no_blockers(self):
        self.assertEqual(proactive.blockers(snapshot(), CFG, NOON), [])

    def test_every_blocker_says_why(self):
        cases = [
            (dict(cfg=dict(CFG, enabled=False)), "proactive offers are off"),
            (dict(screen="locked"), "the screen is locked"),
            (dict(screen="unknown"), "the screen is unknown"),
            (dict(desk=snapshot(idle_s=None)), "he has not touched the desk lately"),
            (dict(desk=snapshot(idle_s=6 * 60)), "he has not touched the desk lately"),
            (dict(desk=snapshot(call="Discord")), "he is in a call (Discord)"),
            (dict(desk=snapshot(fullscreen=True)), "a window is fullscreen"),
            (dict(desk=snapshot(dictating=True)), "he is dictating"),
            (dict(ears="listening"), "the ears are listening"),
            (dict(desk=snapshot(ears=None)), "the ears are not reporting"),
            (dict(busy=True), "a turn is running"),
            (dict(guests=True), "guests are over"),
            (dict(waiting=True), "a question already waits on him"),
            (dict(now=dt.datetime(2026, 12, 7, 23, 30).timestamp()), "it is night"),
            (dict(now=dt.datetime(2026, 12, 7, 7, 0).timestamp()), "it is night"),
        ]
        for given, reason in cases:
            with self.subTest(reason=reason, given=given):
                given = dict(given)
                desk = given.pop("desk", snapshot())
                cfg = given.pop("cfg", CFG)
                now = given.pop("now", NOON)
                self.assertIn(reason, proactive.blockers(desk, cfg, now, **given))

    def test_night_spans_midnight_or_not(self):
        at = lambda h, m=0: dt.datetime(2026, 12, 7, h, m)
        self.assertTrue(deskbox.at_night("23:00-09:00", at(2)))
        self.assertFalse(deskbox.at_night("23:00-09:00", at(9)))
        self.assertTrue(deskbox.at_night("01:00-06:00", at(5, 59)))
        self.assertFalse(deskbox.at_night("01:00-06:00", at(12)))
        self.assertFalse(deskbox.at_night("nonsense", at(2)))


class LimitCase(unittest.TestCase):
    def test_nothing_yet_is_free(self):
        self.assertIsNone(proactive.limits({}, CFG, NOON, NOON - 100))

    def test_one_offer_per_quiet_stretch(self):
        record = proactive.counted({}, NOON, NOON - 100, "q1")
        record = proactive.settle(record, {"state": "answered"}, NOON + 30)
        self.assertEqual(proactive.limits(record, CFG, NOON + 3600, NOON - 100), "already offered in this quiet stretch")
        self.assertIsNone(proactive.limits(record, CFG, NOON + 3600, NOON + 1800))

    def test_an_open_offer_holds(self):
        record = proactive.counted({}, NOON, NOON - 100, "q1")
        self.assertEqual(proactive.limits(record, CFG, NOON + 10, NOON + 5), "an offer is still open")

    def test_cooldown_after_no(self):
        record = {"declined_at": NOON}
        self.assertEqual(proactive.limits(record, CFG, NOON + 74 * 60, 1.0), "he said not now a short while ago")
        self.assertIsNone(proactive.limits(record, CFG, NOON + 76 * 60, 1.0))

    def test_an_offer_left_unanswered_counts_as_a_no(self):
        record = proactive.counted({}, NOON, 1.0, "q1")
        self.assertEqual(proactive.settle(record, {"state": "pending"}, NOON + 60), record)
        settled = proactive.settle(record, {"state": "expired", "updated": NOON + 600}, NOON + 700)
        self.assertEqual(settled["declined_at"], NOON + 600)
        self.assertNotIn("question", settled)
        answered = proactive.settle(record, {"state": "answered", "updated": NOON + 20,
                                             "answer": {"choices": [0], "at": NOON + 20}}, NOON + 30)
        self.assertNotIn("declined_at", answered)
        said_no = proactive.settle(record, {"state": "answered", "updated": NOON + 20,
                                            "answer": {"choices": [1], "at": NOON + 15}}, NOON + 30)
        self.assertEqual(said_no["declined_at"], NOON + 15)

    def test_daily_cap_resets_the_next_day(self):
        record = {}
        for n in range(3):
            record = proactive.counted(record, NOON + n, float(n + 1), f"q{n}")
            record.pop("question")
        self.assertEqual(record["count"], 3)
        self.assertEqual(proactive.limits(record, CFG, NOON + 10, 99.0), "today's offers are used up")
        tomorrow = NOON + 24 * 3600
        self.assertIsNone(proactive.limits(record, CFG, tomorrow, 99.0))
        self.assertEqual(proactive.counted(record, tomorrow, 99.0, "q9")["count"], 1)


class DeskCase(unittest.TestCase):
    def probe(self, cursor="10, 10", window="w1", sound=()):
        return {"cursor": cursor, "window": window, "sound": list(sound)}

    def test_idle_needs_a_change_seen(self):
        desk = deskbox.Desk()
        self.assertIsNone(desk.observe(self.probe(), NOON)["idle_s"])
        self.assertIsNone(desk.observe(self.probe(), NOON + 60)["idle_s"])
        self.assertEqual(desk.observe(self.probe(cursor="11, 10"), NOON + 120)["idle_s"], 0)
        self.assertEqual(desk.observe(self.probe(cursor="11, 10"), NOON + 180)["idle_s"], 60)
        self.assertEqual(desk.observe(self.probe(cursor="11, 10", window="w2"), NOON + 240)["idle_s"], 0)

    def test_quiet_counts_from_the_last_sound_and_marks_the_stretch(self):
        desk = deskbox.Desk()
        first = desk.observe(self.probe(sound=["Spotify"]), NOON)
        self.assertEqual(first["quiet_s"], 0)
        later = desk.observe(self.probe(), NOON + 600)
        self.assertEqual((later["quiet_s"], later["stretch"]), (600, NOON))
        again = desk.observe(self.probe(sound=["Zen"]), NOON + 660)
        self.assertEqual(again["stretch"], NOON + 660)

    def test_unreadable_sound_is_not_quiet(self):
        desk = deskbox.Desk()
        desk.observe(self.probe(), NOON)
        self.assertIsNone(desk.observe({"cursor": "1, 1", "window": "w", "sound": None}, NOON + 60)["quiet_s"])
        self.assertEqual(desk.observe(self.probe(), NOON + 120)["quiet_s"], 60)

    def test_time_nobody_watched_never_counts_as_quiet(self):
        desk = deskbox.Desk()
        desk.observe(self.probe(), NOON, gap_s=180)
        desk.observe(self.probe(cursor="2, 2"), NOON + 60, gap_s=180)
        back = desk.observe(self.probe(cursor="3, 3"), NOON + 3600, gap_s=180)
        self.assertEqual((back["quiet_s"], back["idle_s"]), (0, None))
        self.assertEqual(desk.observe(self.probe(cursor="4, 4"), NOON + 3660, gap_s=180)["quiet_s"], 60)


class ReplyCase(unittest.TestCase):
    def test_short_yes_and_no(self):
        for text in ("Yes", "yeah sure", "Diablo, yes please", "go ahead", "play some music", "why not", "ok",
                     "sure, why not", "yeah why not", "ok why not then"):
            with self.subTest(text=text):
                self.assertEqual(deskcards.reply_choice(text), 0)
        for text in ("No", "not now", "no thanks", "nah", "maybe later", "No, I'm fine"):
            with self.subTest(text=text):
                self.assertEqual(deskcards.reply_choice(text), 1)

    def test_anything_else_goes_to_the_brain(self):
        for text in ("what's the weather", "no, what time is it in Tokyo", "why not the lights", "yes and turn the lights off please now",
                     "play the new Daft Punk album", ""):
            with self.subTest(text=text):
                self.assertIsNone(deskcards.reply_choice(text))


class LoopBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.state = Path(self.tmp.name) / "proactive.json"
        for patch in (mock.patch.object(events, "publish"),
                      mock.patch.object(proactive, "STATE", self.state)):
            patch.start()
            self.addCleanup(patch.stop)
        settings.set_setting("proactive.night", "off")
        self.said = []
        self.probes = []

    def desk(self, args, timeout=deskbox.TIMEOUT_S, persona=None):
        if args[0] == "probe":
            return self.probes.pop(0)
        if args[0] == "say":
            self.said.append(args[1])
            return {"ok": True}
        return {"ok": True, "how": "resumed"}

    def run_ticks(self, probes, start=None, goal=True, ears_ok=True):
        start = time.time() - 21 * 60 if start is None else start
        if goal:
            db.add_fact("Wants to listen to 100000 minutes of music a year", ["goal/music"], stated=True)
        self.probes = list(probes)
        loop = proactive.Loop(rng=__import__("random").Random(1))
        out = []
        desk = self.desk if ears_ok else (lambda args, timeout=0, persona=None: self.probes.pop(0) if args[0] == "probe" else {"ok": False, "why": "busy (thinking)"})
        with mock.patch.object(deskbox, "call", side_effect=desk), \
                mock.patch("hub.lockguard.screen", return_value="unlocked"), \
                mock.patch("hub.selfrestart.ears_view", return_value={"state": "asleep", "age": 3}), \
                mock.patch("hub.character.guests", return_value=False), \
                mock.patch("hub.brains.any_busy", return_value=False):
            for n in range(len(probes)):
                out.append(loop.tick(start + n * 60))
        return out, loop

    def quiet(self, n, moving=True):
        return [{"cursor": f"{i if moving else 0}, 0", "window": "w", "sound": [], "call": None,
                 "fullscreen": False, "dictating": False, "ears": "asleep"} for i in range(n)]



class LoopCase(LoopBase):
    def test_offers_once_after_twenty_quiet_minutes(self):
        out, _ = self.run_ticks(self.quiet(25))
        self.assertEqual(out.count("music"), 1)
        self.assertEqual(out.index("music"), 20)
        self.assertEqual(len(self.said), 1)
        self.assertIn(self.said[0], proactive.GOALS["music"].lines)
        offer = proactive.pending_offer()
        self.assertEqual([o["label"] for o in offer["options"]], ["Yes, play music", "No, keep it quiet"])
        record = json.loads(self.state.read_text())["goals"]["music"]
        self.assertEqual((record["count"], record["question"]), (1, offer["id"]))

    def test_no_goal_no_look(self):
        out, loop = self.run_ticks(self.quiet(3), goal=False)
        self.assertEqual(out, [None, None, None])
        self.assertEqual(len(self.probes), 3)
        self.assertEqual(loop.last["why"], ["no goal is saved"])

    def test_turned_off_in_settings(self):
        settings.set_setting("proactive.enabled", "off")
        out, loop = self.run_ticks(self.quiet(25))
        self.assertNotIn("music", out)
        self.assertEqual(loop.last["why"], ["proactive offers are off"])

    def test_a_recent_turn_holds_the_offer_for_a_few_minutes(self):
        start = time.time() - 21 * 60
        message_id = db.add_message("voice", "user", "What is on my calendar?", {"persona": "diablo"})
        with db._lock:
            db._conn.execute("UPDATE messages SET ts = ? WHERE id = ?", (start + 18 * 60, message_id))
            db._conn.commit()
        out, loop = self.run_ticks(self.quiet(25), start=start)
        self.assertEqual(out.index("music"), 23)

    def test_away_from_the_desk_never_offers(self):
        out, loop = self.run_ticks(self.quiet(25, moving=False))
        self.assertNotIn("music", out)
        self.assertIn("he has not touched the desk lately", loop.last["why"])

    def test_ears_that_cannot_say_it_withdraw_the_offer(self):
        out, loop = self.run_ticks(self.quiet(22), ears_ok=False)
        self.assertNotIn("music", out)
        self.assertIsNone(proactive.pending_offer())
        self.assertFalse(self.state.exists() and json.loads(self.state.read_text())["goals"].get("music"))
        self.assertIn("the ears could not say it", loop.last["goals"]["music"])

    def test_yes_plays_and_no_starts_the_cooldown(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        with mock.patch.object(deskbox, "call", side_effect=self.desk) as call:
            answered = questions.choose(offer, [0], source="voice")
            self.assertEqual(proactive.answer(answered), proactive.GOALS["music"].started)
        call.assert_called_once_with(["play"], proactive.PLAY_TIMEOUT_S)
        record = json.loads(self.state.read_text())["goals"]["music"]
        self.assertNotIn("question", record)
        self.assertNotIn("declined_at", record)
        no = dict(answered, answer={"choices": [1]})
        self.assertEqual(proactive.answer(no, now=NOON + 5000), proactive.GOALS["music"].declined)
        self.assertEqual(json.loads(self.state.read_text())["goals"]["music"]["declined_at"], NOON + 5000)

    def test_a_failed_start_says_so(self):
        self.run_ticks(self.quiet(21))
        offer = questions.choose(proactive.pending_offer(), [0], source="voice")
        with mock.patch.object(deskbox, "call", return_value={"ok": False, "why": "Spotify did not come up"}):
            self.assertEqual(proactive.answer(offer), proactive.GOALS["music"].failed)


class ServerCase(LoopBase):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)
        db.listeners.append(questions.link)
        self.addCleanup(db.listeners.remove, questions.link)

    def test_a_spoken_yes_answers_the_offer_without_a_brain_turn(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        ask = mock.AsyncMock()
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"), \
                mock.patch.object(deskbox, "call", side_effect=self.desk):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": "yes please", "source": "voice"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body["reply"], body["backend"], body["answered"]),
                         (proactive.GOALS["music"].started, "proactive", offer["id"]))
        ask.assert_not_called()
        self.assertEqual(questions.get(offer["id"])["state"], "answered")

    def test_a_yes_to_the_other_one_leaves_the_offer_open(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        ask = mock.AsyncMock(return_value=brains.Turn(text="On the list.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"), \
                mock.patch.object(deskbox, "call", side_effect=self.desk):
            for who, state in (("milim", "pending"), ("diablo", "answered")):
                response = self.client.post("/v1/chat", headers=HEADERS, json={"text": "yes please", "source": "voice", "persona": who})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(questions.get(offer["id"])["state"], state)
        ask.assert_called_once()

    def test_a_line_that_is_not_an_answer_goes_to_the_brain(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        turn = brains.Turn(text="Sunny.", backend="claude")
        ask = mock.AsyncMock(return_value=turn)
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": "what's the weather", "source": "voice"})
        self.assertEqual(response.status_code, 200)
        ask.assert_called_once()
        self.assertEqual(questions.get(offer["id"])["state"], "cancelled")

    def test_a_yes_while_diablo_asked_himself_is_his(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        questions.ask(brains.MAIN, {"question": "Shall I send the mail to Alex?", "options": [{"label": "Send"}, {"label": "Hold the mail"}]})
        turn = brains.Turn(text="Sent.", backend="claude")
        ask = mock.AsyncMock(return_value=turn)
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"), \
                mock.patch.object(deskbox, "call", side_effect=self.desk) as desk:
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": "yes please", "source": "voice"})
        self.assertEqual(response.status_code, 200)
        ask.assert_called_once()
        desk.assert_not_called()
        self.assertEqual(questions.get(offer["id"])["state"], "cancelled")

    def yes_after(self, *asked, heard=None, **line):
        """What becomes of an offer when Diablo asks this after it, a (text, room, more meta) each, and he then says yes.
        heard: the question he said it right after, from the offer as it was said."""
        self.state.unlink(missing_ok=True)
        db.init(str(Path(self.tmp.name) / f"{time.time_ns()}.db"))
        settings.set_setting("proactive.night", "off")
        gatekeeper.STATE.unlink(missing_ok=True)
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        if heard:
            line["answering"] = {"question": heard(db.get_message(offer["message"])["text"]), "age_s": 1}
        for text, room, *more in asked:
            db.add_message("fleet", "assistant", text, {**({"section": room} if room else {}), **(more[0] if more else {})})
        with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=brains.Turn(text="Very well.", backend="claude"))), \
                mock.patch.object(server, "publish"), mock.patch.object(deskbox, "call", side_effect=self.desk):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": "yes please", "source": "fleet", **line})
        self.assertEqual(response.status_code, 200)
        return questions.get(offer["id"])["state"]

    def test_a_yes_to_what_diablo_asked_after_the_offer_is_not_for_it(self):
        lamp = "The lamp is on. Shall I dim it?"
        for room in ("home", "diablo"):
            self.assertEqual(self.yes_after((lamp, room), section=room), "cancelled", room)
        self.assertEqual(self.yes_after((lamp, "diablo"), section="home"), "cancelled")

    def test_a_yes_right_after_the_offer_is_for_it(self):
        self.assertEqual(self.yes_after(), "answered")
        self.assertEqual(self.yes_after(("The lamp is on.", "diablo")), "answered")
        self.assertEqual(self.yes_after(("The lamp is on. Shall I dim it?", "home"), section="diablo"), "answered")
        self.assertEqual(self.yes_after(("The lamp is on.", "home"), section="home"), "answered")

    def test_what_another_chat_or_a_link_asks_leaves_the_offer(self):
        self.assertEqual(self.yes_after(("Shall I run it?", None, {"chat": "c1"})), "answered")
        self.assertEqual(self.yes_after(("Shall I run it?", None, {"chat": "scratch"})), "cancelled")
        self.assertEqual(self.yes_after(("A parcel is on its way: https://example.com/track?id=1", "diablo")), "answered")

    def test_only_what_the_one_he_names_asked_counts(self):
        hers = ("Shall I log the tea?", "diablo", {"persona": "milim"})
        self.assertEqual(self.yes_after(hers), "cancelled")
        self.assertEqual(self.yes_after(hers, source="voice", persona="diablo"), "answered")

    def test_a_question_with_options_in_another_chat_leaves_the_offer(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        for conv, asked in (("web-c1", False), (brains.MAIN, True)):
            questions.ask(conv, {"question": "Shall I send the mail to Alex?", "options": [{"label": "Send"}, {"label": "Hold the mail"}]}, persona="milim")
            self.assertEqual((answering.asked_since(offer), answering.asked_since(offer, to="milim"), answering.asked_since(offer, to="diablo")),
                             (asked, asked, False))

    def test_a_yes_said_right_after_the_offer_is_for_it_whatever_came_in_silently(self):
        notice = ("Mail from Robin: are you there?", "diablo")
        self.assertEqual(self.yes_after(notice, source="voice"), "cancelled")
        for heard, state in ((lambda offered: offered.split(". ", 1)[1], "answered"), (lambda offered: "Shall I dim it?", "cancelled")):
            self.assertEqual(self.yes_after(notice, source="voice", heard=heard), state)

    def test_an_option_he_names_is_for_the_card_that_has_it(self):
        card = questions.ask(proactive.CONV, {"question": "Which colour shall the lamp be?", "options": [{"label": "Blue"}, {"label": "Green"}]},
                             action={"kind": proactive.KIND, "checkin": "t3_pick"})
        time.sleep(0.01)
        db.add_message("fleet", "assistant", "It is sunny. Shall I open the blinds?", {"section": "diablo"})

        def in_doubt(text):
            return said.asked_else(card, mock.Mock(text=text, asked=None, to=None, section={"id": "diablo"}))

        self.assertEqual((in_doubt("yes"), in_doubt("option two")), (True, False))
        questions.ask(brains.MAIN, {"question": "Which lamp shall I turn on?", "options": [{"label": "Left lamp"}, {"label": "Right lamp"}]})
        self.assertTrue(in_doubt("option two"))

    def test_a_command_question_read_after_the_offer_counts_as_asked_after_it(self):
        words = "Shall I restart the example service?"
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        plain = questions.ask(brains.MAIN, {"header": "Command", "question": words, "options": ["Yes, restart it", "No, leave it running"]}, now=questions.stamp(offer) - 1)
        self.assertFalse(answering.asked_since(offer))
        questions._put(dict(plain, plain=True), expect="pending")
        self.assertLess(questions.stamp(plain), questions.stamp(offer))
        self.assertTrue(answering.asked_since(offer))
        reply = db.add_message("fleet", "assistant", words, {"section": "home"})
        questions._put(dict(questions.get(plain["id"]), message=reply), expect="pending")
        self.assertTrue(answering.asked_since(offer))
        questions.cancel(question_id=plain["id"])
        self.assertFalse(answering.asked_since(offer))

    def test_a_tap_runs_the_action(self):
        self.run_ticks(self.quiet(21))
        offer = proactive.pending_offer()
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            response = self.client.post(f"/v1/questions/{offer['id']}/answer", headers=HEADERS,
                                        json={"choices": [1], "source": "desktop"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["reply"], response.json()["quiet"]), ("", True))
        self.assertEqual([m for m in db.messages_since(0) if m["role"] == "user"], [])
        self.assertIn("declined_at", json.loads(self.state.read_text())["goals"]["music"])

    def test_settings_round_trip(self):
        view = self.client.get("/v1/proactive", headers=HEADERS).json()
        self.assertEqual((view["enabled"], view["quiet_min"], view["choices"]), (True, 20, [10, 20, 30]))
        changed = self.client.post("/v1/proactive", headers=HEADERS, json={"enabled": False, "quiet_min": 30}).json()
        self.assertEqual((changed["enabled"], changed["quiet_min"]), (False, 30))
        self.assertEqual(settings.get("proactive.enabled"), "off")


class QuietProbeCase(unittest.TestCase):
    def node(self, app, kind="output", state="running"):
        return {"kind": kind, "state": state, "app": app.lower(), "name": app.split(" ")[0]}

    def test_sound_is_running_output_that_is_not_his_own(self):
        nodes = [self.node("Spotify", state="paused"), self.node("Zen zen-bin", state="idle"),
                 self.node("Vesktop", state="idle"), self.node("Diablo"), self.node("pw-play"),
                 self.node("Spotify"), self.node("spotify")]
        self.assertEqual(quiet.sound(nodes), ["Spotify"])
        self.assertIsNone(quiet.sound(None))

    def test_a_call_is_an_app_holding_the_microphone(self):
        ears = self.node("PipeWire ALSA [python3.12]", kind="input")
        meter = self.node("parec pacat", kind="input")
        self.assertIsNone(quiet.call([ears, meter]))
        self.assertEqual(quiet.call([ears, self.node("WEBRTC discord", kind="input")]), "WEBRTC")
        self.assertEqual(quiet.call([self.node("OBS obs", kind="input")]), "OBS")
        self.assertIsNone(quiet.call([self.node("Discord", kind="input", state="suspended")]))

    def test_maximized_is_not_fullscreen(self):
        self.assertFalse(quiet.fullscreen({"fullscreen": 0}))
        self.assertFalse(quiet.fullscreen({"fullscreen": 1}))
        self.assertTrue(quiet.fullscreen({"fullscreen": 2}))
        self.assertTrue(quiet.fullscreen({"fullscreen": True, "fullscreenMode": 0}))
        self.assertFalse(quiet.fullscreen({"fullscreen": True, "fullscreenMode": 1}))

    def test_a_cold_spotify_with_nothing_to_play_says_so(self):
        answers = {"players": [{}, {"spotify": "Stopped"}], "status": "Stopped"}
        clock = iter(range(0, 100))

        def run(argv, timeout=5):
            if argv[:2] == ["playerctl", "-a"]:
                found = answers["players"].pop(0) if answers["players"] else {"spotify": "Stopped"}
                return "".join(f"{k}|{v}\n" for k, v in found.items())
            if argv[-1] == "status":
                return answers["status"]
            if argv[0] == "pgrep" or argv[-2:] == ["-j", "clients"]:
                return None
            return "ok\n"

        with mock.patch.object(quiet, "run", side_effect=run) as ran, \
                mock.patch("voice.hands.open_app_via_launcher", return_value=(True, "")) as launch, \
                mock.patch("voice.window.find", return_value=(None, "")), \
                mock.patch("voice.desktop.press_key", return_value="ok") as press, \
                mock.patch.object(quiet.subprocess, "Popen") as popen:
            out = quiet.play(sleep=lambda s: None, clock=lambda: next(clock))
        self.assertEqual(out, {"ok": False, "why": "Spotify has nothing to play"})
        launch.assert_called_once_with("Spotify")
        press.assert_called_with("playpause")
        self.assertFalse(any("dispatch" in c.args[0] for c in ran.call_args_list))
        popen.assert_not_called()
        answers.update(players=[{"spotify": "Paused"}], status="Playing")
        with mock.patch.object(quiet, "run", side_effect=run), \
                mock.patch("voice.window.find", return_value=(None, "")), \
                mock.patch("voice.desktop.press_key", return_value="ok"):
            self.assertEqual(quiet.play(sleep=lambda s: None, clock=lambda: next(clock)), {"ok": True, "how": "resumed"})

    def test_a_running_spotify_is_waited_for_and_never_launched_again(self):
        """playerctl does not list it yet, but a process or a window says Spotify is up: no launch,
        so nothing comes forward, and play waits for the player instead."""
        cases = {
            "process, Hyprland blind": ("4242\n", None),
            "window still mapping": (None, '[{"class": "", "initialClass": "Spotify"}]'),
            "window": (None, '[{"class": "Spotify"}]'),
        }
        for name, (pid, clients) in cases.items():
            seen = iter([None, None, "spotify|Paused\n"])

            def run(argv, timeout=5):
                if argv[:2] == ["playerctl", "-a"]:
                    return next(seen, "spotify|Paused\n")
                if argv[0] == "pgrep":
                    return pid
                if argv[-2:] == ["-j", "clients"]:
                    return clients
                if argv[-1] == "status":
                    return "Playing"
                return "ok\n"

            with self.subTest(name), mock.patch.object(quiet, "run", side_effect=run) as ran, \
                    mock.patch("voice.hands.open_app_via_launcher", return_value=(True, "")) as launch, \
                    mock.patch("voice.window.find", return_value=(None, "")), \
                    mock.patch("voice.desktop.press_key", return_value="ok"), \
                    mock.patch.object(quiet.subprocess, "Popen") as popen:
                self.assertEqual(quiet.play(sleep=lambda s: None, clock=iter(range(100)).__next__),
                                 {"ok": True, "how": "resumed"})
            launch.assert_not_called()
            self.assertFalse(any("exec" in c.args[0] for c in ran.call_args_list))
            popen.assert_not_called()

    def test_ears_state_goes_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ears.json"
            path.write_text(json.dumps({"state": "asleep", "at": NOON}))
            self.assertEqual(quiet.ears(NOON + 5, path), "asleep")
            self.assertEqual(quiet.ears(NOON + 7200, path), "asleep")
            path.write_text(json.dumps({"state": "thinking", "at": NOON}))
            self.assertEqual(quiet.ears(NOON + 5, path), "thinking")
            self.assertIsNone(quiet.ears(NOON + 3600, path))
            path.write_text(json.dumps({"state": "asleep", "at": NOON, "dictation": True}))
            self.assertEqual(quiet.ears(NOON + 5, path), "dictation")


class EarsSayCase(unittest.TestCase):
    def controller(self, on_offer):
        return ears_api.Controller(None, None, lambda: True, None, lambda: 0.0, lambda: 0.0, on_offer=on_offer)

    def test_a_finished_setup_does_not_block_offers(self):
        controller = self.controller(lambda text: (True, ""))
        controller.session = mock.Mock(active=False)
        self.assertEqual(controller.say({"text": "Music?"})[0], 200)
        controller.session = mock.Mock(active=True)
        self.assertEqual(controller.say({"text": "Music?"}), (409, {"ok": False, "why": "a voice setup is running"}))

    def test_say_hands_the_line_on(self):
        got = []
        status, body = self.controller(lambda text: (got.append(text), (True, ""))[1]).say({"text": "  Quiet in here?  "})
        self.assertEqual((status, body, got), (200, {"ok": True}, ["Quiet in here?"]))

    def test_a_key_is_handed_on(self):
        got = []
        controller = self.controller(lambda text, key=None: (got.append(key), (True, ""))[1])
        controller.say({"text": "Stretch.", "key": "remind-task-1-2-3"})
        self.assertEqual(got, ["remind-task-1-2-3"])

    def test_a_line_without_ask_is_handed_on_without_the_question_window(self):
        got = []
        status, _ = self.controller(lambda text, ask=True: (got.append((text, ask)), (True, ""))[1]).say(
            {"text": "Mail from Anna.", "ask": False})
        self.assertEqual((status, got), (200, [("Mail from Anna.", False)]))

    def test_tell_asks_the_ears_for_no_window(self):
        sent = []

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"ok": true}'

        def opener(request, timeout):
            sent.append(json.loads(request.data))
            return Reply()

        self.assertEqual(quiet.say("Mail from Anna.", opener=opener, ask=False), {"ok": True, "why": ""})
        self.assertEqual(sent, [{"text": "Mail from Anna.", "ask": False}])

    def test_a_line_in_milims_voice_names_her(self):
        got = []
        status, _ = self.controller(lambda text, ask=True, persona=None: (got.append((text, ask, persona)), (True, ""))[1]).say(
            {"text": "Have you eaten?", "persona": "Milim"})
        self.assertEqual((status, got), (200, [("Have you eaten?", True, "milim")]))

    def test_say_as_sends_the_persona(self):
        sent = []

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"ok": true}'

        def opener(request, timeout):
            sent.append(json.loads(request.data))
            return Reply()

        with mock.patch.dict(os.environ, {"DIABLO_SAY_AS": "milim"}):
            quiet.say("Have you eaten?", opener=opener)
        self.assertEqual(sent, [{"text": "Have you eaten?", "ask": True, "persona": "milim"}])

    def test_a_busy_refusal_keeps_its_why(self):
        import io
        import urllib.error

        def opener(request, timeout):
            raise urllib.error.HTTPError("http://127.0.0.1", 409, "Conflict", {}, io.BytesIO(b'{"ok": false, "why": "busy (listening)"}'))

        self.assertEqual(quiet.say("Mail.", opener=opener, ask=False), {"ok": False, "why": "busy (listening)"})
    def test_an_interview_question_is_handed_on_with_its_flag(self):
        got = []
        status, _ = self.controller(lambda text, interview=False: (got.append((text, interview)), (True, ""))[1]).say(
            {"text": "First: why?", "interview": True})
        self.assertEqual((status, got), (200, [("First: why?", True)]))

    def test_busy_ears_refuse_with_why(self):
        status, body = self.controller(lambda text: (False, "busy (thinking)")).say({"text": "Music?"})
        self.assertEqual((status, body), (409, {"ok": False, "why": "busy (thinking)"}))
        self.assertEqual(self.controller(None).say({"text": "Music?"})[0], 503)
        self.assertEqual(self.controller(None).say({})[0], 400)


if __name__ == "__main__":
    unittest.main()
