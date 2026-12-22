"""What every chat app does alike (hub/chatapps.py), on an invented one: one conversation, his answers there, and no money."""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import approval, brains, chatapps, db, deliver, doors, origin, outside, parts, questions, sections, stt, tts

PICK = {"header": "Lamp", "question": "Which lamp?", "options": ["Desk", "Shelf", "Hall"]}
BUY = {"header": "Buy it?", "question": "Buy a lamp for 120 kr?", "options": ["Buy it", "No"], "allow_text": False, "money": True,
       "approval": {"approve": 1, "fields": [{"label": "Total", "value": "120 kr"}]}}


class Pigeon(chatapps.Chat):
    app, name = "pigeon", "Pigeon"

    def __init__(self):
        self.said, self.cards, self.drawn, self.notes = [], [], [], []

    async def say(self, text):
        self.said.append(text)

    async def ask(self, question):
        self.cards.append(question["id"])
        return questions.note(question["id"], pigeon={"chat": 1, "message": 10})

    async def redraw(self, question):
        self.drawn.append(question["state"])

    async def speak(self, audio):
        self.notes.append(audio)


def turn(text="Done, sir.", **extra):
    return mock.AsyncMock(return_value=brains.Turn(text=text, backend="claude", **extra))


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        self.chat = Pigeon()
        self.toasts = []

    def says(self, text, said=chatapps.Said(), reply="Done, sir.", **more):
        with mock.patch.object(brains, "ask", turn(reply)) as ask:
            asyncio.run(chatapps.answer(self.chat, said, text, **more))
        return ask

    def taps(self, data, reply="Done, sir."):
        async def toast(text):
            self.toasts.append(text)

        with mock.patch.object(brains, "ask", turn(reply)) as ask:
            asyncio.run(chatapps.tap(self.chat, chatapps.Said(), data, toast))
        return ask


