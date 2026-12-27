import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, db, deliver, devices, events, lockguard, mcp_server, questions, server, standing
from hub import chatapps
from hub.parts.telegram import bot

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
MERGE = {
    "question": "Merge #12 into main?",
    "header": "Merge",
    "options": [{"label": "Merge it", "description": "Squash and merge now"}, {"label": "Leave it open"}],
    "recommended": 1,
    "approval": {
        "kind": "merge_pr",
        "target": "https://github.com/Example/Widgets.git",
        "fields": [{"label": "Repo", "value": "example/widgets"}, {"label": "Pull request", "value": "#12 Fix the widget"}],
    },
}
MAIL = {
    "question": "Send this to Alex?",
    "header": "Mail",
    "options": ["Send it", "Don't send"],
    "recommended": 1,
    "approval": {
        "kind": "send_mail",
        "target": "Alex Example <Alex@Example.com>",
        "name": "Alex Example",
        "fields": [{"label": "To", "value": "Alex Example"}, {"label": "Subject", "value": "Friday"}],
        "body": "Hi Alex,\n\n\n\nFriday works for me.\n\nDiablo",
    },
}


def merge_in(repo, **extra):
    return dict(MERGE, approval=dict(MERGE["approval"], target=repo), **extra)


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.events = []
        publish = mock.patch.object(events, "publish", side_effect=self.events.append)
        publish.start()
        self.addCleanup(publish.stop)


class TestScope(StoreCase):
    def test_repos_and_addresses_are_kept_in_one_form(self):
        self.assertEqual(standing.scope("merge_pr", "https://github.com/Example/Widgets.git"), ("merge_pr", "example/widgets", ""))
        self.assertEqual(standing.scope("merge_pr", "example/widgets/pull/12"), ("merge_pr", "example/widgets", ""))
        self.assertEqual(standing.scope("send_mail", "Alex Example <Alex@Example.com>"), ("send_mail", "alex@example.com", ""))
        self.assertEqual(standing.scope("mail.task", "agent@example.com", "Share-File"), ("mail.task", "agent@example.com", "share-file"))

    def test_there_is_no_blanket_yes(self):
        for kind, target, detail in (
            ("merge_pr", "", ""), ("merge_pr", "*", ""), ("merge_pr", "example/*", ""), ("merge_pr", "widgets", ""),
            ("send_mail", "*@example.com", ""), ("send_mail", "anyone", ""), ("send_mail", "a@example.com, b@example.com", ""),
            ("mail.task", "agent@example.com", ""), ("mail.task", "agent@example.com", "everything"),
            ("mail.reply", "alex@example.com", "check"), ("delete_repo", "example/widgets", ""),
        ):
            self.assertIsNone(standing.scope(kind, target, detail), (kind, target, detail))
        with self.assertRaises(ValueError):
            standing.add("merge_pr", "*")


class TestRules(StoreCase):
    def test_a_rule_matches_its_scope_only_and_is_kept_once(self):
        rule = standing.add("merge_pr", "example/widgets", name="", source="question q1", now=100)
        self.assertEqual(standing.add("merge_pr", "Example/Widgets")["id"], rule["id"])
        self.assertEqual(standing.match("merge_pr", "github.com/example/widgets")["id"], rule["id"])
        self.assertIsNone(standing.match("merge_pr", "example/gadgets"))
        self.assertIsNone(standing.match("send_mail", "example/widgets"))
        self.assertEqual(standing.public(rule)["label"], "Merge pull requests in example/widgets")

    def test_revoked_rules_stop_matching_and_stay_on_record(self):
        rule = standing.add("send_mail", "alex@example.com", name="Alex Example")
        self.assertEqual(standing.revoke(rule["id"])["id"], rule["id"])
        self.assertIsNone(standing.match("send_mail", "alex@example.com"))
        self.assertEqual(standing.listing(), [])
        self.assertEqual([r["id"] for r in standing.listing(revoked=True)], [rule["id"]])
        self.assertIsNone(standing.add("send_mail", "alex@example.com", unless_known=True))
        self.assertIsNone(standing.revoke(999))
        again = standing.add("send_mail", "alex@example.com")
        self.assertNotEqual(again["id"], rule["id"])

    def test_uses_are_counted_and_the_because_line_names_the_day(self):
        rule = standing.add("merge_pr", "example/widgets", now=1764400000)
        used = standing.use(rule, now=1764400100)
        self.assertEqual((used["uses"], used["last_used"]), (1, 1764400100))
        self.assertTrue(standing.because(rule).startswith("Approved because you said always on "))
        self.assertIn(standing.day(1764400000), standing.because(rule))


