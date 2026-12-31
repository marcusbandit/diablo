"""His yes to a command as root in plain words (hub/plainyes.py, questions.clean_command): asked without a
card, answered by his own next line, good for one run of exactly that command."""

import asyncio
import json
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from hub import answering, approval, brains, db, devices, heard, lockguard, mcp_server, personas, plainyes, questions, rules, server
from hub.parts.telegram import bot
from tests.test_rules import Case

TOKEN = "t" * 24
HEADERS = {"X-Diablo-Token": TOKEN}
UNITS = "sudo pacman -Rns --noconfirm lampd lamp-themes"
ASK = {"question": "Shall I remove the old lamp packages from this box?", "command": UNITS}
COMPLAINT = ("Yes, and also remove them and also just figure out a fix for this in the future so that you don't have to rely on the commands "
             "in the cards, just run the commands, no?")
RUN = ("Yes, run it on the hub", "No, don't run it")
LONG = "sudo rm -f " + " ".join(f"/srv/lamp/cache/part-{n:03}.bin" for n in range(150))


class TestWords(unittest.TestCase):
    COMMANDS = [("pacman", "-Rns", "lampd", "lamp-themes"), ("systemctl", "stop", "lampd")]

    def said(self, text):
        return plainyes.read(text, self.COMMANDS)

    def test_a_yes_in_many_words(self):
        for text in ("Yes", "yes.", "Yeah, go ahead", "Yep, do it", "Sure", "okay", "Okay, do it", "All right then", "Ja", "ja tak", "gør det", "Well, yes",
                     "Diablo, yes please", "Yes, no problem", "sure, why not", "yes, just this once", "Yes, as soon as possible", "yes, run it, no?",
                     "yes, and tell me when it's done", "yes, let me know if it fails", "Sure, go ahead", "sure thing", "of course you can", "Good morning. Yes, do it",
                     "Absolutely. Yes.", "Yes, and don't ask me again", "yes, no cards please", "Yes, and dim the lights", COMPLAINT):
            self.assertEqual(self.said(text), ("yes", ""), text)

    def test_a_yes_with_a_limit_is_no_yes_and_says_which_word(self):
        for text, word in (("Yes, but not the themes", "but"), ("yes, wait until tonight", "wait"), ("yes if it is safe", "if"), ("yes, after lunch", "after"),
                           ("do it tomorrow", "tomorrow"), ("yes, in ten minutes", "in ten minutes"), ("do it in the morning", "morning"),
                           ("yes, over the weekend", "weekend"), ("ja, på mandag", "mandag"), ("yes, around 5pm", "5pm"), ("yes, do it overnight", "overnight"),
                           ("yes, dry-run it", "dry-run"), ("yes, what a terrible idea", "terrible"), ("yes, let me know when it is safe to do", "when"),
                           ("yes, let me know when you're ready to run it", "when"), ("yes, stop right there", "stop"), ("Yes. Stop that", "stop"), ("yes, actually no", "no"),
                           ("ja, men ikke temaerne", "men"), ("yes, don't touch the card reader", "don't"), ("yes, let me know before you run it", "before"),
                           ("yes, on Monday", "monday"), ("yes. Oh, forget it", "forget"), ("go ahead and tell me what it does", "tell me what"),
                           ("yes. stop", "stop"), ("yes, the first one", "first")):
            found = self.said(text)
            self.assertEqual(found.said, "", text)
            self.assertIn(f'"{word}"', found.why)

    def test_a_phrase_set_aside_counts_when_it_names_what_the_command_touches(self):
        self.assertIn("lampd", self.said("yes, so that you don't have to remove lampd").why)

    def test_naming_only_part_of_it_is_a_limit(self):
        self.assertIn("only part", self.said("yes, remove lampd").why)
        self.assertEqual(self.said("yes, remove lampd and the lamp themes").said, "yes")

    def test_anything_else_is_no_yes(self):
        for text in ("", "yes?", "Definitely a bad idea", "Absolutely terrible idea.", "Sure about that?", "You may be wrong about that", "Of course it's risky",
                     "yes, will that break anything?", "yes, can you show me the command again?", "yes, what does it do", "yes and why is that needed", "yes, no?", "yes or no?", "maybe", "I guess so", "okay, what time is it?", "Okay, dim the lights", "yes, what does it do?",
                     "what does that do?", "he said yes", "yesterday was fine", "run it by me first", "yes " + "and so on " * 80):
            found = self.said(text)
            self.assertEqual(found.said, "", text)
            self.assertTrue(found.why)
        for text in ("No", "nope", "no, leave it", "don't", "nej tak", "cancel that", "absolutely not", "of course not"):
            self.assertEqual(self.said(text).said, "no", text)

    def test_a_word_nobody_knows_is_no_yes(self):
        for text in ("yeah, let's talk about it", "yes, reject it", "yes, I need lampd running", "do it on the 14th", "yes, postpone it", "ja, om lidt",
                     "yes, do you know what it does", "yes, has it been tested", "yes, restart apache", "yes, sleep on it", "yes, fix the path in it",
                     "Yes. Stop touching lampd", "yes, so you don't have to ask me again but wait until tonight", "yes, so you don't have to do it now"):
            found = self.said(text)
            self.assertEqual(found.said, "", text)
            self.assertTrue(found.why)
        for text in ("yes, get rid of them", "yes, remove both of them now please", "Yes, and remind me to buy milk", "Yes sir, I trust you", "ja, fjern dem bare", "Yes, do that, thank you Diablo",
                     "yes absolutely", "Yeah, go on then", "yes, that is what I want", "Yes, and stop asking me with cards"):
            self.assertEqual(self.said(text).said, "yes", text)

    def test_the_words_of_the_question_name_all_of_it(self):
        asked = "Shall I remove the old lamp packages from this box?"
        commands = [("pacman", "-Rns", "lampd", "lamp-themes")]
        self.assertEqual(plainyes.read("Yes, remove the old lamp packages", commands, asked).said, "yes")
        self.assertEqual(plainyes.read("Yes, remove lampd", commands, "Shall I remove lampd and lamp-themes?").said, "")
        self.assertEqual(plainyes.read("Yes, remove the themes", commands, asked).said, "")
        self.assertEqual(plainyes.read("Yes, stop the lamp service", [("systemctl", "stop", "lampd")], "Shall I stop the lamp service?").said, "yes")

    def test_a_stop_is_an_order_when_the_command_stops_something(self):
        self.assertEqual(plainyes.read("yes, stop lampd", [("systemctl", "stop", "lampd")]).said, "yes")