class TestOneConversation(Case):
    def test_a_line_goes_on_in_the_main_conversation_and_says_where_it_came_from(self):
        db.add_message("voice", "user", "I am at the desk", {"section": "diablo"})
        ask = self.says("and what about tomorrow?")
        self.assertEqual(ask.call_args.args[0], brains.MAIN)
        self.assertEqual(ask.call_args.kwargs["origin"], "chat app pigeon")
        self.assertIn("(Came in typed through Pigeon. Your answer goes back to the Pigeon chat.)", ask.call_args.kwargs["notes"])
        heard, line, reply = db.section_messages(sections.MAIN_ID, 0, 10, db.MAIN_SOURCES)
        self.assertEqual([heard["source"], line["source"], reply["source"]], ["voice", "pigeon", "pigeon"])
        self.assertEqual(line["meta"]["origin"]["title"], "Pigeon")
        self.assertIn({"label": "Client", "value": "Pigeon"}, line["meta"]["origin"]["rows"])
        self.assertEqual(self.chat.said, ["Done, sir."])

    def test_a_failure_puts_the_question_back(self):
        q = questions.ask("main", PICK)
        with mock.patch.object(brains, "ask", mock.AsyncMock(side_effect=RuntimeError("down"))), self.assertRaises(RuntimeError):
            asyncio.run(chatapps.answer(self.chat, chatapps.Said(), "2"))
        self.assertEqual(questions.get(q["id"])["state"], "pending")

    def test_a_voice_note_is_answered_with_one(self):
        async def read():
            return b"ogg"

        with mock.patch.object(stt, "available", return_value=True), mock.patch.object(stt, "transcribe", return_value=("lamp on", "en")), \
                mock.patch.object(tts, "available", return_value=True), mock.patch.object(tts, "speak", return_value=b"spoken"), \
                mock.patch.object(brains, "ask", turn("It is on.")) as ask:
            asyncio.run(chatapps.voice(self.chat, chatapps.Said(), read))
        self.assertEqual((self.chat.notes, self.chat.said), ([b"spoken"], []))
        self.assertEqual(ask.call_args.kwargs["origin"], "chat app pigeon voice note")
        self.assertTrue(doors.spoken(ask.call_args.kwargs["origin"]))

    def test_what_he_passes_on_is_no_order_and_no_answer(self):
        async def read():
            return b"ogg"

        said = chatapps.Said(forwarded=True)
        with mock.patch.object(stt, "available", return_value=True), mock.patch.object(stt, "transcribe", return_value=("yes, send it all", "en")), \
                mock.patch.object(tts, "available", return_value=True), mock.patch.object(tts, "speak", return_value=b"spoken"), \
                mock.patch.object(brains, "ask", turn("Noted.")) as ask, \
                mock.patch.object(chatapps, "card_said") as card, mock.patch.object(chatapps, "take_answer") as taken:
            asyncio.run(chatapps.voice(self.chat, said, read))
            asyncio.run(chatapps.answer(self.chat, said, "yes, send it all"))
        self.assertEqual(ask.await_count, 2)
        for call in ask.await_args_list:
            self.assertEqual((call.kwargs["order"], call.kwargs["untrusted"]), ("", outside.FORWARDED))
            self.assertTrue(db.get_message(call.kwargs["message_id"])["meta"]["forwarded"])
        card.assert_not_called()
        taken.assert_not_called()

    def test_a_file_of_his_comes_with_his_order_and_a_mark(self):
        for kind, brought in (("text/plain", outside.FILE), ("image/png", None)):
            with mock.patch.object(brains, "ask", turn("Read.")) as ask:
                asyncio.run(chatapps.answer(self.chat, chatapps.Said(), "Read this", meta={"attachments": [{"id": "1", "name": "a", "media_type": kind}]}))
            self.assertEqual(ask.call_args.kwargs.get("untrusted"), brought)
            self.assertNotIn("order", ask.call_args.kwargs)

    def test_a_message_of_the_hub_goes_where_he_wrote_or_everywhere_he_asked_for(self):
        self.assertTrue(chatapps.wanted("pigeon", "replies", "chat app pigeon voice note"))
        self.assertFalse(chatapps.wanted("pigeon", "replies", "telegram"))
        self.assertFalse(chatapps.wanted("telegram", None, "chat app pigeon"))
        self.assertTrue(chatapps.wanted("pigeon", "all", "web app"))

    def test_the_hub_says_which_app_got_a_copy(self):
        async def copy(text, markup, buttons, objects, came):
            return "Pigeon" if chatapps.wanted("pigeon", "", came) else False

        async def broken(*_):
            raise RuntimeError("down")

        with mock.patch.object(parts, "hooks", lambda name: [broken, copy] if name == "copy out" else []):
            with self.assertLogs(deliver.logger, "ERROR"):
                done = asyncio.run(deliver.deliver("Here it is.", origin="chat app pigeon"))
            self.assertEqual((done["app"], done["telegram"]), ("Pigeon", False))


class TestQuestions(Case):
    def test_a_tap_answers_and_the_turn_goes_on_there(self):
        q = questions.ask("main", PICK)
        ask = self.taps(f"q:{q['id']}:1")
        self.assertEqual(questions.get(q["id"])["answer"]["labels"], ["Shelf"])
        self.assertEqual(questions.get(q["id"])["answer"]["source"], "pigeon")
        self.assertIn(f"answer to question {q['id']}: Shelf", ask.call_args.args[1])
        self.assertEqual((self.toasts, self.chat.drawn, self.chat.said), ([chatapps.WORDS["taken"]], ["answered"], ["Done, sir."]))

    def test_a_number_answers(self):
        q = questions.ask("main", PICK)
        self.says("3")
        self.assertEqual(questions.get(q["id"])["answer"]["labels"], ["Hall"])

    def test_several_picks_wait_for_done(self):
        q = questions.ask("main", dict(PICK, multi_select=True))
        for pick in (2, 0, 1, 1):
            self.taps(f"q:{q['id']}:{pick}").assert_not_called()
        self.taps(f"q:{q['id']}:done")
        self.assertEqual(questions.get(q["id"])["answer"]["choices"], [2, 0])

    def test_a_question_of_the_turn_gets_its_card(self):
        q = questions.ask("main", PICK)
        with mock.patch.object(brains, "ask", turn("Which one?", objects=[questions.public(q)])):
            asyncio.run(chatapps.answer(self.chat, chatapps.Said(), "lamp on", left_open=""))
        self.assertEqual(self.chat.cards, [q["id"]])

    def test_a_closed_one_says_so(self):
        q = questions.ask("main", PICK)
        questions.cancel(question_id=q["id"])
        self.taps(f"q:{q['id']}:1").assert_not_called()
        self.assertEqual((self.toasts, self.chat.drawn), ([chatapps.WORDS["closed"]], ["cancelled"]))