class TestQuestions(StoreCase):
    def test_an_approval_carries_its_fields_and_offers_always(self):
        q = questions.ask("main", MAIL)
        block = questions.public(q)
        approval = block["approval"]
        self.assertTrue(approval["always"])
        self.assertEqual(approval["approve"], 0)
        self.assertEqual(approval["target"], "alex@example.com")
        self.assertEqual(approval["scope"], "Send mail to Alex Example")
        self.assertIn({"label": "Subject", "value": "Friday"}, approval["fields"])
        self.assertIn({"label": "To", "value": "Alex Example <alex@example.com>"}, approval["fields"])
        self.assertEqual(approval["body"], "Hi Alex,\n\nFriday works for me.\n\nDiablo")
        self.assertFalse(approval["cut"])

    def test_a_long_body_shows_its_first_lines(self):
        q = questions.ask("main", dict(MAIL, approval=dict(MAIL["approval"], body="line\n" * 40)))
        self.assertTrue(q["approval"]["cut"])
        self.assertEqual(q["approval"]["body"].count("\n"), questions.BODY_LINES - 1)
        self.assertTrue(q["approval"]["body"].endswith("..."))

    def test_fields_alone_give_a_preview_without_always(self):
        q = questions.ask("main", dict(MERGE, approval={"fields": MERGE["approval"]["fields"]}))
        self.assertFalse(q["approval"]["always"])
        self.assertEqual(len(questions.public(q)["approval"]["fields"]), 2)
        multi = questions.ask("main", dict(MERGE, multi_select=True))
        self.assertFalse(multi["approval"]["always"])

    def test_an_approval_is_never_harmless(self):
        q = questions.ask("main", dict(MERGE, harmless=True))
        self.assertFalse(q["harmless"])
        self.assertTrue(questions.ask("main", dict(MERGE, approval=None, harmless=True))["harmless"])

    def test_the_always_answer_names_what_it_covers(self):
        block = questions.public(questions.ask("main", MERGE))
        self.assertEqual(block["approval"]["always_label"], "Always merge pull requests in example/widgets")

    def test_the_brain_cannot_name_the_mail_handlers_kinds(self):
        q = questions.ask("main", dict(MERGE, approval={"kind": "mail.task", "target": "agent@example.com", "detail": "share-file"}))
        self.assertNotIn("approval", q)
        q = questions.ask("main", dict(MERGE, approval={"kind": "mail.task", "target": "agent@example.com", "detail": "share-file"}),
                          kinds=standing.KINDS)
        self.assertTrue(q["approval"]["always"])

    def test_always_keeps_a_rule_and_the_next_ask_is_answered_by_it(self):
        q = questions.ask("main", MERGE)
        answered = questions.choose(q, [], source="phone", always=True)
        self.assertEqual(answered["answer"]["choices"], [0])
        self.assertTrue(answered["answer"]["always"])
        rule = standing.match("merge_pr", "example/widgets")
        self.assertEqual(rule["source"], f"question {q['id']}")
        self.assertIn("always", questions.answer_line(answered))
        self.assertIn("Merge pull requests in example/widgets", questions.answer_line(answered))
        self.assertEqual(questions.shown_text(answered), "Merge it, always")

        pending = questions.ask("main", dict(MERGE, approval=None, question="Shall I do something else for you?"))
        again = questions.ask("main", merge_in("example/widgets"))
        self.assertEqual(again["state"], "answered")
        self.assertTrue(questions.answered_by_rule(again))
        self.assertEqual(again["answer"]["rule"], rule["id"])
        self.assertTrue(again["answer"]["because"].startswith("Approved because you said always on"))
        self.assertEqual(questions.get(pending["id"])["state"], "pending")
        self.assertEqual(standing.get(rule["id"])["uses"], 1)
        self.assertIn("Not asked", questions.tool_text(questions.public(again)))
        self.assertIn(again["id"], [q["id"] for q in questions.listed(("answered",))])

        other = questions.ask("main", merge_in("example/gadgets"))
        self.assertEqual(other["state"], "pending")
        standing.revoke(rule["id"])
        self.assertEqual(questions.ask("main", merge_in("example/widgets"))["state"], "pending")

    def test_always_only_goes_with_the_yes_on_an_approval_that_allows_it(self):
        with self.assertRaises(questions.Problem):
            questions.choose(questions.ask("main", dict(MERGE, approval=None)), [0], always=True)
        with self.assertRaises(questions.Problem):
            questions.choose(questions.ask("main", MERGE), [1], always=True)
        self.assertEqual(standing.listing(), [])

    def test_a_failed_answer_turn_takes_the_always_back(self):
        q = questions.ask("main", MERGE)
        answered = questions.choose(q, [0], always=True)
        questions.reopen(answered)
        self.assertEqual(questions.get(q["id"])["state"], "pending")
        self.assertIsNone(standing.match("merge_pr", "example/widgets"))

    def test_spoken_and_typed_always(self):
        q = questions.ask("main", MERGE)
        for said in ("always", "Yes, always", "always approve", "Merge it, always", "ja altid", "always, sir"):
            self.assertTrue(questions.says_always(q, said), said)
        for said in ("not always", "always ask me", "no", "yes", "always merge the other one too please and more words"):
            self.assertFalse(questions.says_always(q, said), said)
        self.assertFalse(questions.says_always(questions.ask("main", dict(MERGE, approval=None)), "always"))
        q = questions.ask("main", MERGE)
        found, choices = questions.match_reply("main", "yes, always")
        self.assertEqual((found["id"], choices), (q["id"], [0]))
        self.assertEqual(questions.spoken_text(q), q["question"])