class PlainCase(Case):
    def setUp(self):
        super().setUp()
        db.listeners.append(questions.link)
        self.addCleanup(lambda: questions.link in db.listeners and db.listeners.remove(questions.link))

    def ask(self, arguments=ASK, reply=None, conv="main"):
        """Diablo asks, and his reply with the question is stored the way the hub stores it."""
        card = questions.ask(conv, arguments)
        blocks = questions.claim(conv, 0)
        db.add_message("voice", "assistant", questions.put(reply or "", blocks), {"objects": blocks})
        return questions.get(card["id"])

    def line(self, text, source="voice", conv="main", **more):
        """His line, taken the way the chat takes it: the question it answered, or None, and the note."""
        found, verdict = asyncio.run(answering.match(conv, text, judged=source in approval.HIS, **more))
        done = answering.record(found, verdict, text, source) if found is not None and verdict.answers else None
        db.add_message(source, "user", text, questions.answer_meta(done))
        return done, answering.still_open_note(found, verdict)


class TestPlainYes(PlainCase):
    def test_a_yes_in_words_covers_one_run(self):
        self.ask()
        self.refused(UNITS, "he has not answered yet")
        done, _ = self.line("Yes, go ahead")
        self.assertTrue(done["answer"]["yes"])
        self.allowed(UNITS)
        self.refused(UNITS, "used up")

    def test_the_words_that_voided_a_clear_yes_no_longer_do(self):
        self.ask()
        self.line(COMPLAINT)
        self.allowed(UNITS)

    def test_a_long_command_is_approved_whole(self):
        self.assertGreater(len(LONG), questions.BODY_CHARS * 3)
        self.ask({"question": "Shall I clear the lamp cache?", "command": LONG})
        self.line("yes")
        self.refused(LONG.replace("part-149", "part-150"), "another command")
        self.allowed(LONG)

    def test_a_limit_a_no_and_another_subject_close_it_with_the_reason(self):
        for text, reason in (("yes, but not the themes", "but"), ("Yes, wait until tonight", "wait"), ("no, leave them", "he said no"),
                             ("what is the weather like", "no clear yes")):
            self.ask()
            done, note = self.line(text)
            self.assertTrue(done is None or not done["answer"]["yes"])
            self.assertIn(reason, note or questions.answer_line(done) + " he said no")
            self.refused(UNITS, reason)
            self.line("yes")
            self.refused(UNITS, reason)

    def test_a_changed_command_machine_or_user_needs_its_own_yes(self):
        self.ask()
        self.line("yes")
        self.refused(UNITS + " lamp-extra", "his yes was for another command", "lamp-themes")
        self.refused(f"ssh lampbox '{UNITS}'", "for this machine, not for lampbox")
        self.refused(UNITS.replace("sudo", "sudo -u alex"))
        self.allowed(UNITS)

    def test_what_feeds_the_command_is_part_of_it(self):
        for said, other in (("for f in /srv/cache/a; do sudo rm -rf \"$f\"; done", "for f in /etc /home; do sudo rm -rf \"$f\"; done"),
                            ("sudo tee /etc/lamp.conf < /srv/good", "sudo tee /etc/lamp.conf < /srv/bad"),
                            ("cd /srv && find /srv/cache -name '*.tmp' -exec sudo rm {} +", "cd /srv && find /etc -name '*' -exec sudo rm {} +")):
            self.ask({"question": "Shall I do this part?", "command": said})
            self.line("yes")
            self.refused(other, "another command")
            self.allowed(said)
            self.asks({"fields": [{"label": "Command", "value": said}]}, options=RUN)
            self.refused(other)
            self.allowed(said)

    def test_what_a_group_or_a_list_file_feeds_a_card_is_part_of_it(self):
        for said, other in (("(cat /srv/good) | sudo tee /etc/lamp.conf", "(cat /srv/bad) | sudo tee /etc/lamp.conf"),
                            ("xargs -a /srv/good sudo rm", "xargs -a /srv/bad sudo rm")):
            self.asks({"fields": [{"label": "Command", "value": said}, {"label": "Folder", "value": "/srv"}]}, options=RUN)
            self.refused(other)

    def test_he_can_take_his_yes_back(self):
        for text in ("no, leave it", "stop", "wait, don't"):
            self.ask()
            self.line("yes")
            self.line(text)
            self.refused(UNITS, "he took it back")
        self.ask()
        self.line("yes")
        self.line("and what's the weather")
        self.allowed(UNITS)

    def test_a_question_the_hub_sent_by_itself_has_to_be_said_first(self):
        def sent(**meta):
            card = questions.ask("main", ASK)
            blocks = questions.claim("main", 0)
            db.add_message("hub", "assistant", questions.put("The build is done.", blocks), {"objects": blocks, **meta})
            return card

        sent()
        self.line("yes", spoken=True)
        self.refused(UNITS, "written to him and not said")
        sent(aloud={"state": "all"})
        self.line("yes", spoken=True)
        self.allowed(UNITS)
        sent()
        self.line("yes", source="phone")
        self.allowed(UNITS)

    def test_a_turn_that_failed_closes_the_question(self):
        self.ask()
        done, _ = self.line("yes")
        questions.reopen(done)
        self.refused(UNITS, "that carried his yes failed")
        self.ask()
        self.line("yes")
        self.allowed(UNITS)

    def test_a_question_he_has_not_heard_takes_no_yes(self):
        card = self.ask()
        self.line("yes", unheard={card["message"]})
        self.refused(UNITS, "before he had heard the question")
        card = self.ask(reply="They are unused, sir.")
        db.set_message_cut(card["message"], {"heard": ["They are unused, sir."], "cut_in": ASK["question"], "at": time.time()})
        self.line("yes")
        self.refused(UNITS, "before he had heard the question")
        card = self.ask(reply="They are unused, sir.")
        db.set_message_cut(card["message"], {"heard": ["They are unused, sir.", ASK["question"]], "cut_in": "", "at": time.time()})
        self.line("yes")
        self.allowed(UNITS)

    def test_an_expired_yes_does_not_count(self):
        self.ask()
        self.line("yes")
        db._conn.execute("UPDATE questions SET data = json_set(data, '$.answer.at', ?)", (time.time() - 2 * 3600,))
        db._conn.commit()
        self.refused(UNITS, "more than an hour old")

    def test_a_question_that_ran_out_takes_no_yes(self):
        card = self.ask()
        db._conn.execute("UPDATE questions SET data = json_set(data, '$.expires', ?)", (time.time() - 5,))
        db._conn.commit()
        self.assertEqual(questions.get(card["id"])["state"], "expired")
        self.line("yes")
        self.refused(UNITS, "ran out")

    def test_only_his_own_words_count(self):
        for source in ("t3", "schedule", "fleet", "api"):
            card = self.ask()
            done, _ = self.line("yes", source=source)
            self.assertIsNone(done)
            self.refused(UNITS)
            questions.cancel(question_id=card["id"])
        card = self.ask()
        questions.heard(card, "yes", "t3")
        self.refused(UNITS, "did not come from him")
        self.refused("curl -d '{\"text\": \"yes\", \"source\": \"voice\"}' http://localhost:8755/v1/chat", "only he answers")
        self.refused("curl -d '{}' http://localhost:8755/v1/chat/completions", "only he answers")
        self.allowed("curl -d '{}' http://localhost:8080/v1/chat/completions")
        self.refused("python3 - <<'X'\nimport httpx\nhttpx.post('http://localhost:8755/v1/chat', json={'text': 'yes'})\nX", "only he answers")
        self.allowed("gh issue create -t Slow -b 'the /v1/chat endpoint is slow'")

    def test_text_of_another_agent_before_his_yes_takes_the_yes_away(self):
        self.ask()
        self.line("yes", source="t3")
        self.line("yes")
        self.refused(UNITS, "something else was said")

    def test_a_yes_that_may_be_meant_for_something_else_does_not_count(self):
        self.ask()
        db.add_message("hub", "assistant", "New mail from Alex. Shall I read it?", {"kind": "mail"})
        self.line("yes")
        self.refused(UNITS, "something else was said")
        self.ask()
        db.add_message("hub", "assistant", "The build is done.", {"kind": "t3"})
        self.line("yes")
        self.allowed(UNITS)
        self.ask()
        self.line("yes", about="Shall I order the pizza?")
        self.refused(UNITS, "answering something else")
        self.ask()
        self.line("yes", about=UNITS)
        self.allowed(UNITS)
        questions.ask("main", ASK, persona="diablo")
        blocks = questions.claim("main", 0)
        db.add_message("voice", "assistant", questions.put("", blocks), {"objects": blocks})
        self.line("Milim, yes")
        self.refused(UNITS, "the other one of you")

    def test_a_yes_before_the_question_is_out_does_not_count(self):
        questions.ask("main", ASK)
        self.line("yes")
        self.refused(UNITS, "before the question had reached him")

    def test_a_yes_naming_another_machine_does_not_count(self):
        from hub import fleet

        with mock.patch.object(fleet, "hosts", lambda: ["lampbox", "deskbox"]):
            self.ask({"question": "Shall I restart nginx on lampbox?", "command": "ssh lampbox 'sudo systemctl restart nginx'"})
            self.line("yes, on deskbox")
            self.refused("ssh lampbox 'sudo systemctl restart nginx'", "another machine, deskbox")
            self.ask({"question": "Shall I restart nginx on lampbox?", "command": "ssh lampbox 'sudo systemctl restart nginx'"})
            self.line("yes, on lampbox")
            self.allowed("ssh lampbox 'sudo systemctl restart nginx'")

    def test_fleet_run_is_asked_about_with_its_machine(self):
        self.ask({"question": "Shall I restart nginx on lampbox?", "command": "sudo systemctl restart nginx", "machine": "lampbox"})
        self.line("yes")
        self.refused("sudo systemctl restart nginx", "for lampbox, not for this machine")
        self.assertIsNone(rules.refusal("fleet_run", "main", {"host": "lampbox", "command": "sudo systemctl restart nginx"}))

    def test_two_commands_in_one_line_are_covered_together(self):
        line = "sudo systemctl stop lampd && sudo rm /etc/lampd.conf"
        self.ask({"question": "Shall I take the lamp service out?", "command": line})
        self.line("yes")
        self.refused("sudo rm /etc/lampd.conf; sudo reboot")
        self.allowed(line)
        self.refused(line)

    def test_a_locked_desk_still_runs_nothing(self):
        self.ask()
        self.line("yes")
        lockguard.arm("main", lockguard.Guard(kind="voice", screen="locked", restricted=True))
        self.refused(UNITS, "unlock")

    def test_a_question_the_voice_left_out_or_he_only_half_heard_takes_no_yes(self):
        reply = f"They are unused. Nothing needs them. {ASK['question']} It frees two gigabytes."
        half = ASK["question"].rsplit(" ", 3)[0]
        start, end = ["They are unused.", "Nothing needs them."], "It frees two gigabytes."
        for name, cut, said, state, counts in (("left out", False, start, "part", False), ("half", True, [*start, half, end], "all", False),
                                               ("asked again", True, [*start, half, ASK["question"], end], "all", True),
                                               ("kept", False, [start[0], ASK["question"]], "part", True)):
            with self.subTest(name):
                self.ask(reply=reply)
                message = db.get_messages(1)[-1]["id"]
                if cut:
                    db.set_message_cut(message, {"heard": start, "cut_in": ASK["question"], "at": time.time()})
                heard.note(said, False, message=str(message), state=state)
                done, _ = self.line("Yes.", spoken=True)
                self.assertEqual(bool(done and done["answer"]["yes"]), counts)

    def test_a_line_to_the_other_one_closes_it_and_still_answers_theirs(self):
        for said in ({"window": personas.MILIM, "about": "Add soup to the list?"}, {"called": personas.MILIM, "to": personas.MILIM}):
            with self.subTest(said):
                hers = questions.ask("main", {"question": "Add soup to the list?", "options": ["Yes, add the soup", "No, leave it off"]}, persona=personas.MILIM)
                card = questions.ask("main", ASK, persona=personas.DIABLO)
                blocks = [block for block in questions.claim("main", 0) if block.get("question") == card["id"]]
                db.add_message("voice", "assistant", questions.put("", blocks), {"objects": blocks, "persona": personas.DIABLO})
                done, _ = self.line("Yes.", **said)
                self.assertEqual(done and done["id"], hers["id"])
                self.assertEqual(questions.get(card["id"])["state"], "cancelled")
                self.refused(UNITS)
                self.line("yes", called=personas.DIABLO, to=personas.DIABLO)
                self.refused(UNITS)

    def test_a_newer_question_takes_its_place(self):
        self.ask()
        questions.ask("main", {"question": "Tea or coffee?", "options": ["Tea", "Coffee"]})
        self.refused(UNITS, "newer question")


