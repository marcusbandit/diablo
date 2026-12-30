"""Words in the meal log that are no food go on as a chat and are never an entry. Every line here is invented."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, deskbox, gatekeeper, lineup, modules, passon, personas, server, sumup, think, toolcall
from hub.parts.meals import meals
from hub.parts.meals import store as mealstore

HEADERS = {"X-Diablo-Token": "test-token"}
CHAT = "let's have a chat"


def read(says, kcal=0, items=(), what=""):
    return {"says": says, "kcal": kcal, "items": [dict(name=name, kcal=each) for name, each in items], "minutes_ago": 0, "what": what,
            "kind": "meal"}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        self.thought = self.patch(think, "ask", return_value=read("talk"))

    def patch(self, *args, **kwargs):
        patch = mock.patch.object(*args, **kwargs)
        self.addCleanup(patch.stop)
        return patch.start()

    def logged(self):
        return [row["text"] for row in mealstore.meals()]


class TestWhatIsLogged(Case):
    def test_a_chat_or_a_question_about_food_is_never_an_entry(self):
        for text in (CHAT, "what should I eat tonight?", "is rice better than pasta?"):
            with self.assertRaises(meals.NotFood) as raised:
                meals.log(text)
            self.assertEqual(raised.exception.text, text)
        self.assertEqual(self.logged(), [])

    def test_his_words_go_on_whole(self):
        long = "let's talk about the week,\nand then some more. " * 20
        with self.assertRaises(meals.NotFood) as raised:
            meals.log(long)
        self.assertEqual(raised.exception.text, long.strip())
        name = "let's have a long chat about how the whole week at the workshop went and what comes next"
        self.thought.return_value = {"items": [{"name": name, "kcal": 0, "food": False}]}
        with self.assertRaises(meals.NotFood) as raised:
            meals.log_items([{"name": name}])
        self.assertEqual(raised.exception.text, name)

    def test_food_with_no_calories_is_logged(self):
        for text, name in (("a glass of water", "Water"), ("black coffee", "Black coffee"), ("creatine 5 ml", "Creatine")):
            self.thought.return_value = read("food", 0, [(name, 0)], name)
            meal = meals.log(text)
            self.assertEqual((meal["what"], meal["kcal"], meal["estimated"]), (name, 0, True))
        self.assertEqual(len(self.logged()), 3)

    def test_a_line_with_food_and_talk_is_logged(self):
        self.thought.return_value = read("food", 480, [("Chicken wrap", 480)], "Chicken wrap")
        self.assertEqual(meals.log("had a chicken wrap, can we talk about my protein?")["kcal"], 480)

    def test_an_entry_is_kept_when_the_model_fails_or_cannot_tell(self):
        for answer in (RuntimeError("down"), read("unsure"), read("food", 0, what="No food described"), {"says": "talk"}, None):
            self.thought.side_effect = [answer]
            meal = meals.log("the usual")
            self.assertEqual((meal["what"], meal["kcal"]), ("The usual", None), answer)
        self.assertEqual(len(self.logged()), 5)

    def test_foods_beside_the_word_talk_win(self):
        self.thought.return_value = read("talk", 200, [("Toast", 200)], "Toast")
        self.assertEqual(meals.log("toast")["kcal"], 200)

    def test_a_model_that_says_nothing_of_it_logs_as_before(self):
        self.thought.return_value = {key: value for key, value in read("food", 300, [("Soup", 300)], "Soup").items() if key != "says"}
        self.assertEqual(meals.log("soup")["kcal"], 300)

    def test_a_list_of_foods_takes_no_talk_either(self):
        self.thought.return_value = {"items": [{"name": CHAT, "kcal": 0, "food": False}]}
        with self.assertRaises(meals.NotFood):
            meals.log_items([{"name": CHAT}])
        self.thought.return_value = {"items": [{"name": "Rice", "kcal": 200, "food": True}, {"name": CHAT, "kcal": 0, "food": False}]}
        with self.assertRaises(meals.MealError) as raised:
            meals.log_items([{"name": "Rice", "grams": 150}, {"name": CHAT}])
        self.assertNotIsInstance(raised.exception, meals.NotFood)
        self.assertIn(CHAT, str(raised.exception).lower())
        self.assertEqual(self.logged(), [])

    def test_water_on_a_list_of_foods_is_logged(self):
        self.thought.return_value = {"items": [{"name": "Water", "kcal": 0, "food": True}]}
        self.assertEqual(meals.log_items([{"name": "Water", "grams": 250}])["kcal"], 0)

    def test_an_entry_never_turns_into_talk(self):
        old = mealstore.add_meal(1000.0, CHAT, None, {}, "app")
        for action, args in (("reestimate", {"id": old}), ("edit", {"id": old, "items": [{"name": CHAT}]})):
            if action == "edit":
                self.thought.return_value = {"items": [{"name": CHAT, "kcal": 0, "food": False}]}
            with self.assertRaises(modules.ActFailed):
                modules.act("meals", action, args)
        self.assertIsNone(mealstore.meal(old)["kcal"])

    def test_the_tool_logs_nothing_and_says_so(self):
        self.assertEqual(toolcall.run("meal_log", {"text": CHAT}), meals.NOT_LOGGED)
        self.assertEqual(self.logged(), [])


class TestWhereTheWordsGo(Case):
    def setUp(self):
        super().setUp()
        self.patch(server.devices, "authorized", return_value={"master": True})
        self.queued = self.patch(lineup, "add")
        self.patch(lineup, "elsewhere", return_value=False)
        self.client = TestClient(server.app)

    def act(self, **args):
        return self.client.post("/v1/act", headers=HEADERS, json={"module": "meals", "action": "log", "args": {"text": CHAT, "client_id": "meal-1", **args}})

    def test_an_app_that_sends_it_itself_gets_the_line(self):
        chat = self.act(chats=True).json()["chat"]
        self.assertEqual((chat["text"], chat["section"], chat["agent"], chat["sent"]), (CHAT, "meals", "milim", False))
        self.assertEqual(chat["where"], ["Meals", meals.WHERE, meals.WHERE_WHY])
        self.queued.assert_not_called()
        self.assertEqual(self.logged(), [])

    def test_the_hub_sends_it_for_any_other_app(self):
        self.assertTrue(self.act().json()["chat"]["sent"])
        body, caller = self.queued.call_args.args
        self.assertEqual((body["text"], body["client_id"], body["agent"], body["section"], body["source"]), (CHAT, "meal-1", "milim", "diablo", "phone"))
        self.assertNotIn("at_desk", body)
        self.assertEqual(caller, {"master": True})

    def test_a_retry_is_the_same_line_whatever_the_model_says_now(self):
        self.act()
        self.thought.return_value = None
        self.assertEqual(self.logged(), [])
        with mock.patch.object(lineup, "get", return_value={"client_id": "meal-1"}):
            self.assertEqual(self.act().json()["chat"]["client_id"], "meal-1")
        db.add_message("phone", "user", CHAT, {"section": "diablo", "client_id": "meal-1"})
        self.assertEqual(self.act().json()["chat"]["client_id"], "meal-1")
        self.assertEqual(self.logged(), [])

    def test_the_desktop_card_is_answered_aloud(self):
        out = self.client.post("/v1/meals", headers=HEADERS, json={"text": CHAT, "source": "desktop", "client_id": "card-1"}).json()
        self.assertIsNone(out["meal"])
        self.assertEqual(out["chat"]["text"], CHAT)
        body = self.queued.call_args.args[0]
        self.assertEqual((body["source"], body["aloud"], body["at_desk"]), ("desktop", True, True))

    def test_words_that_cannot_go_on_are_an_error_he_sees(self):
        with mock.patch.object(lineup, "elsewhere", return_value=True):
            self.assertEqual(self.act().status_code, 503)
        self.queued.side_effect = lineup.Problem(429, "too many lines wait already")
        self.assertEqual(self.act().status_code, 429)

    def test_every_part_of_the_place_reaches_the_brain_whole(self):
        note = server.where_note(["Meals", meals.WHERE, meals.WHERE_WHY])
        self.assertIn(meals.WHERE_WHY, note)

    def test_the_queue_says_the_answer_only_for_a_line_from_the_desk(self):
        said = self.patch(passon, "answer_soon")
        with mock.patch.object(server, "run_chat", mock.AsyncMock(return_value={"reply": "Sure."})):
            asyncio.run(server.run_queued({"text": CHAT}, {"master": True}))
            said.assert_not_called()
            asyncio.run(server.run_queued({"text": CHAT, "at_desk": True}, {"master": True}))
        said.assert_called_once_with({"reply": "Sure."})

    def test_a_line_that_breaks_off_is_told_to_him(self):
        said = self.patch(passon, "answer_soon")
        with mock.patch.object(server, "run_chat", mock.AsyncMock(side_effect=RuntimeError("gone"))):
            for line in ({"text": CHAT}, {"text": CHAT, "at_desk": True, "agent": "milim"}):
                with self.assertRaises(RuntimeError):
                    asyncio.run(server.run_queued(line, {"master": True}))
        said.assert_called_once_with({"failed": True, "persona": "milim"})

    def test_only_the_hub_has_a_desk_line_written_for_the_ear(self):
        async def aloud(line):
            came = {}

            async def turn(body, caller, **_):
                came.update(await server.line_origin(body, caller, "desktop", []) or {})
                return {"reply": ""}

            with mock.patch.object(server, "run_chat", turn), mock.patch.object(server, "read_lock", return_value=mock.Mock(screen="")):
                await server.run_queued({"text": CHAT, "source": "desktop", "aloud": True, **line}, {"master": True})
            return bool(came.get("aloud"))
        self.assertTrue(asyncio.run(aloud({"at_desk": True})))
        self.assertFalse(asyncio.run(aloud({})))

    def test_a_client_cannot_ask_for_the_desk(self):
        self.client.post("/v1/queue", headers=HEADERS, json={"text": "hello", "client_id": "a", "at_desk": True})
        self.assertNotIn("at_desk", self.queued.call_args.args[0])


class TestTheAnswer(unittest.TestCase):
    OUT = {"reply": "Sure, **what** is on your mind?", "persona": personas.MILIM}

    def answer(self, shut="", probe=None, said=None, out=None):
        with mock.patch.object(deskbox, "shut", return_value=shut), mock.patch.object(deskbox, "call", return_value=probe or {}), \
                mock.patch.object(gatekeeper, "speak", return_value=said or {"ok": True}) as speak, \
                mock.patch.object(gatekeeper, "ping", mock.AsyncMock()) as ping:
            return asyncio.run(passon.answer(self.OUT if out is None else out)), speak, ping

    def test_it_is_said_at_the_desk_in_her_voice(self):
        went, speak, ping = self.answer()
        self.assertEqual(went, "desk")
        self.assertEqual(speak.call_args.args, ("Sure, what is on your mind?", passon.KIND))
        self.assertEqual(speak.call_args.kwargs["persona"], personas.MILIM)
        ping.assert_not_called()

    def test_locked_away_or_with_guests_it_goes_to_his_phone(self):
        for why in ("the screen is locked", "guests are over", "the ears are off"):
            went, speak, ping = self.answer(shut=why)
            self.assertEqual(went, "phone")
            speak.assert_not_called()
            self.assertEqual(ping.call_args.args[0]["title"], "Milim")

    def test_in_a_call_or_refused_by_the_gate_it_goes_to_his_phone(self):
        self.assertEqual(self.answer(probe={"call": "a call"})[0], "phone")
        self.assertEqual(self.answer(said={"ok": False, "why": "busy"})[0], "phone")

    def test_one_he_stopped_says_nothing_and_one_that_failed_tells_his_phone(self):
        went, speak, ping = self.answer(out={"reply": "That failed: stopped", "failed": True, "stopped": True})
        self.assertEqual(went, "")
        ping.assert_not_called()
        went, speak, ping = self.answer(out={"reply": "That failed: no route", "failed": True, "persona": personas.MILIM})
        self.assertEqual(went, "phone")
        speak.assert_not_called()
        self.assertEqual(ping.call_args.args[0]["text"], passon.LINES["failed"])

    def test_no_words_say_nothing(self):
        went, speak, ping = self.answer(out={"reply": "", "answered_by": 4})
        self.assertEqual(went, "")
        speak.assert_not_called()
        ping.assert_not_called()

    def test_a_long_answer_is_summed_up(self):
        long = {"reply": "word " * 400, "persona": personas.MILIM}
        with mock.patch.object(sumup, "sum_up", mock.AsyncMock(return_value={"say": "In short."})):
            self.assertEqual(self.answer(out=long)[1].call_args.args[0], "In short.")


if __name__ == "__main__":
    unittest.main()