class ServerCase(StoreCase):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def turn(self, call, *args, **kwargs):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Merging, sir.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"), \
                mock.patch.object(server.lockguard, "for_turn", return_value=lockguard.Guard()):
            response = call(*args, **kwargs)
        return response, ask


class TestServer(ServerCase):
    def test_always_from_a_tap_keeps_a_rule_that_the_list_shows_and_delete_revokes(self):
        q = questions.ask("main", MERGE)
        response, ask = self.turn(self.client.post, f"/v1/questions/{q['id']}/answer", headers=HEADERS,
                                  json={"always": True, "source": "phone"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(", always]", ask.call_args.args[1])
        self.assertEqual(db.get_message(response.json()["user_id"])["text"], "Merge it, always")
        rules = self.client.get("/v1/approvals/rules", headers=HEADERS).json()["rules"]
        self.assertEqual([(r["kind"], r["target"], r["label"]) for r in rules],
                         [("merge_pr", "example/widgets", "Merge pull requests in example/widgets")])
        gone = self.client.delete(f"/v1/approvals/rules/{rules[0]['id']}", headers=HEADERS)
        self.assertEqual(gone.status_code, 200)
        self.assertIsNotNone(gone.json()["rule"]["revoked"])
        self.assertEqual(self.client.get("/v1/approvals/rules", headers=HEADERS).json()["rules"], [])
        self.assertEqual(len(self.client.get("/v1/approvals/rules?revoked=true", headers=HEADERS).json()["rules"]), 1)
        self.assertEqual(self.client.delete("/v1/approvals/rules/999", headers=HEADERS).status_code, 404)

    def test_always_on_a_question_that_does_not_allow_it_is_refused(self):
        q = questions.ask("main", dict(MERGE, approval=None))
        response, ask = self.turn(self.client.post, f"/v1/questions/{q['id']}/answer", headers=HEADERS, json={"always": True})
        self.assertEqual(response.status_code, 400)
        ask.assert_not_called()
        self.assertEqual(questions.get(q["id"])["state"], "pending")

    def test_a_spoken_yes_always_answers_like_the_button(self):
        q = questions.ask("main", MERGE)
        response, ask = self.turn(self.client.post, "/v1/chat", headers=HEADERS, json={"text": "Yes, always.", "source": "voice"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answered"], q["id"])
        self.assertIn(", always]", ask.call_args.args[1])
        self.assertIsNotNone(standing.match("merge_pr", "example/widgets"))

    def test_the_mcp_tool_hears_that_a_rule_approved_it(self):
        standing.add("merge_pr", "example/widgets")
        response = self.client.post("/v1/questions", headers=HEADERS, json=dict(MERGE, conv="main"))
        self.assertEqual(response.json()["question"]["state"], "answered")
        text = questions.tool_text(response.json()["question"])
        self.assertIn("Merge pull requests in example/widgets", text)
        self.assertIn("Go ahead", text)


class TestActionCards(StoreCase):
    def test_always_on_an_action_card_keeps_the_rule_and_runs_the_yes(self):
        block = deliver.choice("mail-approval-7", "Mail", "Agent asks: send the kit", ["Yes, let it share the file", "No, don't let it share"],
                               {"kind": "mail", "id": 7, "decisions": ["approve", "deny"]},
                               approval={"kind": "mail.task", "target": "agent@example.com", "detail": "share-file",
                                         "name": "Agent", "approve": 1, "fields": [{"label": "Task", "value": "Send the kit"}]})
        self.assertTrue(block["approval"]["always"])
        self.assertEqual(block["approval"]["scope"], "Share file for Agent")
        q = questions.get(block["id"])
        with mock.patch("hub.parts.mail.mailbox.queue_decision", return_value="Allowed.") as queued:
            out = asyncio.run(deliver.answer_action(q, [], source="phone", always=True))
        queued.assert_called_once_with(7, "approve")
        self.assertEqual(out["reply"], "Allowed.")
        self.assertIsNotNone(standing.match("mail.task", "agent@example.com", "share-file"))

    def test_an_action_card_is_always_asked_even_when_a_rule_covers_it(self):
        standing.add("mail.task", "agent@example.com", "share-file")
        block = deliver.choice("mail-approval-8", "Mail", "Agent asks to share a file", ["Yes, let it share the file", "No, don't let it share"],
                               {"kind": "mail", "id": 8, "decisions": ["approve", "deny"]},
                               approval={"kind": "mail.task", "target": "agent@example.com", "detail": "share-file"})
        self.assertEqual(block["state"], "pending")


class TestTelegram(StoreCase):
    def test_an_approval_has_an_always_button_and_its_fields(self):
        q = questions.ask("main", MAIL)
        rows = bot.question_keyboard(q).inline_keyboard
        self.assertEqual(rows[-1][0].callback_data, f"q:{q['id']}:always")
        self.assertEqual(chatapps.parse_tap(f"q:{q['id']}:always"), (q["id"], "always"))
        card = bot.question_card(q)
        self.assertIn("<b>To</b>: Alex Example", card)
        self.assertIn("Friday works for me.", card)
        answered = questions.choose(q, [], always=True)
        self.assertIn("You chose: <b>Send it, always</b>", bot.question_card(answered))

    def test_a_reply_to_the_card_saying_always_counts(self):
        q = questions.ask("main", MAIL)
        questions.note(q["id"], telegram={"chat": 5, "message": 77})
        answered = asyncio.run(bot.take_answer(mock.Mock(reply_to_message=mock.Mock(message_id=77)), "yes, always"))[0]
        self.assertTrue(answered["answer"]["always"])
        self.assertEqual(answered["answer"]["text"], "")

    def test_a_typed_always_on_telegram_counts(self):
        questions.ask("main", MAIL)
        answered = asyncio.run(bot.take_answer(mock.Mock(reply_to_message=None), "always"))[0]
        self.assertTrue(answered["answer"]["always"])
        self.assertIsNotNone(standing.match("send_mail", "alex@example.com"))


if __name__ == "__main__":
    unittest.main()