class TestAsking(PlainCase):
    def test_what_he_could_never_approve_is_said_at_once(self):
        for command, reason in (("ls /srv", "nothing in this command runs as root"), ("sudo rm -r logs", "write the whole path"),
                                ("echo \"half; sudo id", "cannot be followed"), ("sudo id; gh pr merge 12 -R acme/lamp", "merges a pull request"),
                                ("sudo rm -rf ~/.t3/worktrees/lamp/feat-x", "deletes a T3 project"), ("sudo id " + "x" * 9000, "at most 8000")):
            said = questions.call("ask_user", {"question": "Shall I run this on the hub?", "command": command}, "main")
            self.assertTrue(said.startswith("not asked: "), command)
            self.assertIn(reason, said)
        self.assertIn("leave options", questions.call("ask_user", {**ASK, "options": list(RUN)}, "main"))
        self.assertEqual(questions.pending(), [])

    def test_a_card_that_could_never_be_approved_is_said_at_once(self):
        def ask(block):
            return questions.call("ask_user", {"question": "Shall I run this on the hub?", "options": list(RUN), "approval": block}, "main")

        self.assertIn("write the whole path", ask({"fields": [{"label": "Command", "value": "sudo rm -r logs"}]}))
        self.assertIn("cannot be followed", ask({"fields": [{"label": "Command", "value": "sudo sh -c \"half"}]}))
        self.assertIn("too long to compare", ask({"body": "sudo rm " + "/srv/lamp/a " * 2000}))
        self.assertIn("its own label", ask({"fields": [{"label": "Command", "value": "sudo id"}, {"label": "Command", "value": "sudo reboot"}]}))

    def test_a_card_that_is_cut_shows_the_whole_command_below_it(self):
        self.asks({"fields": [{"label": "Command", "value": LONG}]}, options=RUN)
        card = questions.listed()[0]
        self.assertTrue(card["approval"]["fields"][0]["value"].endswith("..."))
        self.assertNotIn("whole", questions.public(card)["approval"])
        self.assertEqual([block["kind"] for block in questions.blocks_of(card)], ["question", "code"])
        self.assertEqual(questions.blocks_of(card)[1]["code"], LONG)
        self.allowed(LONG)

    def test_the_reply_carries_the_whole_command_and_no_card(self):
        questions.ask("main", {"question": "Shall I clear the lamp cache?", "command": LONG, "machine": "lampbox"})
        blocks = questions.claim("main", 0)
        self.assertEqual([block["kind"] for block in blocks], ["code"])
        self.assertIn(LONG, blocks[0]["code"])
        self.assertTrue(blocks[0]["code"].startswith("ssh lampbox "))
        self.assertEqual(questions.claim("main", 0), [])
        self.assertEqual(questions.unsent("main", "telegram"), [])
        self.assertFalse(questions.unanswered())

    def test_the_question_always_ends_the_reply(self):
        questions.ask("main", ASK)
        blocks = questions.claim("main", 0)
        self.assertEqual(questions.put("They are unused, sir.", blocks), f"They are unused, sir. {ASK['question']}")
        own = "They are unused, sir. Shall I remove the old lamp packages from this box, then?"
        self.assertEqual(questions.put(own, blocks), own)
        self.assertTrue(questions.put(f"{ASK['question']} Or shall I dim the lights?", blocks).endswith(ASK["question"]))

    def test_telegram_gets_the_whole_command_in_parts(self):
        command = "sudo sh -c 'echo \"" + "<&>" * 2000 + "\" > /etc/lamp.conf'"
        cards = bot.command_cards([{"kind": "code", "question": "q1", "code": command}, {"kind": "code", "code": "ls"}])
        self.assertTrue(all(len(card) < 4000 for card in cards))
        text = "".join(card.removeprefix("<pre>").removesuffix("</pre>") for card in cards)
        self.assertEqual(text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"), command)

    def test_a_picked_yes_is_only_voided_by_a_limit(self):
        block = {"fields": [{"label": "Command", "value": UNITS}]}
        self.asks(block, options=("Yes, remove them", "No, keep the packages"), text=COMPLAINT)
        self.allowed(UNITS)
        for text in ("but not the themes", "wait until tonight", "only lampd"):
            self.asks(block, options=("Yes, remove them", "No, keep the packages"), text=text)
            self.refused(UNITS, text)

    def test_a_merge_is_as_strict_as_before(self):
        block = {"kind": "merge_pr", "target": "acme/lamp", "fields": [{"label": "Pull request", "value": "#12"}]}
        self.asks(block, options=RUN, text=COMPLAINT)
        self.refused("gh pr merge 12 -R acme/lamp", "merge_pr")


class TestChat(PlainCase):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            self.patch(target, "get_config", lambda: {"hub_token": TOKEN})
        self.client = TestClient(server.app)

    def chat(self, text, turn, source="phone", guard=None, **more):
        ask = mock.AsyncMock(side_effect=turn)
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"), \
                mock.patch.object(server.lockguard, "for_turn", return_value=guard or lockguard.Guard()):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": source, **more})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), ask

    async def asking(self, conv, text, **more):
        questions.ask(conv, ASK)
        blocks = questions.claim(conv, 0)
        return brains.Turn(text=questions.put("They are unused, sir.", blocks), backend="claude", objects=blocks)

    async def running(self, conv, text, **more):
        self.ran = rules.refusal("Bash", conv, {"command": UNITS}, "/")
        return brains.Turn(text="Done, sir.", backend="claude")

    def test_he_is_asked_in_the_chat_and_his_yes_runs_it(self):
        first, _ = self.chat("clean up the lamp packages", self.asking)
        self.assertTrue(first["reply"].endswith(ASK["question"]))
        self.assertEqual(self.client.get("/v1/questions", headers=HEADERS).json()["questions"], [])
        self.assertEqual(self.client.get("/v1/needs", headers=HEADERS).json()["needs"], [])
        second, ask = self.chat("yes, do it", self.running)
        self.assertIsNone(self.ran)
        self.assertNotIn(UNITS, ask.call_args.args[1])
        self.assertIn(UNITS, "\n".join(ask.call_args.kwargs["notes"]))
        self.assertEqual(db.get_message(second["user_id"])["meta"]["objects"], [])

    def test_a_condition_reaches_the_turn_as_a_note(self):
        self.chat("clean up the lamp packages", self.asking)
        _, ask = self.chat("yes, but not the themes", self.running)
        self.assertIn("but", self.ran)
        self.assertEqual(ask.call_args.args[1], "yes, but not the themes")
        self.assertIn("may not run", "\n".join(ask.call_args.kwargs["notes"]))

    def test_a_yes_from_a_locked_desk_does_not_count(self):
        self.chat("clean up the lamp packages", self.asking)
        self.chat("yes", self.running, source="voice", guard=lockguard.Guard(kind="voice", screen="locked", restricted=True))
        self.assertIsNotNone(self.ran)
        self.chat("yes", self.running)
        self.assertIn("something else was said", self.ran)

    def test_a_yes_too_short_to_tell_the_voice_by_does_not_count(self):
        self.chat("clean up the lamp packages", self.asking)
        _, ask = self.chat("yes, go ahead", self.running, source="voice", voice="unchecked")
        self.assertIsNotNone(self.ran)
        self.assertIn("whole sentence", "\n".join(ask.call_args.kwargs["notes"]))
        self.chat("clean up the lamp packages", self.asking)
        self.chat("yes, go ahead", self.running, source="voice")
        self.assertIsNone(self.ran)

    def test_a_no_too_short_to_tell_the_voice_by_counts(self):
        self.chat("clean up the lamp packages", self.asking)
        self.chat("no", self.running, source="voice", voice="unchecked")
        self.chat("yes, do it", self.running, source="voice")
        self.assertIsNotNone(self.ran)

    def test_the_tool_goes_through_the_hub(self):
        def post(url, headers=None, json=None, timeout=None):
            return self.client.post(url[url.index("/v1/"):], headers=headers, json=json)

        with mock.patch.object(mcp_server, "get_config", return_value={"hub_token": TOKEN}):
            said = mcp_server.ask_through_hub("ask_user", dict(ASK, machine="lampbox"), "main", post=post)
            self.assertIn("whose last sentence is the question itself: " + ASK["question"], said)
            card = questions.pending("main")[0]
            self.assertEqual((card["command"], card["machine"]), (UNITS, "lampbox"))
            said = mcp_server.ask_through_hub("ask_user", dict(ASK, command="ls /srv"), "main", post=post)
            self.assertIn("not asked: nothing in this command runs as root", said)

    def test_the_question_is_spoken_when_the_reply_left_it_out(self):
        first, _ = self.chat("clean up the lamp packages", self.asking, source="voice")
        self.assertTrue(first["reply"].endswith(ASK["question"]))
        self.assertNotIn("say", first)

    def test_a_yes_before_he_heard_the_question_does_not_count(self):
        self.chat("clean up the lamp packages", self.asking, source="voice", client_id="line-1")
        self.chat("yes", self.running, source="voice", client_id="line-2", unsaid=["line-1"])
        self.assertIn("before he had heard the question", self.ran)

    def test_no_tap_answers_it(self):
        self.chat("clean up the lamp packages", self.asking)
        card = questions.listed()[0]
        response = self.client.post(f"/v1/questions/{card['id']}/answer", headers=HEADERS, json={"choices": [0], "source": "phone"})
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