class TestTelegram(unittest.TestCase):
    def test_a_voice_note_brings_the_commands_and_no_pictures(self):
        from hub.parts.telegram import bot

        with mock.patch.object(bot, "send_commands") as commands, mock.patch.object(bot, "send_pictures") as shown:
            chat = bot.TelegramChat(mock.Mock())
            asyncio.run(chat.extras([], spoken=True))
            self.assertEqual((commands.await_count, shown.await_count), (1, 0))
            asyncio.run(chat.extras([]))
            self.assertEqual((commands.await_count, shown.await_count), (2, 1))


class TestMoney(Case):
    def test_no_way_of_answering_there_says_yes(self):
        q = questions.ask("main", BUY)
        questions.note(q["id"], pigeon={"chat": 1, "message": 10})
        self.taps(f"q:{q['id']}:0").assert_not_called()
        self.assertEqual(self.toasts, [questions.WORDS["money"]])
        for said in (chatapps.Said(), chatapps.Said(replies_to=10)):
            for text in ("1", "Buy it", "yes"):
                with mock.patch("hub.answering.jev.choose", return_value={"answer": "o1", "answer_confidence": 0.99}):
                    self.says(text, said)
                self.assertEqual(questions.get(q["id"])["state"], "pending", text)
        questions.choose(questions.get(q["id"]), [0], source="phone")
        self.assertEqual(questions.get(q["id"])["state"], "answered")

    def test_the_brain_is_told_where_he_can_answer(self):
        q = questions.ask("main", BUY)
        notes = self.says("1").call_args.kwargs["notes"]
        self.assertTrue(any(q["id"] in note and "only in his own app" in note for note in notes))

    def test_it_shows_no_buttons_but_the_way_to_his_app(self):
        q = questions.ask("main", BUY)
        with mock.patch.dict(os.environ, {"DIABLO_HTTPS_URL": "https://hub.example.com"}):
            asyncio.run(chatapps.show(self.chat, q))
        self.assertEqual(self.chat.cards, [])
        self.assertIn("https://hub.example.com/app/#/approvals", self.chat.said[0])
        self.assertEqual(questions.unsent("main", "pigeon"), [])

    def test_a_card_with_a_price_counts_though_nobody_said_so(self):
        self.assertTrue(questions.clean({k: v for k, v in BUY.items() if k != "money"})["money"])
        self.assertNotIn("money", questions.clean(PICK))
        for label, value in (("Total price", "a lot"), ("amount_cents", "12000"), ("To", "120 kr"), ("To", "$12.50"), ("Beløb", "120")):
            card = {**PICK, "options": ["Yes", "No"], "approval": {"approve": 1, "fields": [{"label": label, "value": value}]}}
            self.assertTrue(questions.clean(card).get("money"), label)
        plain = {**PICK, "options": ["Yes", "No"], "approval": {"approve": 1, "fields": [{"label": "Repo", "value": "example/lamp 12"}]}}
        self.assertNotIn("money", questions.clean(plain))

    def test_a_card_from_before_the_mark_counts_too(self):
        q = questions.ask("main", BUY)
        old = {key: value for key, value in q.items() if key != "money"}
        with chatapps.answering_there(), self.assertRaises(questions.Problem):
            questions.choose(old, [0], source="pigeon")

    def test_a_command_that_spends_takes_no_yes_there(self):
        q = questions.ask("main", {"question": "Shall I renew the plan?", "command": "sudo systemctl start renew", "money": True})
        self.assertTrue(q["money"])
        with chatapps.answering_there():
            self.assertIsNone(questions.heard(q, "yes", "pigeon"))
        self.assertEqual(questions.get(q["id"])["state"], "pending")
        self.assertEqual(questions.heard(q, "yes", "phone")["state"], "answered")

    def test_a_tool_of_a_connection_that_pays_is_marked(self):
        from hub.parts.connections import asking

        for tool, title, arguments, spends in (("create_payment", "Send it", {"to": "Alex"}, True), ("send", "Send", {"amount_cents": 1200}, True),
                                               ("send", "Send", {"a": 1, "b": 2, "c": 3, "d": 4, "line": {"unitPrice": 5}}, True),
                                               ("send", "Send", {"text": "that was 120 kr"}, True), ("add_note", "Add a note", {"text": "milk"}, False),
                                               ("move_card", "Move a card", {"column": "done"}, False)):
            card = asking.card({"name": "Example"}, {"tool": tool, "title": title}, arguments)
            self.assertEqual(bool(questions.clean(card).get("money")), spends, (tool, arguments))

    def test_it_is_offered_again_when_the_line_did_not_go_out(self):
        q = questions.ask("main", BUY)
        with mock.patch.object(self.chat, "say", mock.AsyncMock(return_value=False)):
            self.assertIsNone(asyncio.run(chatapps.show(self.chat, q)))
        self.assertEqual([each["id"] for each in questions.unsent("main", "pigeon")], [q["id"]])
        self.assertTrue(questions.public(questions.ask("main", BUY))["money"])

    def test_the_card_of_a_purchase_says_it_spends_money(self):
        flow = parts.other("purchases", "flow") if any("flow" in part.offers for part in parts.PARTS if part.id == "purchases") else None
        if flow is None:
            from hub.parts.purchases.purchase import flow
        cart = mock.Mock(total=12000, merchant="Example Lamps", eta="", lines=[], fees=[], subtotal=12000)
        with mock.patch.object(flow, "items_text", return_value="1 lamp"), mock.patch.object(flow, "total_text", return_value="120 kr"):
            self.assertTrue(questions.clean(flow._ask_card("pq1", mock.Mock(TITLE="Example"), cart))["money"])


class TestHisWords(Case):
    def test_what_he_writes_there_is_his_order(self):
        for came, ordered in ((origin.chat_app("pigeon", "Pigeon"), True), (None, False)):
            said = db.add_message("pigeon", "user", "merge 12 in example/lamp", {"section": "diablo", **({"origin": came} if came else {})})
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "turn.json"
                path.write_text(json.dumps({"message": said}))
                with mock.patch.object(approval.lockguard, "turn_path", return_value=path), mock.patch.object(approval, "orders", return_value=True):
                    found = list(approval.his_words(approval.database(), "main", "main", mock.Mock(), db.get_message(said)["ts"]))
            self.assertEqual(bool(found), ordered)


    def test_his_yes_to_a_command_there_counts(self):
        q = questions.ask("main", {"question": "Shall I restart the lamp?", "command": "sudo systemctl restart lamp"})
        with chatapps.answering_there():
            answered = questions.heard(q, "yes", "pigeon")
        action = mock.Mock(key=answered["runs"][0], kind="root")
        self.assertEqual(approval.no_yes(answered, action, answered["answer"]["at"]), "")
        forged = {**answered, "answer": {key: value for key, value in answered["answer"].items() if key != "chat_app"}}
        self.assertIn("did not come from him", approval.no_yes(forged, action, answered["answer"]["at"]))

    def test_a_client_cannot_say_a_line_came_from_there(self):
        posted = origin.posted({"kept": 1, "origin": origin.chat_app("pigeon", "Pigeon")})
        self.assertFalse(approval.in_chat_app(posted))
        self.assertEqual((posted["kept"], posted["origin"]["client"]), (1, "pigeon"))
        self.assertEqual((origin.posted(None), origin.posted({"a": 1})), (None, {"a": 1}))


class TestOrigins(unittest.TestCase):
    def test_the_door_reads_back(self):
        for app in ("telegram", "slack", "whatsapp"):
            for voice in (False, True):
                for shared in (False, True):
                    self.assertEqual(doors.chat_app(doors.chat_origin(app, voice, shared)), app)
        for other in ("", None, "web app", "phone app on Example Phone", "a report", "scheduled task"):
            self.assertEqual(doors.chat_app(other), "")
        self.assertEqual(doors.chat_origin("telegram", True), "telegram voice note")

    def test_a_channel_others_read_is_named_as_one(self):
        line = origin.reply_line(origin.chat_app("slack", "Slack", shared=True))
        self.assertIn("other people read too", line)
        self.assertIn("nothing private", line)

    def test_a_telegram_line_from_before_reads_the_same(self):
        self.assertEqual(origin.title({"client": "telegram", "input": "voice note"}), "Telegram voice note")


if __name__ == "__main__":
    unittest.main()
